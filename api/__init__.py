"""
FoxGrow API 集成层 - 统一异步 API 接口

提供 FoxGrow（九尾狐智联系统）的统一异步 API 接口类 `FoxGrowAPI`，
整合所有已有模块：
- core（Berty gRPC/Auth/Identity/Rustdesk）
- agent（Agent三层架构/技能注册中心）
- evolution（行为学习/自适应调度/性能调优）
- enterprise（任务路由/设备编组/CRDT状态同步/审计日志）
- network（IPFS客户端/QRC设备配对/分块传输/Gossip协议）
- cli（命令行工具）
"""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set

logger = logging.getLogger(__name__)


@dataclass
class FoxGrowStatus:
    """FoxGrow 系统状态摘要"""

    core_connected: bool = False
    berty_connected: bool = False
    identity_loaded: bool = False
    agents_running: int = 0
    skills_registered: int = 0
    devices_online: int = 0
    ipfs_available: bool = False
    rustdesk_available: bool = False
    enterprise_enabled: bool = False
    evolution_learning: bool = False
    active_connections: int = 0
    errors: list[str] = field(default_factory=list)


class FoxGrowAPI:
    """
    FoxGrow 统一异步 API 接口类

    整合所有模块，提供统一的启动、停止、状态查询接口。
    所有方法都是异步的，支持并发操作。
    """

    def __init__(self, config_path: str | None = None):
        """
        初始化 FoxGrow API

        Args:
            config_path: 配置文件路径，如为 None 则使用默认路径
        """
        self.config_path = config_path
        self._config = None
        self._running = False
        self._status = FoxGrowStatus()

        # Core 模块
        self._identity_manager = None
        self._berty_client = None
        self._auth_protocol = None
        self._rustdesk_bridge = None

        # Agent 模块
        self._agent_orchestrator = None
        self._skill_registry = None

        # Network 模块
        self._ipfs_client = None
        self._qrc_protocol = None
        self._transfer_protocol = None
        self._gossip_protocol = None

        # Enterprise 模块
        self._task_router = None
        self._device_group_manager = None
        self._state_synchronizer = None
        self._audit_logger = None

        # Evolution 模块
        self._pattern_learner = None
        self._adaptive_scheduler = None
        self._performance_tuner = None

        # 模块运行状态标志
        self._evolution_running = False
        self._enterprise_enabled = False
        self._network_running = False

        # 初始化锁
        self._init_lock = asyncio.Lock()

    # ========================
    # 生命周期管理
    # ========================

    async def start(self) -> bool:
        """
        启动 FoxGrow 系统

        按顺序初始化所有模块：
        1. 加载配置和设备身份
        2. 连接 Berty daemon
        3. 初始化网络模块
        4. 启动 Agent 编排器
        5. 启动企业级功能
        6. 启动进化学习

        Returns:
            bool: 启动是否成功
        """
        if self._running:
            logger.warning("FoxGrow already running")
            return True

        async with self._init_lock:
            try:
                logger.info("Starting FoxGrow system...")

                # 1. 加载配置
                await self._load_config()
                if not self._config:
                    logger.error("Failed to load config")
                    return False

                # 2. 初始化 Core 模块
                await self._init_core()
                if not self._status.berty_connected:
                    logger.error("Failed to connect to Berty daemon")
                    return False

                # 3. 初始化 Network 模块
                await self._init_network()

                # 4. 初始化 Agent 模块
                await self._init_agents()

                # 5. 初始化 Enterprise 模块
                await self._init_enterprise()

                # 6. 初始化 Evolution 模块
                await self._init_evolution()

                self._running = True
                self._status.core_connected = True
                logger.info("FoxGrow system started successfully")
                return True

            except Exception as e:
                logger.error(f"Failed to start FoxGrow: {e}")
                self._status.errors.append(f"Startup failed: {e}")
                await self._cleanup()
                return False

    async def stop(self) -> bool:
        """
        停止 FoxGrow 系统

        按顺序关闭所有模块：
        1. 停止进化学习
        2. 停止企业级功能
        3. 停止 Agent 编排器
        4. 断开网络连接
        5. 断开 Berty 连接

        Returns:
            bool: 停止是否成功
        """
        if not self._running:
            logger.warning("FoxGrow not running")
            return True

        try:
            logger.info("Stopping FoxGrow system...")

            # 1. 停止 Evolution 模块
            if self._evolution_running:
                await self._stop_evolution()

            # 2. 停止 Enterprise 模块
            if self._enterprise_enabled:
                await self._stop_enterprise()

            # 3. 停止 Agent 模块
            if self._agent_orchestrator:
                self._agent_orchestrator.stop_all()

            # 4. 停止 Network 模块
            if self._network_running:
                await self._stop_network()

            # 5. 停止 Core 模块
            await self._stop_core()

            self._running = False
            self._status = FoxGrowStatus()
            logger.info("FoxGrow system stopped successfully")
            return True

        except Exception as e:
            logger.error(f"Error stopping FoxGrow: {e}")
            self._status.errors.append(f"Shutdown error: {e}")
            return False

    async def get_status(self) -> FoxGrowStatus:
        """
        获取系统状态摘要

        Returns:
            FoxGrowStatus: 包含各模块状态的摘要对象
        """
        if not self._running:
            return self._status

        # 更新实时状态
        try:
            # Core 状态
            if self._berty_client:
                self._status.berty_connected = self._berty_client.is_connected()

            # Agent 状态
            if self._agent_orchestrator:
                agents = self._agent_orchestrator.get_all_status()
                self._status.agents_running = len(
                    [a for a in agents if a.get("status") == "running"]
                )

            # Skill 状态
            if self._skill_registry:
                self._status.skills_registered = len(self._skill_registry.list_all())

            # Network 状态
            if self._gossip_protocol:
                peers = self._gossip_protocol.list_peers()
                self._status.devices_online = len([p for p in peers if p.status == "online"])

            # IPFS 状态
            if self._ipfs_client:
                self._status.ipfs_available = self._ipfs_client.is_available()

            # RustDesk 状态
            if self._rustdesk_bridge:
                self._status.rustdesk_available = self._rustdesk_bridge.is_available()

        except Exception as e:
            logger.error(f"Error updating status: {e}")
            self._status.errors.append(f"Status update error: {e}")

        return self._status

    # ========================
    # Core 模块 API
    # ========================

    async def berty_send_message(
        self, conversation_id: str, content: str, message_type: str = "text"
    ) -> str | None:
        """通过 Berty 发送消息"""
        if not self._berty_client or not self._status.berty_connected:
            raise RuntimeError("Berty not connected")

        try:
            return await self._berty_client.send_message(
                conversation_id=conversation_id,
                content=content,
                message_type=message_type,
            )
        except Exception as e:
            logger.error(f"Failed to send message: {e}")
            raise

    async def berty_receive_messages(
        self, conversation_id: str, max_messages: int = 100
    ) -> list[dict[str, Any]]:
        """接收 Berty 消息"""
        if not self._berty_client or not self._status.berty_connected:
            raise RuntimeError("Berty not connected")

        try:
            return await self._berty_client.receive_messages(
                conversation_id=conversation_id,
                max_messages=max_messages,
            )
        except Exception as e:
            logger.error(f"Failed to receive messages: {e}")
            raise

    async def create_device_identity(
        self, device_name: str, device_type: str = "desktop"
    ) -> dict[str, Any]:
        """创建设备身份"""
        if not self._identity_manager:
            raise RuntimeError("Identity manager not initialized")

        try:
            identity = await self._identity_manager.create_identity(
                device_name=device_name,
                device_type=device_type,
            )
            return identity.to_dict()
        except Exception as e:
            logger.error(f"Failed to create device identity: {e}")
            raise

    async def request_auth(
        self, target_device: str, request_type: str = "remote_control", message: str = ""
    ) -> dict[str, Any]:
        """发起授权请求"""
        if not self._auth_protocol:
            raise RuntimeError("Auth protocol not initialized")

        try:
            request = self._auth_protocol.create_auth_request(
                target_device=target_device,
                request_type=request_type,
                message=message,
            )
            return {
                "request_id": request.request_id,
                "from_device": request.from_device,
                "to_device": request.to_device,
                "type": request.request_type,
                "message": request.message,
            }
        except Exception as e:
            logger.error(f"Failed to create auth request: {e}")
            raise

    async def start_rustdesk_session(
        self, peer_id: str, password: str, relay_server: str = ""
    ) -> str | None:
        """启动 rustdesk 远程会话"""
        if not self._rustdesk_bridge:
            raise RuntimeError("RustDesk bridge not available")

        try:
            session = await self._rustdesk_bridge.connect(
                peer_id=peer_id,
                password=password,
                relay_server=relay_server,
            )
            return session.session_id if session else None
        except Exception as e:
            logger.error(f"Failed to start rustdesk session: {e}")
            raise

    # ========================
    # Agent 模块 API
    # ========================

    async def register_skill(
        self,
        name: str,
        handler: Callable,
        description: str = "",
        version: str = "1.0.0",
        category: str = "custom",
        access: str = "private",
        permissions: set[str] | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """注册技能"""
        if not self._skill_registry:
            raise RuntimeError("Skill registry not initialized")

        try:
            from agent.skill_registry import SkillAccess, SkillCategory

            skill_category = SkillCategory(category)
            skill_access = SkillAccess(access)

            meta = self._skill_registry.register(
                name=name,
                handler=handler,
                description=description,
                version=version,
                category=skill_category,
                access=skill_access,
                permissions=permissions,
                tags=tags,
            )
            return {
                "skill_id": meta.skill_id,
                "name": meta.name,
                "description": meta.description,
                "version": meta.version,
                "category": meta.category.value,
                "access": meta.access.value,
            }
        except Exception as e:
            logger.error(f"Failed to register skill: {e}")
            raise

    async def execute_skill(
        self, skill_id_or_name: str, params: dict[str, Any], auth_token: str | None = None
    ) -> Any:
        """执行技能"""
        if not self._skill_registry:
            raise RuntimeError("Skill registry not initialized")

        try:
            return await self._skill_registry.execute(
                skill_id_or_name=skill_id_or_name,
                params=params,
                auth_token=auth_token,
            )
        except Exception as e:
            logger.error(f"Failed to execute skill: {e}")
            raise

    async def dispatch_agent_task(self, capability: str, params: dict[str, Any]) -> dict[str, Any]:
        """派发任务到合适的 Agent"""
        if not self._agent_orchestrator:
            raise RuntimeError("Agent orchestrator not running")

        try:
            task = await self._agent_orchestrator.dispatch(
                capability=capability,
                params=params,
            )
            return {
                "task_id": task.task_id,
                "description": task.description,
                "status": task.status,
                "assigned_agent": task.params.get("agent_name"),
            }
        except Exception as e:
            logger.error(f"Failed to dispatch agent task: {e}")
            raise

    # ========================
    # Network 模块 API
    # ========================

    async def ipfs_add_file(self, file_path: str) -> str | None:
        """添加文件到 IPFS"""
        if not self._ipfs_client:
            raise RuntimeError("IPFS client not initialized")

        try:
            metadata = await self._ipfs_client.add(file_path)
            return metadata.cid if metadata else None
        except Exception as e:
            logger.error(f"Failed to add file to IPFS: {e}")
            raise

    async def ipfs_get_file(self, cid: str, output_path: str) -> bool:
        """从 IPFS 获取文件"""
        if not self._ipfs_client:
            raise RuntimeError("IPFS client not initialized")

        try:
            return await self._ipfs_client.get(cid, output_path)
        except Exception as e:
            logger.error(f"Failed to get file from IPFS: {e}")
            raise

    async def qrc_generate_session(self) -> dict[str, Any]:
        """生成 QRC 配对会话"""
        if not self._qrc_protocol:
            raise RuntimeError("QRC protocol not initialized")

        try:
            session = self._qrc_protocol.create_session()
            return {
                "session_id": session.session_id,
                "qr_data": session.qr_data,
                "expires_at": session.expires_at,
            }
        except Exception as e:
            logger.error(f"Failed to generate QRC session: {e}")
            raise

    async def transfer_file(
        self, file_path: str, target_device: str, chunk_size: int = 262144
    ) -> dict[str, Any]:
        """分块传输文件"""
        if not self._transfer_protocol:
            raise RuntimeError("Transfer protocol not initialized")

        try:
            transfer = await self._transfer_protocol.initiate_transfer(
                file_path=file_path,
                target_device=target_device,
                chunk_size=chunk_size,
            )
            return {
                "transfer_id": transfer.transfer_id,
                "file_name": transfer.file_name,
                "file_size": transfer.file_size,
                "total_chunks": transfer.total_chunks,
            }
        except Exception as e:
            logger.error(f"Failed to initiate file transfer: {e}")
            raise

    async def get_network_peers(self) -> list[dict[str, Any]]:
        """获取网络中的设备列表"""
        if not self._gossip_protocol:
            raise RuntimeError("Gossip protocol not initialized")

        try:
            peers = self._gossip_protocol.list_peers()
            return [
                {
                    "device_id": p.device_id,
                    "status": p.status.value,
                    "capabilities": list(p.capabilities),
                    "last_seen": p.last_seen,
                    "latency_ms": p.latency_ms,
                }
                for p in peers
            ]
        except Exception as e:
            logger.error(f"Failed to get network peers: {e}")
            raise

    # ========================
    # Enterprise 模块 API
    # ========================

    async def create_device_group(
        self, name: str, description: str = "", parent_group_id: str | None = None
    ) -> dict[str, Any]:
        """创建设备编组"""
        if not self._device_group_manager:
            raise RuntimeError("Device group manager not initialized")

        try:
            group = self._device_group_manager.create_group(
                name=name,
                description=description,
                parent_id=parent_group_id,
            )
            return {
                "group_id": group.group_id,
                "name": group.name,
                "description": group.description,
                "device_count": len(group.devices),
            }
        except Exception as e:
            logger.error(f"Failed to create device group: {e}")
            raise

    async def route_enterprise_task(
        self,
        description: str,
        required_capabilities: set[str],
        priority: str = "normal",
        timeout_seconds: float = 300.0,
    ) -> str | None:
        """路由企业级任务"""
        if not self._task_router:
            raise RuntimeError("Task router not initialized")

        try:
            from enterprise import TaskPriority

            task_priority = TaskPriority[priority.upper()]

            device_id = await self._task_router.route_task(
                description=description,
                required_capabilities=required_capabilities,
                priority=task_priority,
                timeout_seconds=timeout_seconds,
            )
            return device_id
        except Exception as e:
            logger.error(f"Failed to route enterprise task: {e}")
            raise

    async def sync_state(self, key: str, value: Any, operation: str = "set") -> dict[str, Any]:
        """同步分布式状态"""
        if not self._state_synchronizer:
            raise RuntimeError("State synchronizer not initialized")

        try:
            op = None
            if operation == "set":
                op = self._state_synchronizer.set(key, value)
            elif operation == "delete":
                op = self._state_synchronizer.delete(key)
            elif operation == "counter_inc":
                op = self._state_synchronizer.counter_increment(key, value)
            elif operation == "merge":
                op = self._state_synchronizer.merge(key, value)

            if op:
                return {
                    "op_id": op.op_id,
                    "key": op.key,
                    "value": op.value,
                    "op_type": op.op_type,
                    "timestamp": op.timestamp,
                }
            return {}
        except Exception as e:
            logger.error(f"Failed to sync state: {e}")
            raise

    async def log_audit_entry(
        self, action: str, target_device: str | None = None, details: dict | None = None
    ) -> dict[str, Any]:
        """记录审计日志"""
        if not self._audit_logger:
            raise RuntimeError("Audit logger not initialized")

        try:
            entry = await self._audit_logger.log(
                action=action,
                actor_device_id=self._config.device.device_id,
                target_device_id=target_device,
                details=details,
            )
            return {
                "entry_id": entry.entry_id,
                "action": entry.action,
                "timestamp": entry.timestamp,
                "hash": entry.hash,
            }
        except Exception as e:
            logger.error(f"Failed to log audit entry: {e}")
            raise

    # ========================
    # Evolution 模块 API
    # ========================

    async def record_action(
        self,
        action: str,
        target: str,
        duration: float = 0,
        context: dict | None = None,
        result: str = "unknown",
    ) -> None:
        """记录行为用于学习"""
        if not self._pattern_learner:
            raise RuntimeError("Pattern learner not initialized")

        try:
            self._pattern_learner.record_action(
                action=action,
                target=target,
                duration=duration,
                context=context,
                result=result,
            )
        except Exception as e:
            logger.error(f"Failed to record action: {e}")
            raise

    async def predict_next_action(self, current_action: str) -> list[dict[str, Any]]:
        """预测下一步操作"""
        if not self._pattern_learner:
            raise RuntimeError("Pattern learner not initialized")

        try:
            predictions = self._pattern_learner.predict_next_action(current_action)
            return [{"action": action, "probability": prob} for action, prob in predictions]
        except Exception as e:
            logger.error(f"Failed to predict next action: {e}")
            raise

    async def get_usage_profile(self) -> dict[str, Any]:
        """获取设备使用画像"""
        if not self._adaptive_scheduler:
            raise RuntimeError("Adaptive scheduler not initialized")

        try:
            profile = self._adaptive_scheduler.get_usage_profile(self._config.device.device_id)
            return {
                "hourly_usage": profile.hourly_usage,
                "idle_periods": profile.idle_periods,
                "best_time_slot": self._adaptive_scheduler.get_best_time_slot(
                    self._config.device.device_id
                ),
            }
        except Exception as e:
            logger.error(f"Failed to get usage profile: {e}")
            raise

    async def optimize_performance(self) -> dict[str, Any]:
        """优化性能参数"""
        if not self._performance_tuner:
            raise RuntimeError("Performance tuner not initialized")

        try:
            changes = self._performance_tuner.optimize()
            return {
                "changes": changes,
                "current_params": self._performance_tuner.get_params(),
            }
        except Exception as e:
            logger.error(f"Failed to optimize performance: {e}")
            raise

    # ========================
    # CLI 集成
    # ========================

    def register_cli_commands(self, cli_group):
        """
        注册 CLI 命令

        Args:
            cli_group: click.Group 实例
        """
        from cli import cli as foxgrow_cli

        # 将所有 CLI 命令注册到指定组
        for command in foxgrow_cli.commands.values():
            cli_group.add_command(command)

    # ========================
    # 私有初始化方法
    # ========================

    async def _load_config(self):
        """加载配置"""
        from core.config import get_default_data_dir, load_config

        try:
            if self.config_path:
                config = load_config(self.config_path)
            else:
                data_dir = get_default_data_dir()
                config_path = f"{data_dir}/config.yaml"
                config = load_config(config_path)

            self._config = config
            logger.info(f"Config loaded for device: {config.device.device_name}")
        except Exception as e:
            logger.error(f"Failed to load config: {e}")
            raise

    async def _init_core(self):
        """初始化 Core 模块"""
        from core.auth import AuthorizationProtocol
        from core.berty_client import BertyGRPCClient
        from core.identity import DeviceIdentityManager
        from core.rustdesk import RustDeskBridge

        try:
            # 1. 设备身份管理器
            self._identity_manager = DeviceIdentityManager(self._config.storage.data_dir)
            await self._identity_manager.load()
            self._status.identity_loaded = True
            logger.info("Device identity loaded")

            # 2. Berty 客户端
            self._berty_client = BertyGRPCClient(
                host=self._config.network.berty_daemon_host,
                port=self._config.network.berty_grpc_port,
            )
            connected = await self._berty_client.connect()
            self._status.berty_connected = connected
            if connected:
                logger.info("Berty daemon connected")
            else:
                raise ConnectionError("Failed to connect to Berty daemon")

            # 3. 授权协议
            # 需要从身份管理器获取密钥
            secret_key = await self._identity_manager.get_secret_key()
            self._auth_protocol = AuthorizationProtocol(
                device_id=self._config.device.device_id,
                secret_key=secret_key,
            )
            logger.info("Auth protocol initialized")

            # 4. RustDesk 桥接
            self._rustdesk_bridge = RustDeskBridge(
                data_dir=self._config.storage.data_dir,
            )
            self._status.rustdesk_available = self._rustdesk_bridge.is_available()
            if self._status.rustdesk_available:
                logger.info("RustDesk bridge available")

        except Exception as e:
            logger.error(f"Failed to initialize core modules: {e}")
            raise

    async def _init_network(self):
        """初始化 Network 模块"""
        from network.gossip import GossipProtocol
        from network.ipfs_client import IPFSClient
        from network.qr_connect import QRCProtocol
        from network.transfer import ChunkedTransfer

        try:
            # 1. IPFS 客户端
            self._ipfs_client = IPFSClient(
                api_url=self._config.network.ipfs_api_url,
            )
            self._status.ipfs_available = await self._ipfs_client.connect()
            if self._status.ipfs_available:
                logger.info("IPFS client initialized")

            # 2. QRC 协议
            self._qrc_protocol = QRCProtocol(
                device_id=self._config.device.device_id,
                public_key=self._config.device.public_key,
            )
            logger.info("QRC protocol initialized")

            # 3. 分块传输协议
            self._transfer_protocol = ChunkedTransfer(
                max_parallel=4,
                rate_limit_bytes=0,
            )
            logger.info("Chunked transfer protocol initialized")

            # 4. Gossip 协议
            self._gossip_protocol = GossipProtocol(
                device_id=self._config.device.device_id,
                public_key=self._config.device.public_key,
                send_message=self._berty_client.send_message,
            )
            await self._gossip_protocol.start()
            logger.info("Gossip protocol started")

            self._network_running = True

        except Exception as e:
            logger.error(f"Failed to initialize network modules: {e}")
            # 网络模块部分失败不影响系统启动
            self._status.errors.append(f"Network init warning: {e}")

    async def _init_agents(self):
        """初始化 Agent 模块"""
        from agent import AgentOrchestrator, CommsAgent, FileAgent, OAuthAgent
        from agent.skill_registry import SkillRegistry

        try:
            # 1. 技能注册中心
            self._skill_registry = SkillRegistry(
                store_dir=self._config.storage.data_dir,
            )
            self._skill_registry.load()
            self._status.skills_registered = len(self._skill_registry.list_all())
            logger.info(f"Skill registry loaded: {self._status.skills_registered} skills")

            # 2. Agent 编排器
            self._agent_orchestrator = AgentOrchestrator()

            # 3. 注册基础 Agent
            file_agent = FileAgent(workspace=self._config.storage.data_dir)
            self._agent_orchestrator.register(file_agent)

            comms_agent = CommsAgent(berty_client=self._berty_client)
            self._agent_orchestrator.register(comms_agent)

            oauth_agent = OAuthAgent(
                auth_protocol=self._auth_protocol,
                rustdesk_service=self._rustdesk_bridge,
            )
            self._agent_orchestrator.register(oauth_agent)

            # 4. 启动所有 Agent
            asyncio.create_task(self._agent_orchestrator.start_all())
            self._status.agents_running = 3
            logger.info("Agent orchestrator started with 3 agents")

        except Exception as e:
            logger.error(f"Failed to initialize agent modules: {e}")
            raise

    async def _init_enterprise(self):
        """初始化 Enterprise 模块"""
        from enterprise import (
            AuditLogger,
            DeviceGroupManager,
            StateSynchronizer,
            TaskRouter,
        )

        try:
            # 1. 任务路由器
            self._task_router = TaskRouter()
            logger.info("Task router initialized")

            # 2. 设备编组管理器
            self._device_group_manager = DeviceGroupManager()
            logger.info("Device group manager initialized")

            # 3. 状态同步器
            self._state_synchronizer = StateSynchronizer(
                device_id=self._config.device.device_id,
            )
            logger.info("State synchronizer initialized")

            # 4. 审计日志
            audit_log_dir = f"{self._config.storage.data_dir}/audit"
            self._audit_logger = AuditLogger(store_dir=audit_log_dir)
            logger.info("Audit logger initialized")

            self._enterprise_enabled = True
            self._status.enterprise_enabled = True

        except Exception as e:
            logger.error(f"Failed to initialize enterprise modules: {e}")
            # 企业模块失败不影响系统启动
            self._status.errors.append(f"Enterprise init warning: {e}")

    async def _init_evolution(self):
        """初始化 Evolution 模块"""
        from evolution import (
            AdaptiveScheduler,
            PatternLearner,
            PerformanceTuner,
        )

        try:
            # 1. 行为模式学习器
            evolution_dir = f"{self._config.storage.data_dir}/evolution"
            self._pattern_learner = PatternLearner(store_dir=evolution_dir)
            self._pattern_learner.load()
            logger.info("Pattern learner initialized")

            # 2. 自适应调度器
            self._adaptive_scheduler = AdaptiveScheduler(
                pattern_learner=self._pattern_learner,
            )
            logger.info("Adaptive scheduler initialized")

            # 3. 性能调优器
            self._performance_tuner = PerformanceTuner()
            logger.info("Performance tuner initialized")

            self._evolution_running = True
            self._status.evolution_learning = True

        except Exception as e:
            logger.error(f"Failed to initialize evolution modules: {e}")
            # 进化模块失败不影响系统启动
            self._status.errors.append(f"Evolution init warning: {e}")

    async def _stop_core(self):
        """停止 Core 模块"""
        try:
            if self._berty_client:
                await self._berty_client.disconnect()
                self._status.berty_connected = False
            if self._rustdesk_bridge:
                await self._rustdesk_bridge.cleanup()
        except Exception as e:
            logger.error(f"Error stopping core modules: {e}")

    async def _stop_network(self):
        """停止 Network 模块"""
        try:
            if self._gossip_protocol:
                await self._gossip_protocol.stop()
            self._network_running = False
        except Exception as e:
            logger.error(f"Error stopping network modules: {e}")

    async def _stop_enterprise(self):
        """停止 Enterprise 模块"""
        try:
            # Enterprise 模块主要是内存状态，无需特殊清理
            self._enterprise_enabled = False
        except Exception as e:
            logger.error(f"Error stopping enterprise modules: {e}")

    async def _stop_evolution(self):
        """停止 Evolution 模块"""
        try:
            if self._pattern_learner:
                self._pattern_learner.save()
            self._evolution_running = False
        except Exception as e:
            logger.error(f"Error stopping evolution modules: {e}")

    async def _cleanup(self):
        """清理所有资源"""
        await self._stop_evolution()
        await self._stop_enterprise()
        await self._stop_network()
        await self._stop_core()

        self._running = False
        self._status = FoxGrowStatus()


# 导出主要类
__all__ = ["FoxGrowAPI", "FoxGrowStatus"]
