# FoxGrow API 参考文档

## 概述

FoxGrowAPI 是 FoxGrow 九尾狐智联系统的统一异步编程接口，整合了 core、agent、network、enterprise、evolution 五大模块。所有公开方法均为 `async` 方法，需在 asyncio 事件循环中调用。

```python
from api import FoxGrowAPI

api = FoxGrowAPI(config_path="~/.foxgrow/config.yaml")
await api.start()

# ... 使用 API ...

await api.stop()
```

---

## 数据类型

### FoxGrowStatus
系统运行状态摘要。

| 字段 | 类型 | 说明 |
|------|------|------|
| `core_connected` | `bool` | Core 层是否就绪 |
| `berty_connected` | `bool` | Berty daemon 是否连接 |
| `identity_loaded` | `bool` | 设备身份是否已加载 |
| `agents_running` | `int` | 正在运行的 Agent 数量 |
| `skills_registered` | `int` | 已注册的技能数量 |
| `devices_online` | `int` | 在线设备数量 |
| `ipfs_available` | `bool` | IPFS 是否可用 |
| `rustdesk_available` | `bool` | RustDesk 是否可用 |
| `enterprise_enabled` | `bool` | 企业功能是否启用 |
| `evolution_learning` | `bool` | 进化学习是否启用 |
| `active_connections` | `int` | 活跃连接数 |
| `errors` | `List[str]` | 错误信息列表 |

---

## 生命周期管理

### `start()`

启动 FoxGrow 系统，按顺序初始化所有模块。

```python
async def start() -> bool
```

**返回值**: `bool` - 启动是否成功

**初始化顺序**:
1. 加载配置和设备身份
2. 连接 Berty daemon
3. 初始化网络模块（IPFS / QRC / 分块传输 / Gossip）
4. 启动 Agent 编排器
5. 启动企业级功能
6. 启动进化学习

**示例**:
```python
api = FoxGrowAPI()
success = await api.start()
if success:
    print("FoxGrow started")
```

---

### `stop()`

停止 FoxGrow 系统，按逆序关闭所有模块。

```python
async def stop() -> bool
```

**返回值**: `bool` - 停止是否成功

**示例**:
```python
await api.stop()
```

---

### `get_status()`

获取实时系统状态摘要。

```python
async def get_status() -> FoxGrowStatus
```

**返回值**: `FoxGrowStatus` - 当前各模块状态

**示例**:
```python
status = await api.get_status()
print(f"在线设备: {status.devices_online}")
print(f"已注册技能: {status.skills_registered}")
```

---

## Core 模块 API

### `berty_send_message()`

通过 Berty 发送消息到指定会话。

```python
async def berty_send_message(
    conversation_id: str,
    content: str,
    message_type: str = "text"
) -> Optional[str]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `conversation_id` | `str` | 必填 | 目标会话 ID（Berty group_pk） |
| `content` | `str` | 必填 | 消息内容文本 |
| `message_type` | `str` | `"text"` | 消息类型：`text` / `file` / `system` / `authorization` |

**返回值**: `Optional[str]` - 发送成功的消息 ID，失败返回 `None`

**异常**: `RuntimeError` - Berty 未连接时抛出

**示例**:
```python
msg_id = await api.berty_send_message(
    conversation_id="abc123...",
    content="Hello from FoxGrow!",
    message_type="text"
)
```

---

### `berty_receive_messages()`

从指定会话接收消息。

```python
async def berty_receive_messages(
    conversation_id: str,
    max_messages: int = 100
) -> List[Dict[str, Any]]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `conversation_id` | `str` | 必填 | 会话 ID |
| `max_messages` | `int` | `100` | 最大返回消息数 |

**返回值**: `List[Dict[str, Any]]` - 消息列表，每条消息包含 `message_id`、`conversation_id`、`sender_id`、`content`、`message_type`、`timestamp`

**示例**:
```python
messages = await api.berty_receive_messages("abc123...", max_messages=50)
for msg in messages:
    print(f"[{msg['sender_id']}]: {msg['content']}")
```

---

### `create_device_identity()`

创建新的设备身份（公钥/私钥对）。

