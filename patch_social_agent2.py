import sys

content = open("backend/social_agent.py").read()

new_endpoints = """
from pydantic import BaseModel

class PostUpdateRequest(BaseModel):
    content: str
    scheduled_at: str

@router.get("/posts", summary="查询所有的帖子(用于日历视图)")
def list_all_posts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    campaigns = db.query(SocialCampaign).filter(SocialCampaign.user_id == current_user.id).all()
    campaign_ids = [c.id for c in campaigns]
    
    if not campaign_ids:
        return {"posts": []}
        
    posts = db.query(ScheduledPost).filter(ScheduledPost.campaign_id.in_(campaign_ids)).all()
    
    return {
        "posts": [
            {
                "id": p.id,
                "campaign_id": p.campaign_id,
                "campaign_name": next((c.name for c in campaigns if c.id == p.campaign_id), "Unknown"),
                "platform": p.platform,
                "content": p.content,
                "status": p.status,
                "scheduled_at": p.scheduled_at.isoformat() if p.scheduled_at else None,
            }
            for p in posts
        ]
    }

@router.put("/posts/{post_id}", summary="修改帖子内容和时间")
def update_post(
    post_id: int,
    req: PostUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    post = db.query(ScheduledPost).filter(ScheduledPost.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="帖子不存在")
        
    campaign = db.query(SocialCampaign).filter(SocialCampaign.id == post.campaign_id, SocialCampaign.user_id == current_user.id).first()
    if not campaign:
        raise HTTPException(status_code=403, detail="无权修改该帖子")
        
    post.content = req.content
    try:
        dt = datetime.fromisoformat(req.scheduled_at.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.replace(tzinfo=None)
        post.scheduled_at = dt
    except Exception:
        pass
        
    db.commit()
    
    return {"status": "success"}
"""

content = content + new_endpoints

open("backend/social_agent.py", "w").write(content)
