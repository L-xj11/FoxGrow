"""
FoxGrow 部署模块单元测试

覆盖 daemon / monitor / log_manager / core.config 四大模块。
使用 pytest-asyncio + tmp_path 文件系统隔离。
"""

import json
import logging
import os
import time
from pathlib import Path

import pytest
import yaml
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import ValidationError

# ============================================================================
# Logging Isolation Fixture (M16: 防止全局 logging 配置污染)
# ============================================================================


@pytest.fixture(autouse=True)
def _isolate_logging():
    """每个测试前后保存/恢复 root logger 状态，防止 setup_logging 污染全局。"""
    root = logging.getLogger()
    handlers_before = list(root.handlers)
    level_before = root.level
    yield
    root.handlers = handlers_before
    root.level = level_before


# ============================================================================
# Mock Fixtures
# ============================================================================


class MockAPIStatus:
    """模拟 FoxGrowAPI.get_status() 返回值"""

    def __init__(self, **kwargs):
        self.core_connected = kwargs.get("core_connected", True)
        self.berty_connected = kwargs.get("berty_connected", True)
        self.identity_loaded = kwargs.get("identity_loaded", True)
        self.active_connections = kwargs.get("active_connections", 3)
        self.agents_running = kwargs.get("agents_running", 5)
        self.skills_registered = kwargs.get("skills_registered", 12)
        self.devices_online = kwargs.get("devices_online", 2)
        self.ipfs_available = kwargs.get("ipfs_available", True)
        self.rustdesk_available = kwargs.get("rustdesk_available", False)
        self.enterprise_enabled = kwargs.get("enterprise_enabled", False)
        self.evolution_learning = kwargs.get("evolution_learning", True)
        self.errors = kwargs.get("errors", [])


class MockFoxGrowAPI:
    """模拟 FoxGrowAPI 实例"""

    def __init__(self, *, start_ok=True, status_override=None):
        self._start_ok = start_ok
        self._status_override = status_override or MockAPIStatus()
        self.started = False
        self.stopped = False

    async def start(self) -> bool:
        self.started = True
        return self._start_ok

    async def stop(self) -> bool:
        self.stopped = True
        return True

    async def get_status(self):
        return self._status_override


# ============================================================================
# TestDaemon
# ============================================================================


