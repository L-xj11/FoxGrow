"""
QRC 协议 - Quick Remote Connect 扫码设备配对

流程:
1. 设备 A 生成包含公钥+会话 ID 的二维码
2. 设备 B 扫描二维码，提取公钥和会话 ID
3. 设备 B 通过 Berty 向设备 A 发起加密握手
4. 双方交换设备信息，建立 P2P 连接
5. 生成共享密钥，后续通讯加密

安全特性:
- 临时会话密钥（5 分钟过期）
- MITM 防护：显示双方设备指纹需人工确认
- 一次性使用：每个 QR 码仅接受一次连接
"""

import hashlib
import json
import logging
import secrets
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)


class QRCState(Enum):
    """QRC 会话状态"""

    CREATED = "created"  # 已生成，等待扫描
    SCANNED = "scanned"  # 已被扫描，握手进行中
    HANDSHAKING = "handshaking"  # 密钥交换
    CONFIRMING = "confirming"  # 等待人工确认
    ESTABLISHED = "established"  # 已建立
    EXPIRED = "expired"  # 超时
    REJECTED = "rejected"  # 被拒绝
    REVOKED = "revoked"  # 主动撤销


@dataclass
class QRCSession:
    """
    QRC 配对会话

    会话信息需要在发起方和接收方之间同步。
    """

    session_id: str
    initiator_device_id: str
    initiator_pubkey: str  # 发起方公钥
    state: QRCState = QRCState.CREATED
    recipient_device_id: str = ""  # 接收方设备 ID
    shared_secret: str = ""  # 共享密钥 (hex)
    device_fingerprint_hex: str = ""  # 设备指纹 (hex)
    nonce: str = field(default_factory=lambda: secrets.token_hex(16))
    created_at: float = field(default_factory=time.time)
    expires_at: float = 0.0
    confirm_callback: Callable | None = None

    def __post_init__(self):
        if self.expires_at == 0.0:
            self.expires_at = self.created_at + 300  # 5 分钟过期

    @property
    def is_expired(self) -> bool:
        return time.time() > self.expires_at

    @property
    def is_active(self) -> bool:
        return (
            self.state
            in (
                QRCState.CREATED,
                QRCState.SCANNED,
                QRCState.HANDSHAKING,
            )
            and not self.is_expired
        )

    def to_payload(self) -> dict:
        """序列化为可传输负载"""
        return {
            "session_id": self.session_id,
            "initiator_device_id": self.initiator_device_id,
            "initiator_pubkey": self.initiator_pubkey,
            "nonce": self.nonce,
        }

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "initiator_device_id": self.initiator_device_id,
            "initiator_pubkey": self.initiator_pubkey,
            "state": self.state.value,
            "recipient_device_id": self.recipient_device_id,
            "device_fingerprint_hex": self.device_fingerprint_hex,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
        }

    def generate_fingerprint(self, recipient_pubkey: str) -> str:
        """生成双方设备指纹（需双方确认一致）"""
        combined = "|".join(
            sorted(
                [
                    self.initiator_pubkey,
                    recipient_pubkey,
                ]
            )
        )
        digest = hashlib.sha3_256(combined.encode()).hexdigest()
        # 取前 32 字符，格式化为 4 组
        fingerprint = ":".join(digest[i : i + 8] for i in range(0, 32, 8))
        self.device_fingerprint_hex = fingerprint
        logger.info(f"QRC fingerprint: {fingerprint}")
        return fingerprint


