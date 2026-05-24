"""
Gossip 协议 - 设备发现与状态同步

基于 Berty 群聊的轻量广播协议:
1. 每个设备定期广播自己的状态 (HEARTBEAT)
2. 收到 HEARTBEAT 的设备更新本地设备表
3. 状态变更时广播 UPDATE 消息
4. 设备离线时广播 BYE 或从超时列表中移除

支持:
- 设备发现 (新设备上线)
- 状态同步 (在线/离线/忙碌/空闲)
- 能力广播 (设备支持哪些技能)
- 网络拓扑感知 (延迟、带宽)
"""

import asyncio
import contextlib
import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)


class PeerStatus(Enum):
    """设备状态"""

    ONLINE = "online"
    OFFLINE = "offline"
    BUSY = "busy"  # 高负载
    IDLE = "idle"  # 空闲
    UNKNOWN = "unknown"


@dataclass
class PeerInfo:
    """设备信息"""

    device_id: str
    public_key: str
    status: PeerStatus = PeerStatus.UNKNOWN
    capabilities: set[str] = field(default_factory=set)
    last_seen: float = field(default_factory=time.time)
    latency_ms: float = 0.0
    bandwidth_mbps: float = 0.0
    ip_address: str = ""
    port: int = 0
    metadata: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "public_key": self.public_key,
            "status": self.status.value,
            "capabilities": list(self.capabilities),
            "last_seen": self.last_seen,
            "latency_ms": self.latency_ms,
            "bandwidth_mbps": self.bandwidth_mbps,
            "ip_address": self.ip_address,
            "port": self.port,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PeerInfo":
        return cls(
            device_id=d["device_id"],
            public_key=d["public_key"],
            status=PeerStatus(d.get("status", "unknown")),
            capabilities=set(d.get("capabilities", [])),
            last_seen=d.get("last_seen", time.time()),
            latency_ms=d.get("latency_ms", 0.0),
            bandwidth_mbps=d.get("bandwidth_mbps", 0.0),
            ip_address=d.get("ip_address", ""),
            port=d.get("port", 0),
            metadata=d.get("metadata", {}),
        )

    @property
    def is_online(self) -> bool:
        return self.status in (PeerStatus.ONLINE, PeerStatus.BUSY, PeerStatus.IDLE)

    @property
    def is_recent(self, threshold: float = 60.0) -> bool:
        """最近活跃（阈值秒内）"""
        return time.time() - self.last_seen < threshold


class GossipMessageType(Enum):
    """消息类型"""

    HEARTBEAT = "heartbeat"  # 心跳
    UPDATE = "update"  # 状态变更
    BYE = "bye"  # 离线
    QUERY = "query"  # 查询
    RESPONSE = "response"  # 查询响应
    PING = "ping"  # 延迟测量
    PONG = "pong"  # 延迟响应


@dataclass
class GossipMessage:
    """Gossip 消息"""

    msg_type: GossipMessageType
    sender_id: str
    sender_pubkey: str
    payload: dict = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    ttl: int = 3  # 跳数限制
    signature: str = ""

    def to_json(self) -> str:
        data = {
            "type": self.msg_type.value,
            "sender_id": self.sender_id,
            "sender_pubkey": self.sender_pubkey,
            "payload": self.payload,
            "timestamp": self.timestamp,
            "ttl": self.ttl,
        }
        if self.signature:
            data["signature"] = self.signature
        return json.dumps(data, separators=(",", ":"))

    @classmethod
    def from_json(cls, s: str) -> "GossipMessage":
        data = json.loads(s)
        return cls(
            msg_type=GossipMessageType(data["type"]),
            sender_id=data["sender_id"],
            sender_pubkey=data["sender_pubkey"],
            payload=data["payload"],
            timestamp=data["timestamp"],
            ttl=data.get("ttl", 3),
            signature=data.get("signature", ""),
        )