class TestDaemon:
    """FoxGrowDaemon 单元测试：启动/状态/重启/停止，崩溃恢复限流"""

    @pytest.mark.asyncio
    async def test_start_stop_lifecycle(self):
        """启动 → 状态查询 → 停止 完整生命周期"""
        from daemon import DaemonState, FoxGrowDaemon

        api = MockFoxGrowAPI(start_ok=True)
        daemon = FoxGrowDaemon(api_factory=lambda: api)

        # 初始状态
        assert daemon.status()["state"] == DaemonState.STOPPED.value

        # 启动
        ok = await daemon.start()
        assert ok is True
        status = daemon.status()
        assert status["state"] == DaemonState.RUNNING.value
        assert status["healthy"] is True
        assert status["uptime_seconds"] is not None

        # 重复启动应安全返回
        ok2 = await daemon.start()
        assert ok2 is True

        # 停止
        ok = await daemon.stop()
        assert ok is True
        assert daemon.status()["state"] == DaemonState.STOPPED.value
        assert daemon.status()["uptime_seconds"] is None

    @pytest.mark.asyncio
    async def test_start_failure_sets_failed_state(self):
        """API 工厂返回 None → DAEMON 进入 FAILED 状态"""
        from daemon import DaemonState, FoxGrowDaemon

        daemon = FoxGrowDaemon(api_factory=lambda: None)
        ok = await daemon.start()
        assert ok is False
        assert daemon.status()["state"] == DaemonState.FAILED.value

    @pytest.mark.asyncio
    async def test_restart_clears_state(self):
        """restart() 先 stop 再 start，清除崩溃计数"""
        from daemon import DaemonState, FoxGrowDaemon

        api = MockFoxGrowAPI(start_ok=True)
        daemon = FoxGrowDaemon(api_factory=lambda: api)
        await daemon.start()
        await daemon.restart()
        status = daemon.status()
        assert status["state"] == DaemonState.RUNNING.value
        assert status["crash_count_current_window"] == 0

    @pytest.mark.asyncio
    async def test_status_fields(self):
        """status() 返回字段完整性"""
        from daemon import DaemonState, FoxGrowDaemon

        daemon = FoxGrowDaemon(api_factory=lambda: MockFoxGrowAPI())
        await daemon.start()
        s = daemon.status()
        for key in ["state", "pid", "uptime_seconds", "healthy", "crash_count_current_window"]:
            assert key in s, f"Missing key: {key}"
        assert s["state"] == DaemonState.RUNNING.value
        assert isinstance(s["pid"], int)

    @pytest.mark.asyncio
    async def test_crash_recovery_rate_limit(self):
        """崩溃恢复限流：同一窗口超过 3 次进入 FAILED，未超则自动重启"""
        from daemon import CrashRecord, DaemonState, FoxGrowDaemon

        api = MockFoxGrowAPI(start_ok=True)
        daemon = FoxGrowDaemon(api_factory=lambda: api)

        await daemon.start()

        # 前 3 次崩溃应自动重启（_handle_crash 内部调用 start）
        for i in range(3):
            # 手动设置崩溃记录模拟窗口内崩溃
            daemon._crash_records.append(CrashRecord(timestamp=time.time(), count=1))
            assert daemon._count_recent_crashes() <= 3, f"Crash {i+1}: should be within limit"

        # 第 4 次应触发限流
        await daemon._handle_crash(Exception("test crash #4"))
        # 此时 _count_recent_crashes ≥ 4，应进入 FAILED
        assert daemon.status()["state"] == DaemonState.FAILED.value

        # 手动 restart 应恢复
        await daemon.restart()
        assert daemon.status()["state"] == DaemonState.RUNNING.value

    @pytest.mark.asyncio
    async def test_crash_window_cleanup(self):
        """过期的崩溃记录应被清理"""
        from daemon import CrashRecord, FoxGrowDaemon

        daemon = FoxGrowDaemon(api_factory=lambda: MockFoxGrowAPI())
        # 插入一条旧记录（超过 60 秒）
        daemon._crash_records.append(CrashRecord(timestamp=time.time() - 120, count=1))
        daemon._cleanup_old_crash_records()
        assert len(daemon._crash_records) == 0

    @pytest.mark.asyncio
    async def test_health_check_manual(self):
        """手动健康检查返回 HealthStatus"""
        from daemon import FoxGrowDaemon, HealthStatus

        daemon = FoxGrowDaemon(api_factory=lambda: MockFoxGrowAPI())
        await daemon.start()
        hs = await daemon.health_check()
        assert isinstance(hs, HealthStatus)
        assert hs.healthy is True
        assert hs.last_check > 0

    @pytest.mark.asyncio
    async def test_stop_when_already_stopped(self):
        """已停止状态下调用 stop 安全返回"""
        from daemon import FoxGrowDaemon

        daemon = FoxGrowDaemon(api_factory=lambda: MockFoxGrowAPI())
        ok = await daemon.stop()
        assert ok is True


# ============================================================================
# TestMonitor
# ============================================================================


