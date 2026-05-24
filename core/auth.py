"""
授权协议模块
实现扫码授权的一整套协议：
1. 授权请求发起（A设备 → B设备，通过Berty通道）
2. 一次性token生成与校验
3. 授权状态管理（已授权/使用中/已过期）
4. 与 rustdesk 的联动
"""

import hashlib
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)


class AuthStatus(Enum):
    """授权状态"""

    PENDING = "pending"  # 等待确认
    APPROVED = "approved"  # 已授权
    ACTIVE = "active"  # 使用中
    EXPIRED = "expired"  # 已过期
    REVOKED = "revoked"  # 已撤销
    REJECTED = "rejected"  # 已拒绝


@dataclass
class AuthToken:
    """授权令牌"""

    token_id: str
    issuer_device: str  # 发起授权的设备 ID
    granter_device: str  # 批准授权的设备 ID
    status: AuthStatus = AuthStatus.PENDING
    created_at: float = field(default_factory=time.time)
    expires_at: float = 0.0
    permissions: set[str] = field(default_factory=lambda: {"remote_view", "remote_control"})
    session_id: str | None = None
    rustdesk_connection: dict[str, str] | None = None


@dataclass
class AuthRequest:
    """授权请求"""

    request_id: str
    from_device: str  # 发起者设备 ID
    to_device: str  # 目标设备 ID
    request_type: str = "remote_control"  # 请求类型: remote_control / file_access / skill_exec
    message: str = ""  # 请求附带信息
    timestamp: float = field(default_factory=time.time)
    nonce: str = field(default_factory=lambda: str(uuid.uuid4()))
    signature: str = ""  # Ed25519 签名


