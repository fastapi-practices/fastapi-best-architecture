import asyncio
import os
import threading
import weakref

from collections.abc import Awaitable, Callable
from contextvars import Context
from functools import wraps
from inspect import isawaitable
from typing import Any

from gevent.monkey import get_original, is_module_patched

# 同一原生线程的 greenlet 共用运行器，重入标记只属于运行循环的 greenlet
_native_context = get_original('threading', 'local')()
_runner_context = threading.local()


class _GeventEventLoop(asyncio.SelectorEventLoop):
    """同一原生线程的其他 greenlet 提交回调时也要唤醒事件循环"""

    def call_soon(self, callback: Callable[..., Any], *args: Any, context: Context | None = None) -> asyncio.Handle:
        # asyncio 按原生线程判断当前循环，跨 greenlet 的 Future 完成和取消可能只入队而不唤醒
        if self.is_running() and not getattr(_runner_context, 'active', False):
            return self.call_soon_threadsafe(callback, *args, context=context)
        return super().call_soon(callback, *args, context=context)


class _TaskRunner:
    """在后台线程上运行 asyncio 事件循环的任务运行器"""

    def __init__(self) -> None:
        self.pid = os.getpid()
        self.__loop: asyncio.AbstractEventLoop | None = None
        self.__lock = threading.RLock()

    @staticmethod
    def _close(pid: int, loop: asyncio.AbstractEventLoop, thread: threading.Thread) -> None:
        """调用线程退出时取消后台任务并回收循环，子进程不操作父进程的运行器"""
        if os.getpid() != pid or not thread.is_alive() or not loop.is_running():
            return

        async def cancel_pending_tasks() -> None:
            current_task = asyncio.current_task()
            pending_tasks = [task for task in asyncio.all_tasks() if task is not current_task]
            for task in pending_tasks:
                task.cancel()
            await asyncio.gather(*pending_tasks, return_exceptions=True)
            await loop.shutdown_asyncgens()

        try:
            asyncio.run_coroutine_threadsafe(cancel_pending_tasks(), loop).result()
        finally:
            loop.call_soon_threadsafe(loop.stop)
            thread.join()

    @staticmethod
    def _target(loop: asyncio.AbstractEventLoop) -> None:
        """后台线程的目标函数"""
        _runner_context.active = True
        try:
            loop.run_forever()
        finally:
            _runner_context.active = False
            loop.close()

    def get_loop(self) -> asyncio.AbstractEventLoop:
        """按需启动常驻事件循环，保留跨调用的后台任务"""
        with self.__lock:
            if self.__loop is None:
                loop = _GeventEventLoop() if is_module_patched('threading') else asyncio.new_event_loop()
                name = f'TaskRunner-{self.pid}-{threading.get_native_id()}'
                thread = threading.Thread(target=self._target, args=(loop,), daemon=True, name=name)
                thread.start()
                weakref.finalize(self, self._close, self.pid, loop, thread)
                self.__loop = loop
            return self.__loop


def _wait_for_result[T](awaitable: Awaitable[T]) -> T:
    """在目标循环等待结果，并在调用方被中断时传递取消信号"""
    if asyncio.isfuture(awaitable):
        if awaitable.done():
            return awaitable.result()
        # Future 必须在创建它的循环中等待
        loop = awaitable.get_loop()
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        if not loop.is_running():
            if current_loop is not None:
                raise RuntimeError('事件循环运行时不能同步等待 Future')
            return loop.run_until_complete(awaitable)
        if current_loop is loop and not isinstance(loop, _GeventEventLoop):
            raise RuntimeError('不能在 Future 所属事件循环中同步等待')
    else:
        runner: _TaskRunner | None = getattr(_native_context, 'runner', None)
        if runner is None or runner.pid != os.getpid():
            runner = _native_context.runner = _TaskRunner()
        loop = runner.get_loop()

    async def wait_for_result() -> T:
        return await awaitable

    future = asyncio.run_coroutine_threadsafe(wait_for_result(), loop)
    try:
        return future.result()
    except BaseException:
        future.cancel()
        raise


def run_await[T](coro: Callable[..., Awaitable[T]]) -> Callable[..., T]:
    """将协程包装在函数中，直到它执行完为止"""

    @wraps(coro)
    def wrapped(*args: Any, **kwargs: Any) -> T:
        inner = coro(*args, **kwargs)
        if not isawaitable(inner):
            raise TypeError(f'预期为可等待对象，实际为 {type(inner)}')
        if getattr(_runner_context, 'active', False):
            if asyncio.iscoroutine(inner):
                inner.close()
            raise RuntimeError('run_await 不能在自身事件循环线程中同步等待')
        return _wait_for_result(inner)

    wrapped.__doc__ = coro.__doc__
    return wrapped