```python
async def create_device_identity(
    device_name: str,
    device_type: str = "desktop"
) -> Dict[str, Any]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `device_name` | `str` | 必填 | 设备名称 |
| `device_type` | `str` | `"desktop"` | 设备类型 |

**返回值**: `Dict[str, Any]` - 设备身份信息，包含 `device_id`、`device_name`、`device_type`、`berty_account_id`、`public_key`

**示例**:
```python
identity = await api.create_device_identity("My MacBook", "laptop")
print(f"Device ID: {identity['device_id']}")
```

---

### `request_auth()`

向目标设备发起授权请求（用于远程控制、文件访问等）。

```python
async def request_auth(
    target_device: str,
    request_type: str = "remote_control",
    message: str = ""
) -> Dict[str, Any]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `target_device` | `str` | 必填 | 目标设备 ID |
| `request_type` | `str` | `"remote_control"` | 授权类型 |
| `message` | `str` | `""` | 授权请求附言 |

**返回值**: `Dict[str, Any]` - 授权请求信息，包含 `request_id`、`from_device`、`to_device`、`type`、`message`

**示例**:
```python
auth = await api.request_auth(
    target_device="device_abc",
    request_type="remote_control",
    message="需要远程协助排查问题"
)
```

---

### `start_rustdesk_session()`

启动 RustDesk 远程桌面会话。

```python
async def start_rustdesk_session(
    peer_id: str,
    password: str,
    relay_server: str = ""
) -> Optional[str]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `peer_id` | `str` | 必填 | 对等设备 ID |
| `password` | `str` | 必填 | 连接密码 |
| `relay_server` | `str` | `""` | 中继服务器地址（可选） |

**返回值**: `Optional[str]` - 会话 ID，失败返回 `None`

**示例**:
```python
session_id = await api.start_rustdesk_session(
    peer_id="peer_xyz",
    password="secure_pass",
    relay_server="relay.example.com"
)
```

---

## Agent 模块 API

### `register_skill()`

向技能注册中心注册新技能。

```python
async def register_skill(
    name: str,
    handler: callable,
    description: str = "",
    version: str = "1.0.0",
    category: str = "custom",
    access: str = "private",
    permissions: Optional[Set[str]] = None,
    tags: Optional[List[str]] = None
) -> Dict[str, Any]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `name` | `str` | 必填 | 技能名称 |
| `handler` | `callable` | 必填 | 技能执行函数 |
| `description` | `str` | `""` | 技能描述 |
| `version` | `str` | `"1.0.0"` | 语义化版本号 |
| `category` | `str` | `"custom"` | 分类：`file_ops` / `communication` / `system` / `custom` |
| `access` | `str` | `"private"` | 访问级别：`private` / `trusted` / `discoverable` / `public` |
| `permissions` | `Optional[Set[str]]` | `None` | 所需权限集合 |
| `tags` | `Optional[List[str]]` | `None` | 标签列表 |

**返回值**: `Dict[str, Any]` - 注册结果，包含 `skill_id`、`name`、`description`、`version`、`category`、`access`

**示例**:
```python
async def my_skill(params):
    return {"result": f"Processed {params['input']}"}

result = await api.register_skill(
    name="text_summarizer",
    handler=my_skill,
    description="文本摘要生成器",
    version="1.0.0",
    category="custom",
    access="trusted",
    tags=["nlp", "text"]
)
```

---

### `execute_skill()`

按名称或 ID 执行已注册的技能。

```python
async def execute_skill(
    skill_id_or_name: str,
    params: Dict[str, Any],
    auth_token: Optional[str] = None
) -> Any
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `skill_id_or_name` | `str` | 必填 | 技能名称或 ID |
| `params` | `Dict[str, Any]` | 必填 | 技能参数 |
| `auth_token` | `Optional[str]` | `None` | 授权令牌（跨设备调用时必填） |

**返回值**: `Any` - 技能执行结果

**示例**:
```python
result = await api.execute_skill(
    skill_id_or_name="text_summarizer",
    params={"input": "这是一段很长的文本..."}
)
```

---

### `dispatch_agent_task()`

根据能力标签将任务派发给合适的 Agent。

```python
async def dispatch_agent_task(
    capability: str,
    params: Dict[str, Any]
) -> Dict[str, Any]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `capability` | `str` | 必填 | 能力标签（如 `file_read`、`send_message`、`remote_control`） |
| `params` | `Dict[str, Any]` | 必填 | 任务参数 |

**返回值**: `Dict[str, Any]` - 任务信息，包含 `task_id`、`description`、`status`、`assigned_agent`

