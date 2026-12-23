"""独立调度服务：定时把到期 scheduled_posts 投递到 publish RQ 队列。

启动方式：
  python -m backend.scheduler

可靠性：
- PostgreSQL `FOR UPDATE SKIP LOCKED` 多实例安全领取，无需全局单点锁；
- 队列不可用时保留 queued 状态下一轮重试；
- 同时通过 rq-scheduler 注册周期任务兼容基于 Redis 的调度观测。
"""

import logging
import os
import time
from datetime import datetime, timedelta, timezone

from backend.publishing import claim_and_enqueue_due_posts

logger = logging.getLogger("scheduler")


def reap_expired_agent_leases() -> int:
    from backend.db.models import AgentRun
    from backend.db.session import SessionLocal

    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        cutoff = now - timedelta(minutes=2)
        stale = (
            db.query(AgentRun)
            .filter(
                AgentRun.status.in_(["queued", "running"]),
                AgentRun.lease_expires_at.isnot(None),
                AgentRun.lease_expires_at < cutoff,
            )
            .all()
        )
        for r in stale:
            r.status = "error"
            r.error = "Run lease expired and reaped by scheduler"
            r.updated_at = now
        db.commit()
        return len(stale)
    finally:
        db.close()


def run_once() -> list[str]:
    return claim_and_enqueue_due_posts()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    interval = int(os.getenv("SCHEDULER_INTERVAL_SECONDS", "30"))
    logger.info("scheduler started, interval=%ss", interval)
    while True:
        try:
            ids = run_once()
            if ids:
                logger.info("dispatched %d scheduled posts", len(ids))
            reaped = reap_expired_agent_leases()
            if reaped:
                logger.info("reaped %d expired agent runs", reaped)
        except Exception as exc:
            logger.exception("scheduler tick failed: %s", exc)
        time.sleep(max(5, interval))


if __name__ == "__main__":
    main()