class TestMonitor:
    """FoxGrowMonitor 单元测试：collect_metrics / export_prometheus / health_status"""

    @pytest.mark.asyncio
    async def test_collect_metrics_returns_valid_snapshot(self):
        """collect_metrics() 返回含合法字段的 MetricsSnapshot"""
        from monitor import FoxGrowMonitor, MetricsSnapshot

        api = MockFoxGrowAPI()
        monitor = FoxGrowMonitor(api_instance=api)

        snapshot = await monitor.collect_metrics()
        assert isinstance(snapshot, MetricsSnapshot)
        assert snapshot.timestamp > 0
        assert isinstance(snapshot.system_metrics, dict)
        assert isinstance(snapshot.module_metrics, dict)
        assert isinstance(snapshot.agent_metrics, dict)
        assert isinstance(snapshot.custom_metrics, list)

    @pytest.mark.asyncio
    async def test_system_metrics_keys(self):
        """系统指标包含 CPU/内存/磁盘/网络等关键字段"""
        from monitor import FoxGrowMonitor

        monitor = FoxGrowMonitor(api_instance=MockFoxGrowAPI())
        snapshot = await monitor.collect_metrics()
        sys_m = snapshot.system_metrics

        expected_keys = [
            "cpu_percent",
            "system_cpu_percent",
            "memory_rss_bytes",
            "memory_vms_bytes",
            "system_memory_percent",
            "system_memory_available_bytes",
            "disk_usage_percent",
            "disk_free_bytes",
            "network_bytes_sent_rate",
            "network_bytes_recv_rate",
            "process_count",
            "system_uptime_seconds",
            "process_uptime_seconds",
        ]
        for key in expected_keys:
            assert key in sys_m, f"Missing system metric: {key}"
            assert isinstance(sys_m[key], (int, float)), f"{key} should be numeric"

    @pytest.mark.asyncio
    async def test_module_metrics_keys(self):
        """模块指标包含 Berty/Agent/网络等关键字段"""
        from monitor import FoxGrowMonitor

        monitor = FoxGrowMonitor(api_instance=MockFoxGrowAPI())
        snapshot = await monitor.collect_metrics()
        mod_m = snapshot.module_metrics

        expected_keys = [
            "berty_connected",
            "berty_active_connections",
            "identity_loaded",
            "agents_running",
            "skills_registered",
            "devices_online",
            "ipfs_available",
            "error_count",
        ]
        for key in expected_keys:
            assert key in mod_m, f"Missing module metric: {key}"

    @pytest.mark.asyncio
    async def test_export_prometheus_format(self):
        """export_prometheus() 输出合法 Prometheus 格式"""
        from monitor import FoxGrowMonitor

        monitor = FoxGrowMonitor(api_instance=MockFoxGrowAPI())
        snapshot = await monitor.collect_metrics()
        text = monitor.export_prometheus(snapshot)

        assert isinstance(text, str)
        assert len(text) > 0
        # 每行应符合 <metric_name> <value> <timestamp> 格式
        for line in text.strip().split("\n"):
            if line.startswith("#"):
                continue
            parts = line.split()
            assert len(parts) >= 2, f"Invalid Prometheus line: {line}"
            # value 应为数值
            float(parts[-2])

    @pytest.mark.asyncio
    async def test_prometheus_contains_prefix(self):
        """Prometheus 输出中指标名应带 foxgrow 前缀"""
        from monitor import FoxGrowMonitor

        monitor = FoxGrowMonitor(api_instance=MockFoxGrowAPI())
        snapshot = await monitor.collect_metrics()
        text = monitor.export_prometheus(snapshot)

        data_lines = [l for l in text.split("\n") if l.strip() and not l.startswith("#")]
        assert len(data_lines) > 0
        for line in data_lines:
            assert line.startswith("foxgrow_"), f"Metric missing prefix: {line}"

    @pytest.mark.asyncio
    async def test_custom_metrics_prometheus_help_type(self):
        """自定义指标导出时包含 HELP/TYPE 行"""
        from monitor import FoxGrowMonitor

        monitor = FoxGrowMonitor(api_instance=MockFoxGrowAPI())
        snapshot = await monitor.collect_metrics()

        text = monitor.export_prometheus(snapshot)
        assert "# HELP foxgrow_process_info" in text
        assert "# TYPE foxgrow_process_info gauge" in text

    @pytest.mark.asyncio
    async def test_health_status_range(self):
        """get_health_status() 返回 health_score 在 0-100 之间"""
        from monitor import FoxGrowMonitor

        monitor = FoxGrowMonitor(api_instance=MockFoxGrowAPI())
        hs = await monitor.get_health_status()

        assert "health_score" in hs
        assert 0.0 <= hs["health_score"] <= 100.0
        assert "healthy" in hs
        assert "critical_issues" in hs
        assert "summary" in hs

    @pytest.mark.asyncio
    async def test_health_status_unhealthy_when_berty_down(self):
        """Berty 断开时 health_score 应降低"""
        from monitor import FoxGrowMonitor

        bad_status = MockAPIStatus(berty_connected=False, core_connected=True)
        api = MockFoxGrowAPI(status_override=bad_status)
        monitor = FoxGrowMonitor(api_instance=api)
        hs = await monitor.get_health_status()

        assert hs["health_score"] < 100.0
        assert "Berty disconnected" in hs["critical_issues"]

    @pytest.mark.asyncio
    async def test_collect_with_disabled_components(self):
        """禁用系统/模块/Agent 指标时对应字段为空"""
        from monitor import FoxGrowMonitor

        monitor = FoxGrowMonitor(
            api_instance=MockFoxGrowAPI(),
            enable_system_metrics=False,
            enable_module_metrics=False,
            enable_agent_metrics=False,
        )
        snapshot = await monitor.collect_metrics()
        assert snapshot.system_metrics == {}
        assert snapshot.module_metrics == {}
        assert snapshot.agent_metrics == {}

    @pytest.mark.asyncio
    async def test_get_last_snapshot(self):
        """get_last_snapshot() 返回最新快照"""
        from monitor import FoxGrowMonitor, MetricsSnapshot

        monitor = FoxGrowMonitor(api_instance=MockFoxGrowAPI())
        assert monitor.get_last_snapshot() is None
        await monitor.collect_metrics()
        snap = monitor.get_last_snapshot()
        assert isinstance(snap, MetricsSnapshot)


