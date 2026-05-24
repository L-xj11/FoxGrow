"""
FoxGrow 技能中心 - 跨设备技能发现、分发与市场

设计理念:
- 每个设备可发布自己的技能（Python 函数/脚本）
- 其他设备通过 Berty 通道发现并请求远程执行
- 基于 OAuth 授权控制技能执行权限
- 支持技能评分、版本管理、沙箱隔离
"""

import asyncio
import hashlib
import json
import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class SkillCategory(Enum):
    """技能分类"""

    FILE_OPS = "file_ops"
    SYSTEM = "system"
    MEDIA = "media"
    NETWORK = "network"
    AUTOMATION = "automation"
    CUSTOM = "custom"


class SkillAccess(Enum):
    """技能访问级别"""

    PRIVATE = "private"  # 仅本设备
    TRUSTED = "trusted"  # 已授权设备
    DISCOVERABLE = "discoverable"  # 可被发现
    PUBLIC = "public"  # 对所有人开放


@dataclass
class SkillMeta:
    """技能元数据"""

    skill_id: str
    name: str
    description: str
    version: str
    author_device_id: str
    category: SkillCategory = SkillCategory.CUSTOM
    access: SkillAccess = SkillAccess.PRIVATE
    permissions: set[str] = field(default_factory=set)
    tags: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    rating: float = 0.0
    downloads: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    signature: str | None = None


@dataclass
class SkillExecutionRequest:
    """技能执行请求（通过 Berty 通道传输）"""

    request_id: str
    skill_id: str
    params: dict[str, Any] = field(default_factory=dict)
    requester_device_id: str = ""
    auth_token: str | None = None
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class SkillExecutionResult:
    """技能执行结果"""

    request_id: str
    skill_id: str
    success: bool
    result: Any = None
    error: str | None = None
    duration_ms: float = 0.0
    executor_device_id: str = ""


