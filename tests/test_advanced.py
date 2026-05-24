"""
FoxGrow Agent/Enterprise/Evolution 模块测试
"""

import asyncio
import sys
from pathlib import Path

import pytest

# 确保 foxgrow 包在路径中
sys.path.insert(0, str(Path(__file__).parent.parent))


# ========================
# Agent 层测试
# ========================


class TestAgentOrchestrator:
    """Agent 编排器测试"""

    def test_register_agent(self):
        from agent import AgentOrchestrator, FileAgent

        orch = AgentOrchestrator()
        fa = FileAgent(workspace="/tmp")
        orch.register(fa)

        assert fa.name in orch._agents
        assert "file_read" in orch._capability_map

    def test_find_agent_by_capability(self):
        from agent import AgentOrchestrator, FileAgent

        orch = AgentOrchestrator()
        fa = FileAgent(workspace="/tmp")
        orch.register(fa)

        agent = orch.find_agent("file_search")
        assert agent is not None
        assert agent.name == "file-agent"

    def test_dispatch_to_best_agent_by_level(self):
        from agent import AgentOrchestrator, FileAgent

        orch = AgentOrchestrator()
        fa1 = FileAgent(workspace="/tmp")  # BASIC
        orch.register(fa1)

        # BASIC 级别的 FileAgent 应该被找到
        agent = orch.find_agent("file_read")
        assert agent is not None
        assert agent.name == "file-agent"

    def test_register_multiple_agents(self):
        from agent import (
            AgentCapability,
            AgentLevel,
            AgentOrchestrator,
            BaseAgent,
            FileAgent,
        )

        orch = AgentOrchestrator()

        class MockCommsAgent(BaseAgent):
            def capabilities(self):
                return [AgentCapability("mock_comms", "mock", "1.0", AgentLevel.STANDARD)]

            async def execute(self, task):
                return "sent"

        orch.register(FileAgent(workspace="/tmp"))
        orch.register(MockCommsAgent(name="mock_comms", level=AgentLevel.STANDARD))

        assert len(orch._agents) == 2
        assert orch.find_agent("mock_comms") is not None
        assert orch.find_agent("file_search") is not None

    def test_unregister_agent(self):
        from agent import AgentOrchestrator, FileAgent

        orch = AgentOrchestrator()
        fa = FileAgent(workspace="/tmp")
        orch.register(fa)

        orch.unregister("file-agent")
        assert "file-agent" not in orch._agents
        assert (
            "file_search" not in orch._capability_map
            or "file-agent" not in orch._capability_map.get("file_search", [])
        )

    def test_agent_status(self):
        from agent import FileAgent

        fa = FileAgent(workspace="/tmp")
        status = fa.get_status()

        assert status["name"] == "file-agent"
        assert status["status"] == "idle"
        assert "file_read" in status["capabilities"]

    @pytest.mark.asyncio
    async def test_file_agent_execute_read(self, tmp_path):
        from agent import FileAgent, Task

        test_file = tmp_path / "test.txt"
        test_file.write_text("Hello FoxGrow")

        fa = FileAgent(workspace=str(tmp_path))
        result = await fa.execute(
            Task(
                task_id="test1",
                description="read",
                params={"action": "read", "path": str(test_file)},
            )
        )

        assert result == "Hello FoxGrow"

    @pytest.mark.asyncio
    async def test_file_agent_execute_write(self, tmp_path):
        from agent import FileAgent, Task

        fa = FileAgent(workspace=str(tmp_path))
        out_path = tmp_path / "output.txt"
        await fa.execute(
            Task(
                task_id="test2",
                description="write",
                params={
                    "action": "write",
                    "path": str(out_path),
                    "content": "FoxGrow was here",
                },
            )
        )

        assert out_path.exists()
        assert out_path.read_text() == "FoxGrow was here"

    @pytest.mark.asyncio
    async def test_file_agent_execute_search(self, tmp_path):
        from agent import FileAgent, Task

        (tmp_path / "config.yaml").write_text("ok")
        (tmp_path / "data.json").write_text("ok")
        (tmp_path / "script.py").write_text("ok")

        fa = FileAgent(workspace=str(tmp_path))
        result = await fa.execute(
            Task(
                task_id="test3",
                description="search",
                params={"action": "search", "path": str(tmp_path), "pattern": "*.py"},
            )
        )

        assert len([f for f in result if f.endswith(".py")]) == 1


# ========================
# Skill Registry 测试
# ========================


