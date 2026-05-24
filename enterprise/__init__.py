"""
FoxGrow Enterprise 层 - 多设备编排与跨节点路由

核心能力:
1. 设备编组 (Device Groups): 将多设备按组织/场景编组
2. 任务路由 (Task Router): 根据设备能力智能分发任务
3. 状态同步 (State Sync): CRDT 驱动的分布式状态同步
4. 审计日志 (Audit Log): 不可篡改的操作审计链
"""

import asyncio
import hashlib
import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


# ========================
# 基础数据类型
# ========================


class DeviceCapability(Enum):
    """设备能力标签"""

    GPU = "gpu"
    CPU_HEAVY = "cpu_heavy"
    STORAGE = "storage"
    NETWORK = "network"
    CAMERA = "camera"
    MICROPHONE = "microphone"
    PRINTER = "printer"
    IOT_HUB = "iot_hub"
    WEB_ACCESS = "web_access"


class TaskPriority(Enum):
    """任务优先级"""

    LOW = 0
    NORMAL = 50
    HIGH = 100
    CRITICAL = 200


class TaskStatus(Enum):
    """任务状态"""

    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class DeviceInfo:
    """设备信息"""

    device_id: str
    name: str
    device_type: str  # desktop/laptop/phone/server
    capabilities: set[DeviceCapability] = field(default_factory=set)
    load: float = 0.0  # 0-100 负载百分比
    online: bool = False
    last_seen: str = ""
    tags: dict[str, str] = field(default_factory=dict)
    address: str = ""  # Berty 地址


@dataclass
class DeviceGroup:
    """设备编组"""

    group_id: str
    name: str
    description: str = ""
    devices: set[str] = field(default_factory=set)
    parent_group_id: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class RoutedTask:
    """路由任务"""

    task_id: str
    description: str
    priority: TaskPriority = TaskPriority.NORMAL
    required_capabilities: set[DeviceCapability] = field(default_factory=set)
    status: TaskStatus = TaskStatus.PENDING
    assigned_device: str | None = None
    result: Any = None
    error: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    completed_at: str | None = None
    retries: int = 0
    max_retries: int = 3
    timeout_seconds: float = 300.0
    metadata: dict[str, Any] = field(default_factory=dict)


# ========================
# 任务路由器
# ========================


class TaskRouter:
    """
    智能任务路由器

    策略:
    - 基于设备能力标签匹配
    - 负载均衡（选择负载最低的设备）
    - 亲和性（同类任务优先同一设备）
    - 故障转移（任务失败自动重试/切换设备）
    """

    def __init__(self):
        self._devices: dict[str, DeviceInfo] = {}
        self._affinity_map: dict[str, str] = {}  # task_pattern → device_id
        self._tasks: dict[str, RoutedTask] = {}
        self._lock = asyncio.Lock()

    # --- 设备管理 ---

    async def register_device(self, device: DeviceInfo):
        """注册设备"""
        async with self._lock:
            self._devices[device.device_id] = device
            device.online = True
            device.last_seen = datetime.now(UTC).isoformat()

    async def unregister_device(self, device_id: str):
        """注销设备"""
        async with self._lock:
            self._devices.pop(device_id, None)

    async def update_device_status(self, device_id: str, load: float = None, online: bool = None):
        """更新设备状态"""
        async with self._lock:
            device = self._devices.get(device_id)
            if device:
                if load is not None:
                    device.load = load
                if online is not None:
                    device.online = online
                device.last_seen = datetime.now(UTC).isoformat()

    async def get_online_devices(self) -> list[DeviceInfo]:
        """获取在线设备"""
        async with self._lock:
            return [d for d in self._devices.values() if d.online]

    # --- 任务路由 ---

    async def route_task(self, task: RoutedTask) -> str | None:
        """
        为任务分配最佳设备

        返回设备 ID，若无可执行设备则返回 None
        """
        async with self._lock:
            # 1. 检查亲和性
            affinity_key = self._get_affinity_key(task.description)
            if affinity_key and affinity_key in self._affinity_map:
                device_id = self._affinity_map[affinity_key]
                device = self._devices.get(device_id)
                if device and device.online and device.load < 90:
                    return self._assign(task, device_id)

            # 2. 筛选有能力执行任务的在线设备（排除已失败的设备）
            failed_device = task.assigned_device if task.retries > 0 else None
            candidates = []
            for device in self._devices.values():
                if not device.online or device.device_id == failed_device:
                    continue
                if not task.required_capabilities or task.required_capabilities.issubset(
                    device.capabilities
                ):
                    candidates.append(device)

            if not candidates:
                logger.warning(f"No capable device for task: {task.description}")
                return None

            # 3. 按负载排序，选负载最低的
            candidates.sort(key=lambda d: d.load)
            best_device = candidates[0]

            # 4. 记录亲和性
            if affinity_key:
                self._affinity_map[affinity_key] = best_device.device_id

            return self._assign(task, best_device.device_id)

    def _assign(self, task: RoutedTask, device_id: str) -> str:
        """分配任务到设备"""
        task.assigned_device = device_id
        task.status = TaskStatus.QUEUED
        self._tasks[task.task_id] = task
        logger.info(f"Task {task.task_id} routed to {device_id}")
        return device_id

    def _get_affinity_key(self, description: str) -> str | None:
        """从描述中提取亲和性模式"""
        # 简单实现: 提取前 30 个字符的 hash 作为模式
        if len(description) > 5:
            return hashlib.md5(description[:30].encode()).hexdigest()[:8]
        return None

    async def handle_task_result(
        self, task_id: str, success: bool, result: Any = None, error: str = None
    ):
        """处理任务结果"""
        task = self._tasks.get(task_id)
        if not task:
            return

        if success:
            task.status = TaskStatus.COMPLETED
            task.result = result
            task.completed_at = datetime.now(UTC).isoformat()
        else:
            task.retries += 1
            if task.retries < task.max_retries:
                task.status = TaskStatus.PENDING
                task.assigned_device = None
                logger.info(f"Task {task_id} retry {task.retries}/{task.max_retries}")
                # 重新路由（排除失败的设备）
                await self.route_task(task)
            else:
                task.status = TaskStatus.FAILED
                task.error = error
                task.completed_at = datetime.now(UTC).isoformat()

    def get_queue_summary(self) -> dict[str, int]:
        """获取队列概览"""
        summary = {"pending": 0, "queued": 0, "running": 0, "completed": 0, "failed": 0}
        for task in self._tasks.values():
            summary[task.status.value] += 1
        return summary


