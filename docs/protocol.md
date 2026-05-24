# FoxGrow 通讯协议规范

## 概述

FoxGrow 基于 Berty 协议的 gRPC 通道进行设备间通讯，并通过 IPFS 实现内容寻址。本文档定义所有底层通讯协议的格式和交互流程。

---

## 1. Berty gRPC 消息格式

### 1.1 协议栈

```
┌─────────────────────────────────┐
│       FoxGrow 应用层            │
├─────────────────────────────────┤
│   Berty Weshnet Protocol       │
│   (berty.protocol.v1)          │
├─────────────────────────────────┤
│   gRPC (HTTP/2)                │
├─────────────────────────────────┤
│   TCP/IP                       │
└─────────────────────────────────┘
```

### 1.2 gRPC 服务定义

Berty daemon 暴露 `berty.protocol.v1.ProtocolService` 服务，FoxGrow 通过通用 gRPC unary 调用进行通信。

**连接参数**:

| 参数 | 默认值 | 说明 |
|------|--------|------|
| 主机 | `127.0.0.1` | Berty daemon 地址 |
| 端口 | `9091` | gRPC 端口 |
| keepalive | 30s | 心跳间隔 |
| 消息大小上限 | 100MB | 收发均限制 |

**gRPC 调用路径格式**:
```
/berty.protocol.v1.ProtocolService/{MethodName}
```

### 1.3 主要 RPC 方法

| 方法 | 类型 | 说明 |
|------|------|------|
| `SendMessage` | Unary | 发送消息到指定会话 |
| `ListMessages` | Unary | 获取消息列表 |
| `EventStream` | Server Stream | 订阅消息事件流 |
| `ListConversations` | Unary | 获取会话列表 |
| `MultiMemberGroupCreate` | Unary | 创建多人群聊 |
| `MultiMemberGroupInvitationCreate` | Unary | 邀请成员加入群聊 |
| `ListPeers` | Unary | 发现附近节点 |
| `ServiceInstanceShareableBertyID` | Unary | 获取可分享的 Berty ID |
| `InstanceGetConfiguration` | Unary | 获取实例配置 |

### 1.4 消息格式

**发送消息负载 (SendMessage)**:
```json
{
    "group_pk": "<会话公钥>",
    "message": "<消息内容>",
    "metadata": {
        "type": "text|file|system|authorization",
        "<自定义字段>": "<值>"
    }
}
```

**返回消息 (ListMessages)**:
```json
{
    "messages": [
        {
            "cid": "<消息 CID>",
            "group_pk": "<会话公钥>",
            "sender": "<发送者 ID>",
            "body": "<消息正文>",
            "sent_date": <13位Unix毫秒时间戳>,
            "metadata": {
                "type": "text|file|system|authorization"
            }
        }
    ]
}
```

### 1.5 会话类型

| 类型 | 常量值 | 说明 |
|------|--------|------|
| `ACCOUNT` | `0` | 个人账户 |
| `CONTACT` | `1` | 一对一联系 |
| `MULTI_MEMBER` | `2` | 多人群聊 |

---

## 2. Gossip 协议

### 2.1 协议概述

Gossip 协议基于 Berty 群聊通道，实现轻量级的设备发现和状态同步。每个设备定期在广播群中发送心跳，所有设备据此维护本地设备表。

**协议参数**:

| 参数 | 默认值 | 说明 |
|------|--------|------|
| 心跳间隔 | 30s | HEARTBEAT 广播间隔 |
| 超时阈值 | 120s | 设备离线判定时间 |
| 最大设备数 | 100 | 本地设备表上限 |
| TTL | 3 | 消息转发跳数限制 |

### 2.2 消息类型

