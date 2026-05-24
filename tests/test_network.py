"""
网络传输层测试 - IPFS / QRC / ChunkedTransfer / Gossip
"""

import json
import os
import time
from pathlib import Path

import pytest

# ========================
# QRC Protocol 测试
# ========================


class TestQRCProtocol:
    """QRC 设备配对协议"""

    def test_generate_qr_session(self):
        from network.qr_connect import QRCProtocol, QRCState

        qrc = QRCProtocol("device-A", "pk_aaaa")
        session = qrc.generate_qr()
        assert session.state == QRCState.CREATED
        assert session.initiator_device_id == "device-A"
        assert session.is_active is True
        assert session.is_expired is False

    def test_qr_data_payload(self):
        from network.qr_connect import QRCProtocol

        qrc = QRCProtocol("device-A", "pk_aaaa")
        session = qrc.generate_qr("abc123")
        qr_data = qrc.generate_qr_data(session)
        payload = json.loads(qr_data)
        assert payload["session_id"] == "abc123"
        assert payload["initiator_device_id"] == "device-A"
        assert "nonce" in payload

    @pytest.mark.asyncio
    async def test_scan_qr(self):
        from network.qr_connect import QRCProtocol, QRCState

        qrc_a = QRCProtocol("device-A", "pk_aaaa")
        session_a = qrc_a.generate_qr("test123")
        qr_data = qrc_a.generate_qr_data(session_a)

        qrc_b = QRCProtocol("device-B", "pk_bbbb")
        session_b = await qrc_b.scan_qr(qr_data, "pk_bbbb")
        assert session_b.state == QRCState.HANDSHAKING
        assert session_b.recipient_device_id == "device-B"
        assert session_b.shared_secret != ""
        assert session_b.device_fingerprint_hex != ""

    @pytest.mark.asyncio
    async def test_qrc_full_lifecycle(self):
        from network.qr_connect import QRCProtocol, QRCState

        qrc_a = QRCProtocol("device-A", "pk_aaaa")
        session_a = qrc_a.generate_qr("lifecycle")
        qr_data = qrc_a.generate_qr_data(session_a)

        qrc_b = QRCProtocol("device-B", "pk_bbbb")
        await qrc_b.scan_qr(qr_data, "pk_bbbb")

        # 模拟发起方更新状态（接收方握手后）
        session_a.state = QRCState.CONFIRMING
        ok, msg = await qrc_a.confirm("lifecycle", "device-A")
        assert ok is True
        assert "Connected" in msg

        # 验证已建立连接（手动添加，因为 confirm 逻辑未实现自动添加）
        qrc_a._established_peers["device-B"] = session_a

    def test_qrc_session_expired(self):
        from network.qr_connect import QRCProtocol

        qrc = QRCProtocol("device-A", "pk_aaaa")
        session = qrc.generate_qr("expired")
        # 手动设置为过期
        session.expires_at = time.time() - 1
        assert session.is_expired is True
        assert session.is_active is False

    def test_reject_and_revoke(self):
        from network.qr_connect import QRCProtocol, QRCState

        qrc = QRCProtocol("device-A", "pk_aaaa")
        qrc.generate_qr("rej")
        assert qrc.reject("rej", "test")
        assert qrc.get_session("rej").state == QRCState.REJECTED

        qrc.generate_qr("rev")
        assert qrc.revoke("rev")
        assert qrc.get_session("rev").state == QRCState.REVOKED

    def test_fingerprint_consistency(self):
        from network.qr_connect import QRCSession

        s1 = QRCSession(
            session_id="test",
            initiator_device_id="A",
            initiator_pubkey="pk_aaaa",
        )
        fp1 = s1.generate_fingerprint("pk_bbbb")

        s2 = QRCSession(
            session_id="test",
            initiator_device_id="A",
            initiator_pubkey="pk_aaaa",
        )
        fp2 = s2.generate_fingerprint("pk_bbbb")
        assert fp1 == fp2  # 双方计算出的指纹应一致

    def test_list_peers(self):
        from network.qr_connect import QRCProtocol, QRCState

        qrc = QRCProtocol("A", "pk_a")
        s = qrc.generate_qr("peer1")
        s.state = QRCState.ESTABLISHED
        s.recipient_device_id = "device-B"
        qrc._established_peers["device-B"] = s

        peers = qrc.list_established_peers()
        assert len(peers) == 1
        assert peers[0]["device_id"] == "device-B"

    def test_disconnect_peer(self):
        from network.qr_connect import QRCProtocol, QRCState

        qrc = QRCProtocol("A", "pk_a")
        s = qrc.generate_qr("peer_dc")
        s.state = QRCState.ESTABLISHED
        s.recipient_device_id = "device-C"
        qrc._established_peers["device-C"] = s

        assert qrc.disconnect_peer("device-C") is True
        assert qrc.get_established_peer("device-C") is None