# ========================
# 设备编组管理器
# ========================


class DeviceGroupManager:
    """
    设备编组管理器

    支持:
    - 创建/删除/修改设备组
    - 层级编组（子组）
    - 组内广播
    - 组策略（如：组成员自动共享技能）
    """

    def __init__(self):
        self._groups: dict[str, DeviceGroup] = {}
        self._device_groups: dict[str, set[str]] = {}  # device_id → {group_ids}

    def create_group(self, name: str, description: str = "", parent_id: str = None) -> DeviceGroup:
        """创建设备组"""
        group_id = f"group_{uuid.uuid4().hex[:8]}"
        group = DeviceGroup(
            group_id=group_id,
            name=name,
            description=description,
            parent_group_id=parent_id,
        )
        self._groups[group_id] = group
        return group

    def delete_group(self, group_id: str):
        """删除设备组"""
        group = self._groups.pop(group_id, None)
        if group:
            for device_id in group.devices:
                self._device_groups.get(device_id, set()).discard(group_id)

    def add_device(self, group_id: str, device_id: str):
        """添加设备到组"""
        group = self._groups.get(group_id)
        if group:
            group.devices.add(device_id)
            if device_id not in self._device_groups:
                self._device_groups[device_id] = set()
            self._device_groups[device_id].add(group_id)

    def remove_device(self, group_id: str, device_id: str):
        """从组移除设备"""
        group = self._groups.get(group_id)
        if group:
            group.devices.discard(device_id)
            self._device_groups.get(device_id, set()).discard(group_id)

    def get_device_groups(self, device_id: str) -> list[DeviceGroup]:
        """获取设备所属的所有组"""
        group_ids = self._device_groups.get(device_id, set())
        return [self._groups[gid] for gid in group_ids if gid in self._groups]

    def get_group_devices(self, group_id: str, visited: set[str] | None = None) -> set[str]:
        """获取组内所有设备（含子组递归），visited 用于检测循环引用防止栈溢出"""
        if visited is None:
            visited = set()

        if group_id in visited:
            logger.warning(f"Cycle detected in device groups at {group_id}, skipping")
            return set()
        visited.add(group_id)

        group = self._groups.get(group_id)
        if not group:
            return set()

        devices = set(group.devices)
        # 递归收集子组设备
        for child in self._groups.values():
            if child.parent_group_id == group_id:
                devices.update(self.get_group_devices(child.group_id, visited))
        return devices


# ========================
# CRDT 状态同步
# ========================


