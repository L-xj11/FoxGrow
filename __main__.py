"""
FoxGrow 主入口模块

用法:
    python -m foxgrow [command] [options]
    python -m foxgrow start --config ~/.foxgrow/config.yaml
    python -m foxgrow start --daemon --log-dir ~/.foxgrow/logs --metrics-port 9090
    python -m foxgrow stop
    python -m foxgrow status [--json]
    python -m foxgrow cli [command] [options]

支持的命令:
    start    启动 FoxGrow 系统
    stop     停止 FoxGrow 系统
    status   查看运行状态
    cli      进入 CLI 交互模式（兼容原有 foxgrow CLI）

全局参数:
    --log-dir LOG_DIR    日志文件目录（默认 ~/.foxgrow/logs）

start 专属参数:
    --daemon             以守护进程模式运行（支持自动重启和健康检查）
    --metrics-port PORT  Prometheus 指标导出端口（默认不启用）
    --web                启动 Web 管理后台（默认端口 8765）
    --web-port PORT      Web 管理后台端口（默认 8765）
"""

import argparse
import asyncio
import contextlib
import logging
import sys
import traceback
from pathlib import Path

# ========================
# 日志配置
# ========================

logger = logging.getLogger("foxgrow.main")


def _configure_logging(log_dir: str | None = None) -> None:
    """初始化日志系统"""
    from foxgrow.log_manager import setup_logging

    if log_dir:
        log_dir = str(Path(log_dir).expanduser())

    setup_logging(
        log_dir=log_dir,
        log_level="INFO",
        enable_console=True,
        enable_json=True,
        enable_file=True,
    )


# ========================
# 信号处理
# ========================

_shutdown_event = asyncio.Event()
_daemon_instance = None
_monitor_instance = None
_metrics_server = None
_web_server_task: asyncio.Task | None = None


def _signal_handler():
    """处理 SIGINT / SIGTERM 信号"""
    logger.info("Received shutdown signal")
    _shutdown_event.set()


# ========================
# Prometheus 指标服务
# ========================


class _PrometheusMetricsServer:
    """轻量级 HTTP 服务器，暴露 Prometheus 格式指标"""

    def __init__(self, monitor, port: int = 9090):
        self._monitor = monitor
        self._port = port
        self._server = None

    async def start(self):
        """启动 HTTP 服务器"""
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        monitor_ref = self._monitor

        class MetricsHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/metrics":
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    try:
                        snapshot = loop.run_until_complete(monitor_ref.collect_metrics())
                        output = monitor_ref.export_prometheus(snapshot)
                    finally:
                        loop.close()

                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(output.encode("utf-8"))
                elif self.path == "/health":
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"status":"ok"}')
                else:
                    self.send_response(404)
                    self.end_headers()
                    self.wfile.write(b"Not Found")

            def log_message(self, format, *args):
                pass  # 禁用 HTTP 访问日志

        self._server = HTTPServer(("0.0.0.0", self._port), MetricsHandler)
        thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        thread.start()
        logger.info(
            f"Prometheus metrics server started on port {self._port} (http://localhost:{self._port}/metrics)"
        )

    def stop(self):
        """停止 HTTP 服务器"""
        if self._server:
            self._server.shutdown()
            self._server = None


# ========================
# 命令实现
# ========================