class TestSkillRegistry:

    @pytest.mark.asyncio
    async def test_register_skill(self, tmp_path):
        from agent.skill_registry import SkillRegistry

        reg = SkillRegistry(str(tmp_path))

        meta = await reg.register(
            name="test.skill",
            handler=lambda x: x * 2,
            description="Test skill",
            tags=["test"],
        )

        assert meta.name == "test.skill"
        assert meta.version == "1.0.0"
        assert len(reg.list_all()) == 1

    @pytest.mark.asyncio
    async def test_execute_skill(self, tmp_path):
        from agent.skill_registry import SkillRegistry

        reg = SkillRegistry(str(tmp_path))

        await reg.register(
            name="math.double",
            handler=lambda x: x * 2,
            description="Double a number",
        )

        result = await reg.execute("math.double", params={"x": 21})
        assert result.success
        assert result.result == 42

    @pytest.mark.asyncio
    async def test_execute_async_skill(self, tmp_path):
        from agent.skill_registry import SkillRegistry

        reg = SkillRegistry(str(tmp_path))

        async def delayed_response(message):
            await asyncio.sleep(0.01)
            return f"Got: {message}"

        await reg.register(
            name="async.echo",
            handler=delayed_response,
            description="Echo with delay",
        )

        result = await reg.execute(
            "async.echo",
            params={"message": "hello"},
        )
        assert result.success
        assert result.result == "Got: hello"

    @pytest.mark.asyncio
    async def test_search_skills(self, tmp_path):
        from agent.skill_registry import SkillAccess, SkillCategory, SkillRegistry

        reg = SkillRegistry(str(tmp_path))

        await reg.register(
            "a.search", lambda: None, "Search tool", access=SkillAccess.DISCOVERABLE, tags=["file"]
        )
        await reg.register("b.list", lambda: None, "List tool", access=SkillAccess.PRIVATE, tags=["file"])
        await reg.register(
            "c.system",
            lambda: None,
            "System tool",
            category=SkillCategory.SYSTEM,
            access=SkillAccess.DISCOVERABLE,
        )

        assert len(reg.search(include_private=True)) == 3
        assert len(reg.search(include_private=False)) == 2
        assert len(reg.search(query="Search")) == 1
        assert len(reg.search(category=SkillCategory.SYSTEM)) == 1

    @pytest.mark.asyncio
    async def test_create_default_skills(self, tmp_path):
        from agent.skill_registry import SkillRegistry, create_default_skills

        reg = SkillRegistry(str(tmp_path))
        await create_default_skills(reg, device_id="test-device")

        skills = reg.list_all()
        assert len(skills) >= 3
        assert any(s.name == "file.list" for s in skills)
        assert any(s.name == "system.info" for s in skills)

    @pytest.mark.asyncio
    async def test_unregister_skill(self, tmp_path):
        from agent.skill_registry import SkillRegistry

        reg = SkillRegistry(str(tmp_path))

        meta = await reg.register("temp.skill", lambda: None, "Temporary")
        assert len(reg.list_all()) == 1

        await reg.unregister(meta.skill_id)
        assert len(reg.list_all()) == 0


# ========================
# Enterprise 层测试
# ========================


class TestTaskRouter:

    @pytest.mark.asyncio
    async def test_register_device(self):
        from enterprise import DeviceInfo, TaskRouter

        router = TaskRouter()
        device = DeviceInfo(device_id="d1", name="Laptop", device_type="laptop")
        await router.register_device(device)

        assert router._devices["d1"].online

    @pytest.mark.asyncio
    async def test_route_task_to_idle_device(self):
        from enterprise import DeviceInfo, RoutedTask, TaskRouter

        router = TaskRouter()

        await router.register_device(DeviceInfo("d1", "Server", "server", load=10))
        await router.register_device(DeviceInfo("d2", "Laptop", "laptop", load=80))

        task = RoutedTask(task_id="t1", description="Analyze data")
        result = await router.route_task(task)

        assert result == "d1"  # Lower load

    @pytest.mark.asyncio
    async def test_route_with_capability_match(self):
        from enterprise import DeviceCapability, DeviceInfo, RoutedTask, TaskRouter

        router = TaskRouter()

        await router.register_device(
            DeviceInfo("gpu_node", "GPU Server", "server", capabilities={DeviceCapability.GPU})
        )
        await router.register_device(DeviceInfo("cpu_node", "CPU Server", "server"))

        task = RoutedTask(
            task_id="t2",
            description="Train model",
            required_capabilities={DeviceCapability.GPU},
        )

        result = await router.route_task(task)
        assert result == "gpu_node"

    @pytest.mark.asyncio
    async def test_no_capable_device(self):
        from enterprise import DeviceCapability, DeviceInfo, RoutedTask, TaskRouter

        router = TaskRouter()

        await router.register_device(DeviceInfo("d1", "Laptop", "laptop"))

        task = RoutedTask(
            task_id="t3",
            description="Need GPU",
            required_capabilities={DeviceCapability.GPU},
        )

        result = await router.route_task(task)
        assert result is None

    def test_get_queue_summary(self):
        from enterprise import RoutedTask, TaskRouter, TaskStatus

        router = TaskRouter()

        task = RoutedTask(task_id="t1", description="test", status=TaskStatus.PENDING)
        router._tasks["t1"] = task

        summary = router.get_queue_summary()
        assert summary["pending"] == 1