| 类型 | 枚举值 | 方向 | 说明 |
|------|--------|------|------|
| `HEARTBEAT` | `"heartbeat"` | 广播 | 定期心跳，携带设备能力和元数据 |
| `UPDATE` | `"update"` | 广播 | 设备状态变更（在线/忙碌/空闲） |
| `BYE` | `"bye"` | 广播 | 设备主动离线通知 |
| `QUERY` | `"query"` | 点对点 | 查询指定类型的信息 |
| `RESPONSE` | `"response"` | 点对点 | 查询响应 |
| `PING` | `"ping"` | 点对点 | 延迟测量请求 |
| `PONG` | `"pong"` | 点对点 | 延迟测量响应 |

### 2.3 消息格式

**通用 Gossip 消息结构**:
```json
{
    "type": "heartbeat|update|bye|query|response|ping|pong",
    "sender_id": "<设备 ID>",
    "sender_pubkey": "<发送者公钥>",
    "payload": {},
    "timestamp": <Unix时间戳>,
    "ttl": <跳数>,
    "signature": "<消息签名>"
}
```

### 2.4 各类型负载示例

**HEARTBEAT**:
```json
{
    "type": "heartbeat",
    "sender_id": "device_abc123",
    "sender_pubkey": "ed25519:...",
    "payload": {
        "capabilities": ["file_read", "send_message", "gpu_render"],
        "metadata": {
            "hostname": "my-macbook",
            "os": "macOS"
        }
    },
    "timestamp": 1716451200.0,
    "ttl": 3
}
```

**UPDATE (状态变更)**:
```json
{
    "type": "update",
    "sender_id": "device_abc123",
    "sender_pubkey": "ed25519:...",
    "payload": {
        "status": "busy",
        "capacity": {
            "cpu": 85,
            "memory": 70
        }
    }
}
```

**BYE (离线)**:
```json
{
    "type": "bye",
    "sender_id": "device_abc123",
    "sender_pubkey": "ed25519:..."
}
```

**PING (延迟测量)**:
```json
{
    "type": "ping",
    "sender_id": "device_abc123",
    "sender_pubkey": "ed25519:...",
    "payload": {
        "ping_id": "a1b2c3d4",
        "timestamp": 1716451200.0
    }
}
```

**PONG (延迟响应)**:
```json
{
    "type": "pong",
    "sender_id": "device_xyz789",
    "sender_pubkey": "ed25519:...",
    "payload": {
        "ping_id": "a1b2c3d4",
        "timestamp": 1716451200.0
    }
}
```

### 2.5 设备状态机

```
    ┌─────────┐
    │ UNKNOWN │ ─── 首次接收 HEARTBEAT ──> ┌─────────┐
    └─────────┘                            │ ONLINE  │
                                           └────┬────┘
                          超时无心跳              │ UPDATE(busy)
    ┌──────────┐  <──────────────┐        ┌─────▼─────┐
    │ OFFLINE  │                 └────────│ BUSY/IDLE │
    └──────────┘                          └─────┬─────┘
         ▲                                      │
         │          BYE/超时                    │ UPDATE(online)
         └──────────────────────────────────────┘
```

### 2.6 设备信息数据结构 (PeerInfo)

| 字段 | 类型 | 说明 |
|------|------|------|
| `device_id` | `str` | 设备唯一标识 |
| `public_key` | `str` | 设备公钥 |
| `status` | `PeerStatus` | 当前状态：ONLINE/OFFLINE/BUSY/IDLE/UNKNOWN |
| `capabilities` | `Set[str]` | 设备能力标签集合 |
| `last_seen` | `float` | 最后活跃时间（Unix 时间戳） |
| `latency_ms` | `float` | 网络延迟（毫秒） |
| `bandwidth_mbps` | `float` | 带宽估算（Mbps） |
| `ip_address` | `str` | IP 地址 |
| `port` | `int` | 端口号 |
| `metadata` | `Dict[str, str]` | 自定义元数据 |

---

## 3. QRC 设备配对握手流程

### 3.1 协议概述