**示例**:
```python
task = await api.dispatch_agent_task(
    capability="file_read",
    params={"path": "/home/user/document.pdf"}
)
print(f"任务 {task['task_id']} 分配给 {task['assigned_agent']}")
```

---

## Network 模块 API

### `ipfs_add_file()`

将本地文件添加到 IPFS 网络。

```python
async def ipfs_add_file(file_path: str) -> Optional[str]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `file_path` | `str` | 必填 | 本地文件绝对路径 |

**返回值**: `Optional[str]` - 文件 CID（内容标识符），失败返回 `None`

**示例**:
```python
cid = await api.ipfs_add_file("/home/user/photo.jpg")
print(f"IPFS CID: {cid}")
# 输出: IPFS CID: QmX...abc
```

---

### `ipfs_get_file()`

从 IPFS 网络获取文件内容到本地。

```python
async def ipfs_get_file(cid: str, output_path: str) -> bool
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `cid` | `str` | 必填 | IPFS 内容标识符 |
| `output_path` | `str` | 必填 | 本地保存路径 |

**返回值**: `bool` - 下载是否成功

**示例**:
```python
success = await api.ipfs_get_file(
    cid="QmX...abc",
    output_path="/home/user/downloads/photo.jpg"
)
```

---

### `qrc_generate_session()`

生成 QRC 扫码配对会话（发起方调用）。

```python
async def qrc_generate_session() -> Dict[str, Any]
```

**返回值**: `Dict[str, Any]` - 会话信息，包含 `session_id`、`qr_data`（二维码编码数据）、`expires_at`

**示例**:
```python
session = await api.qrc_generate_session()
print(f"Session: {session['session_id']}")
print(f"Expires: {session['expires_at']}")
# 将 session['qr_data'] 渲染为二维码供对端扫描
```

---

### `transfer_file()`

发起分块文件传输到目标设备。

```python
async def transfer_file(
    file_path: str,
    target_device: str,
    chunk_size: int = 262144
) -> Dict[str, Any]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `file_path` | `str` | 必填 | 本地文件路径 |
| `target_device` | `str` | 必填 | 目标设备 ID |
| `chunk_size` | `int` | `262144` (256KB) | 分块大小（字节），128KB ~ 8MB |

**返回值**: `Dict[str, Any]` - 传输信息，包含 `transfer_id`、`file_name`、`file_size`、`total_chunks`

**示例**:
```python
transfer = await api.transfer_file(
    file_path="/home/user/large_video.mp4",
    target_device="device_abc",
    chunk_size=1048576  # 1MB
)
print(f"传输 {transfer['file_name']}: {transfer['total_chunks']} 个块")
```

---

### `get_network_peers()`

获取当前网络中所有在线设备列表。

```python
async def get_network_peers() -> List[Dict[str, Any]]
```

**返回值**: `List[Dict[str, Any]]` - 设备列表，每项包含 `device_id`、`status`、`capabilities`、`last_seen`、`latency_ms`

**示例**:
```python
peers = await api.get_network_peers()
for p in peers:
    print(f"{p['device_id']}: {p['status']} ({p['latency_ms']}ms)")
```

---

## Enterprise 模块 API

### `create_device_group()`

创建设备编组（用于多设备管理和任务分发）。

```python
async def create_device_group(
    name: str,
    description: str = "",
    parent_group_id: Optional[str] = None
) -> Dict[str, Any]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `name` | `str` | 必填 | 编组名称 |
| `description` | `str` | `""` | 编组描述 |
| `parent_group_id` | `Optional[str]` | `None` | 父编组 ID（层级结构） |

**返回值**: `Dict[str, Any]` - 编组信息，包含 `group_id`、`name`、`description`、`device_count`

**示例**:
```python
group = await api.create_device_group(
    name="办公设备",
    description="公司所有办公电脑"
)
```

---

### `route_enterprise_task()`

将企业级任务路由到最优设备执行。