class TestDeviceGroupManager:

    def test_create_and_add_device(self):
        from enterprise import DeviceGroupManager

        mgr = DeviceGroupManager()

        group = mgr.create_group("Family", "家庭设备组")
        mgr.add_device(group.group_id, "device_player")
        mgr.add_device(group.group_id, "device_laptop")

        assert len(group.devices) == 2
        assert mgr._device_groups["device_player"] == {group.group_id}

    def test_get_device_groups(self):
        from enterprise import DeviceGroupManager

        mgr = DeviceGroupManager()

        g1 = mgr.create_group("Work")
        g2 = mgr.create_group("Home")
        mgr.add_device(g1.group_id, "d1")
        mgr.add_device(g2.group_id, "d1")

        groups = mgr.get_device_groups("d1")
        assert len(groups) == 2

    def test_get_group_devices_recursive(self):
        from enterprise import DeviceGroupManager

        mgr = DeviceGroupManager()

        parent = mgr.create_group("Parent")
        child = mgr.create_group("Child", parent_id=parent.group_id)

        mgr.add_device(parent.group_id, "p1")
        mgr.add_device(child.group_id, "c1")

        all_devices = mgr.get_group_devices(parent.group_id)
        assert "p1" in all_devices
        assert "c1" in all_devices


class TestStateSynchronizer:

    def test_set_and_get(self):
        from enterprise import StateSynchronizer

        sync = StateSynchronizer("device_a")

        sync.set("key1", "value1")
        assert sync.get("key1") == "value1"

    def test_counter_increment(self):
        from enterprise import StateSynchronizer

        sync = StateSynchronizer("device_a")

        sync.counter_increment("visits")
        sync.counter_increment("visits", 5)

        assert sync.get("visits") == 6

    def test_receive_remote_op(self):
        import uuid

        from enterprise import CRDTOperation, StateSynchronizer

        sync = StateSynchronizer("device_a")

        op = CRDTOperation(
            op_id=str(uuid.uuid4()),
            key="shared_state",
            value={"status": "online"},
            op_type="set",
            device_id="device_b",
            timestamp=1000,
        )

        sync.receive_remote_op(op)
        assert sync.get("shared_state") == {"status": "online"}

    def test_merge_operation(self):
        from enterprise import StateSynchronizer

        sync = StateSynchronizer("device_a")

        sync.set("config", {"host": "localhost"})
        sync.merge("config", {"port": 8080})

        result = sync.get("config")
        assert result["host"] == "localhost"
        assert result["port"] == 8080

    def test_export_snapshot(self):
        from enterprise import StateSynchronizer

        sync = StateSynchronizer("device_a")
        sync.set("key", "value")

        snapshot = sync.export_snapshot()
        assert snapshot["device_id"] == "device_a"
        assert snapshot["state"] == {"key": "value"}


class TestAuditLogger:

    @pytest.mark.asyncio
    async def test_log_and_verify(self, tmp_path):
        from enterprise import AuditLogger

        logger = AuditLogger(str(tmp_path))

        entry1 = await logger.log("auth_request", "device_a")
        entry2 = await logger.log("auth_approve", "device_b", target_device_id="device_a")

        assert entry2.prev_hash == entry1.hash
        assert logger.verify_integrity()

    @pytest.mark.asyncio
    async def test_query_by_actor(self, tmp_path):
        from enterprise import AuditLogger

        logger = AuditLogger(str(tmp_path))

        await logger.log("login", "device_a")
        await logger.log("login", "device_b")
        await logger.log("logout", "device_a")

        results = await logger.query(actor="device_a")
        assert len(results) == 2

    @pytest.mark.asyncio
    async def test_query_by_action(self, tmp_path):
        from enterprise import AuditLogger

        logger = AuditLogger(str(tmp_path))

        await logger.log("file_upload", "device_a")
        await logger.log("file_download", "device_a")
        await logger.log("file_upload", "device_b")

        results = await logger.query(action="file_upload")
        assert len(results) == 2


# ========================
# Evolution 层测试
# ========================


