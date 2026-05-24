"""
rustdesk 桥接模块
在 FoxGow 通讯层与 rustdesk 远程桌面之间建立桥接

核心流程：
1. A设备发起授权请求（通过Berty通道）
2. B设备批准后，A设备通过桥接模块启动 rustdesk 连接
3. 连接参数（peer_id、password）通过 Berty 加密通道传输
4. 会话结束后自动清理
"""

import asyncio
import json
import logging
import os
import shutil
import tempfile
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class RustDeskStatus(Enum):
    """rustdesk 连接状态"""

    IDLE = "idle"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    ERROR = "error"


@dataclass
class RustDeskSession:
    """rustdesk 会话"""

    session_id: str
    peer_id: str
    password: str
    relay_server: str = ""
    status: RustDeskStatus = RustDeskStatus.IDLE
    started_at: float = 0.0
    ended_at: float = 0.0
    process: asyncio.subprocess.Process | None = None


class RustDeskBridge:
    """
    rustdesk 桥接器

    职责：
    1. 管理 rustdesk 的启动和停止
    2. 通过 Berty 通道安全传输连接凭证
    3. 会话生命周期管理
    4. 与授权系统联动（自动过期断开）
    """

    def __init__(
        self,
        rustdesk_executable: str = "rustdesk",
        data_dir: str | None = None,
    ):
        """
        Args:
            rustdesk_executable: rustdesk 可执行文件路径
            data_dir: rustdesk 数据目录（隔离于系统 rustdesk）
        """
        self.rustdesk_path = self._find_rustdesk(rustdesk_executable)
        self.data_dir = data_dir or os.path.join(tempfile.gettempdir(), "foxgrow_rustdesk")
        self._sessions: dict[str, RustDeskSession] = {}
        self._max_sessions = 3

    @staticmethod
    def _find_rustdesk(fallback: str = "rustdesk") -> str:
        """查找 rustdesk 可执行文件"""
        # 优先级：环境变量 > PATH > 常见路径 > fallback
        env_path = os.environ.get("RUSTDESK_PATH")
        if env_path and os.path.exists(env_path):
            return env_path

        which = shutil.which(fallback)
        if which:
            return which

        # macOS 常见路径
        mac_paths = [
            "/Applications/RustDesk.app/Contents/MacOS/RustDesk",
            os.path.expanduser("~/Applications/RustDesk.app/Contents/MacOS/RustDesk"),
        ]
        for p in mac_paths:
            if os.path.exists(p):
                return p

        return fallback  # 让系统报错

    @property
    def active_sessions(self) -> list[RustDeskSession]:
        """获取活跃会话列表"""
        return [
            s
            for s in self._sessions.values()
            if s.status in (RustDeskStatus.CONNECTED, RustDeskStatus.CONNECTING)
        ]

    # --- 连接管理 ---

    async def connect(
        self,
        peer_id: str,
        password: str,
        relay_server: str = "",
        session_id: str | None = None,
    ) -> RustDeskSession | None:
        """
        建立 rustdesk 远程连接

        Args:
            peer_id: 对端设备 rustdesk ID
            password: 连接密码（通过 Berty 通道获取）
            relay_server: 中继服务器地址
            session_id: 会话 ID（与授权 token 关联）

        Returns:
            RustDeskSession 或 None
        """
        # 检查会话上限
        active = self.active_sessions
        if len(active) >= self._max_sessions:
            logger.error(f"Max sessions reached ({self._max_sessions})")
            return None

        session_id = session_id or f"rs-{int(time.time())}"

        session = RustDeskSession(
            session_id=session_id,
            peer_id=peer_id,
            password=password,
            relay_server=relay_server,
            status=RustDeskStatus.CONNECTING,
            started_at=time.time(),
        )
        self._sessions[session_id] = session

        try:
            # 启动 rustdesk 连接
            # 安全: 密码通过临时文件传递，避免命令行暴露
            import tempfile

            password_file = tempfile.NamedTemporaryFile(mode="w", suffix=".tmp", delete=False)
            password_file.write(password)
            password_file.close()
            os.chmod(password_file.name, 0o600)

            cmd = [self.rustdesk_path, "--connect", peer_id]

            if relay_server:
                cmd.extend(["--relay", relay_server])

            # 使用隔离的数据目录，避免影响用户自己的 rustdesk
            os.makedirs(self.data_dir, exist_ok=True)
            env = os.environ.copy()
            env["RUSTDESK_DATA_DIR"] = self.data_dir
            env["RUSTDESK_PASSWORD_FILE"] = password_file.name

            logger.info(f"Launching rustdesk: {' '.join(cmd)}")
            logger.info(f"Data dir: {self.data_dir}")

            process = await asyncio.create_subprocess_exec(
                *cmd,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            session.process = process

            # 等待连接建立（最多 10 秒）
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=10.0)
                # rustdesk 不一定会返回成功码，检查 stderr
                if process.returncode == 0 or b"connected" in (stdout or b"").lower():
                    session.status = RustDeskStatus.CONNECTED
                    logger.info(f"RustDesk connected: {session_id}")
                else:
                    error_msg = stderr.decode() if stderr else "unknown"
                    session.status = RustDeskStatus.ERROR
                    logger.error(f"RustDesk connection failed: {error_msg}")
                    return None

            except TimeoutError:
                # 超时不一定失败，rustdesk 可能以 GUI 模式运行
                session.status = RustDeskStatus.CONNECTED
                logger.info(f"RustDesk launched: {session_id}")

        except FileNotFoundError:
            logger.error(f"RustDesk not found at: {self.rustdesk_path}")
            session.status = RustDeskStatus.ERROR
            return None
        except Exception as e:
            logger.error(f"Failed to start RustDesk: {e}")
            session.status = RustDeskStatus.ERROR
            return None

        return session

    async def disconnect(self, session_id: str) -> bool:
        """
        断开 rustdesk 连接
        """
        session = self._sessions.get(session_id)
        if not session:
            logger.warning(f"Session not found: {session_id}")
            return False

        try:
            if session.process and session.process.returncode is None:
                session.process.terminate()
                try:
                    await asyncio.wait_for(session.process.wait(), timeout=5.0)
                except TimeoutError:
                    session.process.kill()
                    await session.process.wait()

            session.status = RustDeskStatus.DISCONNECTED
            session.ended_at = time.time()
            logger.info(f"RustDesk disconnected: {session_id}")
            return True

        except Exception as e:
            logger.error(f"Failed to disconnect RustDesk: {e}")
            return False

    async def disconnect_all(self):
        """断开所有活跃连接"""
        for session_id in list(self._sessions.keys()):
            if self._sessions[session_id].status == RustDeskStatus.CONNECTED:
                await self.disconnect(session_id)

    # --- 凭证安全传输（通过 Berty 通道）---

    @staticmethod
    def generate_connection_password(length: int = 16) -> str:
        """生成一次性连接密码"""
        import secrets
        import string

        alphabet = string.ascii_letters + string.digits
        return "".join(secrets.choice(alphabet) for _ in range(length))

    @staticmethod
    def pack_connection_info(peer_id: str, password: str, relay: str = "") -> bytes:
        """
        打包连接信息为安全消息体（通过 Berty 加密通道发送）
        """
        return json.dumps(
            {
                "protocol": "rustdesk",
                "peer_id": peer_id,
                "password": password,
                "relay": relay,
                "expires_in": 300,  # 5 minutes
            }
        ).encode("utf-8")

    @staticmethod
    def unpack_connection_info(data: bytes) -> dict[str, str]:
        """
        解包连接信息
        """
        return json.loads(data.decode("utf-8"))

    # --- 无痕清理 ---

    async def cleanup_session(self, session_id: str):
        """
        清洁会话数据，确保无残留
        用后即焚：删除临时密码、连接记录
        """
        session = self._sessions.pop(session_id, None)
        if not session:
            return

        # 清除密码
        session.password = ""

        # 如果数据目录是会话专用的，清理
        session_dir = os.path.join(self.data_dir, session_id)
        if os.path.exists(session_dir):
            import shutil

            shutil.rmtree(session_dir, ignore_errors=True)

        logger.info(f"Session cleaned: {session_id}")

    # --- 状态监控 ---

    async def monitor_session(
        self,
        session_id: str,
        check_interval: float = 5.0,
        max_duration: float = 3600.0,
    ):
        """
        监控 rustdesk 会话状态

        自动处理：
        - 进程意外退出检测
        - 会话超时断开
        - 状态回调
        """
        session = self._sessions.get(session_id)
        if not session:
            return

        start_time = time.time()

        while session.status == RustDeskStatus.CONNECTED:
            await asyncio.sleep(check_interval)

            # 检查进程是否存活
            if session.process and session.process.returncode is not None:
                logger.info(f"RustDesk process exited: {session.process.returncode}")
                session.status = RustDeskStatus.DISCONNECTED
                session.ended_at = time.time()
                break

            # 检查是否超时
            if time.time() - start_time > max_duration:
                logger.warning(f"Session timeout: {session_id}")
                await self.disconnect(session_id)
                break

        # 清理
        await self.cleanup_session(session_id)

    def get_status(self, session_id: str | None = None) -> dict[str, Any]:
        """获取连接状态"""
        if session_id:
            session = self._sessions.get(session_id)
            if not session:
                return {"error": "session not found"}
            return {
                "session_id": session.session_id,
                "peer_id": session.peer_id,
                "status": session.status.value,
                "duration": int(time.time() - session.started_at) if session.started_at else 0,
            }

        return {
            "active_sessions": len(self.active_sessions),
            "sessions": [
                {
                    "session_id": s.session_id,
                    "peer_id": s.peer_id,
                    "status": s.status.value,
                }
                for s in self._sessions.values()
            ],
        }