async def _cmd_start(
    config_path: str | None = None,
    use_daemon: bool = False,
    metrics_port: int | None = None,
    start_web: bool = False,
    web_port: int = 8765,
):
    """启动 FoxGrow 系统"""
    global _daemon_instance, _monitor_instance, _metrics_server, _web_server_task

    logger.info("=" * 50)
    logger.info("  FoxGrow 九尾狐智联系统 启动中...")
    logger.info("=" * 50)

    from api import FoxGrowAPI
    from daemon import FoxGrowDaemon
    from monitor import FoxGrowMonitor

    try:
        if use_daemon:
            # ========================
            # 守护进程模式
            # ========================
            logger.info("启动模式: 守护进程（支持自动重启、健康检查）")

            def _create_api():
                return FoxGrowAPI(config_path=config_path)

            _daemon_instance = FoxGrowDaemon(
                api_factory=_create_api,
                config_path=config_path,
                health_check_interval=30.0,
                max_crashes_per_minute=3,
            )

            # 启动守护进程
            success = await _daemon_instance.start()
            if not success:
                logger.error("FoxGrow 守护进程启动失败，请检查日志")
                sys.exit(1)

            # 初始化监控
            if _daemon_instance._api:
                _monitor_instance = FoxGrowMonitor(
                    api_instance=_daemon_instance._api,
                )

                # 启动 Prometheus 指标服务
                if metrics_port:
                    _metrics_server = _PrometheusMetricsServer(
                        monitor=_monitor_instance,
                        port=metrics_port,
                    )
                    await _metrics_server.start()

                # 启动 Web 管理后台
                if start_web:
                    from web import start_web as _start_web

                    _web_server_task = asyncio.create_task(
                        _start_web(
                            api=_daemon_instance._api,
                            monitor=_monitor_instance,
                            daemon=_daemon_instance,
                            port=web_port,
                        )
                    )
                    logger.info(f"Web admin UI started at http://localhost:{web_port}")

                # 启动后台采集
                await _monitor_instance.start_continuous_collection()

            # 打印状态
            status = _daemon_instance.status()
            logger.info(f"PID: {status.pid}")
            logger.info(f"状态: {status.state}")

            if _daemon_instance._api:
                api_status = await _daemon_instance._api.get_status()
                logger.info(f"Berty 连接: {'在线' if api_status.berty_connected else '离线'}")
                logger.info(f"Agent 数量: {api_status.agents_running}")
                logger.info(f"在线设备: {api_status.devices_online}")
                if metrics_port:
                    logger.info(f"指标端口: {metrics_port}")

            logger.info("\nFoxGrow 守护进程运行中，按 Ctrl+C 停止")

            # 等待关闭信号
            await _daemon_instance.wait_for_shutdown()

        else:
            # ========================
            # 前台模式（原有逻辑）
            # ========================
            logger.info("启动模式: 前台")

            _daemon_instance = None
            api = FoxGrowAPI(config_path=config_path)

            success = await api.start()
            if not success:
                logger.error("FoxGrow 启动失败，请检查日志")
                sys.exit(1)

            # 初始化监控
            _monitor_instance = FoxGrowMonitor(api_instance=api)

            # 启动 Prometheus 指标服务
            if metrics_port:
                _metrics_server = _PrometheusMetricsServer(
                    monitor=_monitor_instance,
                    port=metrics_port,
                )
                await _metrics_server.start()

            # 启动 Web 管理后台
            if start_web:
                from web import start_web as _start_web

                _web_server_task = asyncio.create_task(
                    _start_web(
                        api=api,
                        monitor=_monitor_instance,
                        port=web_port,
                    )
                )
                logger.info(f"Web admin UI started at http://localhost:{web_port}")

            # 打印状态
            status = await api.get_status()
            logger.info(f"Berty 连接: {'在线' if status.berty_connected else '离线'}")
            logger.info(f"设备身份: {'已加载' if status.identity_loaded else '未加载'}")
            logger.info(f"Agent 数量: {status.agents_running}")
            logger.info(f"已注册技能: {status.skills_registered}")
            logger.info(f"在线设备: {status.devices_online}")
            logger.info(f"IPFS: {'可用' if status.ipfs_available else '不可用'}")
            logger.info(f"RustDesk: {'可用' if status.rustdesk_available else '不可用'}")
            logger.info(f"企业功能: {'已启用' if status.enterprise_enabled else '未启用'}")
            logger.info(f"进化学习: {'运行中' if status.evolution_learning else '未启动'}")

            if status.errors:
                logger.warning(f"警告信息: {status.errors}")

            if metrics_port:
                logger.info(f"指标端口: {metrics_port}")
            logger.info("\nFoxGrow 运行中，按 Ctrl+C 停止")

            # 等待关闭信号
            await _shutdown_event.wait()

    except Exception as e:
        logger.error(f"FoxGrow 启动异常: {e}")
        traceback.print_exc()
        sys.exit(1)
    finally:
        # 清理资源
        logger.info("\n正在停止 FoxGrow...")

        # 停止 Web 管理后台
        if _web_server_task and not _web_server_task.done():
            _web_server_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await _web_server_task
            _web_server_task = None

        # 停止指标服务
        if _metrics_server:
            _metrics_server.stop()
            _metrics_server = None

        # 停止监控
        if _monitor_instance:
            await _monitor_instance.stop_continuous_collection()
            _monitor_instance = None

        # 停止守护进程或 API
        if _daemon_instance:
            await _daemon_instance.stop()
            _daemon_instance = None

        logger.info("FoxGrow 已停止")


async def _cmd_stop():
    """停止 FoxGrow 系统"""
    global _daemon_instance, _monitor_instance, _metrics_server

    logger.info("正在停止 FoxGrow...")

    # 停止指标服务
    if _metrics_server:
        _metrics_server.stop()
        _metrics_server = None

    # 停止监控
    if _monitor_instance:
        await _monitor_instance.stop_continuous_collection()
        _monitor_instance = None

    # 停止守护进程或触发关闭信号
    if _daemon_instance:
        await _daemon_instance.stop()
        _daemon_instance = None
    else:
        _shutdown_event.set()