class QRCProtocol:
    """
    QRC 协议控制器

    管理设备配对生命周期:
    - generate_qr: 生成供扫描的二维码数据
    - scan_qr: 扫描二维码并发起握手
    - confirm: 人工确认设备指纹
    - reject/revoke: 终止配对
    """

    # 会话默认 TTL: 5 分钟
    SESSION_TTL = 300

    def __init__(self, device_id: str, public_key: str):
        self.device_id = device_id
        self.public_key = public_key
        self._sessions: dict[str, QRCSession] = {}
        self._established_peers: dict[str, QRCSession] = {}

    def generate_qr(
        self,
        session_id: str | None = None,
    ) -> QRCSession:
        """
        生成二维码会话（发起方调用）

        Returns:
            QRCSession - 包含可编码为 QR 的数据
        """
        # 清理过期会话
        self._cleanup()

        if session_id is None:
            session_id = str(uuid.uuid4())[:12]

        # 确保 session_id 唯一
        while session_id in self._sessions:
            session_id = str(uuid.uuid4())[:12]

        session = QRCSession(
            session_id=session_id,
            initiator_device_id=self.device_id,
            initiator_pubkey=self.public_key,
        )
        self._sessions[session_id] = session
        logger.info(f"QRC generated: {session_id}")
        return session

    def generate_qr_data(self, session: QRCSession) -> str:
        """生成二维码编码数据（JSON 字符串）"""
        payload = session.to_payload()
        return json.dumps(payload, separators=(",", ":"))

    async def scan_qr(
        self,
        qr_data: str,
        recipient_pubkey: str,
    ) -> QRCSession:
        """
        扫描二维码并启动握手（接收方调用）

        Args:
            qr_data: 从二维码中读取的数据
            recipient_pubkey: 接收方的公钥

        Returns:
            QRCSession - 含设备指纹，需后续 confirm
        """
        try:
            payload = json.loads(qr_data)
        except json.JSONDecodeError:
            raise ValueError("Invalid QR data")

        session_id = payload.get("session_id")
        initiator_device_id = payload.get("initiator_device_id", "")
        initiator_pubkey = payload.get("initiator_pubkey", "")

        # 创建本地方回话
        session = QRCSession(
            session_id=session_id,
            initiator_device_id=initiator_device_id,
            initiator_pubkey=initiator_pubkey,
            state=QRCState.SCANNED,
        )
        session.recipient_device_id = self.device_id

        # 将 nonce 混入密钥派生
        initiator_nonce = payload.get("nonce", "")
        shared_material = f"{initiator_pubkey}:{recipient_pubkey}:{initiator_nonce}"
        session.shared_secret = hashlib.sha3_256(shared_material.encode()).hexdigest()

        # 生成设备指纹 - 需要双方确认
        session.generate_fingerprint(recipient_pubkey)
        session.state = QRCState.HANDSHAKING

        self._sessions[session_id] = session
        logger.info(f"QRC scanned: {session_id} from {initiator_device_id}")
        return session

    async def confirm(self, session_id: str, caller_device_id: str) -> tuple[bool, str]:
        """
        确认配对（发起方在收到接收方握手应答后调用）。

        M11: 验证调用者身份，确保只有会话发起方（initiator）才能确认配对，
        防止仅凭 session_id 冒认。

        Args:
            session_id: 会话 ID
            caller_device_id: 调用方设备 ID，必须与 initiator_device_id 匹配

        Returns:
            (success, message)
        """
        session = self._sessions.get(session_id)
        if not session:
            return False, "Session not found"

        # M11: 验证调用者是否为该会话的发起方
        if caller_device_id != session.initiator_device_id:
            logger.warning(
                f"QRC confirm denied: caller {caller_device_id} is not initiator "
                f"{session.initiator_device_id}"
            )
            return False, "Unauthorized: only the session initiator can confirm"

        if session.is_expired:
            session.state = QRCState.EXPIRED
            return False, "Session expired"
        if session.state not in (QRCState.HANDSHAKING, QRCState.CONFIRMING):
            return False, f"Invalid state: {session.state.value}"

        session.state = QRCState.ESTABLISHED

        # 加入已建立列表
        peer_id = session.recipient_device_id or session.initiator_device_id
        self._established_peers[peer_id] = session

        logger.info(f"QRC established: {session_id}, fingerprint={session.device_fingerprint_hex}")
        return True, f"Connected. Fingerprint: {session.device_fingerprint_hex}"

    def reject(self, session_id: str, reason: str = "") -> bool:
        """拒绝配对"""
        session = self._sessions.get(session_id)
        if not session:
            return False
        session.state = QRCState.REJECTED
        logger.info(f"QRC rejected: {session_id}, reason={reason}")
        return True

    def revoke(self, session_id: str) -> bool:
        """主动撤销"""
        session = self._sessions.get(session_id)
        if not session:
            return False
        session.state = QRCState.REVOKED
        logger.info(f"QRC revoked: {session_id}")
        return True

    def get_session(self, session_id: str) -> QRCSession | None:
        return self._sessions.get(session_id)

    def get_established_peer(self, device_id: str) -> QRCSession | None:
        return self._established_peers.get(device_id)

    def list_established_peers(self) -> list[dict]:
        """列出所有已建立配对的设备"""
        peers = []
        for device_id, session in self._established_peers.items():
            peers.append(
                {
                    "device_id": device_id,
                    "session_id": session.session_id,
                    "fingerprint": session.device_fingerprint_hex,
                    "established_at": session.created_at,
                }
            )
        return peers

    def disconnect_peer(self, device_id: str) -> bool:
        """断开已配对的设备"""
        session = self._established_peers.pop(device_id, None)
        if session:
            logger.info(f"QRC disconnected: {device_id}")
            return True
        return False

    @property
    def active_sessions(self) -> int:
        self._cleanup()
        return len([s for s in self._sessions.values() if s.is_active])

    def _cleanup(self):
        """清理过期和已结束的会话"""
        time.time()
        stale = [
            sid
            for sid, s in self._sessions.items()
            if s.is_expired
            or s.state
            in (
                QRCState.ESTABLISHED,
                QRCState.REJECTED,
                QRCState.REVOKED,
            )
        ]
        for sid in stale:
            del self._sessions[sid]