QRC（Quick Remote Connect）是一种基于二维码的安全设备配对协议。利用 Berty 已有的加密通道，通过二维码交换临时会话密钥并建立可信连接。

### 3.2 配对流程

```
发起方 (设备 A)                          接收方 (设备 B)
    │                                         │
    │ 1. generate_qr()                        │
    │   生成 session_id + nonce                 │
    │   编码为 QR 数据                          │
    │                                         │
    │        ┌──────────────┐                 │
    │        │  二维码展示   │                 │
    │        └──────┬───────┘                 │
    │               │                         │
    │               │   2. scan_qr()          │
    │               └─────────────────────────>
    │                                         3. 提取 session_id, pubkey, nonce
    │                                         4. 派生 shared_secret
    │                                         5. 生成 device_fingerprint
    │                                         6. 状态 → HANDSHAKING
    │               <──────────────────────────
    │               │   7. 通过 Berty 加密通道
    │               │      回传 recipient_pubkey
    │               │
    │ 8. 生成 device_fingerprint               │
    │ 9. 展示指纹，等待人工确认                  │
    │                                         │
    │        ┌──────────────┐                 │
    │        │  人工确认指纹  │                 │
    │        └──────────────┘                 │
    │                                         │
    │ 10. confirm()                            │
    │     状态 → ESTABLISHED                   │
    │               ──────────────────────────>
    │                                         11. 连接建立
    │                                         │
```

### 3.3 会话状态机

```
CREATED ──> SCANNED ──> HANDSHAKING ──> CONFIRMING ──> ESTABLISHED
   │           │              │              │
   └───────────┴──────────────┴──────────────┴──> EXPIRED (5分钟超时)
                                                    REJECTED (被拒)
                                                    REVOKED (撤销)
```

### 3.4 QR 数据格式

二维码编码的 JSON 数据（最小化，不含空格）:
```json
{"session_id":"a1b2c3d4e5f6","initiator_device_id":"device_abc","initiator_pubkey":"ed25519:...","nonce":"hex_32_bytes"}
```

**字段说明**:

| 字段 | 说明 |
|------|------|
| `session_id` | 12 字符 UUID，唯一会话标识 |
| `initiator_device_id` | 发起方设备 ID |
| `initiator_pubkey` | 发起方公钥（ed25519） |
| `nonce` | 32 字节随机数（hex），用于密钥派生 |

### 3.5 安全参数

| 参数 | 值 | 说明 |
|------|-----|------|
| 会话 TTL | 300s (5分钟) | 扫码窗口期 |
| 密钥派生算法 | SHA3-256 | `SHA3(pubkey_A:pubkey_B:nonce)` |
| 指纹哈希 | SHA3-256 | 前 32 字符格式化为 `XXXX:XXXX:XXXX:XXXX` |
| 一次性使用 | 是 | 每个 QR 码仅接受一次连接 |
| MITM 防护 | 人工指纹确认 | 双方对比设备指纹 |

### 3.6 QRCSession 数据结构

| 字段 | 类型 | 说明 |
|------|------|------|
| `session_id` | `str` | 会话标识 |
| `initiator_device_id` | `str` | 发起方设备 ID |
| `initiator_pubkey` | `str` | 发起方公钥 |
| `state` | `QRCState` | 当前状态 |
| `recipient_device_id` | `str` | 接收方设备 ID |
| `shared_secret` | `str` | 共享密钥（hex） |
| `device_fingerprint_hex` | `str` | 设备指纹（4组8字符） |
| `nonce` | `str` | 32字节随机数 |
| `created_at` | `float` | 创建时间 |
| `expires_at` | `float` | 过期时间 |

---

## 4. 分块传输协议

### 4.1 协议概述

ChunkedTransfer 协议用于大文件在设备间的可靠传输，支持自适应分块、逐块校验、断点续传和并行传输。

### 4.2 分块格式

**TransferMeta（传输元数据）** - 发送方在首次握手时发送:

