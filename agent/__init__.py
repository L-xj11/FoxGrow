"""
FoxGrow Agent 层 - 智能体能力框架

三层结构:
- 基础 Agent（读/写本地文件）
- 标准 Agent（+ Berty 通讯）
- 高级 Agent（+ 跨设备授权 + 技能市场）
"""

import asyncio
import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger(__name__)


class AgentLevel(Enum):
    """Agent 能力等级"""

    BASIC = auto()  # 基础: 本地文件操作
    STANDARD = auto()  # 标准: + Berty 通讯
    ADVANCED = auto()  # 高级: + 跨设备授权 + 技能市场


class AgentStatus(Enum):
    """Agent 运行状态"""

    IDLE = "idle"
    RUNNING = "running"
    WAITING_AUTH = "waiting_auth"
    ERROR = "error"
    TERMINATED = "terminated"


@dataclass
class AgentCapability:
    """能力声明"""

    name: str
    description: str
    version: str
    required_level: AgentLevel = AgentLevel.BASIC
    permissions: set[str] = field(default_factory=set)


@dataclass
class Task:
    """任务定义"""

    task_id: str
    description: str
    params: dict[str, Any] = field(default_factory=dict)
    status: str = "pending"
    result: Any = None
    error: str | None = None


class BaseAgent(ABC):
    """
    Agent 基类

    定义 Agent 的生命周期和能力声明机制。
    所有 Agent 必须实现:
    - capabilities: 声明自己能做什么
    - execute: 执行任务
    """

    def __init__(
        self,
        name: str,
        level: AgentLevel = AgentLevel.BASIC,
    ):
        self.name = name
        self.level = level
        self.status = AgentStatus.IDLE
        self._capabilities: dict[str, AgentCapability] = {}
        self._task_queue: asyncio.Queue = asyncio.Queue()
        self._running = False

    @abstractmethod
    def capabilities(self) -> list[AgentCapability]:
        """返回 Agent 的能力列表"""
        ...

    @abstractmethod
    async def execute(self, task: Task) -> Any:
        """执行任务"""
        ...

    def register_capability(self, cap: AgentCapability):
        """注册一个能力"""
        self._capabilities[cap.name] = cap
        logger.debug(f"[{self.name}] Capability registered: {cap.name}")

    def has_capability(self, capability_name: str) -> bool:
        """检查是否具备某能力"""
        return capability_name in self._capabilities

    async def submit_task(self, task: Task) -> Task:
        """提交任务到队列"""
        await self._task_queue.put(task)
        return task

    async def run(self):
        """Agent 主循环"""
        self._running = True
        self.status = AgentStatus.RUNNING
        logger.info(f"[{self.name}] Agent started (level={self.level.name})")

        while self._running:
            try:
                task = await asyncio.wait_for(
                    self._task_queue.get(),
                    timeout=1.0,
                )
                task.status = "running"
                logger.info(f"[{self.name}] Executing: {task.description}")

                try:
                    task.result = await self.execute(task)
                    task.status = "completed"
                except Exception as e:
                    task.status = "failed"
                    task.error = str(e)
                    logger.error(f"[{self.name}] Task failed: {e}")

                self._task_queue.task_done()

            except TimeoutError:
                continue
            except Exception as e:
                logger.error(f"[{self.name}] Loop error: {e}")
                await asyncio.sleep(1)

        self.status = AgentStatus.TERMINATED
        logger.info(f"[{self.name}] Agent stopped")

    def stop(self):
        """停止 Agent"""
        self._running = False

    def get_status(self) -> dict[str, Any]:
        """获取 Agent 状态"""
        return {
            "name": self.name,
            "level": self.level.name,
            "status": self.status.value,
            "capabilities": list(self._capabilities.keys()),
            "queue_size": self._task_queue.qsize(),
        }


