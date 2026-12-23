"""生产级社媒发布器：RQ 队列投递 + 数据库行锁幂等 + OAuth token 自动刷新 + 重试。"""

import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
from redis import Redis
from rq import Queue, Retry
from rq_scheduler import Scheduler

from backend.config import REDIS_URL
from backend.db.models import ScheduledPost, SocialConnection
from backend.db.session import SessionLocal
from backend.social import encrypt_secret, get_social_token, linkedin_api_headers

PUBLISH_QUEUE_NAME = "publish"
MAX_PUBLISH_ATTEMPTS = 3


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _redis() -> Redis:
    return Redis.from_url(REDIS_URL)


def enqueue_publish_post(
    post_id: int,
    user_id: int,
    *,
    run_at: Optional[datetime] = None,
) -> str:
    """投递立即或指定时间发布任务到 RQ，返回 job id。"""
    try:
        conn = _redis()
        conn.ping()
    except Exception as exc:
        raise RuntimeError(f"Redis 队列不可用，无法投递发布任务: {exc}") from exc

    retry = Retry(max=MAX_PUBLISH_ATTEMPTS, interval=[30, 120, 600])
    kwargs = {
        "retry": retry,
        "timeout": 180,
        "result_ttl": 86400,
        "failure_ttl": 7 * 86400,
    }
    if run_at is not None and run_at > _utcnow():
        sched = Scheduler(connection=conn, queue_name=PUBLISH_QUEUE_NAME)
        job = sched.enqueue_at(run_at, "backend.publishing.publish_post_task", post_id, user_id, **kwargs)
        return job.id

    q = Queue(PUBLISH_QUEUE_NAME, connection=conn)
    job = q.enqueue("backend.publishing.publish_post_task", post_id, user_id, **kwargs)
    return job.id


async def _refresh_linkedin_token(db, conn_row: SocialConnection) -> None:
    """使用 refresh_token 刷新过期的 LinkedIn access_token 并加密入库。"""
    refresh_token = get_social_token(db, conn_row, "refresh_token")
    client_id = os.getenv("LINKEDIN_CLIENT_ID")
    client_secret = os.getenv("LINKEDIN_CLIENT_SECRET")
    if not refresh_token or not client_id or not client_secret:
        raise RuntimeError("LinkedIn token 已过期且缺少 refresh_token / OAuth 配置，请重新连接账号")

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://www.linkedin.com/oauth/v2/accessToken",
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": client_id,
                "client_secret": client_secret,
            },
        )
    if resp.status_code != 200:
        raise RuntimeError(f"LinkedIn token 刷新失败 ({resp.status_code})，请重新连接账号")
    payload = resp.json()
    new_access = payload.get("access_token")
    if not new_access:
        raise RuntimeError("LinkedIn token 刷新响应缺少 access_token")

    conn_row.access_token = encrypt_secret(new_access)
    if payload.get("refresh_token"):
        conn_row.refresh_token = encrypt_secret(payload["refresh_token"])
    expires_in = int(payload.get("expires_in", 3600))
    conn_row.expires_at = _utcnow() + timedelta(seconds=expires_in)
    db.add(conn_row)
    db.commit()


async def ensure_fresh_access_token(db, conn_row: SocialConnection) -> str:
    if conn_row.platform == "linkedin" and conn_row.expires_at:
        if conn_row.expires_at <= _utcnow() + timedelta(minutes=5) and conn_row.refresh_token:
            await _refresh_linkedin_token(db, conn_row)
    return get_social_token(db, conn_row, "access_token") or ""