```json
{
    "transfer_id": "<传输 ID (16字符 hex)>",
    "file_name": "<文件名>",
    "file_size": <文件总字节数>,
    "mime_type": "<MIME 类型>",
    "chunk_size": <每块字节数>,
    "total_chunks": <总块数>,
    "chunk_checksums": ["<chunk0 SHA-256>", "<chunk1 SHA-256>", ...],
    "checksum": "<全文件校验和 (SHA-256 of concatenated checksums)>"
}
```

### 4.3 分块大小自动选择

| 文件大小 | 分块大小 |
|----------|----------|
| < 128 KB | 128 KB |
| < 1 MB | 256 KB (默认) |
| < 10 MB | 512 KB |
| < 100 MB | 1 MB |
| < 1 GB | 2 MB |
| >= 1 GB | 4 MB |

### 4.4 块校验

每个 Chunk 独立校验：
```
chunk_checksum = SHA-256(chunk_data)
```

全文件校验：
```
full_checksum = SHA-256(concat(chunk_checksums))
```

接收方对每个到达的 Chunk 执行即时校验，不匹配则标记 retry_count++ 并请求重传。

### 4.5 断点续传

接收方维护每个块的接收状态 (`received: bool`)，重新连接时：

1. 检查本地文件已有大小
2. 计算已完整接收的块数 = `existing_size / chunk_size`
3. 标记已接收的块为 `received = True`
4. 仅请求 `missing_chunks` 列表中的块

```python
# 获取续传起点
next_chunk_index, bytes_done = transfer.get_resume_point(transfer_id)

# 获取缺失块列表
missing = transfer.get_missing_chunk_indices(transfer_id)
```

### 4.6 并行传输

支持多通道并行请求不同块，参数：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `max_parallel` | 4 | 最大并行块数 |
| `rate_limit_bytes` | 0 | 限速（字节/秒），0 表示不限速 |

**并行发送**:
```python
await transfer.send_parallel(
    transfer_id="tx_001",
    send_fn=async_send_chunk,  # (chunk_index, data) -> None
    on_progress=lambda p: print(f"{p:.1%}")
)
```

**并行接收**:
```python
await transfer.receive_parallel(
    transfer_id="tx_001",
    receive_fn=async_receive_chunk,  # (chunk_index) -> bytes
    on_progress=lambda p: print(f"{p:.1%}")
)
```

### 4.7 ChunkedTransferSession 数据结构

| 字段 | 类型 | 说明 |
|------|------|------|
| `transfer_id` | `str` | 传输标识 |
| `file_path` | `str` | 文件路径 |
| `direction` | `TransferDirection` | 方向：SENDING / RECEIVING |
| `meta` | `TransferMeta` | 传输元数据 |
| `chunks` | `Dict[int, ChunkMeta]` | 块映射表 |
| `completed` | `bool` | 是否完成 |
| `bytes_transferred` | `int` | 已传输字节数 |
| `progress` | `float` | 进度 0.0 ~ 1.0 |
| `missing_chunks` | `List[int]` | 待传输块索引列表 |

---

## 5. IPFS CID 规范

### 5.1 CID 格式

FoxGrow 使用 IPFS 内容标识符 (Content Identifier, CID) 定位文件。

**CID v0**:
- 格式: `Qm` + 44 个 base58 字符，共 46 字符
- 示例: `QmWv2KzBkRqD4Xx72HYPTmPcQWqcVFvBDy8AmN8PZBmc9c`
- 哈希: SHA-256，multihash 格式

**CID v1** (推荐):
- 格式: 多字节前缀 + multibase 编码
- 示例: `bafybeigdyrzt5sfp7udm7hu76uh7y26nf3efuylqabf3oclgtqy55fbzdi`
- 支持 SHA-256 和 SHA-512

### 5.2 版本判断

```python
def cid_is_v0(cid: str) -> bool:
    return cid.startswith("Qm") and len(cid) == 46
```

