## 任务介绍

当前任务使用 Celery
实现，实施方案请查看 [#225](https://github.com/fastapi-practices/fastapi-best-architecture/discussions/225)

使用 `fba celery worker` 启动 gevent Worker。同步任务在 greenlet 中执行，异步任务通过 `TaskBase` 和 `run_await` 复用同一原生线程上的 asyncio 事件循环。任务函数可以直接使用 `async def`，无需额外包装

自定义异步任务基类需继承 `TaskBase`，重写 `__init__` 或 `on_bound` 时保留父类调用。任务主体及 `before_start`、`on_success`、`on_failure`、`on_retry`、`after_return` 支持返回可等待对象。协程内部直接使用 `await`，不要在同一事件循环中嵌套调用 `run_await`

任务通知通过 Socket.IO 发布，复用项目的 Redis 连接池。单次发布的排队和读写总时间受 `REDIS_TIMEOUT` 限制。Redis 异常或超时会记录警告，任务继续执行。通知可能丢失，任务状态以 Celery 结果后端为准

Worker 启动时会发现已启用插件根目录下的 `tasks.py`。安装、启停或更新包含任务的插件后，需重启 Worker

## 升级与回归验证

任务上下文适配使用了 Celery 的内部任务栈。升级 Celery、gevent 或 Python 后，在独立的 gevent Worker 中并发执行同步和异步任务，核对 `current_task.request.id` 与 `self.request.id` 是否一致，并验证重试、撤销和生命周期钩子

Celery 5.7.0 的 gevent Worker 使用 RabbitMQ 时，每接收一条消息可能额外等待 100 毫秒。当前仅在该版本的 gevent AMQP Worker 进程中按[上游修复](https://github.com/celery/celery/pull/11156)将事件连接读取等待调整为 1 毫秒，保留心跳和任务监控。升级到包含该修复的版本后，可移除 `configure_gevent_event_drain`

使用独立测试实例分别验证 Redis 和 RabbitMQ。批量提交任务时，核对实际并发、完成的任务 ID 和通知数量。重启消息代理后确认 Worker 能继续消费，再验证正常停机能等待运行中的任务结束。异常退出时，只有尚未确认的消息才有机会重新投递，使用延迟确认的任务需保证幂等

## 定时任务

在 `backend/app/task/tasks/beat.py` 文件内编写相关定时任务

### 简单任务

在 `backend/app/task/tasks/tasks.py` 文件内编写相关任务代码

### 层级任务

如果你想对任务进行目录层级划分，使任务结构更加清晰，你可以新建任意目录，但必须注意的是

1. 在 `backend/app/task/tasks` 目录下新建 python 包目录
2. 在新建目录下，务必添加 `tasks.py` 文件，并在此文件中编写相关任务代码

## 消息代理

你可以通过 `CELERY_BROKER` 控制消息代理选择，它支持 redis 和 rabbitmq

对于本地调试，建议使用 redis

对于线上环境，强制使用 rabbitmq

## Flower 只读监控

`fba celery flower` 默认启用只读模式，允许查看 worker 和任务，禁止撤销任务、调整进程池、关闭 worker 等管理操作。Supervisor 部署也显式启用只读模式。

需要管理操作时，使用 `fba celery flower --no-read-only`。部署方式可将 `fba_celery_flower.conf` 中的 `--read-only=True` 改为 `--read-only=False`。

Flower 2.2 对跨站写请求进行校验，反向代理应保留正确的 Host；同源 Basic Auth 页面无需额外的 cookie XSRF token。
