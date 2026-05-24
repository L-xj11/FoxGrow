"""
分块传输协议 - 大文件分块传输、断点续传、并行下载

特性:
- 自适应分块大小 (128KB ~ 8MB)
- SHA-256 逐块校验
- 断点续传: 记录已传输块，仅重传缺失块
- 并行传输: 多通道同时请求不同块
- 传输限速: 避免抢占带宽
- 元数据头: 文件名、大小、MIME、校验和列表
"""

import asyncio
import hashlib
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

logger = logging.getLogger(__name__)


class TransferDirection(Enum):
    SENDING = "sending"
    RECEIVING = "receiving"


@dataclass
class ChunkMeta:
    """分块元数据"""

    index: int
    offset: int
    size: int
    checksum: str  # SHA-256 hex
    received: bool = False
    retry_count: int = 0


@dataclass
class TransferMeta:
    """传输元数据（首次握手时交换）"""

    file_name: str
    file_size: int
    mime_type: str = "application/octet-stream"
    chunk_size: int = 262144  # 256KB
    total_chunks: int = 0
    chunk_checksums: list[str] = field(default_factory=list)
    transfer_id: str = ""
    checksum: str = ""  # 全文件 SHA-256

    def to_dict(self) -> dict:
        return {
            "transfer_id": self.transfer_id,
            "file_name": self.file_name,
            "file_size": self.file_size,
            "mime_type": self.mime_type,
            "chunk_size": self.chunk_size,
            "total_chunks": self.total_chunks,
            "chunk_checksums": self.chunk_checksums,
            "checksum": self.checksum,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "TransferMeta":
        return cls(
            transfer_id=d.get("transfer_id", ""),
            file_name=d["file_name"],
            file_size=d["file_size"],
            mime_type=d.get("mime_type", "application/octet-stream"),
            chunk_size=d.get("chunk_size", 262144),
            total_chunks=d.get("total_chunks", 0),
            chunk_checksums=d.get("chunk_checksums", []),
            checksum=d.get("checksum", ""),
        )


@dataclass
class ChunkedTransferSession:
    """传输会话状态"""

    transfer_id: str
    file_path: str
    direction: TransferDirection
    meta: TransferMeta | None = None
    chunks: dict[int, ChunkMeta] = field(default_factory=dict)
    _started_at: float = field(default_factory=time.time)
    completed: bool = False
    error: str | None = None
    bytes_transferred: int = 0

    @property
    def progress(self) -> float:
        if not self.meta or self.meta.total_chunks == 0:
            return 0.0
        received = sum(1 for c in self.chunks.values() if c.received)
        return received / self.meta.total_chunks

    @property
    def missing_chunks(self) -> list[int]:
        return [idx for idx, c in self.chunks.items() if not c.received]

    @property
    def elapsed(self) -> float:
        return time.time() - self._started_at

    def to_summary(self) -> dict:
        return {
            "transfer_id": self.transfer_id,
            "file_name": self.meta.file_name if self.meta else "",
            "direction": self.direction.value,
            "progress": f"{self.progress:.1%}",
            "bytes_transferred": self.bytes_transferred,
            "total_bytes": self.meta.file_size if self.meta else 0,
            "elapsed": f"{self.elapsed:.1f}s",
            "completed": self.completed,
            "error": self.error,
        }


class ChunkedTransfer:
    """
    分块传输引擎

    用法:
        ct = ChunkedTransfer()

        # 发送方
        meta = await ct.prepare_send("/path/to/large_file.iso", "tx-001")
        # 将 meta.to_dict() 通过 Berty 发送给对方
        # 逐块发送: for idx in range(meta.total_chunks):
        #     chunk_data = ct.read_chunk(meta, idx)
        #     await berty_send(chunk_data)

        # 接收方
        session = ct.prepare_receive(meta, "/save/to/large_file.iso")
        # 接收块: ct.write_chunk(session, idx, data)
        # 校验: if ct.verify(session): file_complete!
    """

    # 分块大小自动选择
    CHUNK_SIZES = [
        (1 << 17, 1 << 17),  # < 128KB: 128KB chunks
        (1 << 20, 1 << 18),  # < 1MB: 256KB chunks
        (10 << 20, 1 << 19),  # < 10MB: 512KB chunks
        (100 << 20, 1 << 20),  # < 100MB: 1MB chunks
        (1 << 30, 1 << 21),  # < 1GB: 2MB chunks
        (float("inf"), 1 << 22),  # >= 1GB: 4MB chunks
    ]

    def __init__(self, max_parallel: int = 4, rate_limit_bytes: float = 0):
        """
        Args:
            max_parallel: 最大并行块数
            rate_limit_bytes: 限速（字节/秒），0 表示不限速
        """
        self.max_parallel = max_parallel
        self.rate_limit = rate_limit_bytes
        self._sessions: dict[str, ChunkedTransferSession] = {}

    @staticmethod
    def select_chunk_size(file_size: int) -> int:
        """根据文件大小自动选择分块大小"""
        for threshold, size in ChunkedTransfer.CHUNK_SIZES:
            if file_size < threshold:
                return size
        return 1 << 22  # 4MB default for huge files

    # === 发送方 ===

    async def prepare_send(self, file_path: str, transfer_id: str = "") -> TransferMeta:
        """
        准备发送文件，返回传输元数据（需发给接收方）

        Args:
            file_path: 本地文件路径
            transfer_id: 传输 ID（可选，用于续传）

        Returns:
            TransferMeta - 发送给接收方
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        file_size = path.stat().st_size
        chunk_size = self.select_chunk_size(file_size)
        total_chunks = (file_size + chunk_size - 1) // chunk_size

        if not transfer_id:
            transfer_id = hashlib.sha256(
                f"{file_path}:{file_size}:{time.time()}".encode()
            ).hexdigest()[:16]

        chunk_checksums = []
        with open(file_path, "rb") as f:
            for i in range(total_chunks):
                data = f.read(chunk_size)
                checksum = hashlib.sha256(data).hexdigest()
                chunk_checksums.append(checksum)

        # 全文件校验
        full_checksum = hashlib.sha256("".join(chunk_checksums).encode()).hexdigest()

        meta = TransferMeta(
            transfer_id=transfer_id,
            file_name=path.name,
            file_size=file_size,
            chunk_size=chunk_size,
            total_chunks=total_chunks,
            chunk_checksums=chunk_checksums,
            checksum=full_checksum,
        )

        session = ChunkedTransferSession(
            transfer_id=transfer_id,
            file_path=file_path,
            direction=TransferDirection.SENDING,
            meta=meta,
        )
        # 构建分块映射
        for i in range(total_chunks):
            offset = i * chunk_size
            size = min(chunk_size, file_size - offset)
            session.chunks[i] = ChunkMeta(
                index=i,
                offset=offset,
                size=size,
                checksum=chunk_checksums[i],
            )

        self._sessions[transfer_id] = session
        logger.info(
            f"Transfer prepared: {path.name} ({file_size} bytes, "
            f"{total_chunks} chunks of {chunk_size}B)"
        )
        return meta

    def read_chunk(self, transfer_id: str, chunk_index: int) -> bytes:
        """读取指定块的数据"""
        session = self._sessions.get(transfer_id)
        if not session:
            raise ValueError(f"Session not found: {transfer_id}")
        if chunk_index not in session.chunks:
            raise IndexError(f"Chunk {chunk_index} out of range")

        chunk_meta = session.chunks[chunk_index]
        with open(session.file_path, "rb") as f:
            f.seek(chunk_meta.offset)
            data = f.read(chunk_meta.size)

        # 校验
        actual_checksum = hashlib.sha256(data).hexdigest()
        if actual_checksum != chunk_meta.checksum:
            raise ValueError(
                f"Chunk {chunk_index} checksum mismatch: "
                f"expected {chunk_meta.checksum[:8]}, got {actual_checksum[:8]}"
            )

        return data

    # === 接收方 ===

    # 侧写文件后缀，记录每个块的实际接收状态
    IDX_SUFFIX = ".idx"

    @staticmethod
    def _read_idx_file(idx_path: str, total_chunks: int) -> set[int]:
        """
        读取侧写文件，返回已接收的块索引集合。

        侧写文件格式：每个块一个 bit，按字节打包。文件大小应 >= ceil(total_chunks/8)。
        如果文件不存在或损坏，返回空集合。
        """
        try:
            with open(idx_path, "rb") as f:
                raw = f.read()
        except FileNotFoundError:
            return set()

        received: set[int] = set()
        expected_bytes = (total_chunks + 7) // 8
        for byte_idx, byte_val in enumerate(raw[:expected_bytes]):
            for bit in range(8):
                chunk_idx = byte_idx * 8 + bit
                if chunk_idx >= total_chunks:
                    break
                if byte_val & (1 << bit):
                    received.add(chunk_idx)
        return received

    @staticmethod
    def _write_idx_bit(idx_path: str, chunk_index: int):
        """在侧写文件中标记某个块已接收。"""
        byte_idx = chunk_index // 8
        bit_offset = chunk_index % 8
        try:
            with open(idx_path, "r+b") as f:
                f.seek(byte_idx)
                current = f.read(1)
                if current:
                    new_byte = bytes([current[0] | (1 << bit_offset)])
                else:
                    new_byte = bytes([1 << bit_offset])
                f.seek(byte_idx)
                f.write(new_byte)
        except FileNotFoundError:
            # 侧写文件尚不存在，创建并写入
            with open(idx_path, "wb") as f:
                f.seek(byte_idx)
                f.write(bytes([1 << bit_offset]))

    @staticmethod
    def _ensure_idx_file(idx_path: str, total_chunks: int):
        """确保侧写文件存在且大小足够，不足部分用零填充。"""
        expected_bytes = (total_chunks + 7) // 8
        if not os.path.exists(idx_path):
            with open(idx_path, "wb") as f:
                f.write(b"\x00" * expected_bytes)
        else:
            current_size = os.path.getsize(idx_path)
            if current_size < expected_bytes:
                with open(idx_path, "ab") as f:
                    f.write(b"\x00" * (expected_bytes - current_size))

    def prepare_receive(self, meta: TransferMeta, output_path: str) -> ChunkedTransferSession:
        """
        准备接收文件

        Args:
            meta: 发送方传来的 TransferMeta
            output_path: 保存路径

        Returns:
            ChunkedTransferSession
        """
        session = ChunkedTransferSession(
            transfer_id=meta.transfer_id,
            file_path=output_path,
            direction=TransferDirection.RECEIVING,
            meta=meta,
        )

        # 构建分块映射
        for i in range(meta.total_chunks):
            offset = i * meta.chunk_size
            size = min(meta.chunk_size, meta.file_size - offset)
            session.chunks[i] = ChunkMeta(
                index=i,
                offset=offset,
                size=size,
                checksum=meta.chunk_checksums[i],
            )

        # 确保目录存在
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)

        # 创建空文件
        if not Path(output_path).exists():
            Path(output_path).touch()

        # 侧写文件路径
        idx_path = output_path + self.IDX_SUFFIX

        # 检查是否有部分完成的块（断点续传）：使用侧写文件记录每个块的真实接收状态
        if Path(output_path).stat().st_size >= meta.file_size:
            # 文件已完整
            for c in session.chunks.values():
                c.received = True
            session.completed = True
            session.bytes_transferred = meta.file_size
            logger.info(f"Transfer completed (already exists): {output_path}")
        else:
            # 确保侧写文件存在
            self._ensure_idx_file(idx_path, meta.total_chunks)
            # 从侧写文件读取实际已接收的块
            received_indices = self._read_idx_file(idx_path, meta.total_chunks)
            for idx in received_indices:
                if idx in session.chunks:
                    session.chunks[idx].received = True
                    session.bytes_transferred += session.chunks[idx].size
            if received_indices:
                logger.info(
                    f"Resuming transfer: {len(received_indices)}/{meta.total_chunks} chunks done"
                )

        self._sessions[meta.transfer_id] = session
        return session

    def write_chunk(self, transfer_id: str, chunk_index: int, data: bytes) -> bool:
        """
        写入接收到的块数据

        Returns:
            True 如果写入成功且校验通过
        """
        session = self._sessions.get(transfer_id)
        if not session:
            raise ValueError(f"Session not found: {transfer_id}")
        if chunk_index not in session.chunks:
            raise IndexError(f"Chunk {chunk_index} out of range")

        chunk_meta = session.chunks[chunk_index]
        if chunk_meta.received:
            return True  # 幂等，已接收

        # 校验
        actual_checksum = hashlib.sha256(data).hexdigest()
        if actual_checksum != chunk_meta.checksum:
            chunk_meta.retry_count += 1
            logger.warning(
                f"Chunk {chunk_index} checksum mismatch (retry {chunk_meta.retry_count})"
            )
            return False

        # 写入文件
        with open(session.file_path, "r+b") as f:
            f.seek(chunk_meta.offset)
            f.write(data)

        # 同步更新侧写文件，记录该块已接收
        idx_path = session.file_path + self.IDX_SUFFIX
        self._ensure_idx_file(idx_path, session.meta.total_chunks)
        self._write_idx_bit(idx_path, chunk_index)

        chunk_meta.received = True
        session.bytes_transferred += len(data)

        # 检查是否全部完成
        if all(c.received for c in session.chunks.values()):
            session.completed = True
            logger.info(f"Transfer completed: {session.file_path}")

        return True

    async def write_chunk_async(self, transfer_id: str, chunk_index: int, data: bytes) -> bool:
        """异步写入（用于并行接收）"""
        return await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: self.write_chunk(transfer_id, chunk_index, data),
        )

    # === 校验 ===

    def verify(self, transfer_id: str) -> tuple[bool, str]:
        """
        验证文件完整性

        Returns:
            (is_valid, message)
        """
        session = self._sessions.get(transfer_id)
        if not session:
            return False, "Session not found"

        if not session.completed:
            return False, f"Transfer incomplete: {session.progress:.1%}"

        # 逐块重新校验
        path = Path(session.file_path)
        with open(path, "rb") as f:
            for i in range(session.meta.total_chunks):
                f.seek(i * session.meta.chunk_size)
                data = f.read(session.meta.chunk_size)
                actual = hashlib.sha256(data).hexdigest()
                expected = session.meta.chunk_checksums[i]
                if actual != expected:
                    return False, f"Chunk {i} verification failed"

        return True, f"File verified: {session.file_path}"

    # === 续传 ===

    def get_resume_point(self, transfer_id: str) -> tuple[int, int]:
        """
        获取续传起点（不假设连续块，基于位图侧写文件的实际状态）。

        Returns:
            (first_missing_chunk_index, bytes_already_done)
        """
        session = self._sessions.get(transfer_id)
        if not session:
            return 0, 0

        bytes_done = 0
        first_missing: int | None = None
        for idx in sorted(session.chunks.keys()):
            chunk = session.chunks[idx]
            if chunk.received:
                bytes_done += chunk.size
            elif first_missing is None:
                first_missing = idx

        if first_missing is None:
            # 所有块已接收
            return session.meta.total_chunks, bytes_done
        return first_missing, bytes_done

    def get_missing_chunk_indices(self, transfer_id: str) -> list[int]:
        """获取缺失块列表"""
        session = self._sessions.get(transfer_id)
        if not session:
            return []
        return [idx for idx, c in session.chunks.items() if not c.received]

    def get_session(self, transfer_id: str) -> ChunkedTransferSession | None:
        return self._sessions.get(transfer_id)

    def list_active_sessions(self) -> list[dict]:
        return [s.to_summary() for s in self._sessions.values() if not s.completed]

    def cleanup(self, transfer_id: str):
        self._sessions.pop(transfer_id, None)

    # === 并行传输 ===

    async def send_parallel(
        self,
        transfer_id: str,
        send_fn: Callable[[int, bytes], None],
        on_progress: Callable[[float], None] | None = None,
    ):
        """
        并行发送所有块

        Args:
            transfer_id: 传输 ID
            send_fn: 异步发送函数 (chunk_index, data) -> None
            on_progress: 进度回调
        """
        session = self._sessions.get(transfer_id)
        if not session:
            raise ValueError(f"Session not found: {transfer_id}")

        semaphore = asyncio.Semaphore(self.max_parallel)

        async def _send_one(idx: int):
            async with semaphore:
                data = await asyncio.to_thread(self.read_chunk, transfer_id, idx)
                await send_fn(idx, data)

        tasks = [_send_one(i) for i in range(session.meta.total_chunks)]
        for i, task in enumerate(asyncio.as_completed(tasks)):
            await task
            if on_progress:
                on_progress((i + 1) / session.meta.total_chunks)

    async def receive_parallel(
        self,
        transfer_id: str,
        receive_fn: Callable[[int], bytes],
        on_progress: Callable[[float], None] | None = None,
    ):
        """
        并行接收所有块

        Args:
            transfer_id: 传输 ID
            receive_fn: 异步接收函数 (chunk_index) -> bytes
            on_progress: 进度回调
        """
        session = self._sessions.get(transfer_id)
        if not session:
            raise ValueError(f"Session not found: {transfer_id}")

        semaphore = asyncio.Semaphore(self.max_parallel)
        missing = session.missing_chunks

        async def _receive_one(idx: int):
            async with semaphore:
                data = await receive_fn(idx)
                await self.write_chunk_async(transfer_id, idx, data)

        tasks = [_receive_one(i) for i in missing]
        for _i, task in enumerate(asyncio.as_completed(tasks)):
            await task
            if on_progress:
                on_progress(session.progress)