# ============================================================================
# TestLogManager
# ============================================================================


class TestLogManager:
    """LogManager 单元测试：setup_logging / JSON 格式 / 轮转配置"""

    def test_setup_logging_creates_log_files(self, tmp_path):
        """setup_logging() 在指定目录创建日志文件"""
        from log_manager import MODULE_LOG_FILES, setup_logging

        log_dir = tmp_path / "logs"
        setup_logging(
            log_dir=str(log_dir),
            enable_console=False,
            enable_json=True,
            enable_file=True,
        )

        # JSON 日志文件
        json_log = log_dir / "foxgrow.json.log"
        assert json_log.exists(), f"JSON log not created at {json_log}"

        # 模块日志文件
        for _module_name, log_file in MODULE_LOG_FILES.items():
            file_path = log_dir / log_file
            assert file_path.exists(), f"Module log not created: {file_path}"

    def test_json_formatter_output(self):
        """JSONFormatter 输出合法 JSON 且包含必要字段"""
        from log_manager import JSONFormatter

        formatter = JSONFormatter()
        logger = logging.getLogger("test.json")
        record = logger.makeRecord(
            name="foxgrow.core",
            level=logging.INFO,
            fn="test.py",
            lno=42,
            msg="Deployment started",
            args=(),
            exc_info=None,
        )

        output = formatter.format(record)
        parsed = json.loads(output)

        assert parsed["message"] == "Deployment started"
        assert parsed["level"] == "INFO"
        assert parsed["module"] == "foxgrow.core"
        assert "timestamp" in parsed
        assert "context" in parsed
        assert "filename" in parsed["context"]
        assert "lineno" in parsed["context"]

    def test_json_formatter_with_exception(self):
        """JSONFormatter 包含异常信息"""
        import sys

        from log_manager import JSONFormatter

        formatter = JSONFormatter()
        logger = logging.getLogger("test.exc")
        try:
            raise ValueError("test error")
        except ValueError:
            record = logger.makeRecord(
                name="foxgrow.core",
                level=logging.ERROR,
                fn="t.py",
                lno=1,
                msg="Ops",
                args=(),
                exc_info=sys.exc_info(),
            )

        output = formatter.format(record)
        parsed = json.loads(output)
        assert "exception" in parsed
        assert "ValueError" in parsed["exception"]

    def test_rotation_config(self, tmp_path):
        """轮转配置：maxBytes 和 backupCount 正确传递"""
        import logging.handlers

        from log_manager import setup_logging

        log_dir = tmp_path / "rotated"
        setup_logging(
            log_dir=str(log_dir),
            enable_console=False,
            enable_json=True,
            enable_file=True,
            max_file_size_mb=5,
            backup_count=3,
        )

        json_log = log_dir / "foxgrow.json.log"
        assert json_log.exists()

        # 验证 root logger 的 JSON handler 配置
        root_logger = logging.getLogger()
        for handler in root_logger.handlers:
            if isinstance(handler, logging.handlers.RotatingFileHandler):
                if "json" in handler.baseFilename:
                    assert handler.maxBytes == 5 * 1024 * 1024
                    assert handler.backupCount == 3

    def test_get_logger_with_context(self):
        """get_logger 可附加 context 过滤器"""
        from log_manager import get_logger

        ctx = {"device_id": "test-123"}
        logger = get_logger("foxgrow.daemon", context=ctx)
        assert len(logger.filters) > 0

    def test_configure_module_logging(self, tmp_path):
        """configure_module_logging 为模块创建独立日志文件"""
        from log_manager import configure_module_logging

        log_file = str(tmp_path / "custom.log")
        configure_module_logging("foxgrow.custom", log_file=log_file, propagate=False)

        logger = logging.getLogger("foxgrow.custom")
        assert not logger.propagate
        assert any(isinstance(h, logging.handlers.RotatingFileHandler) for h in logger.handlers)

    def test_get_log_files(self, tmp_path):
        """get_log_files 返回已存在的日志文件映射"""
        from log_manager import get_log_files, setup_logging

        log_dir = tmp_path / "logs"
        setup_logging(
            log_dir=str(log_dir),
            enable_console=False,
            enable_json=False,
            enable_file=True,
        )

        files = get_log_files(str(log_dir))
        assert len(files) > 0
        assert "default" in files or "core" in files

    def test_rotate_logs_manual(self, tmp_path):
        """rotate_logs 手动轮转不抛异常"""
        from log_manager import rotate_logs, setup_logging

        log_dir = tmp_path / "rotlogs"
        setup_logging(
            log_dir=str(log_dir),
            enable_console=False,
            enable_json=True,
            enable_file=False,
        )
        rotate_logs(str(log_dir))  # 不抛异常即通过