async def _cmd_status(config_path: str | None = None, json_output: bool = False):
    """查看 FoxGrow 运行状态"""
    import json

    global _daemon_instance, _monitor_instance

    if json_output:
        # JSON 格式输出
        if _daemon_instance:
            daemon_status = _daemon_instance.status()
            if _daemon_instance._api:
                api_status = await _daemon_instance._api.get_status()

                output = {
                    "daemon": daemon_status,
                    "api": {
                        "berty_connected": api_status.berty_connected,
                        "identity_loaded": api_status.identity_loaded,
                        "agents_running": api_status.agents_running,
                        "skills_registered": api_status.skills_registered,
                        "devices_online": api_status.devices_online,
                        "ipfs_available": api_status.ipfs_available,
                        "rustdesk_available": api_status.rustdesk_available,
                        "enterprise_enabled": api_status.enterprise_enabled,
                        "evolution_learning": api_status.evolution_learning,
                        "active_connections": api_status.active_connections,
                        "errors": api_status.errors,
                    },
                }
                print(json.dumps(output, ensure_ascii=False, indent=2))
            else:
                print(
                    json.dumps(
                        {"status": "not_running", "message": "FoxGrow is not running"}, indent=2
                    )
                )
        else:
            print(
                json.dumps({"status": "not_running", "message": "FoxGrow is not running"}, indent=2)
            )
        return

    # 文本格式输出
    logger.info("=" * 50)
    logger.info("  FoxGrow 运行状态")
    logger.info("=" * 50)

    if _daemon_instance:
        daemon_status = _daemon_instance.status()
        logger.info("\n守护进程:")
        logger.info(f"  状态:           {daemon_status['state']}")
        logger.info(f"  PID:            {daemon_status['pid']}")
        logger.info(
            f"  运行时长:       {daemon_status['uptime_seconds']}s"
            if daemon_status["uptime_seconds"]
            else "  运行时长:       -"
        )
        logger.info(f"  健康状态:       {'正常' if daemon_status['healthy'] else '异常'}")
        logger.info(f"  连续失败:       {daemon_status['consecutive_failures']}")
        logger.info(f"  窗口内崩溃:     {daemon_status['crash_count_current_window']}")

        if _daemon_instance._api:
            status = await _daemon_instance._api.get_status()

            logger.info("\n核心模块:")
            logger.info(f"  Berty 连接:     {'✓ 在线' if status.berty_connected else '✗ 离线'}")
            logger.info(f"  设备身份:       {'✓ 已加载' if status.identity_loaded else '✗ 未加载'}")
            logger.info(
                f"  RustDesk:       {'✓ 可用' if status.rustdesk_available else '✗ 不可用'}"
            )

            logger.info("\nAgent 状态:")
            logger.info(f"  运行中 Agent:   {status.agents_running}")
            logger.info(f"  已注册技能:     {status.skills_registered}")

            logger.info("\n网络状态:")
            logger.info(f"  在线设备:       {status.devices_online}")
            logger.info(f"  IPFS:           {'✓ 可用' if status.ipfs_available else '✗ 不可用'}")
            logger.info(f"  活跃连接:       {status.active_connections}")

            logger.info("\n高级功能:")
            logger.info(
                f"  企业编组:       {'✓ 已启用' if status.enterprise_enabled else '✗ 未启用'}"
            )
            logger.info(
                f"  进化学习:       {'✓ 运行中' if status.evolution_learning else '✗ 未启动'}"
            )

            if status.errors:
                logger.warning("\n警告:")
                for err in status.errors:
                    logger.warning(f"  - {err}")

        # 监控指标摘要
        if _monitor_instance:
            snapshot = _monitor_instance.get_last_snapshot()
            if snapshot:
                logger.info("\n系统资源:")
                logger.info(
                    f"  CPU:             {snapshot.system_metrics.get('cpu_percent', 0):.1f}%"
                )
                mem_mb = snapshot.system_metrics.get("memory_rss_bytes", 0) / 1048576
                logger.info(f"  内存 RSS:        {mem_mb:.1f}MB")
                logger.info(
                    f"  网络入速率:      {snapshot.system_metrics.get('network_bytes_recv_rate', 0) / 1024:.1f}KB/s"
                )
                logger.info(
                    f"  网络出速率:      {snapshot.system_metrics.get('network_bytes_sent_rate', 0) / 1024:.1f}KB/s"
                )
    else:
        logger.info("\n  FoxGrow 当前未运行")
        logger.info("  运行: python -m foxgrow start")
        logger.info("  守护模式: python -m foxgrow start --daemon")
        logger.info("  或使用 CLI: python -m foxgrow cli")


async def _cmd_cli(cli_args: list):
    """进入 CLI 交互模式"""
    from cli import cli

    with contextlib.suppress(SystemExit):
        cli.main(args=cli_args, prog_name="foxgrow")


# ========================
# 主入口
# ========================


