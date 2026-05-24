"""
FoxGrow 监控指标采集模块

提供 FoxGrowMonitor 类，实现系统级和模块级指标采集：
- CPU/内存/网络使用率等系统指标
- Berty 连接数、Gossip 在线节点数、IPFS 存储量等模块指标
- Agent 任务队列深度等应用指标
- Prometheus 格式导出
"""

import asyncio
import contextlib
import logging
import os
import platform
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

import psutil

logger = logging.getLogger(__name__)


class MetricType(Enum):
    """指标类型枚举"""

    GAUGE = "gauge"  # 瞬时值
    COUNTER = "counter"  # 单调递增
    HISTOGRAM = "histogram"  # 分布统计


@dataclass
class Metric:
    """单个指标定义"""

    name: str
    type: MetricType
    value: float
    labels: dict[str, str] = field(default_factory=dict)
    help_text: str = ""
    timestamp_ms: int = 0

    def to_prometheus_line(self) -> str:
        """转换为 Prometheus 格式行"""
        # HELP 行
        help_line = f"# HELP {self.name} {self.help_text}\n" if self.help_text else ""
        # TYPE 行
        type_line = f"# TYPE {self.name} {self.type.value}\n"
        # 数据行
        labels_str = ""
        if self.labels:
            label_pairs = [f'{k}="{v}"' for k, v in self.labels.items()]
            labels_str = "{" + ",".join(label_pairs) + "}"

        timestamp = f" {self.timestamp_ms}" if self.timestamp_ms else ""
        return f"{help_line}{type_line}{self.name}{labels_str} {self.value}{timestamp}"


@dataclass
class MetricsSnapshot:
    """指标快照，包含所有采集到的指标"""

    timestamp: float
    system_metrics: dict[str, float] = field(default_factory=dict)
    module_metrics: dict[str, float] = field(default_factory=dict)
    agent_metrics: dict[str, float] = field(default_factory=dict)
    custom_metrics: list[Metric] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "timestamp": self.timestamp,
            "system": self.system_metrics,
            "modules": self.module_metrics,
            "agents": self.agent_metrics,
            "custom": [
                {
                    "name": m.name,
                    "type": m.type.value,
                    "value": m.value,
                    "labels": m.labels,
                }
                for m in self.custom_metrics
            ],
        }


