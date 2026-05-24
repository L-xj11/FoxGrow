"""
核心通讯层单元测试
"""

import tempfile
import time
from pathlib import Path

import pytest

from core.config import (
    DeviceIdentity,
    create_default_config,
)


class TestConfig:
    """配置模块测试"""

    def test_create_default_config(self):
        """测试创建默认配置"""
        with tempfile.TemporaryDirectory() as tmpdir:
            config = create_default_config(
                device_name="test-device",
                data_dir=tmpdir,
            )

            assert config.device.device_name == "test-device"
            assert config.device.device_type == "desktop"
            assert config.device.device_id is not None
            assert len(config.device.device_id) == 36  # UUID format

            assert config.storage.db_path == str(Path(tmpdir) / "foxgrow.db")
            assert config.network.berty_grpc_port == 9091

    def test_config_save_load(self):
        """测试配置保存和加载"""
        with tempfile.TemporaryDirectory() as tmpdir:
            config = create_default_config("test-save", data_dir=tmpdir)
            config_path = Path(tmpdir) / "test_config.yaml"

            from core.config import load_config, save_config

            save_config(config, str(config_path))

            loaded = load_config(str(config_path))
            assert loaded.device.device_name == "test-save"
            assert loaded.device.device_id == config.device.device_id

    def test_device_identity_model(self):
        """测试设备身份数据模型"""
        device = DeviceIdentity(
            device_id="test-001",
            device_name="My Mac",
            device_type="desktop",
        )
        assert device.device_id == "test-001"
        assert device.device_type == "desktop"
        assert device.berty_account_id is None


class TestAuthProtocol:
    """授权协议测试"""

    def test_create_auth_request(self):
        """测试创建授权请求"""
        from core.auth import AuthorizationProtocol

        secret = b"x" * 32  # 模拟 Ed25519 私钥
        protocol = AuthorizationProtocol("device-a", secret)

        request = protocol.create_auth_request(
            target_device="device-b",
            request_type="remote_control",
        )

        assert request.from_device == "device-a"
        assert request.to_device == "device-b"
        assert request.request_type == "remote_control"
        assert len(request.nonce) > 0

    def test_approve_and_activate(self):
        """测试完整授权流程：请求→批准→激活"""
        from core.auth import AuthorizationProtocol, AuthStatus

        secret_a = b"a" * 32
        secret_b = b"b" * 32

        # A设备发起请求
        protocol_a = AuthorizationProtocol("device-a", secret_a)
        request = protocol_a.create_auth_request("device-b")

        # B设备批准
        protocol_b = AuthorizationProtocol("device-b", secret_b)
        token = protocol_b.approve_request(request)

        assert token.status == AuthStatus.APPROVED
        assert token.issuer_device == "device-a"
        assert token.granter_device == "device-b"
        assert token.expires_at > time.time()

        # A设备激活会话
        protocol_a._active_tokens[token.token_id] = token
        activated = protocol_a.activate_session(token)

        assert activated
        assert token.status == AuthStatus.ACTIVE
        assert token.session_id is not None

    def test_token_expiry(self):
        """测试 token 过期"""
        from core.auth import AuthorizationProtocol, AuthStatus, AuthToken

        secret = b"t" * 32
        protocol = AuthorizationProtocol("device-a", secret)

        # 创建一个已过期的 token
        expired_token = AuthToken(
            token_id="expired-001",
            issuer_device="device-b",
            granter_device="device-a",
            status=AuthStatus.APPROVED,
            expires_at=time.time() - 10,  # 10 秒前过期
        )
        protocol._active_tokens["expired-001"] = expired_token

        result = protocol.activate_session(expired_token)
        assert not result
        assert expired_token.status == AuthStatus.EXPIRED

    def test_serialize_request(self):
        """测试授权请求序列化"""
        from core.auth import AuthorizationProtocol

        secret = b"s" * 32
        protocol = AuthorizationProtocol("device-a", secret)
        request = protocol.create_auth_request("device-b")

        data = protocol.serialize_request(request)
        assert isinstance(data, bytes)

        restored = protocol.deserialize_request(data)
        assert restored.request_id == request.request_id
        assert restored.from_device == "device-a"
        assert restored.to_device == "device-b"


class TestOTPToken:
    """一次性 token 测试"""

    def test_generate_token(self):
        from core.auth import OTPTokenGenerator

        token1 = OTPTokenGenerator.generate()
        token2 = OTPTokenGenerator.generate()

        assert len(token1) == 64  # 256 bits = 64 hex chars
        assert token1 != token2  # 每次应不同

    def test_hash_token(self):
        from core.auth import OTPTokenGenerator

        token = "deadbeef" * 8
        hashed = OTPTokenGenerator.hash_token(token)

        assert len(hashed) == 64  # SHA-256 hex digest
        assert OTPTokenGenerator.hash_token(token) == hashed  # 确定性


class TestDeviceIdentity:
    """设备身份管理测试"""

    @pytest.mark.asyncio
    async def test_create_identity(self):
        from core.identity import DeviceIdentityManager

        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = DeviceIdentityManager(tmpdir)
            device = await mgr.create_identity(
                device_name="Test Mac",
                device_type="desktop",
            )

            assert device.device_id is not None
            assert device.device_name == "Test Mac"
            assert device.device_type == "desktop"
            assert device.platform in ("darwin", "linux", "windows")

            # 确认文件已持久化
            identity_file = Path(tmpdir) / "device_identity.json"
            assert identity_file.exists()

    @pytest.mark.asyncio
    async def test_load_identity(self):
        from core.identity import DeviceIdentityManager

        with tempfile.TemporaryDirectory() as tmpdir:
            mgr1 = DeviceIdentityManager(tmpdir)
            device1 = await mgr1.create_identity(
                device_name="Device 1",
                device_type="laptop",
            )

            mgr2 = DeviceIdentityManager(tmpdir)
            device2 = await mgr2.load_identity()

            assert device2 is not None
            assert device2.device_id == device1.device_id
            assert device2.device_name == "Device 1"
            assert device2.device_type == "laptop"

    @pytest.mark.asyncio
    async def test_update_berty_mapping(self):
        from core.identity import DeviceIdentityManager

        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = DeviceIdentityManager(tmpdir)
            await mgr.create_identity("Test", "desktop")

            await mgr.update_berty_mapping(
                berty_account_id="berty-account-001",
                berty_peer_id="12D3KooW1234567890",
            )

            assert mgr.berty_account_id == "berty-account-001"
            assert mgr.berty_peer_id == "12D3KooW1234567890"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
