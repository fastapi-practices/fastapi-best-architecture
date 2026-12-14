from celery import shared_task

from backend.app.admin.service.login_log_service import login_log_service
from backend.app.admin.service.opera_log_service import opera_log_service
from backend.database.db import async_db_session


@shared_task(ignore_result=True, store_errors_even_if_ignored=True)
async def delete_db_opera_log() -> str:
    """每次调度只清理一批过期操作日志"""
    async with async_db_session.begin() as db:
        await opera_log_service.delete_expired(db=db)
    return 'Success'


@shared_task(ignore_result=True, store_errors_even_if_ignored=True)
async def delete_db_login_log() -> str:
    """每次调度只清理一批过期登录日志"""
    async with async_db_session.begin() as db:
        await login_log_service.delete_expired(db=db)
    return 'Success'