class SkillRegistry:
    """
    技能注册中心

    管理本设备上的所有技能，提供注册、发现、搜索、执行等操作。
    每个技能是一个可调用的函数，附带元数据和沙箱约束。
    """

    def __init__(self, store_dir: str):
        self.store_dir = Path(store_dir) / "skills"
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self._skills: dict[str, SkillMeta] = {}
        self._handlers: dict[str, Callable] = {}
        self._exec_history: list[SkillExecutionResult] = []
        self._lock = asyncio.Lock()
        self._load_index()

    # === 注册 ===

    async def register(
        self,
        name: str,
        handler: Callable,
        description: str = "",
        version: str = "1.0.0",
        category: SkillCategory = SkillCategory.CUSTOM,
        access: SkillAccess = SkillAccess.PRIVATE,
        permissions: set[str] | None = None,
        tags: list[str] | None = None,
        dependencies: list[str] | None = None,
        device_id: str = "",
    ) -> SkillMeta:
        """
        注册一个技能

        Args:
            name: 技能名称（唯一标识）
            handler: 可调用对象（async def 或 def）
            description: 技能描述
            version: 版本号
            category: 分类
            access: 访问级别
            permissions: 所需权限
            tags: 标签
            dependencies: 依赖包
            device_id: 所属设备 ID
        """
        async with self._lock:
            skill_id = hashlib.sha256(f"{device_id}:{name}:{version}".encode()).hexdigest()[:16]

            meta = SkillMeta(
                skill_id=skill_id,
                name=name,
                description=description,
                version=version,
                author_device_id=device_id,
                category=category,
                access=access,
                permissions=permissions or set(),
                tags=tags or [],
                dependencies=dependencies or [],
            )

            self._skills[skill_id] = meta
            self._handlers[skill_id] = handler

            self._save_index()
            logger.info(f"Skill registered: {name} (id={skill_id}, access={access.value})")
            return meta

    async def unregister(self, skill_id: str):
        """注销技能"""
        async with self._lock:
            meta = self._skills.pop(skill_id, None)
            self._handlers.pop(skill_id, None)
            if meta:
                self._save_index()
                logger.info(f"Skill unregistered: {meta.name}")

    # === 发现 ===

    def search(
        self,
        query: str | None = None,
        category: SkillCategory | None = None,
        tags: list[str] | None = None,
        include_private: bool = False,
    ) -> list[SkillMeta]:
        """搜索技能"""
        results = []
        for meta in self._skills.values():
            if not include_private and meta.access == SkillAccess.PRIVATE:
                continue
            if category and meta.category != category:
                continue
            if query and query.lower() not in (meta.name.lower() + " " + meta.description.lower()):
                continue
            if tags and not set(tags).intersection(meta.tags):
                continue
            results.append(meta)
        return sorted(results, key=lambda m: m.rating, reverse=True)

    def get(self, skill_id: str) -> SkillMeta | None:
        """获取技能元数据"""
        return self._skills.get(skill_id)

    def list_all(self) -> list[SkillMeta]:
        """列出所有技能"""
        return list(self._skills.values())

    # === 执行 ===

    async def execute(
        self,
        skill_id_or_name: str,
        params: dict[str, Any] = None,
        auth_token: str | None = None,
    ) -> SkillExecutionResult:
        """
        执行技能

        Args:
            skill_id_or_name: 技能 ID 或名称
            params: 参数
            auth_token: 授权令牌（远程调用时需要）
        """
        import time

        params = params or {}
        request_id = str(uuid.uuid4())
        start = time.monotonic()

        # 支持通过名称查找
        meta = self._skills.get(skill_id_or_name)
        if not meta:
            # 尝试通过名称查找
            for m in self._skills.values():
                if m.name == skill_id_or_name:
                    meta = m
                    break
        if not meta:
            return SkillExecutionResult(
                request_id=request_id,
                skill_id=skill_id_or_name,
                success=False,
                error=f"Skill not found: {skill_id_or_name}",
            )

        # 检查访问权限（远程调用需要授权令牌）
        if meta.access != SkillAccess.PRIVATE and not auth_token:
            raise PermissionError(f"Access denied: skill '{meta.skill_id}' requires authentication")

        handler = self._handlers.get(meta.skill_id)
        if not handler:
            return SkillExecutionResult(
                request_id=request_id,
                skill_id=meta.skill_id,
                success=False,
                error="Skill handler not found",
            )

        try:
            if asyncio.iscoroutinefunction(handler):
                result = await handler(**params)
            else:
                result = handler(**params)

            duration = (time.monotonic() - start) * 1000

            exec_result = SkillExecutionResult(
                request_id=request_id,
                skill_id=meta.skill_id,
                success=True,
                result=result,
                duration_ms=duration,
            )
        except Exception as e:
            duration = (time.monotonic() - start) * 1000
            exec_result = SkillExecutionResult(
                request_id=request_id,
                skill_id=meta.skill_id,
                success=False,
                error=str(e),
                duration_ms=duration,
            )
            logger.error(f"Skill execution failed [{meta.name}]: {e}")

        self._exec_history.append(exec_result)
        return exec_result

    # === 序列化 ===

    def _save_index(self):
        """保存技能索引到磁盘"""
        index = {
            skill_id: {
                "name": meta.name,
                "description": meta.description,
                "version": meta.version,
                "author_device_id": meta.author_device_id,
                "category": meta.category.value,
                "access": meta.access.value,
                "permissions": list(meta.permissions),
                "tags": meta.tags,
                "dependencies": meta.dependencies,
                "rating": meta.rating,
                "downloads": meta.downloads,
                "created_at": meta.created_at,
                "signature": meta.signature,
            }
            for skill_id, meta in self._skills.items()
        }
        index_file = self.store_dir / "skill_index.json"
        index_file.write_text(
            json.dumps(index, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _load_index(self):
        """从磁盘加载技能索引"""
        index_file = self.store_dir / "skill_index.json"
        if not index_file.exists():
            return
        data = json.loads(index_file.read_text(encoding="utf-8"))
        for skill_id, info in data.items():
            self._skills[skill_id] = SkillMeta(
                skill_id=skill_id,
                name=info["name"],
                description=info["description"],
                version=info["version"],
                author_device_id=info["author_device_id"],
                category=SkillCategory(info["category"]),
                access=SkillAccess(info["access"]),
                permissions=set(info.get("permissions", [])),
                tags=info.get("tags", []),
                dependencies=info.get("dependencies", []),
                rating=info.get("rating", 0.0),
                downloads=info.get("downloads", 0),
                created_at=info.get("created_at", ""),
                signature=info.get("signature"),
            )

    # === 远程技能发现 ===

    async def discover_remote_skills(
        self,
        berty_client,
        query: str | None = None,
    ) -> list[SkillMeta]:
        """
        通过 Berty 通道发现远程设备上的可用技能

        发送发现广播，收集各设备的技能列表
        """
        # 构建发现请求
        request = {
            "type": "skill_discovery",
            "query": query,
            "timestamp": datetime.now(UTC).isoformat(),
        }

        # 查找或创建发现会话
        conversations = await berty_client.list_conversations()
        discovery_group = None
        for conv in conversations:
            if conv.display_name == "skill_discovery":
                discovery_group = conv.group_id
                break
        if not discovery_group:
            discovery_group = await berty_client.create_group("skill_discovery", [])

        # 发送到发现频道
        if discovery_group:
            await berty_client.send_message(
                conversation_id=discovery_group,
                content=json.dumps(request),
            )

        # 收集响应
        remote_skills = []
        messages = await berty_client.receive_messages(max_messages=100)
        for msg in messages:
            try:
                content = json.loads(msg.content)
                if content.get("type") == "skill_discovery_response":
                    for skill_data in content.get("skills", []):
                        remote_skills.append(SkillMeta(**skill_data))
            except (json.JSONDecodeError, TypeError):
                continue

        logger.info(f"Discovered {len(remote_skills)} remote skills")
        return remote_skills

    def export_manifest(self) -> dict[str, Any]:
        """导出本地技能清单（供远程发现）"""
        return {
            "device_id": getattr(self, "_device_id", ""),
            "skills": [
                {
                    "skill_id": meta.skill_id,
                    "name": meta.name,
                    "description": meta.description,
                    "version": meta.version,
                    "category": meta.category.value,
                    "access": meta.access.value,
                    "permissions": list(meta.permissions),
                    "tags": meta.tags,
                    "dependencies": meta.dependencies,
                    "rating": meta.rating,
                    "downloads": meta.downloads,
                }
                for meta in self._skills.values()
                if meta.access in (SkillAccess.DISCOVERABLE, SkillAccess.PUBLIC)
            ],
        }


# === 内置技能工厂 ===


async def create_default_skills(registry: SkillRegistry, device_id: str = ""):
    """注册 FoxGrow 内置默认技能"""

    # --- 文件操作 ---
    await registry.register(
        name="file.list",
        handler=lambda path=".": [str(p) for p in Path(path).iterdir()],
        description="列出目录内容",
        category=SkillCategory.FILE_OPS,
        access=SkillAccess.DISCOVERABLE,
        tags=["file", "list"],
        device_id=device_id,
    )

    await registry.register(
        name="file.search",
        handler=lambda path, pattern: [str(p) for p in Path(path).rglob(pattern)],
        description="递归搜索文件",
        category=SkillCategory.FILE_OPS,
        access=SkillAccess.TRUSTED,
        permissions={"file_read"},
        tags=["file", "search"],
        device_id=device_id,
    )

    # --- 系统信息 ---
    await registry.register(
        name="system.info",
        handler=lambda: {
            "platform": __import__("platform").platform(),
            "hostname": __import__("socket").gethostname(),
            "cpus": __import__("os").cpu_count(),
        },
        description="获取系统基本信息",
        category=SkillCategory.SYSTEM,
        access=SkillAccess.DISCOVERABLE,
        tags=["system", "info"],
        device_id=device_id,
    )

    # --- 自动化 ---
    await registry.register(
        name="cron.status",
        handler=lambda: {"scheduled_tasks": []},
        description="查看定时任务状态",
        category=SkillCategory.AUTOMATION,
        access=SkillAccess.PRIVATE,
        tags=["cron", "schedule"],
        device_id=device_id,
    )

    logger.info(f"Default skills registered for device: {device_id}")