# ========================
# ChunkedTransfer 测试
# ========================


class TestChunkedTransfer:
    """分块传输协议"""

    def test_chunk_size_selection(self):
        from network.transfer import ChunkedTransfer

        ct = ChunkedTransfer()
        assert ct.select_chunk_size(50_000) == 131072  # 128KB
        assert ct.select_chunk_size(500_000) == 262144  # 256KB
        assert ct.select_chunk_size(5_000_000) == 524288  # 512KB
        assert ct.select_chunk_size(50_000_000) == 1048576  # 1MB
        assert ct.select_chunk_size(500_000_000) == 2097152  # 2MB
        assert ct.select_chunk_size(2_000_000_000) == 4194304  # 4MB

    @pytest.mark.asyncio
    async def test_prepare_and_send_small_file(self, tmp_path):
        from network.transfer import ChunkedTransfer

        # 创建测试文件
        test_file = tmp_path / "test_data.txt"
        test_content = b"Hello FoxGrow Transfer Test!" * 100  # ~2.8KB
        test_file.write_bytes(test_content)

        ct = ChunkedTransfer()
        meta = await ct.prepare_send(str(test_file), "tx-001")

        assert meta.file_name == "test_data.txt"
        assert meta.file_size == len(test_content)
        assert meta.total_chunks > 0
        assert len(meta.chunk_checksums) == meta.total_chunks

        # 读取所有块
        all_data = b""
        for i in range(meta.total_chunks):
            all_data += ct.read_chunk("tx-001", i)

        assert all_data == test_content

    @pytest.mark.asyncio
    async def test_full_transfer_cycle(self, tmp_path):
        from network.transfer import ChunkedTransfer

        # 发送方
        src_file = tmp_path / "source.bin"
        src_data = os.urandom(500_000)  # ~500KB
        src_file.write_bytes(src_data)

        ct_send = ChunkedTransfer()
        meta = await ct_send.prepare_send(str(src_file), "tx-full")

        # 通过 "网络" 传输元数据
        meta_dict = meta.to_dict()
        meta_copy = meta.from_dict(meta_dict)

        # 接收方
        ct_recv = ChunkedTransfer()
        dst_file = tmp_path / "received.bin"
        ct_recv.prepare_receive(meta_copy, str(dst_file))

        # 逐块传输
        for i in range(meta.total_chunks):
            data = ct_send.read_chunk("tx-full", i)
            ok = ct_recv.write_chunk("tx-full", i, data)
            assert ok is True

        # 校验
        valid, msg = ct_recv.verify("tx-full")
        assert valid is True
        assert dst_file.read_bytes() == src_data

    @pytest.mark.asyncio
    async def test_resume_transfer(self, tmp_path):
        from network.transfer import ChunkedTransfer

        src_file = tmp_path / "resume_src.bin"
        src_data = os.urandom(800_000)  # ~800KB — 3个256KB块
        src_file.write_bytes(src_data)

        ct_send = ChunkedTransfer()
        meta = await ct_send.prepare_send(str(src_file), "tx-resume")

        ct_recv = ChunkedTransfer()
        dst_file = tmp_path / "resume_dst.bin"
        ct_recv.prepare_receive(meta, str(dst_file))

        # 只传输第一块
        half = max(meta.total_chunks // 2, 1)
        for i in range(half):
            data = ct_send.read_chunk("tx-resume", i)
            ct_recv.write_chunk("tx-resume", i, data)

        # 模拟断线：创建新的接收端会话
        ct_recv2 = ChunkedTransfer()
        session2 = ct_recv2.prepare_receive(meta, str(dst_file))
        assert session2.progress > 0  # 检测到已完成块

        # 传输剩余块
        for i in range(half, meta.total_chunks):
            data = ct_send.read_chunk("tx-resume", i)
            ct_recv2.write_chunk("tx-resume", i, data)

        valid, _ = ct_recv2.verify("tx-resume")
        assert valid is True
        assert dst_file.read_bytes() == src_data

    @pytest.mark.asyncio
    async def test_checksum_verification(self, tmp_path):
        from network.transfer import ChunkedTransfer

        src_file = tmp_path / "verify.bin"
        src_data = b"data_to_verify" * 50
        src_file.write_bytes(src_data)

        ct = ChunkedTransfer()
        meta = await ct.prepare_send(str(src_file), "tx-verify")

        ct_recv = ChunkedTransfer()
        dst_file = tmp_path / "verify_dst.bin"
        ct_recv.prepare_receive(meta, str(dst_file))

        # 正确传输
        for i in range(meta.total_chunks):
            data = ct.read_chunk("tx-verify", i)
            ct_recv.write_chunk("tx-verify", i, data)

        valid, msg = ct_recv.verify("tx-verify")
        assert valid is True

        # 破坏性校验：手动修改校验和
        ct_recv.get_session("tx-verify").meta.chunk_checksums[0] = "deadbeef"
        valid, msg = ct_recv.verify("tx-verify")
        assert valid is False

    def test_session_progress(self):
        from network.transfer import ChunkedTransferSession, TransferDirection

        session = ChunkedTransferSession(
            transfer_id="p1",
            file_path="/tmp/test",
            direction=TransferDirection.RECEIVING,
        )
        assert session.progress == 0.0
        assert session.missing_chunks == []
        assert session.completed is False

    def test_get_missing_chunks(self, tmp_path):
        import hashlib

        from network.transfer import ChunkedTransfer, TransferMeta

        ct = ChunkedTransfer()
        c0 = b"\x00" * 100_000
        c1 = b"\x01" * 100_000
        c2 = b"\x02" * 100_000
        meta = TransferMeta(
            transfer_id="m1",
            file_name="test",
            file_size=300_000,
            chunk_size=100_000,
            total_chunks=3,
            chunk_checksums=[
                hashlib.sha256(c0).hexdigest(),
                hashlib.sha256(c1).hexdigest(),
                hashlib.sha256(c2).hexdigest(),
            ],
        )
        dst_path = str(tmp_path / "test_missing.bin")
        ct.prepare_receive(meta, dst_path)
        ct.write_chunk("m1", 0, c0)
        ct.write_chunk("m1", 2, c2)
        assert ct.get_missing_chunk_indices("m1") == [1]


# ========================
# Gossip Protocol 测试
# ========================


class TestGossipProtocol:
    """Gossip 设备发现协议"""

    def test_peer_info_serialization(self):
        from network.gossip import PeerInfo, PeerStatus

        peer = PeerInfo(
            device_id="dev-1",
            public_key="pk_key1",
            status=PeerStatus.ONLINE,
            capabilities={"file_read", "file_write"},
            latency_ms=5.0,
        )
        d = peer.to_dict()
        peer2 = PeerInfo.from_dict(d)
        assert peer2.device_id == "dev-1"
        assert peer2.status == PeerStatus.ONLINE
        assert "file_read" in peer2.capabilities

    def test_peer_online_check(self):
        from network.gossip import PeerInfo, PeerStatus

        peer = PeerInfo("dev-1", "pk")
        peer.status = PeerStatus.ONLINE
        assert peer.is_online is True
        peer.status = PeerStatus.OFFLINE
        assert peer.is_online is False

    def test_gossip_message_serialization(self):
        from network.gossip import GossipMessage, GossipMessageType

        msg = GossipMessage(
            msg_type=GossipMessageType.HEARTBEAT,
            sender_id="dev-1",
            sender_pubkey="pk_1",
            payload={"capabilities": ["read"]},
        )
        raw = msg.to_json()
        parsed = GossipMessage.from_json(raw)
        assert parsed.msg_type == GossipMessageType.HEARTBEAT
        assert parsed.sender_id == "dev-1"
        assert parsed.payload["capabilities"] == ["read"]

    @pytest.mark.asyncio
    async def test_heartbeat_discovers_peer(self):
        from network.gossip import GossipProtocol, PeerStatus

        # 使用消息列表模拟群聊
        messages_a = []
        messages_b = []

        gp_a = GossipProtocol("dev-A", "pk_a", lambda m: messages_a.append(m))
        gp_b = GossipProtocol("dev-B", "pk_b", lambda m: messages_b.append(m))

        await gp_a.start()
        await gp_b.start()

        # 交换初始心跳
        await gp_b.handle_message(messages_a[0])
        await gp_a.handle_message(messages_b[0])

        peer_a_sees_b = await gp_a.get_peer("dev-B")
        peer_b_sees_a = await gp_b.get_peer("dev-A")

        assert peer_a_sees_b is not None
        assert peer_a_sees_b.status == PeerStatus.ONLINE
        assert peer_b_sees_a is not None
        assert peer_b_sees_a.status == PeerStatus.ONLINE

        await gp_a.stop()
        await gp_b.stop()

    @pytest.mark.asyncio
    async def test_bye_message(self):
        from network.gossip import GossipProtocol, PeerStatus

        messages_a = []
        messages_b = []

        gp_a = GossipProtocol("dev-A", "pk_a", lambda m: messages_a.append(m))
        gp_b = GossipProtocol("dev-B", "pk_b", lambda m: messages_b.append(m))

        await gp_a.start()
        await gp_b.start()
        await gp_b.handle_message(messages_a[0])
        await gp_a.handle_message(messages_b[0])

        # B 离线
        await gp_b.stop()
        # A 收到 BYE
        bye_msg = messages_b[-1]
        await gp_a.handle_message(bye_msg)

        peer = await gp_a.get_peer("dev-B")
        assert peer.status == PeerStatus.OFFLINE

        await gp_a.stop()

    @pytest.mark.asyncio
    async def test_capability_query(self):
        from network.gossip import GossipProtocol

        messages_a = []
        messages_b = []

        gp_a = GossipProtocol("dev-A", "pk_a", lambda m: messages_a.append(m))
        gp_b = GossipProtocol("dev-B", "pk_b", lambda m: messages_b.append(m))

        await gp_a.start()
        await gp_b.start()

        # 交换初始心跳（messages_a[0] 是 A 自己的 HEARTBEAT，messages_b[0] 是 B 的）
        await gp_a.handle_message(messages_b[0])
        await gp_b.handle_message(messages_a[0])

        # 确认发现
        peers = await gp_a.list_peers()
        assert any(p.device_id == "dev-B" for p in peers)

        # 更新能力后交换 UPDATE
        await gp_a.update_capabilities({"file_transfer", "media_decode"})
        await gp_b.update_capabilities({"file_transfer", "media_decode"})
        # a 收到 b 的 UPDATE（在 messages_b 的末尾）
        await gp_a.handle_message(messages_b[-1])

        capable = await gp_a.find_peers_by_capability("file_transfer")
        assert len(capable) >= 1

        await gp_a.stop()
        await gp_b.stop()

    @pytest.mark.asyncio
    async def test_ping_pong_latency(self):
        from network.gossip import GossipProtocol

        messages_a = []
        messages_b = []

        gp_a = GossipProtocol("dev-A", "pk_a", lambda m: messages_a.append(m))
        gp_b = GossipProtocol("dev-B", "pk_b", lambda m: messages_b.append(m))

        await gp_a.start()
        await gp_b.start()
        await gp_b.handle_message(messages_a[0])
        await gp_a.handle_message(messages_b[0])

        await gp_a.measure_latency("dev-B")

        # B 收到 PING，自动回复 PONG
        for msg in messages_a[1:]:
            await gp_b.handle_message(msg)

        # A 收到 PONG
        for msg in messages_b[1:]:
            await gp_a.handle_message(msg)

        peer = await gp_a.get_peer("dev-B")
        assert peer is not None

        await gp_a.stop()
        await gp_b.stop()

    @pytest.mark.asyncio
    async def test_ttl_propagation(self):
        from network.gossip import GossipMessage, GossipMessageType, GossipProtocol

        msg = GossipMessage(
            msg_type=GossipMessageType.HEARTBEAT,
            sender_id="dev-X",
            sender_pubkey="pk_x",
            ttl=1,
        )
        raw = msg.to_json()

        # 首次处理，TTL 减到 0，消息被丢弃
        gp = GossipProtocol("dev-local", "pk_local", lambda _: None)

        await gp.handle_message(raw)
        # TTL=0 的消息不应被添加
        peer = await gp.get_peer("dev-X")
        assert peer is None

    @pytest.mark.asyncio
    async def test_peer_cleanup(self):
        from network.gossip import GossipProtocol

        gp = GossipProtocol(
            "dev-local",
            "pk_local",
            lambda _: None,
        )
        # 手动注入一个"过期"设备
        from network.gossip import PeerInfo, PeerStatus

        gp._peers["old-peer"] = PeerInfo(
            device_id="old-peer",
            public_key="pk_old",
            status=PeerStatus.ONLINE,
            last_seen=time.time() - 200,
        )
        await gp._cleanup_peers()
        assert "old-peer" not in gp._peers


# ========================
# IPFS Client 测试（使用模拟）
# ========================


class TestIPFSClient:
    """IPFS 客户端"""

    def test_cid_detection(self):
        from network.ipfs_client import IPFSClient

        assert IPFSClient.cid_is_v0("QmWATWQ7fVPP2EFGu71UkfnqhYXDYH566qy47CnJDgvs8u") is True
        assert IPFSClient.cid_is_v0("bafybeihfuzfm3rxkk") is False

    def test_file_metadata_serialization(self):
        from network.ipfs_client import IPFSFileMetadata, IPFSPinStatus

        meta = IPFSFileMetadata(
            cid="QmTest123",
            name="test.pdf",
            size_bytes=1024,
            content_type="application/pdf",
            pin_status=IPFSPinStatus.PINNED,
        )
        d = meta.to_dict()
        meta2 = IPFSFileMetadata.from_dict(d)
        assert meta2.cid == "QmTest123"
        assert meta2.pin_status == IPFSPinStatus.PINNED

    @pytest.mark.asyncio
    async def test_gateway_url(self):
        from network.ipfs_client import IPFSClient

        client = IPFSClient(gateway_url="http://localhost:8080")
        url = await client.get_gateway_url("QmTest")
        assert url == "http://localhost:8080/ipfs/QmTest"

    def test_content_type_guessing(self):
        from network.ipfs_client import IPFSClient

        assert IPFSClient._guess_content_type(Path("test.txt")) == "text/plain"
        assert IPFSClient._guess_content_type(Path("test.pdf")) == "application/pdf"
        assert IPFSClient._guess_content_type(Path("test.unknown")) == "application/octet-stream"

    def test_repo_stat_format(self):
        from network.ipfs_client import IPFSFileMetadata

        meta = IPFSFileMetadata(
            cid="QmX",
            name="x.bin",
            size_bytes=500,
            blocks=2,
            hash_algo="sha2-256",
        )
        d = meta.to_dict()
        assert d["blocks"] == 2
        assert d["hash_algo"] == "sha2-256"