async def _publish_to_linkedin_native(access_token: str, text: str, account_id: Optional[str] = None) -> str:
    """发布 LinkedIn 帖子（组织或会员），返回外部帖子 URN；非 2xx 抛异常交给 RQ 重试。"""
    async with httpx.AsyncClient(timeout=30.0) as client:
        if account_id and account_id.startswith("urn:li:"):
            author_urn = account_id
        else:
            uinfo = await client.get("https://api.linkedin.com/v2/userinfo", headers=linkedin_api_headers(access_token))
            if uinfo.status_code != 200:
                raise RuntimeError(f"LinkedIn 获取用户信息失败 ({uinfo.status_code}): {uinfo.text[:300]}")
            author_urn = f"urn:li:person:{uinfo.json().get('sub')}"

        body = {
            "author": author_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {"text": text},
                    "shareMediaCategory": "NONE",
                }
            },
            "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"},
        }
        resp = await client.post("https://api.linkedin.com/v2/ugcPosts", json=body, headers=linkedin_api_headers(access_token))
        if resp.status_code not in (200, 201):
            raise RuntimeError(f"LinkedIn 发布失败 ({resp.status_code}): {resp.text[:500]}")
        return resp.headers.get("x-restli-id") or resp.headers.get("x-linkedin-id") or "published"


async def _publish_post_async(post_id: int, user_id: int) -> dict[str, Any]:
    db = SessionLocal()
    try:
        # 数据库行级锁保证多 worker 下同一帖子不会被并发发布两次
        q = db.query(ScheduledPost).filter(ScheduledPost.id == post_id, ScheduledPost.user_id == user_id)
        if db.get_bind().dialect.name == "postgresql":
            q = q.with_for_update()
        post = q.first()
        if not post:
            return {"ok": False, "post_id": post_id, "error": "post not found for user"}
        if post.status == "published":
            return {"ok": True, "post_id": post_id, "skipped": True, "reason": "already published"}

        post.status = "publishing"
        db.commit()

        conn_row = (
            db.query(SocialConnection)
            .filter(SocialConnection.user_id == user_id, SocialConnection.platform == post.platform)
            .first()
        )
        if not conn_row:
            post.status = "failed"
            post.publish_result = json.dumps({"error": f"未连接 {post.platform} 账号，请先在设置中连接后再发布"}, ensure_ascii=False)
            db.commit()
            return {"ok": False, "post_id": post_id, "error": "platform account not connected"}

        try:
            access_token = await ensure_fresh_access_token(db, conn_row)
            if post.platform == "linkedin":
                external_id = await _publish_to_linkedin_native(access_token, post.content or "", conn_row.account_id)
                result = {"ok": True, "platform": "linkedin", "external_id": external_id, "published_at": _utcnow().isoformat()}
            else:
                post.status = "failed"
                post.publish_result = json.dumps({"error": f"暂不支持自动发布平台: {post.platform}"}, ensure_ascii=False)
                db.commit()
                return {"ok": False, "error": f"unsupported platform {post.platform}"}
        except Exception as exc:
            post.status = "failed"
            post.publish_result = json.dumps({"error": str(exc)[:2000], "failed_at": _utcnow().isoformat()}, ensure_ascii=False)
            db.commit()
            raise  # 交给 RQ Retry 按退避间隔重试

        post.status = "published"
        post.published_at = _utcnow()
        post.publish_result = json.dumps(result, ensure_ascii=False)
        db.commit()
        return result
    finally:
        db.close()


def publish_post_task(post_id: int, user_id: int) -> dict[str, Any]:
    """RQ Worker 同步入口。"""
    return asyncio.run(_publish_post_async(post_id, user_id))


def claim_and_enqueue_due_posts(now: Optional[datetime] = None, limit: int = 100) -> list[str]:
    """使用 `FOR UPDATE SKIP LOCKED` 领取到期排期帖子并投递 RQ，防止多调度实例重复领取。"""
    current = now or _utcnow()
    db = SessionLocal()
    enqueued: list[str] = []
    try:
        q = (
            db.query(ScheduledPost)
            .filter(
                ScheduledPost.status == "queued",
                ScheduledPost.scheduled_at.isnot(None),
                ScheduledPost.scheduled_at <= current,
            )
            .order_by(ScheduledPost.scheduled_at.asc())
            .limit(limit)
        )
        if db.get_bind().dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)
        due_posts = q.all()
        for p in due_posts:
            try:
                job_id = enqueue_publish_post(p.id, p.user_id)
                p.status = "publishing"
                enqueued.append(job_id)
            except Exception:
                # 队列暂不可用时保留 queued 状态，下一轮重试
                db.rollback()
                break
        db.commit()
    finally:
        db.close()
    return enqueued
