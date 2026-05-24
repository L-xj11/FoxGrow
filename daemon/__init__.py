"""
FoxGrow 守护进程管理模块

提供 FoxGrowDaemon 类，实现进程生命周期管理：
- start/stop/restart 生命周期控制
- status 状态查询（PID、运行状态）
- 自动重启（崩溃后 3 次/分钟内重试，超过限流则停止重试）
- 健康检查定期探活
- SIGTERM 优雅关闭
"""

import asyncio
import contextlib
import logging
import os
import signal
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class DaemonState(Enum):
    """守护进程状态枚举"""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    RESTARTING = "restarting"
    FAILED = "failed"


@dataclass
class HealthStatus:
    """健康检查结果"""

    healthy: bool = True
    last_check: float = 0.0
    consecutive_failures: int = 0
    details: dict = field(default_factory=dict)


@dataclass
class CrashRecord:
    """崩溃记录"""

    timestamp: float = 0.0
    count: int = 0


class FoxGrowDaemon:
    """
    FoxGrow 守护进程管理器

    负责 FoxGrowAPI 实例的进程级生命周期管理，包括：
    - 启动、停止、重启控制
    - 崩溃自动恢复（带速率限制）
    - 定期健康检查
    - 信号处理（SIGTERM 优雅关闭）

    使用方式:
        daemon = FoxGrowDaemon(api_factory=create_api)
        await daemon.start()
        status = daemon.status()
        await daemon.stop()

    自动重启策略:
        同一分钟内最多重试 3 次；超过限制后进入 FAILED 状态，
        需手动 restart() 恢复。
    """

    # 自动重启限制
    MAX_CRASHES_PER_MINUTE = 3
    CRASH_WINDOW_SECONDS = 60

    # 健康检查间隔（秒）
    HEALTH_CHECK_INTERVAL = 30

    def __init__(
        self,
        api_factory,
        config_path: str | None = None,
        health_check_interval: float = 30.0,
        max_crashes_per_minute: int = 3,
    ):
        """
        初始化守护进程管理器

        Args:
            api_factory: 可调用对象，返回 FoxGrowAPI 实例（每次重启时重新创建）
            config_path: 配置文件路径
            health_check_interval: 健康检查间隔（秒），默认 30
            max_crashes_per_minute: 每分钟最大崩溃重试次数，默认 3
        """
        self._api_factory = api_factory
        self._config_path = config_path
        self._health_check_interval = health_check_interval
        self._max_crashes_per_minute = max_crashes_per_minute

        self._state = DaemonState.STOPPED
        self._api = None
        self._pid = os.getpid()
        self._start_time: float | None = None

        # 崩溃追踪
        self._crash_records: list[CrashRecord] = []

        # 健康状态
        self._health = HealthStatus()

        # 控制信号
        self._shutdown_event = asyncio.Event()

        # 后台任务引用
        self._health_check_task: asyncio.Task | None = None

        # 注册信号处理器（可能在事件循环运行前失败，start() 中会重试）
        self._signal_handlers_registered = False
        self._setup_signal_handlers()

    # ========================
    # 生命周期管理
    # ========================

    async def start(self) -> bool:
        """
        启动守护进程

        创建 FoxGrowAPI 实例并调用其 start() 方法。
        启动后开始定期健康检查。

        Returns:
            bool: 启动是否成功
        """
        if self._state == DaemonState.RUNNING:
            logger.warning("Daemon already running")
            return True

        self._state = DaemonState.STARTING
        self._shutdown_event.clear()
        logger.info("FoxGrow daemon starting...")

        try:
            # 创建 API 实例
            self._api = self._api_factory()
            if self._api is None:
                self._state = DaemonState.FAILED
                logger.error("API factory returned None")
                return False

            # 启动 API
            success = await self._api.start()
            if not success:
                self._state = DaemonState.FAILED
                logger.error("API start failed")
                return False

            self._state = DaemonState.RUNNING
            self._start_time = time.time()
            self._health.healthy = True
            self._health.last_check = time.time()

            # 启动健康检查任务
            self._health_check_task = asyncio.create_task(self._health_check_loop())

            # M13: 事件循环已运行，重试信号处理器注册
            if not self._signal_handlers_registered:
                self._setup_signal_handlers()
                if not self._signal_handlers_registered:
                    logger.warning(
                        "Signal handlers still not registered after retry. "
                        "Graceful shutdown on SIGTERM/SIGINT may not work."
                    )

            logger.info(f"FoxGrow daemon started (PID: {self._pid})")
            return True

        except Exception as e:
            self._state = DaemonState.FAILED
            logger.error(f"Daemon start failed: {e}")
            return False

    async def stop(self) -> bool:
        """
        停止守护进程

        触发 SIGTERM 信号流程，等待 API 优雅关闭。

        Returns:
            bool: 停止是否成功
        """
        if self._state == DaemonState.STOPPED:
            logger.warning("Daemon already stopped")
            return True

        self._state = DaemonState.STOPPING
        self._shutdown_event.set()
        logger.info("FoxGrow daemon stopping...")

        try:
            # 取消健康检查任务
            if self._health_check_task and not self._health_check_task.done():
                self._health_check_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._health_check_task
            self._health_check_task = None

            # 停止 API
            if self._api:
                await self._api.stop()
                self._api = None

            self._state = DaemonState.STOPPED
            self._start_time = None
            logger.info("FoxGrow daemon stopped")
            return True

        except Exception as e:
            self._state = DaemonState.FAILED
            logger.error(f"Daemon stop failed: {e}")
            return False

    async def restart(self) -> bool:
        """
        重启守护进程

        先 stop 再 start，清除崩溃计数。
        """
        self._state = DaemonState.RESTARTING
        logger.info("FoxGrow daemon restarting...")

        self._crash_records.clear()
        await self.stop()
        return await self.start()

    # ========================
    # 状态查询
    # ========================

    def status(self) -> dict:
        """
        返回守护进程状态

        Returns:
            dict: 包含以下字段
                - state: 状态字符串 (stopped/starting/running/stopping/restarting/failed)
                - pid: 进程 PID
                - uptime_seconds: 运行时长（秒），未运行时为 None
                - healthy: 健康检查结果
                - crash_count_current_window: 当前时间窗口内崩溃次数
        """
        uptime = None
        if self._start_time and self._state == DaemonState.RUNNING:
            uptime = time.time() - self._start_time

        crash_count = self._count_recent_crashes()

        return {
            "state": self._state.value,
            "pid": self._pid,
            "uptime_seconds": round(uptime, 1) if uptime else None,
            "healthy": self._health.healthy,
            "consecutive_failures": self._health.consecutive_failures,
            "crash_count_current_window": crash_count,
            "last_health_check": self._health.last_check,
        }

    # ========================
    # 自动重启逻辑
    # ========================

    async def _handle_crash(self, error: Exception) -> None:
        """
        处理崩溃事件，判断是否触发自动重启

        限流规则：同一分钟窗口内最多 MAX_CRASHES_PER_MINUTE 次重试，
        超过则进入 FAILED 状态。

        Args:
            error: 导致崩溃的异常
        """
        logger.error(f"FoxGrow daemon crashed: {error}")

        # 清理过期记录
        self._cleanup_old_crash_records()

        # 记录本次崩溃
        now = time.time()
        record = CrashRecord(timestamp=now, count=1)
        self._crash_records.append(record)

        # 计数当前窗口
        crash_count = self._count_recent_crashes()

        if crash_count > self._max_crashes_per_minute:
            self._state = DaemonState.FAILED
            logger.critical(
                f"Crash limit exceeded ({crash_count} crashes in "
                f"{self.CRASH_WINDOW_SECONDS}s). Daemon entering FAILED state. "
                f"Manual restart required."
            )
            return

        # 自动重启
        logger.info(
            f"Auto-restarting daemon (attempt {crash_count}/{self._max_crashes_per_minute})..."
        )
        self._state = DaemonState.RESTARTING

        try:
            success = await self.start()
            if not success:
                # start 内部已设 FAILED
                logger.error("Auto-restart failed")
        except Exception as e:
            self._state = DaemonState.FAILED
            logger.critical(f"Auto-restart exception: {e}")

    def _count_recent_crashes(self) -> int:
        """统计当前时间窗口内的崩溃次数"""
        cutoff = time.time() - self.CRASH_WINDOW_SECONDS
        return sum(1 for r in self._crash_records if r.timestamp >= cutoff)

    def _cleanup_old_crash_records(self):
        """清除超过窗口期的崩溃记录"""
        cutoff = time.time() - self.CRASH_WINDOW_SECONDS
        self._crash_records = [r for r in self._crash_records if r.timestamp >= cutoff]

    # ========================
    # 健康检查
    # ========================

    async def _health_check_loop(self):
        """定期健康检查循环"""
        while not self._shutdown_event.is_set():
            try:
                await self._do_health_check()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Health check error: {e}")

            try:
                await asyncio.wait_for(
                    self._shutdown_event.wait(),
                    timeout=self._health_check_interval,
                )
            except TimeoutError:
                continue

    async def _do_health_check(self):
        """执行一次健康检查"""
        now = time.time()

        if not self._api or self._state != DaemonState.RUNNING:
            self._health.healthy = False
            self._health.last_check = now
            return

        try:
            # 通过 API 获取状态进行探活
            status = await self._api.get_status()
            healthy = status.core_connected

            if healthy:
                self._health.healthy = True
                self._health.consecutive_failures = 0
                self._health.details = {
                    "berty_connected": status.berty_connected,
                    "agents_running": status.agents_running,
                    "ipfs_available": status.ipfs_available,
                }
            else:
                self._health.consecutive_failures += 1
                self._health.healthy = False
                logger.warning(
                    f"Health check failed: core not connected "
                    f"(consecutive failures: {self._health.consecutive_failures})"
                )

        except Exception as e:
            self._health.consecutive_failures += 1
            self._health.healthy = False
            self._health.details = {"error": str(e)}
            logger.warning(
                f"Health check exception: {e} "
                f"(consecutive failures: {self._health.consecutive_failures})"
            )

        finally:
            self._health.last_check = now

    async def health_check(self) -> HealthStatus:
        """
        手动执行一次健康检查

        Returns:
            HealthStatus: 当前健康状态
        """
        await self._do_health_check()
        return self._health

    # ========================
    # 信号处理
    # ========================

    def _setup_signal_handlers(self):
        """注册进程信号处理器"""
        loop = asyncio.get_event_loop()

        try:
            loop.add_signal_handler(
                signal.SIGTERM,
                self._handle_sigterm,
            )
            loop.add_signal_handler(
                signal.SIGINT,
                self._handle_sigterm,
            )
            self._signal_handlers_registered = True
        except NotImplementedError:
            # Windows 不支持 add_signal_handler
            logger.warning("Signal handlers not supported on this platform")
            self._signal_handlers_registered = True  # 非错误状态
        except RuntimeError:
            # 事件循环尚未运行，稍后在 start 中注册
            logger.debug("Signal handler registration deferred: event loop not running")

    def _handle_sigterm(self):
        """SIGTERM / SIGINT 优雅关闭处理"""
        logger.info("Received termination signal")
        if self._state == DaemonState.RUNNING:
            self._state = DaemonState.STOPPING
            self._shutdown_event.set()

    # ========================
    # 等待关闭
    # ========================

    async def wait_for_shutdown(self):
        """
        等待 shutdown_event，阻塞直到收到关闭信号

        用于主进程中保持守护进程运行。
        """
        await self._shutdown_event.wait()
        logger.info("Shutdown event received, cleaning up...")
        if self._api:
            try:
                await self._api.stop()
            except Exception as e:
                logger.error(f"Error during cleanup: {e}")


__all__ = ["FoxGrowDaemon", "DaemonState", "HealthStatus", "CrashRecord"]
