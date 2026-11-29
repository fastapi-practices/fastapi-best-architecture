from importlib.metadata import version

from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.asyncio import AsyncioInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor as BaseSQLAlchemyInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from redis.observability.config import OTelConfig
from redis.observability.providers import get_observability_instance
from redis_fastapi import enable_telemetry as enable_redis_fastapi_sdk_telemetry

from backend.common.observability.resource import init_resource
from backend.core.conf import settings
from backend.database.db import get_database_engines
from backend.database.redis import redis_client


class SQLAlchemyInstrumentor(BaseSQLAlchemyInstrumentor):
    """保留依赖检查，仅扩展已验证的 SQLAlchemy 2.1.x 兼容范围"""

    _instance = None

    def instrumentation_dependencies(self) -> tuple[str, ...]:
        dependencies = tuple(super().instrumentation_dependencies())
        installed_sqlalchemy = version('sqlalchemy')
        # 上游 0.66b1 仍声明 sqlalchemy < 2.1.0，2.1.x 实测兼容
        if dependencies == ('sqlalchemy >= 1.0.0, < 2.1.0',) and installed_sqlalchemy.startswith('2.1.'):
            return (f'sqlalchemy == {installed_sqlalchemy}',)
        return dependencies


def init_tracer(resource: Resource) -> None:
    """
    初始化追踪器

    :param resource: 遥测资源
    :return:
    """
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=settings.GRAFANA_OTLP_GRPC_ENDPOINT, insecure=True)
    processor = BatchSpanProcessor(span_exporter=exporter)

    provider.add_span_processor(processor)
    trace.set_tracer_provider(provider)


def init_metrics(resource: Resource) -> None:
    """
    初始化指标

    :param resource: 遥测资源
    :return:
    """
    exporter = OTLPMetricExporter(endpoint=settings.GRAFANA_OTLP_GRPC_ENDPOINT, insecure=True)
    reader = PeriodicExportingMetricReader(exporter=exporter)
    provider = MeterProvider(resource=resource, metric_readers=[reader])

    metrics.set_meter_provider(provider)


def init_otel() -> None:
    """初始化 OpenTelemetry 链路追踪、指标与外部服务采集"""
    resource = init_resource(settings.GRAFANA_PROMETHEUS_APP_NAME)
    init_tracer(resource)
    init_metrics(resource)

    # Redis 原生指标
    redis_otel = get_observability_instance()
    redis_otel.init(OTelConfig())
    enable_redis_fastapi_sdk_telemetry()

    AsyncioInstrumentor().instrument()
    HTTPXClientInstrumentor().instrument()
    # 禁止在 stdlib root logger 安装 OTEL handler，避免与 loguru sink 重复推送
    LoggingInstrumentor().instrument(set_logging_format=True, enable_log_auto_instrumentation=False)
    RedisInstrumentor.instrument_client(client=redis_client)  # type: ignore
    SQLAlchemyInstrumentor().instrument(
        engines=[engine.sync_engine for engine in get_database_engines().values()],
        tracer_provider=trace.get_tracer_provider(),
        meter_provider=metrics.get_meter_provider(),
    )