class GossipProtocol:
    """
    Gossip 协议控制器

    管理设备发现与状态同步:
    - 定期广播 HEARTBEAT
    - 监听群聊中的消息
    - 维护本地设备表
    - 处理查询/响应
    """

    # 心跳间隔（秒）
    HEARTBEAT_INTERVAL = 30.0
    # 超时阈值（秒）
    PEER_TIMEOUT = 120.0
    # 最大设备数
    MAX_PEERS = 100

    def __init__(
        self,
        device_id: str,
        public_key: str,
        send_message: Callable[[str], None],
        on_peer_updated: Callable[[PeerInfo], None] | None = None,
    ):
        """
        Args:
            device_id: 本设备 ID
            public_key: 本设备公钥
            send_message: 发送消息到群聊的函数
            on_peer_updated: 设备状态变更回调
        """
        self.device_id = device_id
        self.public_key = public_key
        self._send_message = send_message
        self._on_peer_updated = on_peer_updated

        self._peers: dict[str, PeerInfo] = {}
        self._peers_lock = asyncio.Lock()
        self._capabilities: set[str] = set()
        self._metadata: dict[str, str] = {}
        self._heartbeat_task: asyncio.Task | None = None
        self._running = False

    # === 生命周期 ===

    async def start(self, interval: float = HEARTBEAT_INTERVAL):
        """启动 Gossip 协议"""
        if self._running:
            return
        self._running = True

        # 广播初始心跳
        await self._broadcast_heartbeat()

        # 启动心跳任务
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(interval))
        logger.info(f"Gossip started for device {self.device_id}")

    async def stop(self):
        """停止协议"""
        self._running = False
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._heartbeat_task
            self._heartbeat_task = None

        # 广播离线消息
        await self._broadcast_bye()
        logger.info(f"Gossip stopped for device {self.device_id}")

    # === 消息处理 ===

    async def handle_message(self, raw: str):
        """处理收到的 Gossip 消息"""
        try:
            msg = GossipMessage.from_json(raw)
        except Exception as e:
            logger.warning(f"Invalid gossip message: {e}")
            return

        # TTL 递减
        msg.ttl -= 1
        if msg.ttl <= 0:
            return  # 丢弃过期消息

        # 忽略自己的消息
        if msg.sender_id == self.device_id:
            return

        # 根据类型处理
        if msg.msg_type == GossipMessageType.HEARTBEAT:
            await self._handle_heartbeat(msg)
        elif msg.msg_type == GossipMessageType.UPDATE:
            await self._handle_update(msg)
        elif msg.msg_type == GossipMessageType.BYE:
            await self._handle_bye(msg)
        elif msg.msg_type == GossipMessageType.QUERY:
            await self._handle_query(msg)
        elif msg.msg_type == GossipMessageType.RESPONSE:
            await self._handle_response(msg)
        elif msg.msg_type == GossipMessageType.PING:
            await self._handle_ping(msg)
        elif msg.msg_type == GossipMessageType.PONG:
            await self._handle_pong(msg)

    async def _handle_heartbeat(self, msg: GossipMessage):
        """处理心跳"""
        peer = self._peers.get(msg.sender_id)
        if not peer:
            # 新设备
            peer = PeerInfo(
                device_id=msg.sender_id,
                public_key=msg.sender_pubkey,
                status=PeerStatus.ONLINE,
                last_seen=time.time(),
            )
            self._peers[msg.sender_id] = peer
            logger.info(f"New peer discovered: {msg.sender_id}")
        else:
            # 更新现有设备
            peer.last_seen = time.time()
            if peer.status == PeerStatus.OFFLINE:
                peer.status = PeerStatus.ONLINE
                logger.info(f"Peer reconnected: {msg.sender_id}")

        # 更新能力
        if "capabilities" in msg.payload:
            peer.capabilities = set(msg.payload["capabilities"])
        if "metadata" in msg.payload:
            peer.metadata.update(msg.payload["metadata"])

        self._notify_peer_updated(peer)

    async def _handle_update(self, msg: GossipMessage):
        """处理状态更新"""
        async with self._peers_lock:
            peer = self._peers.get(msg.sender_id)
            if not peer:
                return

            payload = msg.payload
            if "status" in payload:
                try:
                    peer.status = PeerStatus(payload["status"])
                except ValueError:
                    logger.warning(f"Invalid peer status: {payload['status']} from {msg.sender_id}")
            if "capabilities" in payload:
                peer.capabilities = set(payload["capabilities"])
            if "latency_ms" in payload:
                peer.latency_ms = payload["latency_ms"]
            if "bandwidth_mbps" in payload:
                peer.bandwidth_mbps = payload["bandwidth_mbps"]

            peer.last_seen = time.time()
            self._notify_peer_updated(peer)

    async def _handle_bye(self, msg: GossipMessage):
        """处理离线消息"""
        async with self._peers_lock:
            peer = self._peers.get(msg.sender_id)
            if peer:
                peer.status = PeerStatus.OFFLINE
                peer.last_seen = time.time()
        if peer:
            self._notify_peer_updated(peer)
            logger.info(f"Peer offline: {msg.sender_id}")

    async def _handle_query(self, msg: GossipMessage):
        """处理查询请求"""
        query_type = msg.payload.get("type", "")
        if query_type == "peers":
            # 返回已知设备列表
            response = GossipMessage(
                msg_type=GossipMessageType.RESPONSE,
                sender_id=self.device_id,
                sender_pubkey=self.public_key,
                payload={
                    "query_type": "peers",
                    "peers": [p.to_dict() for p in self._peers.values()],
                },
            )
            self._send_message(response.to_json())

    async def _handle_response(self, msg: GossipMessage):
        """处理查询响应"""
        # 可扩展，目前仅用于外部查询
        pass

    async def _handle_ping(self, msg: GossipMessage):
        """处理延迟测量请求"""
        pong = GossipMessage(
            msg_type=GossipMessageType.PONG,
            sender_id=self.device_id,
            sender_pubkey=self.public_key,
            payload={
                "ping_id": msg.payload.get("ping_id", ""),
                "timestamp": msg.timestamp,
            },
        )
        self._send_message(pong.to_json())

    async def _handle_pong(self, msg: GossipMessage):
        """处理延迟响应"""
        peer = self._peers.get(msg.sender_id)
        if peer:
            # 计算往返延迟
            rtt = time.time() - msg.payload.get("timestamp", time.time())
            peer.latency_ms = rtt * 1000
            self._notify_peer_updated(peer)

    # === 主动操作 ===

    async def update_status(self, status: PeerStatus):
        """更新本设备状态并广播"""
        # 更新本地记录
        # 广播 UPDATE 消息
        update = GossipMessage(
            msg_type=GossipMessageType.UPDATE,
            sender_id=self.device_id,
            sender_pubkey=self.public_key,
            payload={"status": status.value},
        )
        self._send_message(update.to_json())

    async def update_capabilities(self, capabilities: set[str]):
        """更新本设备能力并广播"""
        self._capabilities = capabilities
        update = GossipMessage(
            msg_type=GossipMessageType.UPDATE,
            sender_id=self.device_id,
            sender_pubkey=self.public_key,
            payload={"capabilities": list(capabilities)},
        )
        self._send_message(update.to_json())

    async def query_peers(self, target_device: str | None = None):
        """查询设备列表"""
        query = GossipMessage(
            msg_type=GossipMessageType.QUERY,
            sender_id=self.device_id,
            sender_pubkey=self.public_key,
            payload={"type": "peers"},
        )
        self._send_message(query.to_json())

    async def measure_latency(self, target_device: str):
        """测量到指定设备的延迟"""
        ping = GossipMessage(
            msg_type=GossipMessageType.PING,
            sender_id=self.device_id,
            sender_pubkey=self.public_key,
            payload={
                "ping_id": hashlib.sha256(
                    f"{self.device_id}:{target_device}:{time.time()}".encode()
                ).hexdigest()[:8],
            },
        )
        self._send_message(ping.to_json())

    # === 心跳循环 ===

    async def _heartbeat_loop(self, interval: float):
        """定期广播心跳"""
        while self._running:
            try:
                await asyncio.sleep(interval)
                if not self._running:
                    break
                await self._broadcast_heartbeat()
                await self._cleanup_peers()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Heartbeat error: {e}")

    async def _broadcast_heartbeat(self):
        """广播心跳"""
        heartbeat = GossipMessage(
            msg_type=GossipMessageType.HEARTBEAT,
            sender_id=self.device_id,
            sender_pubkey=self.public_key,
            payload={
                "capabilities": list(self._capabilities),
                "metadata": self._metadata,
            },
        )
        self._send_message(heartbeat.to_json())

    async def _broadcast_bye(self):
        """广播离线消息"""
        bye = GossipMessage(
            msg_type=GossipMessageType.BYE,
            sender_id=self.device_id,
            sender_pubkey=self.public_key,
        )
        self._send_message(bye.to_json())

    async def _cleanup_peers(self):
        """清理超时设备"""
        now = time.time()
        async with self._peers_lock:
            to_remove = []
            for device_id, peer in self._peers.items():
                if now - peer.last_seen > self.PEER_TIMEOUT:
                    peer.status = PeerStatus.OFFLINE
                    to_remove.append(device_id)

            for device_id in to_remove:
                self._peers.pop(device_id, None)

            # 限制最大设备数
            if len(self._peers) > self.MAX_PEERS:
                # 移除最久未见的设备
                sorted_peers = sorted(self._peers.items(), key=lambda x: x[1].last_seen)
                for device_id, _ in sorted_peers[: len(self._peers) - self.MAX_PEERS]:
                    self._peers.pop(device_id, None)

        for device_id in to_remove:
            self._notify_peer_updated(PeerInfo(
                device_id=device_id,
                public_key="",
                status=PeerStatus.OFFLINE,
            ))

    # === 查询接口 ===

    async def get_peer(self, device_id: str) -> PeerInfo | None:
        async with self._peers_lock:
            return self._peers.get(device_id)

    async def list_peers(self, online_only: bool = True) -> list[PeerInfo]:
        """列出设备"""
        async with self._peers_lock:
            peers = list(self._peers.values())
        if online_only:
            peers = [p for p in peers if p.is_online]
        return sorted(peers, key=lambda p: p.last_seen, reverse=True)

    async def find_peers_by_capability(self, capability: str) -> list[PeerInfo]:
        """查找具有特定能力的设备"""
        async with self._peers_lock:
            return [p for p in self._peers.values() if p.is_online and capability in p.capabilities]

    async def get_peer_count(self) -> int:
        async with self._peers_lock:
            return len(self._peers)

    # === 内部方法 ===

    def _notify_peer_updated(self, peer: PeerInfo):
        if self._on_peer_updated:
            try:
                self._on_peer_updated(peer)
            except Exception as e:
                logger.error(f"Peer update callback error: {e}")