@dataclass
class CRDTOperation:
    """CRDT 操作"""

    op_id: str
    key: str
    value: Any
    op_type: str  # "set" | "delete" | "merge" | "counter_inc" | "counter_dec"
    device_id: str
    timestamp: int  # HLC (Hybrid Logical Clock)
    parent_ops: list[str] = field(default_factory=list)


class StateSynchronizer:
    """
    CRDT 驱动的分布式状态同步

    基于 Operation-based CRDT:
    - 每个操作携带 HLC 时间戳
    - 因果一致性通过 parent_ops 维护
    - 通过 Berty 广播状态变更
    """

    def __init__(self, device_id: str):
        self.device_id = device_id
        self._state: dict[str, Any] = {}
        self._operations: list[CRDTOperation] = []
        self._hlc_timestamp = int(time.time() * 1000)
        self._subscribers: dict[str, list[Callable]] = {}  # key → [callbacks]

    def _next_hlc(self) -> int:
        """生成下一个 HLC 时间戳"""
        now = int(time.time() * 1000)
        self._hlc_timestamp = max(self._hlc_timestamp + 1, now)
        return self._hlc_timestamp

    def set(self, key: str, value: Any) -> CRDTOperation:
        """设置状态值"""
        op = CRDTOperation(
            op_id=str(uuid.uuid4()),
            key=key,
            value=value,
            op_type="set",
            device_id=self.device_id,
            timestamp=self._next_hlc(),
            parent_ops=[op.op_id for op in self._operations[-5:]] if self._operations else [],
        )
        self._apply(op)
        return op

    def delete(self, key: str) -> CRDTOperation:
        """删除状态"""
        op = CRDTOperation(
            op_id=str(uuid.uuid4()),
            key=key,
            value=None,
            op_type="delete",
            device_id=self.device_id,
            timestamp=self._next_hlc(),
        )
        self._apply(op)
        return op

    def counter_increment(self, key: str, delta: int = 1) -> CRDTOperation:
        """计数器增加"""
        op = CRDTOperation(
            op_id=str(uuid.uuid4()),
            key=key,
            value=delta,
            op_type="counter_inc",
            device_id=self.device_id,
            timestamp=self._next_hlc(),
        )
        self._apply(op)
        return op

    def merge(self, key: str, value: dict[str, Any]) -> CRDTOperation:
        """合并字典状态"""
        op = CRDTOperation(
            op_id=str(uuid.uuid4()),
            key=key,
            value=value,
            op_type="merge",
            device_id=self.device_id,
            timestamp=self._next_hlc(),
        )
        self._apply(op)
        return op

    def receive_remote_op(self, op: CRDTOperation):
        """接收来自远程设备的 CRDT 操作"""
        # 检查是否已应用（幂等性）
        for existing in self._operations:
            if existing.op_id == op.op_id:
                return

        self._apply(op)

        # 通知订阅者
        callbacks = self._subscribers.get(op.key, [])
        for cb in callbacks:
            try:
                cb(op.key, self._state.get(op.key), op)
            except Exception as e:
                logger.error(f"State sync callback error: {e}")

    def _apply(self, op: CRDTOperation):
        """应用 CRDT 操作到本地状态"""
        if op.op_type == "set":
            self._state[op.key] = op.value
        elif op.op_type == "delete":
            self._state.pop(op.key, None)
        elif op.op_type == "counter_inc":
            current = self._state.get(op.key, 0)
            self._state[op.key] = current + op.value
        elif op.op_type == "counter_dec":
            current = self._state.get(op.key, 0)
            self._state[op.key] = current - op.value
        elif op.op_type == "merge":
            if op.key in self._state and isinstance(self._state[op.key], dict):
                self._state[op.key].update(op.value)
            else:
                self._state[op.key] = op.value

        self._operations.append(op)

    def subscribe(self, key: str, callback: Callable):
        """订阅状态变更"""
        if key not in self._subscribers:
            self._subscribers[key] = []
        self._subscribers[key].append(callback)

    def get(self, key: str, default: Any = None) -> Any:
        """获取状态值"""
        return self._state.get(key, default)

    def get_all(self) -> dict[str, Any]:
        """获取全部状态"""
        return dict(self._state)

    def export_snapshot(self) -> dict[str, Any]:
        """导出状态快照"""
        return {
            "device_id": self.device_id,
            "state": self.get_all(),
            "last_hlc": self._hlc_timestamp,
            "op_count": len(self._operations),
        }


# ========================
# 审计日志
# ========================


@dataclass
class AuditEntry:
    """审计日志条目"""

    entry_id: str
    action: str
    actor_device_id: str
    target_device_id: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    prev_hash: str | None = None  # 链式哈希（防篡改）
    hash: str | None = None


