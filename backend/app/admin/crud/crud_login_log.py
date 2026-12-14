from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy import delete as sa_delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy_crud_plus import CRUDPlus

from backend.app.admin.model import LoginLog
from backend.app.admin.schema.login_log import CreateLoginLogParam


class CRUDLoginLog(CRUDPlus[LoginLog]):
    """登录日志数据库操作类"""

    async def get_select(self, username: str | None, status: int | None, ip: str | None) -> Select:
        """
        获取登录日志列表查询表达式

        :param username: 用户名
        :param status: 登录状态
        :param ip: IP 地址
        :return:
        """
        filters = {}

        if username is not None:
            filters['username__like'] = f'%{username}%'
        if status is not None:
            filters['status'] = status
        if ip is not None:
            filters['ip__like'] = f'%{ip}%'

        return await self.select_order('created_time', 'desc', **filters)

    async def create(self, db: AsyncSession, obj: CreateLoginLogParam) -> None:
        """
        创建登录日志

        :param db: 数据库会话
        :param obj: 创建登录日志参数
        :return:
        """
        await self.create_model(db, obj, commit=True)

    async def delete(self, db: AsyncSession, pks: list[int]) -> int:
        """
        批量删除登录日志

        :param db: 数据库会话
        :param pks: 登录日志 ID 列表
        :return:
        """
        return await self.delete_model_by_column(db, allow_multiple=True, id__in=pks)

    async def delete_before(self, db: AsyncSession, before: datetime, *, limit: int | None = None) -> int:
        """
        删除指定时间前的登录日志，定时清理通过限量子查询锁定一批记录并跳过已锁定的行

        :param db: 数据库会话
        :param before: 入库时间上界（不含）
        :param limit: 每批删除数量，手动清空时不限制
        :return:
        """
        if limit is None:
            return await self.delete_model_by_column(db, allow_multiple=True, created_time__lt=before)

        ids = (
            select(LoginLog.id)
            .where(LoginLog.created_time < before)
            .order_by(LoginLog.created_time, LoginLog.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        result = await db.execute(
            sa_delete(LoginLog).where(LoginLog.id.in_(ids)).execution_options(synchronize_session=False)
        )
        return result.rowcount


login_log_dao: CRUDLoginLog = CRUDLoginLog(LoginLog)
