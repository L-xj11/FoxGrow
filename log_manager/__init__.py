"""
FoxGrow 统一日志系统

提供结构化日志配置：
- setup_logging() 配置结构化和控制台双输出
- JSON 格式日志（字段：timestamp, level, module, message, context）
- 日志轮转（RotatingFileHandler，10MB/5 个备份）
- 按模块分日志文件（core/agent/network 等）
- get_logger(name) 工厂函数
"""

import json
import logging
import logging.config
import logging.handlers
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

# 默认日志目录
DEFAULT_LOG_DIR = "~/.foxgrow/logs"
DEFAULT_LOG_LEVEL = "INFO"

# 模块到日志文件的映射
MODULE_LOG_FILES = {
    "core": "core.log",
    "agent": "agent.log",
    "network": "network.log",
    "enterprise": "enterprise.log",
    "evolution": "evolution.log",
    "api": "api.log",
    "daemon": "daemon.log",
    "monitor": "monitor.log",
    "cli": "cli.log",
    "default": "foxgrow.log",
}


class JSONFormatter(logging.Formatter):
    """
    JSON 格式化器，输出结构化日志

    输出格式:
        {
            "timestamp": "2024-01-01T12:00:00.000Z",
            "level": "INFO",
            "module": "foxgrow.core",
            "message": "System started",
            "context": {
                "device_id": "device-123",
                "operation": "startup",
                ...
            }
        }
    """

    def __init__(self):
        super().__init__()

    def format(self, record: logging.LogRecord) -> str:
        """将 LogRecord 转换为 JSON 字符串"""
        log_entry = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "module": record.name,
            "message": record.getMessage(),
            "context": self._extract_context(record),
        }

        # 添加异常信息
        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)

        # 添加额外字段
        if hasattr(record, "extra_fields"):
            log_entry.update(record.extra_fields)

        return json.dumps(log_entry, ensure_ascii=False)

    def _extract_context(self, record: logging.LogRecord) -> dict[str, Any]:
        """从 LogRecord 中提取上下文信息"""
        context = {}

        # 标准属性
        standard_fields = [
            "filename",
            "funcName",
            "lineno",
            "process",
            "processName",
            "thread",
            "threadName",
        ]

        for field in standard_fields:
            value = getattr(record, field, None)
            if value:
                context[field] = value

        # 自定义属性
        if hasattr(record, "context") and isinstance(record.context, dict):
            context.update(record.context)

        return context


class ModuleFileHandler(logging.handlers.RotatingFileHandler):
    """
    模块专用文件处理器，支持轮转

    配置:
        - 最大文件大小: 10MB
        - 备份数量: 5
        - 编码: UTF-8
    """

    def __init__(
        self,
        filename: str,
        max_bytes: int = 10 * 1024 * 1024,  # 10MB
        backup_count: int = 5,
        encoding: str = "utf-8",
    ):
        # 确保目录存在
        os.makedirs(os.path.dirname(filename), exist_ok=True)

        super().__init__(
            filename=filename,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding=encoding,
        )