class AuditLogger:
    """
    不可篡改审计日志

    每个条目包含前一条目的哈希，形成不可断开的证据链。
    """

    def __init__(self, store_dir: str):
        self.store_dir = store_dir
        self._entries: list[AuditEntry] = []
        self._lock = asyncio.Lock()

    async def log(
        self,
        action: str,
        actor_device_id: str,
        target_device_id: str | None = None,
        details: dict | None = None,
    ) -> AuditEntry:
        """记录审计日志"""
        async with self._lock:
            prev_hash = self._entries[-1].hash if self._entries else None

            entry = AuditEntry(
                entry_id=str(uuid.uuid4()),
                action=action,
                actor_device_id=actor_device_id,
                target_device_id=target_device_id,
                details=details or {},
                prev_hash=prev_hash,
            )

            # 计算当前条目的哈希（链式）
            raw = (
                f"{entry.entry_id}|{entry.action}|{entry.actor_device_id}"
                f"|{entry.target_device_id or ''}|{json.dumps(entry.details, sort_keys=True)}"
                f"|{json.dumps(entry.metadata, sort_keys=True)}"
                f"|{entry.timestamp}|{prev_hash or ''}"
            )
            entry.hash = hashlib.sha256(raw.encode()).hexdigest()

            self._entries.append(entry)
            return entry

    def verify_integrity(self) -> bool:
        """验证日志链完整性（逐条重算哈希）"""
        for i, entry in enumerate(self._entries):
            prev_hash = self._entries[i - 1].hash if i > 0 else None
            # 重新计算当前条目的哈希
            raw = (
                f"{entry.entry_id}|{entry.action}|{entry.actor_device_id}"
                f"|{entry.target_device_id or ''}|{json.dumps(entry.details, sort_keys=True)}"
                f"|{json.dumps(entry.metadata, sort_keys=True)}"
                f"|{entry.timestamp}|{prev_hash or ''}"
            )
            recomputed = hashlib.sha256(raw.encode()).hexdigest()
            if entry.hash != recomputed:
                logger.error(f"Audit entry {i} hash mismatch (stored={entry.hash[:8]}..., recomputed={recomputed[:8]}...)")
                return False
            if i > 0 and entry.prev_hash != self._entries[i - 1].hash:
                logger.error(f"Audit chain broken at entry {i}")
                return False
        return True

    async def query(
        self,
        actor: str | None = None,
        action: str | None = None,
        limit: int = 100,
    ) -> list[AuditEntry]:
        """查询审计日志"""
        async with self._lock:
            results = []
            for entry in reversed(self._entries):
                if actor and entry.actor_device_id != actor:
                    continue
                if action and entry.action != action:
                    continue
                results.append(entry)
                if len(results) >= limit:
                    break
            return results

    async def save(self) -> str:
        """将审计日志持久化到磁盘（JSON 格式）"""
        import os as _os

        async with self._lock:
            _os.makedirs(self.store_dir, exist_ok=True)
            file_path = _os.path.join(self.store_dir, "audit_log.json")
            entries_data = []
            for entry in self._entries:
                entries_data.append(
                    {
                        "entry_id": entry.entry_id,
                        "action": entry.action,
                        "actor_device_id": entry.actor_device_id,
                        "target_device_id": entry.target_device_id,
                        "details": entry.details,
                        "metadata": entry.metadata,
                        "timestamp": entry.timestamp,
                        "prev_hash": entry.prev_hash,
                        "hash": entry.hash,
                    }
                )
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(entries_data, f, ensure_ascii=False, indent=2)
            logger.info(f"Audit log saved to {file_path} ({len(self._entries)} entries)")
            return file_path

    async def load(self) -> list[AuditEntry]:
        """从磁盘加载审计日志"""
        import os as _os

        file_path = _os.path.join(self.store_dir, "audit_log.json")
        if not _os.path.exists(file_path):
            logger.info(f"No audit log file found at {file_path}")
            return []
        async with self._lock:
            with open(file_path, encoding="utf-8") as f:
                entries_data = json.load(f)
            self._entries = []
            for data in entries_data:
                entry = AuditEntry(
                    entry_id=data["entry_id"],
                    action=data["action"],
                    actor_device_id=data["actor_device_id"],
                    target_device_id=data.get("target_device_id"),
                    details=data.get("details", {}),
                    metadata=data.get("metadata", {}),
                    timestamp=data["timestamp"],
                    prev_hash=data.get("prev_hash"),
                    hash=data.get("hash"),
                )
                self._entries.append(entry)
            logger.info(f"Audit log loaded from {file_path} ({len(self._entries)} entries)")
            return list(self._entries)
