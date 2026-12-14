import inspect
import logging
import re
import sys

from datetime import timedelta
from typing import Any

from loguru import logger

from backend.core.conf import settings
from backend.core.path_conf import LOG_DIR
from backend.utils.trace_id import get_request_trace_id


class InterceptHandler(logging.Handler):
    """
    日志拦截处理器，用于将标准库的日志重定向到 loguru

    参考：https://loguru.readthedocs.io/en/stable/overview.html#entirely-compatible-with-standard-logging
    """

    def emit(self, record: logging.LogRecord) -> None:
        # 获取对应的 Loguru 级别（如果存在）
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        # 查找记录日志消息的调用者
        frame, depth = inspect.currentframe(), 0
        while frame and (depth == 0 or frame.f_code.co_filename == logging.__file__):
            frame = frame.f_back
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


def default_formatter(record: dict) -> str:
    """
    默认日志格式化程序

    :param record: Loguru Record 对象
    :return:
    """
    # 重写 sqlalchemy echo 输出
    # https://github.com/sqlalchemy/sqlalchemy/discussions/12791
    record_name = record['name'] or ''
    if record_name.startswith('sqlalchemy'):
        record['message'] = re.sub(r'\s+', ' ', record['message']).strip()

    base_format = settings.LOG_FORMAT if settings.LOG_FORMAT.endswith('\n') else f'{settings.LOG_FORMAT}\n'
    if record.get('exception') is not None:
        base_format += '{exception}\n'

    return base_format


def request_id_filter(record: dict) -> bool:
    """
    请求 ID 过滤器

    :param record: Loguru Record 对象
    :return:
    """
    rid = get_request_trace_id()
    record['request_id'] = rid[: settings.TRACE_ID_LOG_LENGTH]
    return True


def setup_logging() -> None:
    """
    设置日志处理器

    参考：
    - https://github.com/benoitc/gunicorn/issues/1572#issuecomment-638391953
    - https://github.com/pawamoy/pawamoy.github.io/issues/17
    """
    # 设置根日志处理器和级别
    logging.root.handlers = [InterceptHandler()]
    logging.root.setLevel(settings.LOG_STD_LEVEL)

    for name in logging.root.manager.loggerDict.keys():
        # 清空所有默认日志处理器
        logging.getLogger(name).handlers = []

        # 配置日志传播规则
        if 'uvicorn.access' in name or 'watchfiles.main' in name:
            logging.getLogger(name).propagate = False
        else:
            logging.getLogger(name).propagate = True

        # Debug log handlers
        # logging.debug(f'{logging.getLogger(name)}, {logging.getLogger(name).propagate}')

    # 移除 loguru 默认处理器
    logger.remove()

    # 配置 loguru 处理器
    logger.configure(
        handlers=[  # type: ignore[arg-type]
            {
                'sink': sys.stdout,
                'level': settings.LOG_STD_LEVEL,
                'format': default_formatter,
                'filter': lambda record: request_id_filter(record),
            }
        ]
    )


def set_custom_logfile() -> None:
    """设置自定义日志文件"""
    # 日志文件通用配置
    # https://loguru.readthedocs.io/en/stable/api/logger.html#loguru._logger.Logger.add
    log_config: dict[str, Any] = {
        'format': default_formatter,
        'enqueue': True,
        'rotation': ['00:00', settings.LOG_FILE_ROTATION_SIZE],
        'compression': 'gz',
    }

    if settings.LOG_FILE_ACCESS_ENABLE:
        logger.add(
            LOG_DIR / settings.LOG_ACCESS_FILENAME,
            level=settings.LOG_FILE_ACCESS_LEVEL,
            filter=lambda record: record['level'].no <= 25 and request_id_filter(record),
            retention=timedelta(days=settings.LOG_FILE_ACCESS_RETENTION_DAYS),
            backtrace=False,
            diagnose=False,
            **log_config,
        )

    # 标准错误文件
    logger.add(
        LOG_DIR / settings.LOG_ERROR_FILENAME,
        level=settings.LOG_FILE_ERROR_LEVEL,
        filter=lambda record: record['level'].no >= 30 and request_id_filter(record),
        retention=timedelta(days=settings.LOG_FILE_ERROR_RETENTION_DAYS),
        backtrace=True,
        diagnose=True,
        **log_config,
    )


# 创建 logger 实例
log = logger