### 5.3 IPFS HTTP API

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/v0/add` | POST | 添加文件到 IPFS |
| `/api/v0/cat` | POST | 获取文件内容 |
| `/api/v0/pin/add` | POST | 固定 CID |
| `/api/v0/pin/rm` | POST | 解除固定 CID |
| `/api/v0/pin/ls` | POST | 列出已固定 CID |
| `/api/v0/repo/stat` | POST | 仓库统计 |
| `/api/v0/id` | POST | 节点 ID 信息 |
| `/api/v0/swarm/peers` | POST | 已连接节点列表 |
| `/api/v0/name/publish` | POST | 发布 IPNS 名称 |
| `/api/v0/name/resolve` | POST | 解析 IPNS 名称 |

### 5.4 固定状态 (Pin Status)

| 状态 | 值 | 说明 |
|------|-----|------|
| `PINNED` | `"pinned"` | 已固定，本地永久保留 |
| `QUEUING` | `"queuing"` | 排队等待固定 |
| `PINNING` | `"pinning"` | 正在执行固定 |
| `FAILED` | `"failed"` | 固定失败 |
| `UNPINNED` | `"unpinned"` | 未固定，可能被 GC 回收 |

### 5.5 分块参数

| 参数 | 值 | 说明 |
|------|-----|------|
| 分块策略 | `size-262144` | 256 KB 固定大小分块 |
| 哈希算法 | `sha2-256` | SHA-256 |
| 默认 Pin | `true` | 添加后自动固定 |

### 5.6 IPNS 名称发布

支持 IPNS（InterPlanetary Name System）动态绑定：

```python
# 发布
result = await client.publish(
    cid="Qm...",
    key="self",        # 使用默认密钥
    lifetime="24h"     # 有效期 24 小时
)

# 解析
cid = await client.resolve("/ipns/k51qzi5uqu5...")
```

### 5.7 IPFSFileMetadata 数据结构

| 字段 | 类型 | 说明 |
|------|------|------|
| `cid` | `str` | 内容标识符 |
| `name` | `str` | 文件名 |
| `size_bytes` | `int` | 文件大小（字节） |
| `content_type` | `str` | MIME 类型 |
| `is_directory` | `bool` | 是否为目录 |
| `pin_status` | `IPFSPinStatus` | 固定状态 |
| `blocks` | `int` | 底层块数 |
| `hash_algo` | `str` | 哈希算法 |
| `added_at` | `float` | 添加时间 |

---

## 6. 完整文件传输流程（综合协议）

```
发送方                                    接收方
   │                                         │
   │ 1. ChunkedTransfer.prepare_send()       │
   │    → 生成 TransferMeta                   │
   │                                         │
   │ 2. 通过 Berty 发送 TransferMeta          │
   │ ──────────────────────────────────────> │
   │                                         3. ChunkedTransfer.prepare_receive()
   │                                            创建空文件，检查断点续传
   │                                         │
   │ 4. ChunkedTransfer.send_parallel()      │
   │    逐块发送 Chunk data                   │
   │    ──── Chunk 0 ──────────────────────> │
   │    ──── Chunk 1 ──────────────────────> │
   │    ──── Chunk 2 ──────────────────────> │
   │    ...                                   │
   │                                         5. ChunkedTransfer.write_chunk()
   │                                            SHA-256 校验 → 写入文件
   │                                         │
   │ 6. 全部完成                              │
   │    ChunkedTransfer.verify()              │
   │    全文件完整性校验                       │
   │                                         │
   │         ┌───────────────────┐           │
   │         │ 传输完成 / 重传缺失 │           │
   │         └───────────────────┘           │
```

### 错误恢复

需要重传时，接收方向发送方发送缺失块列表：

```python
missing_chunks = session.missing_chunks  # [5, 12, 23, ...]
```

发送方仅重传这些缺失块，无需全量重传。