"""
FoxGrow 配置管理模块
管理设备身份、网络设置、存储路径等配置
"""

from pathlib import Path

from pydantic import BaseModel, Field


class DeviceIdentity(BaseModel):
    """设备身份"""

    device_id: str = Field(description="九尾狐设备唯一ID")
    device_name: str = Field(description="设备名称")
    device_type: str = Field(default="desktop", description="设备类型: desktop/laptop/phone/server")
    berty_account_id: str | None = Field(default=None, description="关联的Berty账户ID")
    berty_peer_id: str | None = Field(default=None, description="Berty PeerID")


class NetworkConfig(BaseModel):
    """网络配置"""

    berty_daemon_host: str = Field(default="127.0.0.1", description="Berty daemon地址")
    berty_grpc_port: int = Field(default=9091, description="Berty gRPC端口")
    ipfs_api_port: int = Field(default=5001, description="IPFS API端口")
    discovery_interval: int = Field(default=30, description="节点发现间隔(秒)")


class StorageConfig(BaseModel):
    """存储配置"""

    data_dir: str = Field(description="数据目录")
    db_path: str = Field(description="SQLite数据库路径")
    log_dir: str = Field(description="日志目录")


class FoxGrowConfig(BaseModel):
    """FoxGrow 总配置"""

    version: str = Field(default="0.1.0")
    device: DeviceIdentity
    network: NetworkConfig = Field(default_factory=NetworkConfig)
    storage: StorageConfig


def get_default_data_dir() -> str:
    """获取默认数据目录"""
    home = Path.home()
    data_dir = home / ".foxgrow"
    return str(data_dir)


def create_default_config(
    device_name: str, device_type: str = "desktop", data_dir: str | None = None
) -> FoxGrowConfig:
    """创建默认配置"""
    import uuid

    if data_dir is None:
        data_dir = get_default_data_dir()

    data_path = Path(data_dir)
    data_path.mkdir(parents=True, exist_ok=True)
    (data_path / "logs").mkdir(exist_ok=True)

    device = DeviceIdentity(
        device_id=str(uuid.uuid4()),
        device_name=device_name,
        device_type=device_type,
    )

    storage = StorageConfig(
        data_dir=str(data_path),
        db_path=str(data_path / "foxgrow.db"),
        log_dir=str(data_path / "logs"),
    )

    return FoxGrowConfig(
        device=device,
        storage=storage,
    )


def load_config(config_path: str) -> FoxGrowConfig:
    """从YAML文件加载配置"""
    import yaml

    with open(config_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return FoxGrowConfig(**data)


def save_config(config: FoxGrowConfig, config_path: str):
    """保存配置到YAML文件"""
    import yaml

    config_dict = config.model_dump()
    with open(config_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(config_dict, f, default_flow_style=False)