class FileAgent(BaseAgent):
    """
    基础文件 Agent

    能力: 读写本地文件、搜索目录、文件整理
    等级: BASIC
    """

    def __init__(self, workspace: str = "."):
        super().__init__("file-agent", AgentLevel.BASIC)
        self.workspace = workspace
        for cap in self.capabilities():
            self.register_capability(cap)

    def capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability("file_read", "读取文件内容", "1.0"),
            AgentCapability("file_write", "写入文件", "1.0"),
            AgentCapability("file_search", "搜索文件和目录", "1.0"),
            AgentCapability(
                "file_organize",
                "整理文件（移动/重命名/归类）",
                "1.0",
                permissions={"file_write", "file_move"},
            ),
        ]

    async def execute(self, task: Task) -> Any:
        action = task.params.get("action", "")
        path = task.params.get("path", self.workspace)

        if action == "read":
            return await self._read_file(path)
        elif action == "write":
            return await self._write_file(path, task.params.get("content", ""))
        elif action == "search":
            return await self._search_files(path, task.params.get("pattern", "*"))
        elif action == "organize":
            return await self._organize_files(
                path,
                task.params.get("rule", {}),
            )
        else:
            raise ValueError(f"Unknown action: {action}")

    def _validate_path(self, path: str) -> str:
        """路径遍历防护: 解析绝对路径并验证是否在工作目录内"""
        import os

        real_path = os.path.abspath(path)
        workspace_real = os.path.abspath(self.workspace)
        if not real_path.startswith(workspace_real + os.sep) and real_path != workspace_real:
            raise PermissionError(f"Path traversal denied: '{path}' is outside workspace")
        return real_path

    async def _read_file(self, path: str) -> str:
        import aiofiles

        safe_path = self._validate_path(path)
        async with aiofiles.open(safe_path, encoding="utf-8") as f:
            return await f.read()

    async def _write_file(self, path: str, content: str) -> str:
        import os

        import aiofiles

        safe_path = self._validate_path(path)
        await asyncio.to_thread(os.makedirs, os.path.dirname(safe_path), exist_ok=True)
        async with aiofiles.open(safe_path, "w", encoding="utf-8") as f:
            await f.write(content)
        return safe_path

    @staticmethod
    def _sync_search_files(path: str, pattern: str) -> list[str]:
        import glob
        import os

        results = []
        for root, _dirs, files in os.walk(path):
            for name in files:
                if glob.fnmatch.fnmatch(name, pattern):
                    results.append(os.path.join(root, name))
        return results

    async def _search_files(self, path: str, pattern: str) -> list[str]:
        safe_path = self._validate_path(path)
        return await asyncio.to_thread(self._sync_search_files, safe_path, pattern)

    @staticmethod
    def _sync_organize_files(path: str, rule: dict) -> dict:
        """按规则整理文件（同步实现）"""
        import os
        import shutil

        moved = 0
        for root, _dirs, files in os.walk(path):
            for name in files:
                ext = os.path.splitext(name)[1].lower()
                target_dir = rule.get(ext, rule.get("*"))
                if target_dir:
                    src = os.path.join(root, name)
                    dst_dir = os.path.join(path, target_dir)
                    os.makedirs(dst_dir, exist_ok=True)
                    shutil.move(src, os.path.join(dst_dir, name))
                    moved += 1
        return {"moved": moved}

    async def _organize_files(self, path: str, rule: dict) -> dict:
        """按规则整理文件"""
        safe_path = self._validate_path(path)
        return await asyncio.to_thread(self._sync_organize_files, safe_path, rule)


class CommsAgent(BaseAgent):
    """
    通讯 Agent

    能力: 通过 Berty 通道收发消息、管理会话、节点发现
    等级: STANDARD
    """

    def __init__(self, berty_client):
        super().__init__("comms-agent", AgentLevel.STANDARD)
        self.berty = berty_client
        self._message_handlers: list[Callable] = []

    def capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability("message_send", "发送消息", "1.0"),
            AgentCapability("message_receive", "接收消息", "1.0"),
            AgentCapability("group_manage", "管理群组", "1.0"),
            AgentCapability("peer_discover", "发现节点", "1.0"),
        ]

    def on_message(self, handler: Callable):
        """注册消息处理器"""
        self._message_handlers.append(handler)

    async def execute(self, task: Task) -> Any:
        action = task.params.get("action", "")

        if action == "send":
            return await self.berty.send_message(
                conversation_id=task.params["conversation_id"],
                content=task.params["content"],
            )
        elif action == "receive":
            return await self.berty.receive_messages(
                max_messages=task.params.get("max", 100),
            )
        elif action == "discover":
            return await self.berty.discover_peers()
        elif action == "create_group":
            return await self.berty.create_group(
                name=task.params["name"],
                member_ids=task.params["members"],
            )
        else:
            raise ValueError(f"Unknown action: {action}")

    async def listen(self):
        """监听消息流"""
        async for message in self.berty.stream_messages():
            for handler in self._message_handlers:
                try:
                    await handler(message)
                except Exception as e:
                    logger.error(f"Message handler error: {e}")


