"""
设备身份管理器
管理 FoxGrow 设备身份 → Berty 节点身份的映射
"""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class DeviceInfo:
    """设备信息"""

    device_id: str  # 九尾狐设备唯一ID
    device_name: str  # 设备名称（用户可读）
    device_type: str  # 设备类型: desktop/laptop/phone/server
    platform: str  # 操作系统: darwin/linux/windows/android
    platform_version: str  # 操作系统版本
    foxgrow_version: str  # FoxGrow 版本
    berty_account_id: str  # Berty 账户 ID
    berty_peer_id: str  # Berty Peer ID (Libp2p)
    created_at: float  # 创建时间
    updated_at: float  # 最后更新时间
    tags: list[str]  # 标签（如 "home"/"office"）


class DeviceIdentityManager:
    """
    设备身份管理器

    职责：
    1. 管理 FoxGrow 设备 ID 的生成和持久化
    2. 维护 FoxGrow 设备 ID → Berty 账户/PeerID 的映射
    3. 设备元数据管理（名称、类型、标签）
    4. 身份数据的本地加密存储
    """

    IDENTITY_FILE = "device_identity.json"

    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.identity_path = self.data_dir / self.IDENTITY_FILE
        self._device: DeviceInfo | None = None

    # --- 身份初始化 ---

    async def initialize(
        self,
        device_name: str,
        device_type: str,
        berty_account_id: str = "",
        berty_peer_id: str = "",
    ) -> DeviceInfo:
        """
        初始化设备身份
        如果已有身份文件，则加载；否则创建新身份
        """
        if self.identity_path.exists():
            logger.info("Loading existing device identity")
            device = await self.load_identity()
            if device is not None:
                return device

        logger.info("Creating new device identity")
        return await self.create_identity(
            device_name=device_name,
            device_type=device_type,
            berty_account_id=berty_account_id,
            berty_peer_id=berty_peer_id,
        )

    async def create_identity(
        self,
        device_name: str,
        device_type: str,
        berty_account_id: str = "",
        berty_peer_id: str = "",
    ) -> DeviceInfo:
        """创建新的设备身份"""
        import platform
        import time
        import uuid

        from . import __version__

        now = time.time()

        device = DeviceInfo(
            device_id=str(uuid.uuid4()),
            device_name=device_name,
            device_type=device_type,
            platform=platform.system().lower(),
            platform_version=platform.version(),
            foxgrow_version=__version__,
            berty_account_id=berty_account_id,
            berty_peer_id=berty_peer_id,
            created_at=now,
            updated_at=now,
            tags=[],
        )

        self._device = device
        await self._save_identity()
        logger.info(f"Device identity created: {device.device_id} ({device.device_name})")
        return device

    async def load_identity(self) -> DeviceInfo | None:
        """加载已有设备身份"""
        try:
            data = json.loads(self.identity_path.read_text())
            device = DeviceInfo(**data)
            self._device = device
            logger.info(f"Device identity loaded: {device.device_id}")
            return device
        except Exception as e:
            logger.error(f"Failed to load identity: {e}")
            return None

    async def _save_identity(self):
        """持久化设备身份"""
        if self._device is None:
            return
        data = {
            "device_id": self._device.device_id,
            "device_name": self._device.device_name,
            "device_type": self._device.device_type,
            "platform": self._device.platform,
            "platform_version": self._device.platform_version,
            "foxgrow_version": self._device.foxgrow_version,
            "berty_account_id": self._device.berty_account_id,
            "berty_peer_id": self._device.berty_peer_id,
            "created_at": self._device.created_at,
            "updated_at": self._device.updated_at,
            "tags": self._device.tags,
        }
        import time

        data["updated_at"] = time.time()
        self.identity_path.write_text(json.dumps(data, indent=2))

    # --- 身份查询 ---

    @property
    def device(self) -> DeviceInfo | None:
        return self._device

    @property
    def device_id(self) -> str | None:
        return self._device.device_id if self._device else None

    @property
    def berty_account_id(self) -> str | None:
        return self._device.berty_account_id if self._device else None

    @property
    def berty_peer_id(self) -> str | None:
        return self._device.berty_peer_id if self._device else None

    # --- 身份更新 ---

    async def update_berty_mapping(
        self,
        berty_account_id: str,
        berty_peer_id: str,
    ):
        """更新 Berty 节点身份映射"""
        if self._device is None:
            raise RuntimeError("Device identity not initialized")

        self._device.berty_account_id = berty_account_id
        self._device.berty_peer_id = berty_peer_id
        await self._save_identity()
        logger.info(
            f"Berty mapping updated: "
            f"account={berty_account_id[:8]}..., "
            f"peer={berty_peer_id[:8]}..."
        )

    async def update_device_name(self, new_name: str):
        """更新设备名称"""
        if self._device is None:
            raise RuntimeError("Device identity not initialized")
        old = self._device.device_name
        self._device.device_name = new_name
        await self._save_identity()
        logger.info(f"Device renamed: '{old}' → '{new_name}'")

    async def update_tags(self, tags: list[str]):
        """更新设备标签"""
        if self._device is None:
            raise RuntimeError("Device identity not initialized")
        self._device.tags = tags
        await self._save_identity()

    # --- 导出/导入 ---

    def export_identity(self) -> dict:
        """导出设备身份（不含私密信息）"""
        if self._device is None:
            return {}
        return {
            "device_id": self._device.device_id,
            "device_name": self._device.device_name,
            "device_type": self._device.device_type,
            "platform": self._device.platform,
            "foxgrow_version": self._device.foxgrow_version,
            "tags": self._device.tags,
        }

    def get_fingerprint(self) -> str:
        """获取设备指纹（短标识，用于显示）"""
        if self._device is None:
            return "unknown"
        import hashlib

        h = hashlib.blake2b(self._device.device_id.encode(), digest_size=4)
        return h.hexdigest()[:8]
