from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy import delete as sa_delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy_crud_plus import CRUDPlus

from backend.app.admin.model import OperaLog
from backend.app.admin.schema.opera_log import CreateOperaLogParam


class CRUDOperaLog(CRUDPlus[OperaLog]):
    """操作日志数据库操作类"""

    async def get_select(self, username: str | None, status: int | None, ip: str | None) -> Select:
        """
        获取操作日志列表查询表达式

        :param username: 用户名
        :param status: 操作状态
        :param ip: IP 地址
        :return:
        """
        filters = {}

        if username is not None:
            filters['username__like'] = f'%{username}%'
        if status is not None:
            filters['status__eq'] = status
        if ip is not None:
            filters['ip__like'] = f'%{ip}%'

        return await self.select_order('created_time', 'desc', **filters)

    async def create(self, db: AsyncSession, obj: CreateOperaLogParam) -> None:
        """
        创建操作日志

        :param db: 数据库会话
        :param obj: 操作日志创建参数
        :return:
        """
        await self.create_model(db, obj)

    async def bulk_create(self, db: AsyncSession, objs: list[CreateOperaLogParam]) -> None:
        """
        批量创建操作日志

        :param db: 数据库会话
        :param objs: 操作日志创建参数列表
        :return:
        """
        await self.create_models(db, objs)

    async def delete(self, db: AsyncSession, pks: list[int]) -> int:
        """
        批量删除操作日志

        :param db: 数据库会话
        :param pks: 操作日志 ID 列表
        :return:
        """
        return await self.delete_model_by_column(db, allow_multiple=True, id__in=pks)

    async def delete_before(self, db: AsyncSession, before: datetime, *, limit: int | None = None) -> int:
        """
        删除指定时间前的操作日志，定时清理通过限量子查询锁定一批记录并跳过已锁定的行

        :param db: 数据库会话
        :param before: 入库时间上界（不含）
        :param limit: 每批删除数量，手动清空时不限制
        :return:
        """
        if limit is None:
            return await self.delete_model_by_column(db, allow_multiple=True, created_time__lt=before)

        ids = (
            select(OperaLog.id)
            .where(OperaLog.created_time < before)
            .order_by(OperaLog.created_time, OperaLog.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        result = await db.execute(
            sa_delete(OperaLog).where(OperaLog.id.in_(ids)).execution_options(synchronize_session=False)
        )
        return result.rowcount


opera_log_dao: CRUDOperaLog = CRUDOperaLog(OperaLog)