def setup_logging(
    log_dir: str | None = None,
    log_level: str = DEFAULT_LOG_LEVEL,
    enable_console: bool = True,
    enable_json: bool = True,
    enable_file: bool = True,
    max_file_size_mb: int = 10,
    backup_count: int = 5,
) -> None:
    """
    配置 FoxGrow 日志系统

    创建以下日志处理器:
    1. 控制台处理器（可选）：彩色输出，便于开发调试
    2. JSON 文件处理器（可选）：结构化日志，便于分析
    3. 模块文件处理器（可选）：按模块分文件，便于排查

    Args:
        log_dir: 日志目录路径，默认 ~/.foxgrow/logs
        log_level: 日志级别，默认 INFO
        enable_console: 是否启用控制台输出
        enable_json: 是否启用 JSON 格式日志文件
        enable_file: 是否启用模块分文件日志
        max_file_size_mb: 单个日志文件最大大小（MB）
        backup_count: 备份文件数量
    """
    # 解析日志目录
    if log_dir is None:
        log_dir = DEFAULT_LOG_DIR
    log_dir = str(Path(log_dir).expanduser())
    os.makedirs(log_dir, exist_ok=True)

    # 配置字典
    config = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "simple": {
                "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                "datefmt": "%Y-%m-%d %H:%M:%S",
            },
            "colored": {
                "()": "colorlog.ColoredFormatter",
                "format": "%(log_color)s%(asctime)s [%(levelname)s] %(name)s: %(message)s%(reset)s",
                "datefmt": "%Y-%m-%d %H:%M:%S",
                "log_colors": {
                    "DEBUG": "cyan",
                    "INFO": "green",
                    "WARNING": "yellow",
                    "ERROR": "red",
                    "CRITICAL": "red,bg_white",
                },
            },
            "json": {
                "()": JSONFormatter,
            },
        },
        "handlers": {},
        "loggers": {},
        "root": {
            "level": log_level,
            "handlers": [],
        },
    }

    # 1. 控制台处理器（开发调试用）
    if enable_console:
        try:
            import colorlog

            console_formatter = "colored"
        except ImportError:
            console_formatter = "simple"

        config["handlers"]["console"] = {
            "class": "logging.StreamHandler",
            "level": log_level,
            "formatter": console_formatter,
            "stream": sys.stdout,
        }
        config["root"]["handlers"].append("console")

    # 2. JSON 文件处理器（结构化日志）
    if enable_json:
        json_log_path = os.path.join(log_dir, "foxgrow.json.log")
        config["handlers"]["json_file"] = {
            "class": "logging.handlers.RotatingFileHandler",
            "level": log_level,
            "formatter": "json",
            "filename": json_log_path,
            "maxBytes": max_file_size_mb * 1024 * 1024,
            "backupCount": backup_count,
            "encoding": "utf-8",
        }
        config["root"]["handlers"].append("json_file")

    # 3. 模块文件处理器
    if enable_file:
        for module_name, log_file in MODULE_LOG_FILES.items():
            log_path = os.path.join(log_dir, log_file)

            # 创建处理器
            handler_name = f"{module_name}_file"
            config["handlers"][handler_name] = {
                "class": "logging.handlers.RotatingFileHandler",
                "level": log_level,
                "formatter": "simple",
                "filename": log_path,
                "maxBytes": max_file_size_mb * 1024 * 1024,
                "backupCount": backup_count,
                "encoding": "utf-8",
            }

            # 为模块创建 logger
            if module_name != "default":
                config["loggers"][f"foxgrow.{module_name}"] = {
                    "level": log_level,
                    "handlers": [handler_name],
                    "propagate": True,  # 同时传播到 root logger
                }

        # 默认处理器用于未匹配的日志
        config["root"]["handlers"].append("default_file")

    # 应用配置
    logging.config.dictConfig(config)

    # 记录日志配置完成
    logger = logging.getLogger(__name__)
    logger.info(f"Logging configured. Log directory: {log_dir}")
    logger.info(f"Log level: {log_level}")
    logger.info(f"Console output: {'enabled' if enable_console else 'disabled'}")
    logger.info(f"JSON logging: {'enabled' if enable_json else 'disabled'}")
    logger.info(f"Module file logging: {'enabled' if enable_file else 'disabled'}")


class ContextFilter(logging.Filter):
    """上下文过滤器：将上下文信息附加到 LogRecord"""

    def __init__(self, context_dict: dict[str, Any]):
        super().__init__()
        self.context_dict = context_dict

    def filter(self, record):
        record.context = self.context_dict
        return True