```python
async def route_enterprise_task(
    description: str,
    required_capabilities: Set[str],
    priority: str = "normal",
    timeout_seconds: float = 300.0
) -> Optional[str]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `description` | `str` | 必填 | 任务描述 |
| `required_capabilities` | `Set[str]` | 必填 | 所需能力标签集合 |
| `priority` | `str` | `"normal"` | 优先级：`low` / `normal` / `high` / `critical` |
| `timeout_seconds` | `float` | `300.0` | 超时时间（秒） |

**返回值**: `Optional[str]` - 被选中的设备 ID，无可用设备时返回 `None`

**示例**:
```python
device = await api.route_enterprise_task(
    description="视频渲染任务",
    required_capabilities={"gpu_render", "high_memory"},
    priority="high",
    timeout_seconds=600.0
)
```

---

### `sync_state()`

同步分布式状态（基于 CRDT）。

```python
async def sync_state(
    key: str,
    value: Any,
    operation: str = "set"
) -> Dict[str, Any]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `key` | `str` | 必填 | 状态键名 |
| `value` | `Any` | 必填 | 状态值 |
| `operation` | `str` | `"set"` | 操作类型：`set` / `delete` / `counter_inc` / `merge` |

**返回值**: `Dict[str, Any]` - CRDT 操作记录，包含 `op_id`、`key`、`value`、`op_type`、`timestamp`

**示例**:
```python
op = await api.sync_state(
    key="shared_config.theme",
    value="dark",
    operation="set"
)
```

---

### `log_audit_entry()`

记录操作审计日志（防篡改链式哈希）。

```python
async def log_audit_entry(
    action: str,
    target_device: Optional[str] = None,
    details: Optional[Dict] = None
) -> Dict[str, Any]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `action` | `str` | 必填 | 操作描述 |
| `target_device` | `Optional[str]` | `None` | 操作目标设备 ID |
| `details` | `Optional[Dict]` | `None` | 操作详情 |

**返回值**: `Dict[str, Any]` - 审计条目，包含 `entry_id`、`action`、`timestamp`、`hash`

**示例**:
```python
entry = await api.log_audit_entry(
    action="FILE_ACCESS",
    target_device="device_abc",
    details={"file": "document.pdf", "operation": "read"}
)
```

---

## Evolution 模块 API

### `record_action()`

记录用户行为供模式学习器分析。

```python
async def record_action(
    action: str,
    target: str,
    duration: float = 0,
    context: Optional[Dict] = None,
    result: str = "unknown"
) -> None
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `action` | `str` | 必填 | 操作名称（如 `open_file`、`send_message`） |
| `target` | `str` | 必填 | 操作目标（文件路径/设备 ID 等） |
| `duration` | `float` | `0` | 操作耗时（秒） |
| `context` | `Optional[Dict]` | `None` | 上下文信息（时间、位置等） |
| `result` | `str` | `"unknown"` | 操作结果：`success` / `failure` / `unknown` |

**示例**:
```python
await api.record_action(
    action="open_file",
    target="/home/user/report.pdf",
    duration=1.5,
    context={"app": "preview", "hour": 9},
    result="success"
)
```

---

### `predict_next_action()`

根据当前操作预测用户下一步行为。

```python
async def predict_next_action(current_action: str) -> List[Dict[str, Any]]
```

**参数**:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `current_action` | `str` | 必填 | 当前操作名称 |

**返回值**: `List[Dict[str, Any]]` - 预测列表，按概率降序排列，每项含 `action` 和 `probability`

**示例**:
```python
predictions = await api.predict_next_action("open_file")
# [{"action": "edit_document", "probability": 0.72}, ...]
for p in predictions:
    print(f"{p['action']}: {p['probability']:.1%}")
```

---

### `get_usage_profile()`

获取设备使用画像（用于自适应调度）。

```python
async def get_usage_profile() -> Dict[str, Any]
```

**返回值**: `Dict[str, Any]` - 使用画像，包含 `hourly_usage`（每小时使用频率）、`idle_periods`（空闲时段）、`best_time_slot`（最佳执行时段）

**示例**:
```python
profile = await api.get_usage_profile()
print(f"最佳执行时段: {profile['best_time_slot']}")
```

---

### `optimize_performance()`

自动调优系统性能参数（网络参数、存储参数）。

```python
async def optimize_performance() -> Dict[str, Any]
```

**返回值**: `Dict[str, Any]` - 调优结果，包含 `changes`（变更列表）、`current_params`（当前参数）

**示例**:
```python
result = await api.optimize_performance()
for change in result['changes']:
    print(f"  优化: {change}")
```

---

## 异常处理

所有 API 方法在底层模块未初始化时抛出 `RuntimeError`：

```python
try:
    await api.berty_send_message("conv_id", "hello")
except RuntimeError as e:
    print(f"不可用: {e}")
```

建议调用前检查 `get_status()` 结果确认模块可用性。