"""
FoxGrow — 九尾狐智联系统
Berty + rustdesk 驱动的设备间私密通讯与远程控制框架

架构层次:
  core/       → 通讯与安全核心（Berty gRPC、OAuth 授权、rustdesk 桥接）
  agent/      → 智能体能力框架（基础 Agent、技能注册中心）
  enterprise/ → 多设备编排（任务路由、设备编组、CRDT 状态同步、审计日志）
  evolution/  → 自主进化（行为模式学习、自适应调度、性能调优）
  cli/        → 命令行工具
"""

__version__ = "0.3.0"
__author__ = "FoxGrow Team"
__protocol_version__ = "1.0.0"

from foxgrow.agent import (
    AgentLevel,
    AgentOrchestrator,
    AgentStatus,
    CommsAgent,
    FileAgent,
    OAuthAgent,
)
from foxgrow.core import (
    AuthorizationProtocol,
    BertyGRPCClient,
    DeviceIdentity,
    DeviceIdentityManager,
    FoxGrowConfig,
    RustDeskBridge,
)

__all__ = [
    "FoxGrowConfig",
    "DeviceIdentity",
    "DeviceIdentityManager",
    "AuthorizationProtocol",
    "BertyGRPCClient",
    "RustDeskBridge",
    "AgentOrchestrator",
    "FileAgent",
    "CommsAgent",
    "OAuthAgent",
    "AgentLevel",
    "AgentStatus",
    "__version__",
]