class AuthorizationProtocol:
    """
    九尾狐授权协议

    流程：
    1. A设备生成 AuthRequest，通过 Berty 加密通道发送给 B设备
    2. B设备收到后展示授权请求（含二维码），等待用户确认
    3. B设备用户确认后，生成 AuthToken，回传给 A设备
    4. A设备拿到 token 后，启动 rustdesk 连接
    5. 连接断开或超时后，token 自动过期
    """

    # --- 配置 ---
    TOKEN_EXPIRY_SECONDS = 300  # token 有效期 5 分钟
    SESSION_MAX_DURATION_SECONDS = 3600  # 会话最长 1 小时
    MAX_ACTIVE_SESSIONS = 3

    def __init__(
        self,
        device_id: str,
        secret_key: bytes,
    ):
        """
        Args:
            device_id: 本设备 ID
            secret_key: Ed25519 私钥（用于签名和校验）
        """
        self.device_id = device_id
        self.secret_key = secret_key
        self._active_tokens: dict[str, AuthToken] = {}
        self._pending_requests: dict[str, AuthRequest] = {}
        self._session_count = 0

    # --- 发起授权（A设备侧）---

    def create_auth_request(
        self, target_device: str, request_type: str = "remote_control", message: str = ""
    ) -> AuthRequest:
        """创建授权请求"""
        request = AuthRequest(
            request_id=str(uuid.uuid4()),
            from_device=self.device_id,
            to_device=target_device,
            request_type=request_type,
            message=message or f"{self.device_id} 请求远程控制",
        )
        # 使用 Ed25519 签名
        request.signature = self._sign_request(request)
        self._pending_requests[request.request_id] = request
        logger.info(f"Auth request created: {request.request_id} → {target_device}")
        return request

    def serialize_request(self, request: AuthRequest) -> bytes:
        """序列化授权请求为消息体"""
        return json.dumps(
            {
                "request_id": request.request_id,
                "from": request.from_device,
                "to": request.to_device,
                "type": request.request_type,
                "message": request.message,
                "timestamp": request.timestamp,
                "nonce": request.nonce,
                "signature": request.signature,
            }
        ).encode("utf-8")

    @staticmethod
    def deserialize_request(data: bytes) -> AuthRequest:
        """反序列化授权请求"""
        d = json.loads(data.decode("utf-8"))
        return AuthRequest(
            request_id=d["request_id"],
            from_device=d["from"],
            to_device=d["to"],
            request_type=d["type"],
            message=d["message"],
            timestamp=d["timestamp"],
            nonce=d["nonce"],
            signature=d.get("signature", ""),
        )

    # --- 批准授权（B设备侧）---

    def approve_request(
        self,
        request: AuthRequest,
        permissions: set[str] | None = None,
    ) -> AuthToken:
        """批准授权请求，生成一次性 token"""
        token = AuthToken(
            token_id=str(uuid.uuid4()),
            issuer_device=request.from_device,
            granter_device=self.device_id,
            status=AuthStatus.APPROVED,
            expires_at=time.time() + self.TOKEN_EXPIRY_SECONDS,
            permissions=permissions or {"remote_view", "remote_control"},
        )
        self._active_tokens[token.token_id] = token
        self._session_count += 1

        # 清理过期请求
        self._pending_requests.pop(request.request_id, None)

        logger.info(f"Request approved: {request.request_id} → token {token.token_id}")
        return token

    def reject_request(self, request: AuthRequest):
        """拒绝授权请求"""
        self._pending_requests.pop(request.request_id, None)
        logger.info(f"Request rejected: {request.request_id}")

    def serialize_token(self, token: AuthToken) -> bytes:
        """序列化授权 token"""
        return json.dumps(
            {
                "token_id": token.token_id,
                "issuer": token.issuer_device,
                "granter": token.granter_device,
                "status": token.status.value,
                "created_at": token.created_at,
                "expires_at": token.expires_at,
                "permissions": list(token.permissions),
                "session_id": token.session_id,
            }
        ).encode("utf-8")

    @staticmethod
    def deserialize_token(data: bytes) -> AuthToken:
        """反序列化授权 token"""
        d = json.loads(data.decode("utf-8"))
        return AuthToken(
            token_id=d["token_id"],
            issuer_device=d["issuer"],
            granter_device=d["granter"],
            status=AuthStatus(d["status"]),
            created_at=d["created_at"],
            expires_at=d["expires_at"],
            permissions=set(d.get("permissions", [])),
            session_id=d.get("session_id"),
        )

    # --- 连接建立（A设备侧）---

    def activate_session(self, token: AuthToken) -> bool:
        """激活授权会话"""
        if token.token_id not in self._active_tokens:
            logger.error(f"Token not found: {token.token_id}")
            return False

        stored = self._active_tokens[token.token_id]
        if stored.status != AuthStatus.APPROVED:
            logger.error(f"Token not approved: {stored.status}")
            return False

        if time.time() > stored.expires_at:
            stored.status = AuthStatus.EXPIRED
            logger.error(f"Token expired: {token.token_id}")
            return False

        if self._session_count >= self.MAX_ACTIVE_SESSIONS:
            logger.error("Max active sessions reached")
            return False

        stored.status = AuthStatus.ACTIVE
        stored.session_id = str(uuid.uuid4())
        token.session_id = stored.session_id
        token.status = AuthStatus.ACTIVE

        logger.info(f"Session activated: {stored.session_id} for token {token.token_id}")
        return True

    def prepare_rustdesk_connection(self, token: AuthToken) -> dict[str, str]:
        """
        准备 rustdesk 连接参数
        返回: {peer_id, password, relay_server}
        """
        conn_params = {
            "peer_id": token.granter_device,
            "session_id": token.session_id or "",
            "token": token.token_id,
            # rustdesk 需要的连接信息
            "connection_type": "direct",  # 直连或通过 Berty 中继
            "expires_in": str(int(token.expires_at - time.time())),
        }
        token.rustdesk_connection = conn_params
        return conn_params

    # --- 会话管理 ---

    def end_session(self, token: AuthToken):
        """结束授权会话（正常断开）"""
        if token.token_id in self._active_tokens:
            self._active_tokens[token.token_id].status = AuthStatus.REVOKED
            self._session_count = max(0, self._session_count - 1)
            logger.info(f"Session ended: {token.session_id}")

    def cleanup_expired(self):
        """清理过期 token 和会话"""
        now = time.time()
        expired_ids = []
        for tid, token in self._active_tokens.items():
            if now > token.expires_at:
                token.status = AuthStatus.EXPIRED
                expired_ids.append(tid)

        for tid in expired_ids:
            self._active_tokens.pop(tid, None)
            self._session_count = max(0, self._session_count - 1)

        logger.debug(f"Cleaned {len(expired_ids)} expired tokens")

    def list_active_tokens(self) -> list:
        """列出当前活跃的授权"""
        return [
            {
                "token_id": t.token_id,
                "issuer": t.issuer_device,
                "status": t.status.value,
                "expires_in": int(t.expires_at - time.time()) if t.expires_at > time.time() else 0,
                "permissions": list(t.permissions),
            }
            for t in self._active_tokens.values()
            if t.status in (AuthStatus.ACTIVE, AuthStatus.APPROVED)
        ]

    def get_pending_requests(self) -> list:
        """列出待处理的授权请求"""
        return [
            {
                "request_id": r.request_id,
                "from": r.from_device,
                "type": r.request_type,
                "message": r.message,
            }
            for r in self._pending_requests.values()
        ]

    # --- 密码学 ---

    def _sign_request(self, request: AuthRequest) -> str:
        """对授权请求签名"""
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        # 构建签名数据
        sign_data = json.dumps(
            {
                "request_id": request.request_id,
                "from": request.from_device,
                "to": request.to_device,
                "nonce": request.nonce,
                "timestamp": request.timestamp,
            },
            sort_keys=True,
        ).encode("utf-8")

        try:
            private_key = Ed25519PrivateKey.from_private_bytes(self.secret_key)
            signature = private_key.sign(sign_data)
            return signature.hex()
        except Exception as e:
            logger.error(f"Failed to sign request: {e}")
            return ""

    def verify_request(self, request: AuthRequest, public_key_bytes: bytes) -> bool:
        """验证授权请求签名"""
        if not request.signature:
            return False

        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        try:
            public_key = Ed25519PublicKey.from_public_bytes(public_key_bytes)
            sign_data = json.dumps(
                {
                    "request_id": request.request_id,
                    "from": request.from_device,
                    "to": request.to_device,
                    "nonce": request.nonce,
                    "timestamp": request.timestamp,
                },
                sort_keys=True,
            ).encode("utf-8")

            signature_bytes = bytes.fromhex(request.signature)
            public_key.verify(signature_bytes, sign_data)
            return True
        except Exception as e:
            logger.warning(f"Signature verification failed: {e}")
            return False

    # --- 二维码生成 ---

    def generate_qr_content(self, request: AuthRequest) -> str:
        """
        生成二维码内容
        格式: foxgrow://auth?[参数]
        B端扫码后通过 Berty 通道确认
        """
        import urllib.parse

        params = {
            "request_id": request.request_id,
            "from": request.from_device,
            "type": request.request_type,
            "nonce": request.nonce,
            "timestamp": str(int(request.timestamp)),
        }
        return f"foxgrow://auth?{urllib.parse.urlencode(params)}"

    def parse_qr_content(self, qr_content: str) -> AuthRequest | None:
        """解析二维码内容，重建授权请求"""
        import urllib.parse

        if not qr_content.startswith("foxgrow://auth?"):
            return None

        qs = qr_content[len("foxgrow://auth?") :]
        params = dict(urllib.parse.parse_qsl(qs))

        return AuthRequest(
            request_id=params.get("request_id", ""),
            from_device=params.get("from", ""),
            to_device=self.device_id,
            request_type=params.get("type", "remote_control"),
            timestamp=float(params.get("timestamp", time.time())),
            nonce=params.get("nonce", ""),
        )


class OTPTokenGenerator:
    """一次性 token 生成器（用于文件传输和临时授权）"""

    @staticmethod
    def generate(bits: int = 256) -> str:
        """生成随机一次性 token"""
        import secrets

        return secrets.token_hex(bits // 8)

    @staticmethod
    def hash_token(token: str) -> str:
        """对 token 做哈希（用于安全存储）"""
        return hashlib.sha256(token.encode()).hexdigest()
