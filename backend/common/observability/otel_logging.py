from typing import Any

from opentelemetry import _logs
from opentelemetry.context import get_current
from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs._internal import std_to_otel
from opentelemetry.sdk._logs._internal.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource

from backend.common.log import log, request_id_filter
from backend.common.observability.resource import init_resource
from backend.core.conf import settings


def init_logging(resource: Resource) -> None:
    """
    初始化日志

    :param resource: 遥测资源
    :return:
    """
    provider = LoggerProvider(resource=resource)
    exporter = OTLPLogExporter(endpoint=settings.GRAFANA_OTLP_GRPC_ENDPOINT, insecure=True)
    processor = BatchLogRecordProcessor(exporter=exporter)

    provider.add_log_record_processor(processor)
    _logs.set_logger_provider(provider)

    def otel_log_filter(record: dict[str, Any]) -> bool:
        """保留共享请求 ID，并在格式化前检查 OTEL 日志是否启用"""
        logger = provider.get_logger(record['name'])
        return request_id_filter(record) and logger.enabled(
            context=get_current(), severity_number=std_to_otel(record['level'].no)
        )

    otel_logging_handler = LoggingHandler(logger_provider=provider)
    log.add(
        otel_logging_handler,
        level=settings.LOG_STD_LEVEL,
        format=settings.LOG_FORMAT,
        filter=otel_log_filter,
    )


def init_otel_logging() -> None:
    """初始化 OpenTelemetry 日志导出"""
    resource = init_resource(settings.GRAFANA_PROMETHEUS_APP_NAME)
    init_logging(resource)
