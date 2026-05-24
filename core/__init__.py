"""
FoxGrow Core - 核心通讯层

模块说明:
- config: 配置管理（设备身份、网络、存储）
- identity: 设备身份管理器
- berty_client: Berty gRPC 客户端封装
- auth: 授权协议（扫码授权 OAuth）
- rustdesk: rustdesk 桥接模块
"""

__version__ = "0.1.0"
__protocol_version__ = "1.0.0"

from core.auth import AuthorizationProtocol, AuthRequest, AuthStatus, AuthToken
from core.berty_client import BertyGRPCClient, Conversation, Message
from core.config import DeviceIdentity, FoxGrowConfig, NetworkConfig, StorageConfig
from core.identity import DeviceIdentityManager, DeviceInfo
from core.rustdesk import RustDeskBridge, RustDeskService, RustDeskSession, RustDeskStatus

__all__ = [
    "FoxGrowConfig",
    "DeviceIdentity",
    "NetworkConfig",
    "StorageConfig",
    "DeviceIdentityManager",
    "DeviceInfo",
    "AuthorizationProtocol",
    "AuthToken",
    "AuthRequest",
    "AuthStatus",
    "BertyGRPCClient",
    "Message",
    "Conversation",
    "RustDeskBridge",
    "RustDeskService",
    "RustDeskSession",
    "RustDeskStatus",
    "__version__",
]