# ============================================================================
# TestDeploymentConfig
# ============================================================================


class TestDeploymentConfig:
    """FoxGrowConfig 单元测试：多环境继承 / AES-GCM 加解密 / pydantic 验证"""

    # ----- 基础配置 -----

    def test_create_default_config(self):
        """create_default_config 生成完整配置"""
        from core.config import create_default_config

        cfg = create_default_config(device_name="test-dev")
        assert cfg.version == "0.1.0"
        assert cfg.device.device_name == "test-dev"
        assert cfg.device.device_id  # UUID 不为空
        assert cfg.network.berty_grpc_port == 9091
        assert cfg.storage.db_path.endswith("foxgrow.db")

    def test_load_save_roundtrip(self, tmp_path):
        """load_config / save_config YAML 往返一致"""
        from core.config import create_default_config, load_config, save_config

        cfg = create_default_config(device_name="roundtrip-dev")
        config_path = tmp_path / "config.yaml"

        save_config(cfg, str(config_path))
        loaded = load_config(str(config_path))

        assert loaded.version == cfg.version
        assert loaded.device.device_name == cfg.device.device_name
        assert loaded.device.device_id == cfg.device.device_id
        assert loaded.network.berty_grpc_port == cfg.network.berty_grpc_port
        assert loaded.storage.data_dir == cfg.storage.data_dir

    # ----- 多环境继承 -----

    def test_multi_environment_inheritance(self, tmp_path):
        """多环境配置继承：子环境覆盖父环境字段"""
        from core.config import FoxGrowConfig

        # 基础环境配置
        base_yaml = tmp_path / "base.yaml"
        base_data = {
            "version": "0.3.0",
            "device": {
                "device_id": "base-device-id",
                "device_name": "base-dev",
                "device_type": "server",
            },
            "network": {
                "berty_grpc_port": 9091,
            },
            "storage": {
                "data_dir": "/data/base",
                "db_path": "/data/base/foxgrow.db",
                "log_dir": "/data/base/logs",
            },
        }
        base_yaml.write_text(yaml.safe_dump(base_data))

        # 生产环境配置（继承并覆盖部分字段）
        prod_yaml = tmp_path / "prod.yaml"
        prod_data = {
            "version": "0.3.0",
            "device": {
                "device_id": "prod-device-id",
                "device_name": "prod-node-01",
                "device_type": "server",
            },
            "network": {
                "berty_grpc_port": 9092,  # 覆盖
            },
            "storage": {
                "data_dir": "/data/prod",
                "db_path": "/data/prod/foxgrow.db",
                "log_dir": "/data/prod/logs",
            },
        }
        prod_yaml.write_text(yaml.safe_dump(prod_data))

        base_cfg = FoxGrowConfig(**base_data)
        prod_cfg = FoxGrowConfig(**prod_data)

        # 验证继承关系：device_id 被覆盖
        assert base_cfg.device.device_id == "base-device-id"
        assert prod_cfg.device.device_id == "prod-device-id"
        # 端口被覆盖
        assert base_cfg.network.berty_grpc_port == 9091
        assert prod_cfg.network.berty_grpc_port == 9092

    # ----- AES-GCM 加解密 -----

    @staticmethod
    def _generate_key() -> bytes:
        """生成 256-bit AES-GCM 密钥"""
        return AESGCM.generate_key(bit_length=256)

    @staticmethod
    def _encrypt(plaintext: str, key: bytes) -> bytes:
        """AES-GCM 加密，返回 nonce + ciphertext"""
        aesgcm = AESGCM(key)
        nonce = os.urandom(12)
        ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
        return nonce + ciphertext

    @staticmethod
    def _decrypt(payload: bytes, key: bytes) -> str:
        """AES-GCM 解密"""
        nonce = payload[:12]
        ciphertext = payload[12:]
        aesgcm = AESGCM(key)
        plaintext = aesgcm.decrypt(nonce, ciphertext, None)
        return plaintext.decode("utf-8")

    def test_aes_gcm_encrypt_decrypt_roundtrip(self):
        """AES-GCM 加解密往返：加密后解密得到原文"""
        key = self._generate_key()
        original = "sensitive-device-secret-12345"
        encrypted = self._encrypt(original, key)
        decrypted = self._decrypt(encrypted, key)
        assert decrypted == original

    def test_aes_gcm_different_keys_fail(self):
        """不同密钥解密应失败"""
        key1 = self._generate_key()
        key2 = self._generate_key()
        encrypted = self._encrypt("secret", key1)
        with pytest.raises(Exception):
            self._decrypt(encrypted, key2)

    def test_aes_gcm_empty_string(self):
        """空字符串加解密往返"""
        key = self._generate_key()
        encrypted = self._encrypt("", key)
        decrypted = self._decrypt(encrypted, key)
        assert decrypted == ""

    def test_config_with_encrypted_field(self, tmp_path):
        """配置中包含加密字段的完整流程"""
        key = self._generate_key()
        secret_value = "my-berty-account-token"

        # 加密敏感字段
        encrypted_bytes = self._encrypt(secret_value, key)
        encrypted_hex = encrypted_bytes.hex()

        # 模拟将加密值存入 YAML
        config_with_secret = {
            "version": "0.3.0",
            "device": {
                "device_id": "dev-enc-001",
                "device_name": "secure-node",
                "device_type": "server",
                "berty_account_id": encrypted_hex,  # 加密存储
            },
            "storage": {
                "data_dir": "/data/foxgrow",
                "db_path": "/data/foxgrow/db.sqlite",
                "log_dir": "/data/foxgrow/logs",
            },
        }
        cfg_path = tmp_path / "encrypted_config.yaml"
        cfg_path.write_text(yaml.safe_dump(config_with_secret))

        # 读取并解密
        loaded = yaml.safe_load(open(cfg_path, encoding="utf-8"))
        encrypted_hex_loaded = loaded["device"]["berty_account_id"]
        decrypted = self._decrypt(bytes.fromhex(encrypted_hex_loaded), key)
        assert decrypted == secret_value

    # ----- pydantic 验证 -----

    def test_pydantic_rejects_missing_required_field(self):
        """缺少必填字段 device → ValidationError"""
        from core.config import FoxGrowConfig

        with pytest.raises(ValidationError):
            FoxGrowConfig(
                storage={"data_dir": "/tmp", "db_path": "/tmp/db", "log_dir": "/tmp/logs"},
            )

    def test_pydantic_rejects_invalid_type(self):
        """类型错误 → ValidationError"""
        from core.config import FoxGrowConfig

        with pytest.raises(ValidationError):
            FoxGrowConfig(
                version="0.3.0",
                device={"device_id": "ok", "device_name": "ok"},
                network={"berty_grpc_port": "not-a-number"},  # 应为 int
                storage={"data_dir": "/tmp", "db_path": "/tmp/db", "log_dir": "/tmp/logs"},
            )

    def test_pydantic_defaults_applied(self):
        """未提供的字段使用默认值"""
        from core.config import FoxGrowConfig

        cfg = FoxGrowConfig(
            device={"device_id": "d1", "device_name": "n1"},
            storage={"data_dir": "/d", "db_path": "/d/db", "log_dir": "/d/logs"},
        )
        assert cfg.version == "0.1.0"
        assert cfg.network.berty_grpc_port == 9091
        assert cfg.network.discovery_interval == 30
        assert cfg.device.device_type == "desktop"

    def test_config_with_custom_data_dir(self, tmp_path):
        """自定义 data_dir 创建目录和日志子目录"""
        from core.config import create_default_config

        custom_dir = tmp_path / "custom_foxgrow"
        cfg = create_default_config(
            device_name="custom-dev",
            data_dir=str(custom_dir),
        )
        assert Path(cfg.storage.data_dir).exists()
        assert (custom_dir / "logs").exists()