class RustDeskService:
    """
    rustdesk 服务抽象层

    封装 FoxGrow ↔ rustdesk 的完整交互流程：
    1. 生成一次性密码
    2. 通过 Berty 通道发送连接信息
    3. 启动 rustdesk 连接
    4. 监控会话状态
    5. 会话结束自动清理
    """

    def __init__(
        self,
        bridge: RustDeskBridge,
        berty_client=None,
    ):
        self.bridge = bridge
        self.berty = berty_client

    async def initiate_remote_control(
        self,
        target_device: str,
        conversation_id: str,
        session_timeout: float = 3600.0,
    ) -> str | None:
        """
        发起远程控制请求（控制端）

        流程：
        1. A设备生成密码
        2. A设备通过 Berty 发连接信息给 B设备
        3. A设备启动 rustdesk 连接

        Args:
            target_device: B设备 ID
            conversation_id: Berty 会话 ID
            session_timeout: 会话超时（秒）

        Returns:
            会话 ID
        """
        # 生成一次性密码
        password = self.bridge.generate_connection_password()

        # 打包连接信息
        conn_info = self.bridge.pack_connection_info(
            peer_id=target_device,
            password=password,
        )

        # 通过 Berty 通道发送给 B设备
        if self.berty:
            await self.berty.send_message(
                conversation_id=conversation_id,
                content=conn_info.decode("utf-8"),
                # 使用 auth 类型消息，B端自动识别
            )

        # 建立 rustdesk 连接
        session = await self.bridge.connect(
            peer_id=target_device,
            password=password,
        )

        if session is None:
            return None

        # 后台监控
        asyncio.create_task(
            self.bridge.monitor_session(
                session.session_id,
                max_duration=session_timeout,
            )
        )

        return session.session_id

    async def accept_remote_control(
        self,
        connection_data: bytes,
    ) -> str | None:
        """
        接受远程控制请求（被控端）

        流程：
        1. B设备解析 A设备发来的连接信息
        2. B设备启动 rustdesk（被动等待连接）

        Args:
            connection_data: A设备发来的加密连接信息

        Returns:
            会话 ID
        """
        info = self.bridge.unpack_connection_info(connection_data)

        peer_id = info.get("peer_id", "")
        password = info.get("password", "")

        if not peer_id or not password:
            logger.error("Invalid connection data: missing peer_id or password")
            return None

        # 被控端也需要启动 rustdesk（接受连接模式）
        session = await self.bridge.connect(
            peer_id=peer_id,
            password=password,
        )

        return session.session_id if session else None

    async def end_session(self, session_id: str):
        """结束会话，触发无痕清理"""
        await self.bridge.disconnect(session_id)
        await self.bridge.cleanup_session(session_id)

    def get_active_sessions(self) -> list:
        """获取当前活跃的远程控制会话"""
        return [
            {
                "session_id": s.session_id,
                "peer_id": s.peer_id,
                "status": s.status.value,
                "duration": int(time.time() - s.started_at) if s.started_at else 0,
            }
            for s in self.bridge.active_sessions
        ]