def get_logger(name: str, context: dict[str, Any] | None = None) -> logging.Logger:
    """
    获取 logger 的工厂函数，可附加上下文信息

    Args:
        name: logger 名称，通常为模块名（如 "foxgrow.core"）
        context: 上下文信息字典，会包含在日志中

    Returns:
        logging.Logger: 配置好的 logger 实例
    """
    logger = logging.getLogger(name)

    # 添加上下文过滤器
    if context:
        # 检查是否已添加过滤器
        has_filter = any(
            isinstance(f, ContextFilter) and f.context_dict == context for f in logger.filters
        )
        if not has_filter:
            logger.addFilter(ContextFilter(context))

    return logger


def log_with_context(
    logger: logging.Logger,
    level: int,
    message: str,
    context: dict[str, Any],
    **kwargs,
) -> None:
    """
    带上下文的一次性日志记录

    适用于需要临时附加上下文但不希望修改 logger 配置的场景。

    Args:
        logger: logger 实例
        level: 日志级别（logging.INFO 等）
        message: 日志消息
        context: 上下文信息
        **kwargs: 额外字段，会合并到日志中
    """
    # 使用 adapter 添加额外字段
    adapter = logging.LoggerAdapter(logger, extra={"extra_fields": {**context, **kwargs}})
    adapter.log(level, message)


def configure_module_logging(
    module_name: str,
    log_file: str | None = None,
    level: str | None = None,
    propagate: bool = True,
) -> None:
    """
    为特定模块配置独立日志

    用于动态调整模块的日志配置。

    Args:
        module_name: 模块名称（如 "foxgrow.core"）
        log_file: 日志文件路径，不指定则使用模块映射
        level: 日志级别，不指定则使用 root 级别
        propagate: 是否传播到 root logger
    """
    logger = logging.getLogger(module_name)

    # 设置级别
    if level:
        logger.setLevel(getattr(logging, level.upper()))

    # 如果不传播，清除现有处理器
    if not propagate:
        logger.handlers.clear()
        logger.propagate = False

    # 添加文件处理器
    if log_file:
        # 确保目录存在
        os.makedirs(os.path.dirname(log_file), exist_ok=True)

        handler = logging.handlers.RotatingFileHandler(
            filename=log_file,
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        logger.addHandler(handler)


def get_log_files(log_dir: str | None = None) -> dict[str, str]:
    """
    获取所有日志文件路径

    Args:
        log_dir: 日志目录，默认使用配置的目录

    Returns:
        Dict[str, str]: 模块名到文件路径的映射
    """
    if log_dir is None:
        log_dir = DEFAULT_LOG_DIR
    log_dir = str(Path(log_dir).expanduser())

    result = {}
    for module_name, log_file in MODULE_LOG_FILES.items():
        file_path = os.path.join(log_dir, log_file)
        if os.path.exists(file_path):
            result[module_name] = file_path

    return result


def rotate_logs(log_dir: str | None = None) -> None:
    """
    手动轮转所有日志文件

    适用于需要立即清理日志的场景。

    Args:
        log_dir: 日志目录，默认使用配置的目录
    """
    if log_dir is None:
        log_dir = DEFAULT_LOG_DIR
    log_dir = str(Path(log_dir).expanduser())

    # 获取所有 logger
    root_logger = logging.getLogger()
    all_loggers = [root_logger] + [
        logging.getLogger(name) for name in logging.root.manager.loggerDict
    ]

    # 轮转每个处理器的文件
    for logger in all_loggers:
        for handler in logger.handlers:
            if isinstance(handler, logging.handlers.RotatingFileHandler):
                try:
                    handler.doRollover()
                except Exception as e:
                    logging.warning(f"Failed to rotate log file {handler.baseFilename}: {e}")

    logging.info(f"Log files rotated in {log_dir}")


# 导出
__all__ = [
    "setup_logging",
    "get_logger",
    "log_with_context",
    "configure_module_logging",
    "get_log_files",
    "rotate_logs",
    "JSONFormatter",
    "ModuleFileHandler",
    "MODULE_LOG_FILES",
    "DEFAULT_LOG_DIR",
    "DEFAULT_LOG_LEVEL",
]