class FoxGrowMonitor:
    """
    FoxGrow 监控指标采集器

    负责采集：
    1. 系统级指标：CPU/内存/磁盘/网络使用率
    2. 模块级指标：Berty、Gossip、IPFS 等模块状态
    3. Agent 指标：任务队列深度、执行统计
    4. 自定义业务指标

    支持 Prometheus 格式导出，可用于集成到监控系统。

    使用方式:
        monitor = FoxGrowMonitor(api_instance)
        snapshot = await monitor.collect_metrics()
        prom_text = monitor.export_prometheus(snapshot)
    """

    # 指标名称前缀
    METRIC_PREFIX = "foxgrow"

    def __init__(
        self,
        api_instance,
        collect_interval: float = 15.0,
        enable_system_metrics: bool = True,
        enable_module_metrics: bool = True,
        enable_agent_metrics: bool = True,
    ):
        """
        初始化监控器

        Args:
            api_instance: FoxGrowAPI 实例，用于获取模块状态
            collect_interval: 指标采集间隔（秒），默认 15
            enable_system_metrics: 是否采集系统指标
            enable_module_metrics: 是否采集模块指标
            enable_agent_metrics: 是否采集 Agent 指标
        """
        self._api = api_instance
        self._collect_interval = collect_interval
        self._enable_system_metrics = enable_system_metrics
        self._enable_module_metrics = enable_module_metrics
        self._enable_agent_metrics = enable_agent_metrics

        # 进程信息
        self._process = psutil.Process(os.getpid())
        self._start_time = time.time()

        # 网络统计基准
        self._net_io_last = psutil.net_io_counters()
        self._net_io_last_time = time.time()

        # 指标缓存
        self._last_snapshot: MetricsSnapshot | None = None

        # 后台采集任务
        self._collect_task: asyncio.Task | None = None
        self._shutdown_event = asyncio.Event()

    # ========================
    # 指标采集
    # ========================

    async def collect_metrics(self) -> MetricsSnapshot:
        """
        采集所有指标，返回快照

        按顺序采集：
        1. 系统指标（CPU/内存/磁盘/网络）
        2. 模块指标（Berty、Gossip、IPFS 等）
        3. Agent 指标（任务队列、执行统计）
        4. 自定义指标

        Returns:
            MetricsSnapshot: 指标快照
        """
        timestamp = time.time()
        snapshot = MetricsSnapshot(timestamp=timestamp)

        try:
            # 1. 系统指标
            if self._enable_system_metrics:
                snapshot.system_metrics = await self._collect_system_metrics()

            # 2. 模块指标
            if self._enable_module_metrics:
                snapshot.module_metrics = await self._collect_module_metrics()

            # 3. Agent 指标
            if self._enable_agent_metrics:
                snapshot.agent_metrics = await self._collect_agent_metrics()

            # 4. 自定义指标
            snapshot.custom_metrics = await self._collect_custom_metrics()

        except Exception as e:
            logger.error(f"Error collecting metrics: {e}")

        self._last_snapshot = snapshot
        return snapshot

    async def _collect_system_metrics(self) -> dict[str, float]:
        """采集系统级指标"""
        metrics = {}

        try:
            # CPU 使用率
            cpu_percent = self._process.cpu_percent(interval=0.1)
            metrics["cpu_percent"] = cpu_percent

            # 系统 CPU 使用率
            system_cpu_percent = psutil.cpu_percent(interval=0.1)
            metrics["system_cpu_percent"] = system_cpu_percent

            # 内存使用
            memory_info = self._process.memory_info()
            metrics["memory_rss_bytes"] = memory_info.rss
            metrics["memory_vms_bytes"] = memory_info.vms

            # 系统内存
            system_memory = psutil.virtual_memory()
            metrics["system_memory_percent"] = system_memory.percent
            metrics["system_memory_available_bytes"] = system_memory.available

            # 磁盘使用
            disk_usage = psutil.disk_usage("/")
            metrics["disk_usage_percent"] = disk_usage.percent
            metrics["disk_free_bytes"] = disk_usage.free

            # 网络 I/O
            net_io_current = psutil.net_io_counters()
            current_time = time.time()
            time_diff = current_time - self._net_io_last_time

            if time_diff > 0:
                metrics["network_bytes_sent_rate"] = (
                    net_io_current.bytes_sent - self._net_io_last.bytes_sent
                ) / time_diff
                metrics["network_bytes_recv_rate"] = (
                    net_io_current.bytes_recv - self._net_io_last.bytes_recv
                ) / time_diff

            # 更新基准
            self._net_io_last = net_io_current
            self._net_io_last_time = current_time

            # 进程数
            metrics["process_count"] = len(psutil.pids())

            # 系统启动时间
            boot_time = psutil.boot_time()
            metrics["system_uptime_seconds"] = time.time() - boot_time

            # 进程启动时间
            metrics["process_uptime_seconds"] = time.time() - self._start_time

        except Exception as e:
            logger.warning(f"Failed to collect system metrics: {e}")

        return metrics

    async def _collect_module_metrics(self) -> dict[str, float]:
        """采集模块级指标"""
        metrics = {}

        try:
            # 通过 API 获取状态（空指针保护）
            if self._api is None:
                logger.warning("Cannot collect module metrics: api instance is None")
                return metrics
            status = await self._api.get_status()

            # Berty 连接指标
            metrics["berty_connected"] = 1.0 if status.berty_connected else 0.0
            metrics["berty_active_connections"] = status.active_connections

            # 设备身份
            metrics["identity_loaded"] = 1.0 if status.identity_loaded else 0.0

            # Agent 统计
            metrics["agents_running"] = status.agents_running
            metrics["skills_registered"] = status.skills_registered

            # 网络设备
            metrics["devices_online"] = status.devices_online

            # 服务可用性
            metrics["ipfs_available"] = 1.0 if status.ipfs_available else 0.0
            metrics["rustdesk_available"] = 1.0 if status.rustdesk_available else 0.0

            # 企业功能
            metrics["enterprise_enabled"] = 1.0 if status.enterprise_enabled else 0.0

            # 进化学习
            metrics["evolution_learning"] = 1.0 if status.evolution_learning else 0.0

            # 错误计数
            metrics["error_count"] = len(status.errors)

        except Exception as e:
            logger.warning(f"Failed to collect module metrics: {e}")

        return metrics

    async def _collect_agent_metrics(self) -> dict[str, float]:
        """采集 Agent 相关指标"""
        metrics = {}

        try:
            # 这里需要根据实际 Agent 实现获取指标
            # 目前先返回基础统计
            metrics["agent_task_queue_depth"] = 0.0  # TODO: 从 Agent 编排器获取
            metrics["agent_tasks_completed"] = 0.0
            metrics["agent_tasks_failed"] = 0.0
            metrics["agent_tasks_running"] = 0.0

            # 技能执行统计
            metrics["skill_executions_total"] = 0.0
            metrics["skill_execution_errors"] = 0.0
            metrics["skill_avg_execution_time_ms"] = 0.0

        except Exception as e:
            logger.warning(f"Failed to collect agent metrics: {e}")

        return metrics

    async def _collect_custom_metrics(self) -> list[Metric]:
        """采集自定义业务指标"""
        metrics = []
        timestamp_ms = int(time.time() * 1000)

        try:
            # 系统信息标签
            labels = {
                "hostname": platform.node(),
                "platform": platform.system(),
                "python_version": platform.python_version(),
                "process_id": str(os.getpid()),
            }

            # 1. 进程状态指标
            metrics.append(
                Metric(
                    name=f"{self.METRIC_PREFIX}_process_info",
                    type=MetricType.GAUGE,
                    value=1.0,
                    labels=labels,
                    help_text="FoxGrow 进程信息",
                    timestamp_ms=timestamp_ms,
                )
            )

            # 2. 系统启动时间
            boot_time = psutil.boot_time()
            metrics.append(
                Metric(
                    name=f"{self.METRIC_PREFIX}_system_boot_timestamp_seconds",
                    type=MetricType.GAUGE,
                    value=boot_time,
                    labels=labels,
                    help_text="系统启动时间戳（Unix 秒）",
                    timestamp_ms=timestamp_ms,
                )
            )

            # 3. 进程启动时间
            metrics.append(
                Metric(
                    name=f"{self.METRIC_PREFIX}_process_start_timestamp_seconds",
                    type=MetricType.GAUGE,
                    value=self._start_time,
                    labels=labels,
                    help_text="FoxGrow 进程启动时间戳（Unix 秒）",
                    timestamp_ms=timestamp_ms,
                )
            )

        except Exception as e:
            logger.warning(f"Failed to collect custom metrics: {e}")

        return metrics

    # ========================
    # Prometheus 导出
    # ========================

    def export_prometheus(self, snapshot: MetricsSnapshot) -> str:
        """
        将指标快照导出为 Prometheus 格式文本

        Args:
            snapshot: 指标快照

        Returns:
            str: Prometheus 格式文本，可直接由 Prometheus 抓取
        """
        lines = []
        timestamp_ms = int(snapshot.timestamp * 1000)

        # 系统指标
        for name, value in snapshot.system_metrics.items():
            metric_name = f"{self.METRIC_PREFIX}_{name}"
            lines.append(f"{metric_name} {value} {timestamp_ms}")

        # 模块指标
        for name, value in snapshot.module_metrics.items():
            metric_name = f"{self.METRIC_PREFIX}_{name}"
            lines.append(f"{metric_name} {value} {timestamp_ms}")

        # Agent 指标
        for name, value in snapshot.agent_metrics.items():
            metric_name = f"{self.METRIC_PREFIX}_{name}"
            lines.append(f"{metric_name} {value} {timestamp_ms}")

        # 自定义指标（已包含类型和帮助信息）
        for metric in snapshot.custom_metrics:
            lines.append(metric.to_prometheus_line())

        # 添加时间戳指标
        lines.append(
            f"{self.METRIC_PREFIX}_metrics_collection_timestamp {timestamp_ms} {timestamp_ms}"
        )

        return "\n".join(lines)

    # ========================
    # 后台采集
    # ========================

    async def start_continuous_collection(self):
        """启动后台持续采集任务"""
        if self._collect_task and not self._collect_task.done():
            logger.warning("Collection already running")
            return

        self._shutdown_event.clear()
        self._collect_task = asyncio.create_task(self._collection_loop())
        logger.info(f"Started continuous metrics collection (interval: {self._collect_interval}s)")

    async def stop_continuous_collection(self):
        """停止后台采集任务"""
        self._shutdown_event.set()
        if self._collect_task and not self._collect_task.done():
            self._collect_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._collect_task
        self._collect_task = None
        logger.info("Stopped continuous metrics collection")

    async def _collection_loop(self):
        """后台采集循环"""
        while not self._shutdown_event.is_set():
            try:
                await self.collect_metrics()
                logger.debug(f"Collected metrics at {datetime.now().isoformat()}")
            except Exception as e:
                logger.error(f"Error in collection loop: {e}")

            try:
                await asyncio.wait_for(
                    self._shutdown_event.wait(),
                    timeout=self._collect_interval,
                )
            except TimeoutError:
                continue

    # ========================
    # 状态查询
    # ========================

    def get_last_snapshot(self) -> MetricsSnapshot | None:
        """获取最后一次采集的快照"""
        return self._last_snapshot

    async def get_health_status(self) -> dict[str, Any]:
        """
        获取健康状态摘要

        Returns:
            dict: 包含关键指标的健康状态
        """
        snapshot = await self.collect_metrics()

        # 计算健康分数（0-100）
        health_score = 100.0

        # 扣分项
        if snapshot.system_metrics.get("cpu_percent", 0) > 90:
            health_score -= 20
        if snapshot.system_metrics.get("system_memory_percent", 0) > 90:
            health_score -= 20
        if snapshot.module_metrics.get("berty_connected", 0) == 0:
            health_score -= 30
        if snapshot.module_metrics.get("error_count", 0) > 0:
            health_score -= 10 * min(snapshot.module_metrics["error_count"], 5)

        health_score = max(0.0, health_score)

        return {
            "timestamp": snapshot.timestamp,
            "health_score": round(health_score, 1),
            "healthy": health_score >= 70.0,
            "critical_issues": [
                issue
                for issue in [
                    (
                        "High CPU usage"
                        if snapshot.system_metrics.get("cpu_percent", 0) > 90
                        else None
                    ),
                    (
                        "High memory usage"
                        if snapshot.system_metrics.get("system_memory_percent", 0) > 90
                        else None
                    ),
                    (
                        "Berty disconnected"
                        if snapshot.module_metrics.get("berty_connected", 0) == 0
                        else None
                    ),
                    "Errors present" if snapshot.module_metrics.get("error_count", 0) > 0 else None,
                ]
                if issue
            ],
            "summary": {
                "cpu_percent": snapshot.system_metrics.get("cpu_percent", 0),
                "memory_percent": snapshot.system_metrics.get("system_memory_percent", 0),
                "berty_connected": snapshot.module_metrics.get("berty_connected", 0) == 1,
                "agents_running": snapshot.module_metrics.get("agents_running", 0),
                "devices_online": snapshot.module_metrics.get("devices_online", 0),
            },
        }


__all__ = [
    "FoxGrowMonitor",
    "MetricsSnapshot",
    "Metric",
    "MetricType",
]
