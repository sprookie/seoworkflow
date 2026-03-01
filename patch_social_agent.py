import sys

content = open("backend/social_agent.py").read()

content = content.replace(
    "async def _run_campaign_agent(\n    campaign_id: int,\n    archive_path: str,\n    target_platforms: str,\n) -> None:",
    "async def _run_campaign_agent(\n    campaign_id: int,\n    archive_path: str,\n    target_platforms: str,\n    start_date: str = None,\n) -> None:"
)

user_msg_old = """        user_message = (
            f"请处理用户上传的素材包并完成社媒内容生成任务。\\n\\n"
            f"- 素材包路径（绝对路径）: {archive_path}\\n"
            f"- campaign_id: {campaign_id}\\n"
            f"- 目标平台: {target_platforms}\\n\\n"
            f"请参考相关的 skill 规范完成全链路工作：解压素材包、解析文档、提取品牌信息、"
            f"生成一周帖子计划、保存到数据库排期队列。"
        )"""

user_msg_new = """        start_date_info = f"\\n- 排期起始时间: {start_date}" if start_date else ""
        user_message = (
            f"请处理用户上传的素材包并完成社媒内容生成任务。\\n\\n"
            f"- 素材包路径（绝对路径）: {archive_path}\\n"
            f"- campaign_id: {campaign_id}\\n"
            f"- 目标平台: {target_platforms}{start_date_info}\\n\\n"
            f"请参考相关的 skill 规范完成全链路工作：解压素材包、解析文档、提取品牌信息、"
            f"生成一周帖子计划、保存到数据库排期队列。"
        )"""
content = content.replace(user_msg_old, user_msg_new)

upload_old = """async def upload_and_create_campaign(
    name: str,
    target_platforms: str = "linkedin",
    file: UploadFile = File(...),"""

upload_new = """async def upload_and_create_campaign(
    name: str,
    target_platforms: str = "linkedin",
    start_date: Optional[str] = None,
    file: UploadFile = File(...),"""

content = content.replace(upload_old, upload_new)

upload_bg_task_old = """    background_tasks.add_task(
        _run_campaign_agent,
        campaign_id=campaign.id,
        archive_path=str(archive_path),
        target_platforms=target_platforms,
    )"""

upload_bg_task_new = """    background_tasks.add_task(
        _run_campaign_agent,
        campaign_id=campaign.id,
        archive_path=str(archive_path),
        target_platforms=target_platforms,
        start_date=start_date,
    )"""
content = content.replace(upload_bg_task_old, upload_bg_task_new)

demo_old = """async def create_meco_demo_campaign(
    target_platforms: str = "linkedin,twitter",
    name: str = "MECO Demo Campaign",
    background_tasks: BackgroundTasks = BackgroundTasks(),"""

demo_new = """async def create_meco_demo_campaign(
    target_platforms: str = "linkedin,twitter",
    name: str = "MECO Demo Campaign",
    start_date: Optional[str] = None,
    background_tasks: BackgroundTasks = BackgroundTasks(),"""

content = content.replace(demo_old, demo_new)

demo_bg_task_old = """    background_tasks.add_task(
        _run_campaign_agent,
        campaign_id=campaign.id,
        archive_path=str(meco_archive_path),
        target_platforms=target_platforms,
    )"""

demo_bg_task_new = """    background_tasks.add_task(
        _run_campaign_agent,
        campaign_id=campaign.id,
        archive_path=str(meco_archive_path),
        target_platforms=target_platforms,
        start_date=start_date,
    )"""

content = content.replace(demo_bg_task_old, demo_bg_task_new)

open("backend/social_agent.py", "w").write(content)