def _build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器"""
    parser = argparse.ArgumentParser(
        prog="foxgrow",
        description="FoxGrow（九尾狐智联系统）- 统一异步设备互联系统",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python -m foxgrow start --config ~/.foxgrow/config.yaml
  python -m foxgrow start --daemon --log-dir ~/.foxgrow/logs --metrics-port 9090
  python -m foxgrow start --web --web-port 8765
  python -m foxgrow stop
  python -m foxgrow status
  python -m foxgrow status --json
  python -m foxgrow cli status
  python -m foxgrow cli send-file myfile.txt --to device_id
        """,
    )

    # 全局参数
    parser.add_argument(
        "--log-dir",
        type=str,
        default=None,
        help="日志文件目录（默认 ~/.foxgrow/logs）",
    )

    subparsers = parser.add_subparsers(dest="command", help="可用命令")

    # start 命令
    start_parser = subparsers.add_parser("start", help="启动 FoxGrow 系统")
    start_parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="配置文件路径（默认为 ~/.foxgrow/config.yaml）",
    )
    start_parser.add_argument(
        "--daemon",
        action="store_true",
        help="以守护进程模式运行（支持自动重启、健康检查、崩溃恢复）",
    )
    start_parser.add_argument(
        "--metrics-port",
        type=int,
        default=None,
        help="Prometheus 指标导出端口（如 9090），不指定则不启用",
    )
    start_parser.add_argument(
        "--web",
        action="store_true",
        help="启动 Web 管理后台",
    )
    start_parser.add_argument(
        "--web-port",
        type=int,
        default=8765,
        help="Web 管理后台端口（默认 8765）",
    )

    # stop 命令
    subparsers.add_parser("stop", help="停止 FoxGrow 系统")

    # status 命令
    status_parser = subparsers.add_parser("status", help="查看 FoxGrow 运行状态")
    status_parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="配置文件路径",
    )
    status_parser.add_argument(
        "--json",
        action="store_true",
        help="以 JSON 格式输出状态",
    )

    # cli 命令
    cli_parser = subparsers.add_parser("cli", help="CLI 子命令")
    cli_parser.add_argument(
        "cli_command",
        nargs=argparse.REMAINDER,
        help="CLI 子命令和参数",
    )

    # 版本
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version="FoxGrow 0.3.0",
        help="显示版本号",
    )

    return parser


def main():
    """FoxGrow 主入口函数"""
    parser = _build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    # 配置日志（必须在所有操作之前）
    _configure_logging(log_dir=args.log_dir)

    # 初始化摘要信息
    logger.info(f"FoxGrow v0.3.0 - 启动命令: {args.command}")
    if args.log_dir:
        logger.info(f"日志目录: {args.log_dir}")
    if hasattr(args, "daemon") and args.daemon:
        logger.info("守护进程模式: 已启用")
    if hasattr(args, "metrics_port") and args.metrics_port:
        logger.info(f"指标端口: {args.metrics_port}")

    # 设置信号处理
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        if args.command == "start":
            config_path = args.config
            if config_path:
                config_path = str(Path(config_path).expanduser())

            loop.run_until_complete(
                _cmd_start(
                    config_path=config_path,
                    use_daemon=args.daemon,
                    metrics_port=args.metrics_port,
                    start_web=args.web,
                    web_port=args.web_port,
                )
            )

        elif args.command == "stop":
            loop.run_until_complete(_cmd_stop())

        elif args.command == "status":
            config_path = getattr(args, "config", None)
            if config_path:
                config_path = str(Path(config_path).expanduser())
            json_output = getattr(args, "json", False)
            loop.run_until_complete(_cmd_status(config_path=config_path, json_output=json_output))

        elif args.command == "cli":
            cli_args = args.cli_command if args.cli_command else []
            loop.run_until_complete(_cmd_cli(cli_args))

        else:
            parser.print_help()

    except KeyboardInterrupt:
        logger.info("\n收到中断信号")
    except Exception as e:
        logger.error(f"运行错误: {e}")
        traceback.print_exc()
        sys.exit(1)
    finally:
        # 清理全局资源
        global _metrics_server, _monitor_instance, _daemon_instance, _web_server_task

        if _web_server_task and not _web_server_task.done():
            _web_server_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                loop.run_until_complete(_web_server_task)
            _web_server_task = None

        if _metrics_server:
            _metrics_server.stop()
            _metrics_server = None

        if _monitor_instance:
            with contextlib.suppress(Exception):
                loop.run_until_complete(_monitor_instance.stop_continuous_collection())
            _monitor_instance = None

        if _daemon_instance:
            with contextlib.suppress(Exception):
                loop.run_until_complete(_daemon_instance.stop())
            _daemon_instance = None

        # 清理事件循环中未完成的任务
        try:
            pending = asyncio.all_tasks(loop)
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        except Exception:
            pass

        loop.close()


if __name__ == "__main__":
    main()
