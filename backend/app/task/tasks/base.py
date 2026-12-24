from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from functools import wraps
from inspect import isawaitable
from typing import Any

from billiard.einfo import ExceptionInfo
from celery import Celery, Task
from celery._state import _task_stack
from celery.app.task import Context
from celery.utils.threads import LocalManager, LocalStack, get_ident
from sqlalchemy.exc import SQLAlchemyError

from backend.common.socketio.actions import task_notification
from backend.core.conf import settings
from backend.utils.async_helper import run_await

_async_context: ContextVar[object | None] = ContextVar('celery_async_context', default=None)


def _get_task_ident() -> object:
    """同步任务沿用 Celery 的 greenlet 标识，异步任务使用独立的上下文标识"""
    return _async_context.get() or get_ident()


class TaskBase(Task):
    """Celery 任务基类"""

    autoretry_for = (SQLAlchemyError,)
    max_retries = settings.CELERY_TASK_MAX_RETRIES
    request_stack: LocalStack

    @classmethod
    def on_bound(cls, app: Celery) -> None:
        super().on_bound(app)
        # current_task 和 self.request 分别来自 Celery 的任务栈和请求栈
        LocalManager([_task_stack, cls.request_stack], ident_func=_get_task_ident)

    def __init__(self) -> None:
        super().__init__()
        # 在 Celery 注册自动重试前完成适配，确保协程异常进入原生重试流程
        for name in ('run', 'before_start', 'on_success', 'on_failure', 'on_retry', 'after_return'):
            setattr(self, name, self._wrap_task_method(getattr(self, name)))

    def _wrap_task_method(self, method: Callable[..., Any]) -> Callable[..., Any]:
        """同步装饰器可能隐藏协程函数，按实际返回值决定是否等待"""

        @wraps(method)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            result = method(*args, **kwargs)
            if isawaitable(result):
                return self._await_result(result, self.request)
            return result

        return wrapped

    @run_await
    async def _await_result(self, result: Awaitable[Any], request: Context) -> Any:
        # Worker 撤销任务后，协程的 finally 仍需访问原请求
        token = _async_context.set(object())
        _task_stack.push(self)
        self.request_stack.push(request)
        try:
            return await result
        finally:
            self.request_stack.pop()
            _task_stack.pop()
            _async_context.reset(token)

    async def before_start(self, task_id: str, args: Sequence[Any], kwargs: dict[str, Any]) -> None:
        """
        任务开始前执行钩子

        :param task_id: 任务 ID
        :return:
        """
        await task_notification(msg=f'任务 {task_id} 开始执行')

    async def on_success(self, retval: Any, task_id: str, args: Sequence[Any], kwargs: dict[str, Any]) -> None:
        """
        任务成功后执行钩子

        :param retval: 任务返回值
        :param task_id: 任务 ID
        :return:
        """
        await task_notification(msg=f'任务 {task_id} 执行成功')

    async def on_failure(
        self, exc: Exception, task_id: str, args: Sequence[Any], kwargs: dict[str, Any], einfo: ExceptionInfo
    ) -> None:
        """
        任务失败后执行钩子

        :param exc: 异常对象
        :param task_id: 任务 ID
        :param einfo: 异常信息
        :return:
        """
        await task_notification(msg=f'任务 {task_id} 执行失败')