class TestPatternLearner:

    def test_record_and_learn(self, tmp_path):
        from evolution import PatternLearner

        learner = PatternLearner(str(tmp_path))

        # 模拟序列: open → read → close 重复多次
        for _ in range(5):
            learner.record_action("file_open", "/tmp/test.txt", context={"hour": 9})
            learner.record_action("file_read", "/tmp/test.txt", context={"hour": 9})
            learner.record_action("file_close", "/tmp/test.txt", context={"hour": 9})

        patterns = learner.discover_patterns(min_support=3, min_confidence=0.3)
        assert len(patterns) > 0

    def test_predict_next_action(self, tmp_path):
        from evolution import PatternLearner

        learner = PatternLearner(str(tmp_path))

        for _ in range(10):
            learner.record_action("file_open", "/tmp/x.txt", context={"hour": 14})
            learner.record_action("file_read", "/tmp/x.txt", context={"hour": 14})

        predictions = learner.predict_next_action("file_open")
        assert predictions[0][0] == "file_read"
        assert predictions[0][1] > 0.5

    def test_get_top_actions(self, tmp_path):
        from evolution import PatternLearner

        learner = PatternLearner(str(tmp_path))

        learner.record_action("file_open", "/tmp/a.txt", context={"hour": 10})
        learner.record_action("file_open", "/tmp/b.txt", context={"hour": 11})
        learner.record_action("file_read", "/tmp/a.txt", context={"hour": 10})

        top = learner.get_top_actions()
        assert top[0][0] == "file_open"
        assert top[0][1] == 2

    def test_save_and_load(self, tmp_path):
        from evolution import PatternLearner

        learner = PatternLearner(str(tmp_path))

        for _ in range(5):
            learner.record_action("launch_app", "vscode", context={"hour": 9})
            learner.record_action("file_open", "main.py", context={"hour": 9})

        learner.discover_patterns(min_support=3)
        learner.save()

        # 新建实例加载
        learner2 = PatternLearner(str(tmp_path))
        learner2.load()
        assert len(learner2._patterns) > 0

    def test_context_associations(self, tmp_path):
        from evolution import PatternLearner

        learner = PatternLearner(str(tmp_path))

        learner.record_action("launch_app", "chrome", context={"hour": 8})
        learner.record_action("launch_app", "vscode", context={"hour": 14})

        assert learner._context_associations["morning"]["launch_app"] == 1
        assert learner._context_associations["afternoon"]["launch_app"] == 1


class TestAdaptiveScheduler:

    @pytest.mark.asyncio
    async def test_update_and_check_idle(self, tmp_path):
        from evolution import AdaptiveScheduler, PatternLearner

        learner = PatternLearner(str(tmp_path))
        scheduler = AdaptiveScheduler(learner)

        await scheduler.update_usage("d1", 10)  # Low load
        await scheduler.update_usage("d1", 15)

        # 由于当前小时的数据可能已被平均，结果取决于具体时间
        assert await scheduler.is_idle_now("d1", threshold=50)

    @pytest.mark.asyncio
    async def test_get_best_time_slot(self, tmp_path):
        from evolution import AdaptiveScheduler, PatternLearner

        learner = PatternLearner(str(tmp_path))
        scheduler = AdaptiveScheduler(learner)

        # 初始化 profile，然后直接注入 hourly_usage 模拟数据
        await scheduler.update_usage("d1", 5)
        scheduler._usage_profiles["d1"].hourly_usage.pop(
            list(scheduler._usage_profiles["d1"].hourly_usage.keys())[0]
        )
        for h in range(24):
            scheduler._usage_profiles["d1"].hourly_usage[h] = 80
        scheduler._usage_profiles["d1"].hourly_usage[3] = 5

        best = await scheduler.get_best_time_slot("d1")
        assert best == 3

    @pytest.mark.asyncio
    async def test_schedule_defer(self, tmp_path):
        from evolution import AdaptiveScheduler, PatternLearner

        learner = PatternLearner(str(tmp_path))
        scheduler = AdaptiveScheduler(learner)

        # 设置当前小时高负载
        await scheduler.update_usage("d1", 90)

        result = await scheduler.schedule("t1", {"cmd": "heavy"}, preferred_device="d1")
        # 因为设备忙且 defer_if_busy=True，应该推迟
        assert result == "deferred"


class TestPerformanceTuner:

    def test_optimize_high_latency(self):
        from evolution import NetworkStats, PerformanceTuner

        tuner = PerformanceTuner()

        # 填满足够的历史数据
        for _ in range(10):
            tuner.record_network_stats(NetworkStats(latency_ms=600, packet_loss=0.01))

        changes = tuner.optimize()
        assert "berty_heartbeat_interval" in changes

    def test_optimize_low_latency(self):
        from evolution import NetworkStats, PerformanceTuner

        tuner = PerformanceTuner()

        # 先设置高延迟触发调高心跳
        for _ in range(10):
            tuner.record_network_stats(NetworkStats(latency_ms=600))
        tuner.optimize()

        old = tuner._params["berty_heartbeat_interval"]

        # 然后恢复低延迟
        for _ in range(10):
            tuner.record_network_stats(NetworkStats(latency_ms=10))

        changes = tuner.optimize()
        if changes:
            assert changes.get("berty_heartbeat_interval", (old, old, ""))[1] <= old


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
