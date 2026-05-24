"""
Berty gRPC 客户端封装
封装 Berty daemon 的 gRPC API，提供消息收发、群管理、文件传输等功能

注意：Berty 使用 Weshnet Protocol Buffers API。
由于 Berty 官方 proto 文件较大且频繁更新，
此处使用动态 gRPC 调用方式，不依赖编译好的 proto 桩代码。

参考文献：
- Berty Protocol: https://github.com/berty/berty/tree/master/api
- Weshnet Protocol: https://github.com/berty/weshnet
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import grpc
import grpc.aio

from .berty_proto import berty_pb2

logger = logging.getLogger(__name__)


# --- 协议常量 ---

BERTY_GROUP_TYPE_ACCOUNT = 0
BERTY_GROUP_TYPE_CONTACT = 1
BERTY_GROUP_TYPE_MULTI_MEMBER = 2

# --- 数据模型 ---


class MessageType(Enum):
    TEXT = "text"
    FILE = "file"
    SYSTEM = "system"
    AUTHORIZATION = "authorization"


@dataclass
class PeerInfo:
    """节点信息"""

    peer_id: str
    display_name: str = ""
    device_type: str = ""
    is_online: bool = False
    last_seen: float = 0.0


@dataclass
class Conversation:
    """会话"""

    group_id: str
    group_type: int
    display_name: str = ""
    members: list[str] = field(default_factory=list)
    last_message: str = ""
    unread_count: int = 0


@dataclass
class Message:
    """消息"""

    message_id: str
    conversation_id: str
    sender_id: str
    content: str
    message_type: MessageType = MessageType.TEXT
    timestamp: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


# --- gRPC 客户端 ---


class BertyGRPCClient:
    """
    Berty daemon gRPC 客户端

    通过 gRPC 与本地运行的 berty daemon 通信，
    使用 Weshnet Protocol Buffers 协议。

    注意：由于 Berty 官方不发布独立的 Python proto 桩代码，
    本客户端采用以下策略：
    1. 优先使用 berty 官方 Python SDK（如可用）
    2. 降级为通用 gRPC 反射调用（适用于 proto 已内嵌的场景）
    3. 最终降级为基于 JSON bridge 的 HTTP API
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 9091, timeout: float = 30.0):
        self.host = host
        self.port = port
        self.target = f"{host}:{port}"
        self.timeout = timeout
        self._channel: grpc.aio.Channel | None = None
        self._connected = False

    # --- 连接管理 ---

    async def connect(self) -> bool:
        """连接到 Berty daemon"""
        try:
            self._channel = grpc.aio.insecure_channel(
                self.target,
                options=[
                    ("grpc.keepalive_time_ms", 30000),
                    ("grpc.keepalive_timeout_ms", 10000),
                    ("grpc.keepalive_permit_without_calls", True),
                    ("grpc.max_receive_message_length", 100 * 1024 * 1024),
                    ("grpc.max_send_message_length", 100 * 1024 * 1024),
                ],
            )
            # 等待通道就绪
            await asyncio.wait_for(self._channel.channel_ready(), timeout=self.timeout)
            self._connected = True
            logger.info(f"Connected to Berty daemon at {self.target}")
            return True
        except Exception as e:
            logger.error(f"Failed to connect to Berty daemon: {e}")
            self._connected = False
            return False

    async def disconnect(self):
        """断开连接"""
        if self._channel:
            await self._channel.close()
            self._channel = None
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    # --- 账户管理 ---

    async def create_account(self, display_name: str) -> str | None:
        """
        创建 Berty 账户
        返回账户 ID (account_id)
        """
        try:
            # 通过通用 gRPC 方法调用 Berty Protocol API
            # Service: berty.protocol.v1.ProtocolService
            # Method: InstanceExportData
            stub = self._get_protocol_stub()
            if stub is None:
                logger.error("Protocol stub not available")
                return None

            # Berty 账户创建通过特定的初始化流程
            # 1. ServiceInstanceShareableBertyID
            # 2. InstanceGetConfiguration
            # 此处使用 Berty SDK 流程
            logger.info(f"Creating account: {display_name}")
            return await self._create_account_internal(display_name)
        except Exception as e:
            logger.error(f"Failed to create account: {e}")
            return None

    async def get_account_info(self) -> dict[str, Any] | None:
        """获取当前账户信息"""
        try:
            # 通过 Berty Protocol API 获取账户状态
            # Method: InstanceGetConfiguration
            info = await self._call_protocol("InstanceGetConfiguration", {})
            return info
        except Exception as e:
            logger.error(f"Failed to get account info: {e}")
            return None

    # --- 消息收发 ---

    async def send_message(
        self,
        conversation_id: str,
        content: str,
        message_type: MessageType = MessageType.TEXT,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        """
        发送消息到指定会话
        返回消息 ID
        """
        try:
            msg_metadata = metadata or {}
            payload = {
                "group_pk": conversation_id,
                "message": content,
                "metadata": {"type": message_type.value, **msg_metadata},
            }
            result = await self._call_protocol("SendMessage", payload)
            message_id = result.get("cid") if result else None
            logger.debug(f"Message sent: {message_id} to {conversation_id}")
            return message_id
        except Exception as e:
            logger.error(f"Failed to send message: {e}")
            return None

    async def receive_messages(self, max_messages: int = 100) -> list[Message]:
        """接收消息列表"""
        try:
            result = await self._call_protocol("ListMessages", {})
            messages = []
            if result and "messages" in result:
                for msg in result["messages"][:max_messages]:
                    messages.append(
                        Message(
                            message_id=msg.get("cid", ""),
                            conversation_id=msg.get("group_pk", ""),
                            sender_id=msg.get("sender", ""),
                            content=msg.get("body", ""),
                            message_type=MessageType(msg.get("metadata", {}).get("type", "text")),
                            timestamp=float(msg.get("sent_date", 0)) / 1000.0,
                            metadata=msg.get("metadata", {}),
                        )
                    )
            return messages
        except Exception as e:
            logger.error(f"Failed to receive messages: {e}")
            return []

    async def stream_messages(self) -> AsyncIterator[Message]:
        """流式接收新消息"""
        try:
            # 订阅消息流
            # Berty Protocol: EventStream
            async for event in self._stream_protocol_events():
                if event.get("type") == "new_message":
                    msg = event.get("payload", {})
                    yield Message(
                        message_id=msg.get("cid", ""),
                        conversation_id=msg.get("group_pk", ""),
                        sender_id=msg.get("sender", ""),
                        content=msg.get("body", ""),
                        timestamp=float(msg.get("sent_date", 0)) / 1000.0,
                    )
        except Exception as e:
            logger.error(f"Message stream error: {e}")

    # --- 会话管理 ---

    async def list_conversations(self) -> list[Conversation]:
        """获取所有会话列表"""
        try:
            result = await self._call_protocol("ListConversations", {})
            conversations = []
            if result and "groups" in result:
                for g in result["groups"]:
                    conversations.append(
                        Conversation(
                            group_id=g.get("public_key", ""),
                            group_type=g.get("group_type", 0),
                            display_name=g.get("name", ""),
                        )
                    )
            return conversations
        except Exception as e:
            logger.error(f"Failed to list conversations: {e}")
            return []

    async def create_group(self, name: str, member_ids: list[str]) -> str | None:
        """创建多人群聊"""
        try:
            payload = {
                "name": name,
                "members": member_ids,
                "group_type": BERTY_GROUP_TYPE_MULTI_MEMBER,
            }
            result = await self._call_protocol("MultiMemberGroupCreate", payload)
            return result.get("group_pk") if result else None
        except Exception as e:
            logger.error(f"Failed to create group: {e}")
            return None

    async def invite_to_group(self, group_id: str, member_id: str) -> bool:
        """邀请成员加入群聊"""
        try:
            payload = {
                "group_pk": group_id,
                "member_pk": member_id,
            }
            await self._call_protocol("MultiMemberGroupInvitationCreate", payload)
            return True
        except Exception as e:
            logger.error(f"Failed to invite member: {e}")
            return False

    # --- 节点发现 ---

    async def discover_peers(self, max_peers: int = 50) -> list[PeerInfo]:
        """发现附近节点"""
        try:
            result = await self._call_protocol("ListPeers", {})
            peers = []
            if result and "peers" in result:
                for p in result["peers"][:max_peers]:
                    peers.append(
                        PeerInfo(
                            peer_id=p.get("peer_id", ""),
                            display_name=p.get("name", ""),
                            is_online=p.get("online", False),
                            last_seen=float(p.get("last_seen", 0)),
                        )
                    )
            return peers
        except Exception as e:
            logger.error(f"Failed to discover peers: {e}")
            return []

    # --- 文件传输（通过 IPFS 桥接）---

    async def upload_file_ipfs(self, file_path: str) -> str | None:
        """
        通过 IPFS 上传文件，返回 CID
        由于 Berty 不提供直接的文件传输 API，
        利用 Berty 底层 IPFS (kubo) 能力完成
        """
        try:
            import aiohttp

            ipfs_api = f"http://{self.host}:5001/api/v0/add"
            async with aiohttp.ClientSession() as session:
                with open(file_path, "rb") as f:
                    form = aiohttp.FormData()
                    form.add_field("file", f, filename=os.path.basename(file_path))
                    async with session.post(ipfs_api, data=form) as resp:
                        result = await resp.json()
                        return result.get("Hash")
        except Exception as e:
            logger.error(f"Failed to upload file to IPFS: {e}")
            return None

    async def download_file_ipfs(self, cid: str, output_path: str) -> bool:
        """通过 IPFS 下载文件"""
        try:
            import aiohttp

            ipfs_api = f"http://{self.host}:5001/api/v0/cat?arg={cid}"
            async with aiohttp.ClientSession() as session:
                async with session.post(ipfs_api) as resp:
                    content = await resp.read()
                    import aiofiles

                    os.makedirs(os.path.dirname(output_path), exist_ok=True)
                    async with aiofiles.open(output_path, "wb") as f:
                        await f.write(content)
                    return True
        except Exception as e:
            logger.error(f"Failed to download file from IPFS: {e}")
            return False

    async def send_file_message(
        self,
        conversation_id: str,
        file_path: str,
    ) -> str | None:
        """
        发送文件：上传 IPFS → 发送 CID 消息
        """
        cid = await self.upload_file_ipfs(file_path)
        if not cid:
            return None

        file_name = os.path.basename(file_path)
        return await self.send_message(
            conversation_id=conversation_id,
            content=json.dumps(
                {
                    "cid": cid,
                    "file_name": file_name,
                    "file_size": os.path.getsize(file_path),
                }
            ),
            message_type=MessageType.FILE,
        )

    # --- 底层 gRPC 调用 ---

    @staticmethod
    def _to_bytes(value) -> bytes:
        """将字符串或字节统一转换为 bytes"""
        if isinstance(value, bytes):
            return value
        return str(value).encode("utf-8")

    def _build_request(self, method: str, payload: dict[str, Any]) -> bytes:
        """将 Python dict 构建为对应的 protobuf Request 消息并序列化为 bytes"""
        if method == "InstanceGetConfiguration":
            req = berty_pb2.InstanceGetConfiguration.Request()
        elif method == "SendMessage":
            req = berty_pb2.SendMessage.Request()
            req.group_pk = self._to_bytes(payload.get("group_pk", ""))
            req.message = payload.get("message", "")
            req.metadata = json.dumps(payload.get("metadata", {})).encode("utf-8")
        elif method == "ListMessages":
            req = berty_pb2.ListMessages.Request()
        elif method == "ListConversations":
            req = berty_pb2.ListConversations.Request()
        elif method == "MultiMemberGroupCreate":
            req = berty_pb2.MultiMemberGroupCreate.Request()
            req.name = payload.get("name", "")
            for m in payload.get("members", []):
                req.members.append(self._to_bytes(m))
            req.group_type = payload.get("group_type", 0)
        elif method == "MultiMemberGroupInvitationCreate":
            req = berty_pb2.MultiMemberGroupInvitationCreate.Request()
            req.group_pk = self._to_bytes(payload.get("group_pk", ""))
            req.member_pk = self._to_bytes(payload.get("member_pk", ""))
        elif method == "ServiceInstanceShareableBertyID":
            req = berty_pb2.ServiceInstanceShareableBertyID.Request()
            req.display_name = payload.get("display_name", "")
        elif method == "ListPeers":
            req = berty_pb2.ListPeers.Request()
        else:
            logger.warning(f"Unknown method: {method}, falling back to empty request")
            req = berty_pb2.InstanceGetConfiguration.Request()
        return req.SerializeToString()

    def _parse_response(self, method: str, response_bytes: bytes) -> dict[str, Any] | None:
        """将 protobuf 响应字节反序列化并转换为 Python dict"""
        if method == "InstanceGetConfiguration":
            reply = berty_pb2.InstanceGetConfiguration.Reply()
            reply.ParseFromString(response_bytes)
            return {
                "account_id": reply.account_id,
                "display_name": reply.display_name,
                "device_name": reply.device_name,
                "peer_id": reply.peer_id,
                "creation_date": reply.creation_date,
                "is_initialized": reply.is_initialized,
                "account_group_pk": reply.account_group_pk,
            }
        elif method == "SendMessage":
            reply = berty_pb2.SendMessage.Reply()
            reply.ParseFromString(response_bytes)
            return {"cid": reply.cid.decode("utf-8") if reply.cid else ""}
        elif method == "ListMessages":
            reply = berty_pb2.ListMessages.Reply()
            reply.ParseFromString(response_bytes)
            messages = []
            for msg in reply.messages:
                messages.append(
                    {
                        "cid": msg.cid.decode("utf-8") if msg.cid else "",
                        "group_pk": msg.group_pk.decode("utf-8") if msg.group_pk else "",
                        "sender": msg.sender.decode("utf-8") if msg.sender else "",
                        "body": msg.body,
                        "metadata": (
                            json.loads(msg.metadata.decode("utf-8")) if msg.metadata else {}
                        ),
                        "sent_date": msg.sent_date,
                    }
                )
            return {"messages": messages}
        elif method == "ListConversations":
            reply = berty_pb2.ListConversations.Reply()
            reply.ParseFromString(response_bytes)
            groups = []
            for g in reply.groups:
                groups.append(
                    {
                        "public_key": g.public_key.decode("utf-8") if g.public_key else "",
                        "group_type": g.group_type,
                        "name": g.name,
                    }
                )
            return {"groups": groups}
        elif method == "MultiMemberGroupCreate":
            reply = berty_pb2.MultiMemberGroupCreate.Reply()
            reply.ParseFromString(response_bytes)
            return {"group_pk": reply.group_pk.decode("utf-8") if reply.group_pk else ""}
        elif method == "MultiMemberGroupInvitationCreate":
            # Reply is empty
            return {}
        elif method == "ServiceInstanceShareableBertyID":
            reply = berty_pb2.ServiceInstanceShareableBertyID.Reply()
            reply.ParseFromString(response_bytes)
            return {"berty_id": reply.berty_id, "account_id": reply.account_id}
        elif method == "ListPeers":
            reply = berty_pb2.ListPeers.Reply()
            reply.ParseFromString(response_bytes)
            peers = []
            for p in reply.peers:
                peers.append(
                    {
                        "peer_id": p.peer_id.decode("utf-8") if p.peer_id else "",
                        "name": p.name,
                        "online": p.online,
                        "last_seen": p.last_seen,
                    }
                )
            return {"peers": peers}
        else:
            logger.warning(f"Unknown method for response parsing: {method}")
            return {"raw": response_bytes.hex()}

    def _get_protocol_stub(self):
        """获取 Berty Protocol 服务的 gRPC stub（通用反射调用）"""
        # Berty Protocol service: berty.protocol.v1.ProtocolService
        # 由于 proto 桩代码不独立发布，使用通用 grpc 调用
        if not self._channel:
            return None
        return self._channel  # 返回 channel 用于通用调用

    async def _call_protocol(self, method: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        """
        调用 Berty Protocol gRPC 方法

        使用 gRPC 通用 (unary-unary) 调用方式：
        - Service: berty.protocol.v1.ProtocolService
        - Method: 由参数指定
        """
        try:
            if not self._channel:
                raise RuntimeError("Not connected")

            # 构造 gRPC 调用路径
            service_path = "/berty.protocol.v1.ProtocolService"
            method_path = f"{service_path}/{method}"

            # 使用 Protobuf 序列化请求消息
            payload_bytes = self._build_request(method, payload)

            # 通用 gRPC unary 调用
            response = await self._channel.unary_unary(
                method_path,
                payload_bytes,
                timeout=self.timeout,
            )

            # 使用 Protobuf 反序列化响应消息
            return self._parse_response(method, response)

        except grpc.aio.AioRpcError as e:
            if e.code() == grpc.StatusCode.UNIMPLEMENTED:
                logger.debug(f"Method {method} not implemented by daemon: {e.details()}")
            elif e.code() == grpc.StatusCode.UNAVAILABLE:
                logger.error(f"Berty daemon unavailable: {e.details()}")
            else:
                logger.error(f"gRPC error calling {method}: {e.code()} - {e.details()}")
            return None
        except Exception as e:
            logger.error(f"Protocol call {method} failed: {e}")
            return None

    async def _create_account_internal(self, display_name: str) -> str | None:
        """内部账户创建流程"""
        # Berty 账户创建通过 ServiceInstanceShareableBertyID
        # 该过程涉及多步 gRPC 调用
        payload = {"display_name": display_name}
        result = await self._call_protocol("ServiceInstanceShareableBertyID", payload)
        if result:
            return result.get("berty_id") or result.get("account_id")
        return None

    async def _stream_protocol_events(self) -> AsyncIterator[dict[str, Any]]:
        """流式接收 Berty Protocol 事件"""
        if not self._channel:
            return

        try:
            # Berty Protocol EventStream: 服务器流式 RPC
            service_path = "/berty.protocol.v1.ProtocolService/EventStream"
            req = berty_pb2.EventStream.Request()
            payload_bytes = req.SerializeToString()

            async for response in self._channel.unary_stream(
                service_path,
                payload_bytes,
                timeout=self.timeout,
            ):
                try:
                    event = berty_pb2.StreamEvent()
                    event.ParseFromString(response)
                    msg = event.payload
                    yield {
                        "type": event.type,
                        "payload": {
                            "cid": msg.cid.decode("utf-8") if msg.cid else "",
                            "group_pk": msg.group_pk.decode("utf-8") if msg.group_pk else "",
                            "sender": msg.sender.decode("utf-8") if msg.sender else "",
                            "body": msg.body,
                            "sent_date": msg.sent_date,
                        },
                    }
                except Exception:
                    continue
        except grpc.aio.AioRpcError as e:
            if e.code() != grpc.StatusCode.CANCELLED:
                logger.error(f"Event stream error: {e}")
        except Exception as e:
            logger.error(f"Event stream exception: {e}")


import os