class OAuthAgent(BaseAgent):
    """
    授权 Agent

    能力: OAuth 授权流程管理、扫码授权、会话监控
    等级: ADVANCED
    """

    def __init__(self, auth_protocol, rustdesk_service=None):
        super().__init__("auth-agent", AgentLevel.ADVANCED)
        self.auth = auth_protocol
        self.rustdesk = rustdesk_service
        self._session_tasks: dict[str, asyncio.Task] = {}

    def capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability("auth_request", "发起授权请求", "1.0"),
            AgentCapability("auth_approve", "批准授权", "1.0"),
            AgentCapability("auth_revoke", "撤销授权", "1.0"),
            AgentCapability(
                "remote_control",
                "远程桌面控制",
                "1.0",
                permissions={"remote_view", "remote_control"},
            ),
        ]

    async def execute(self, task: Task) -> Any:
        action = task.params.get("action", "")

        if action == "request":
            return self.auth.create_auth_request(
                target_device=task.params["target"],
                request_type=task.params.get("type", "remote_control"),
            )
        elif action == "approve":
            return self.auth.approve_request(task.params["request"])
        elif action == "revoke":
            return self.auth.end_session(task.params["token"])
        elif action == "remote_control":
            if self.rustdesk:
                session_id = await self.rustdesk.initiate_remote_control(
                    target_device=task.params["target"],
                    conversation_id=task.params["conversation_id"],
                )
                return {"session_id": session_id}
        else:
            raise ValueError(f"Unknown action: {action}")


class AgentOrchestrator:
    """
    Agent 编排器

    职责:
    - 管理所有 Agent 实例
    - 任务路由（根据能力匹配 Agent）
    - Agent 生命周期管理
    """

    def __init__(self):
        self._agents: dict[str, BaseAgent] = {}
        self._capability_map: dict[str, list[str]] = {}  # capability_name → [agent_names]

    def register(self, agent: BaseAgent):
        """注册 Agent"""
        self._agents[agent.name] = agent
        # 建立能力索引
        for cap in agent.capabilities():
            if cap.name not in self._capability_map:
                self._capability_map[cap.name] = []
            self._capability_map[cap.name].append(agent.name)
        logger.info(f"Agent registered: {agent.name} (level={agent.level.name})")

    def unregister(self, agent_name: str):
        """注销 Agent"""
        self._agents.pop(agent_name, None)
        # 清理能力索引
        for cap_name, agents in list(self._capability_map.items()):
            self._capability_map[cap_name] = [a for a in agents if a != agent_name]

    def find_agent(self, capability: str) -> BaseAgent | None:
        """根据能力查找 Agent"""
        candidates = self._capability_map.get(capability, [])
        if not candidates:
            return None
        # 优先选择高级 Agent
        best = max(candidates, key=lambda name: self._agents[name].level.value)
        return self._agents[best]

    async def dispatch(self, capability: str, params: dict[str, Any]) -> Task:
        """派发任务到合适的 Agent"""
        agent = self.find_agent(capability)
        if not agent:
            raise ValueError(f"No agent found for capability: {capability}")

        import uuid

        task = Task(
            task_id=str(uuid.uuid4()),
            description=f"[{capability}] with params: {params}",
            params=params,
        )
        await agent.submit_task(task)
        return task

    async def start_all(self):
        """启动所有 Agent"""
        tasks = []
        for agent in self._agents.values():
            t = asyncio.create_task(agent.run())
            tasks.append(t)
        await asyncio.gather(*tasks, return_exceptions=True)

    def stop_all(self):
        """停止所有 Agent"""
        for agent in self._agents.values():
            agent.stop()

    def get_all_status(self) -> list[dict]:
        """获取所有 Agent 状态"""
        return [agent.get_status() for agent in self._agents.values()]
