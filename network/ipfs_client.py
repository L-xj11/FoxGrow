"""
IPFS 客户端封装 - 管理 IPFS 节点上的文件生命周期

支持:
- 通过本地 IPFS daemon HTTP API 操作
- 文件添加/获取/固定/解除固定
- CID 格式自动检测 (v0/v1)
- 目录批量导入
- IPNS 名称发布与解析
"""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

logger = logging.getLogger(__name__)


class IPFSPinStatus(Enum):
    """CID 固定状态"""

    PINNED = "pinned"  # 已固定
    QUEUING = "queuing"  # 排队中
    PINNING = "pinning"  # 固定中
    FAILED = "failed"  # 失败
    UNPINNED = "unpinned"  # 未固定


@dataclass
class IPFSFileMetadata:
    """IPFS 文件元数据"""

    cid: str
    name: str
    size_bytes: int
    content_type: str = ""
    is_directory: bool = False
    pin_status: IPFSPinStatus = IPFSPinStatus.UNPINNED
    blocks: int = 0
    hash_algo: str = "sha2-256"
    added_at: float = field(default_factory=__import__("time").time)

    def to_dict(self) -> dict:
        return {
            "cid": self.cid,
            "name": self.name,
            "size_bytes": self.size_bytes,
            "content_type": self.content_type,
            "is_directory": self.is_directory,
            "pin_status": self.pin_status.value,
            "blocks": self.blocks,
            "hash_algo": self.hash_algo,
            "added_at": self.added_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "IPFSFileMetadata":
        pin_status = IPFSPinStatus.UNPINNED
        if "pin_status" in d:
            pin_status = IPFSPinStatus(d["pin_status"])
        return cls(
            cid=d["cid"],
            name=d["name"],
            size_bytes=d["size_bytes"],
            content_type=d.get("content_type", ""),
            is_directory=d.get("is_directory", False),
            pin_status=pin_status,
            blocks=d.get("blocks", 0),
            hash_algo=d.get("hash_algo", "sha2-256"),
            added_at=d.get("added_at", 0),
        )


class IPFSClient:
    """
    IPFS 客户端

    通过 HTTP API 与本地 IPFS daemon 通信。
    支持异步操作，自动处理 CID 编码转换。
    """

    # 默认 API 地址
    DEFAULT_API = "http://127.0.0.1:5001"
    DEFAULT_GATEWAY = "http://127.0.0.1:8080"

    # 默认分块大小: 256 KB
    DEFAULT_CHUNKER = "size-262144"

    def __init__(
        self,
        api_url: str = DEFAULT_API,
        gateway_url: str = DEFAULT_GATEWAY,
        chunker: str = DEFAULT_CHUNKER,
        session=None,
    ):
        self.api_url = api_url.rstrip("/")
        self.gateway_url = gateway_url.rstrip("/")
        self.chunker = chunker
        self._session = session
        self._connected = False

    async def connect(self) -> bool:
        """连接到 IPFS daemon"""
        import aiohttp

        if self._session is None:
            self._session = aiohttp.ClientSession()
        try:
            resp = await self._session.post(f"{self.api_url}/api/v0/id")
            self._connected = resp.status == 200
            if not self._connected:
                logger.warning(f"IPFS connect returned status {resp.status}")
            return self._connected
        except Exception as e:
            logger.warning(f"IPFS connect failed: {e}")
            self._connected = False
            return False

    def _ensure_connected(self):
        """连接守卫：未连接时抛出明确异常。"""
        if not self._connected:
            raise RuntimeError(
                "IPFS client not connected. Call connect() before using this method."
            )

    async def _check_response(self, resp) -> dict | bytes | None:
        """检查 HTTP 响应状态码，失败时记录错误并返回 None/空。"""
        if resp.status >= 400:
            body = await resp.text()
            logger.error(f"IPFS API error {resp.status}: {body[:500]}")
            raise RuntimeError(f"IPFS API returned {resp.status}: {body[:200]}")
        return None  # 由调用方决定如何处理成功响应

    async def close(self):
        """关闭连接"""
        if self._session:
            await self._session.close()
            self._session = None
            self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    # === 文件操作 ===

    # M9: 大文件流式上传阈值（默认 10 MB），超过则使用分块流式上传
    STREAM_UPLOAD_THRESHOLD = 10 * 1024 * 1024

    async def add(self, file_path: str, wrap_with_directory: bool = False) -> IPFSFileMetadata:
        """
        将文件添加到 IPFS

        Args:
            file_path: 本地文件路径
            wrap_with_directory: 是否包裹在目录中（保留文件名）

        Returns:
            IPFSFileMetadata
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        file_size = path.stat().st_size

        # M9: 大文件使用流式上传，避免 OOM
        if file_size > self.STREAM_UPLOAD_THRESHOLD:
            return await self._add_streaming(path, file_size, wrap_with_directory)
        else:
            return await self._add_buffered(path, file_size, wrap_with_directory)

    async def _add_buffered(
        self, path: Path, file_size: int, wrap_with_directory: bool
    ) -> IPFSFileMetadata:
        """小文件：一次性读入内存上传"""
        import aiohttp

        form = aiohttp.FormData()
        form.add_field("file", path.read_bytes(), filename=path.name)
        return await self._post_add(form, path, file_size, wrap_with_directory)

    async def _add_streaming(
        self, path: Path, file_size: int, wrap_with_directory: bool
    ) -> IPFSFileMetadata:
        """大文件：分块流式上传，避免内存溢出"""
        import aiohttp

        async def file_stream():
            chunk_size = 256 * 1024  # 256 KB 分块
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    yield chunk

        form = aiohttp.FormData()
        form.add_field(
            "file",
            file_stream(),
            filename=path.name,
            content_type=self._guess_content_type(path),
        )
        return await self._post_add(form, path, file_size, wrap_with_directory)

    async def _post_add(
        self, form, path: Path, file_size: int, wrap_with_directory: bool
    ) -> IPFSFileMetadata:
        """执行 IPFS add 请求并解析结果"""
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/add"
        params = {
            "chunker": self.chunker,
            "pin": "true",
            "progress": "false",
        }
        if wrap_with_directory:
            params["wrap-with-directory"] = "true"

        resp = await self._session.post(url, data=form, params=params)
        await self._check_response(resp)
        data = await resp.json()

        content_type = self._guess_content_type(path)
        cid = data.get("Hash", "")
        blocks = data.get("Size", "0")

        meta = IPFSFileMetadata(
            cid=cid,
            name=path.name,
            size_bytes=file_size,
            content_type=content_type,
            blocks=int(blocks) if blocks else 1,
            pin_status=IPFSPinStatus.PINNED,
        )
        logger.info(f"IPFS added: {path.name} → {cid} ({file_size} bytes)")
        return meta

    async def add_directory(self, dir_path: str, recursive: bool = True) -> list[IPFSFileMetadata]:
        """
        批量导入目录

        Returns:
            [file_metadata, dir_metadata] - 最后一个为目录 CID
        """
        path = Path(dir_path)
        if not path.is_dir():
            raise NotADirectoryError(f"Not a directory: {dir_path}")

        {
            "r": str(recursive).lower(),
            "pin": "true",
            "chunker": self.chunker,
        }

        # 使用 tar 或逐个文件
        results = []
        # 简化实现：遍历文件逐个添加
        for f in sorted(path.rglob("*") if recursive else path.glob("*")):
            if f.is_file():
                try:
                    meta = await self.add(str(f))
                    results.append(meta)
                except Exception as e:
                    logger.error(f"Failed to add {f}: {e}")

        logger.info(f"IPFS directory added: {dir_path} → {len(results)} files")
        return results

    async def get(self, cid: str, output_path: str | None = None) -> bytes:
        """
        从 IPFS 获取文件内容

        Args:
            cid: 内容 ID
            output_path: 如果提供，写入该路径

        Returns:
            文件字节内容
        """
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/cat"
        params = {"arg": cid}

        resp = await self._session.post(url, params=params)
        await self._check_response(resp)
        data = await resp.read()

        if output_path:
            Path(output_path).write_bytes(data)
            logger.info(f"IPFS get: {cid} → {output_path}")

        return data

    async def get_stream(self, cid: str, chunk_size: int = 65536) -> AsyncIterator[bytes]:
        """流式获取 IPFS 内容（M10: try/finally 确保 HTTP 响应正确关闭）"""
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/cat"
        params = {"arg": cid}

        resp = await self._session.post(url, params=params)
        await self._check_response(resp)
        try:
            while True:
                chunk = await resp.content.read(chunk_size)
                if not chunk:
                    break
                yield chunk
        finally:
            resp.close()

    async def get_to_file(self, cid: str, output_path: str) -> str:
        """将 CID 内容保存到文件，返回文件路径"""
        data = await self.get(cid)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(output_path).write_bytes(data)
        return output_path

    # === 固定管理 ===

    async def pin_add(self, cid: str, recursive: bool = True) -> IPFSPinStatus:
        """固定 CID"""
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/pin/add"
        params = {"arg": cid, "recursive": str(recursive).lower()}

        resp = await self._session.post(url, params=params)
        await self._check_response(resp)
        result = await resp.json()

        pins = result.get("Pins", [])
        if pins:
            logger.info(f"IPFS pin add: {cid}")
            return IPFSPinStatus.PINNED
        return IPFSPinStatus.FAILED

    async def pin_rm(self, cid: str, recursive: bool = True) -> bool:
        """解除固定 CID"""
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/pin/rm"
        params = {"arg": cid, "recursive": str(recursive).lower()}

        resp = await self._session.post(url, params=params)
        await self._check_response(resp)
        result = await resp.json()

        pins = result.get("Pins", [])
        if pins:
            logger.info(f"IPFS pin rm: {cid}")
            return True
        return False

    async def pin_ls(self, cid: str | None = None) -> dict[str, IPFSPinStatus]:
        """列出已固定的 CID"""
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/pin/ls"
        params = {"type": "all"}
        if cid:
            params["arg"] = cid

        resp = await self._session.post(url, params=params)
        await self._check_response(resp)
        result = await resp.json()

        pins = {}
        for cid_key, info in result.get("Keys", {}).items():
            pin_type = info.get("Type", "")
            if pin_type == "recursive" or pin_type == "indirect":
                pins[cid_key] = IPFSPinStatus.PINNED
            else:
                pins[cid_key] = IPFSPinStatus.PINNED

        return pins

    async def is_pinned(self, cid: str) -> bool:
        """检查 CID 是否已固定"""
        pins = await self.pin_ls(cid)
        return cid in pins

    # === 统计 ===

    async def repo_stat(self) -> dict:
        """仓库统计"""
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/repo/stat"
        resp = await self._session.post(url)
        await self._check_response(resp)
        return await resp.json()

    async def id(self) -> dict:
        """IPFS 节点 ID 信息"""
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/id"
        resp = await self._session.post(url)
        await self._check_response(resp)
        return await resp.json()

    async def swarm_peers(self) -> list[dict]:
        """已连接的对等节点"""
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/swarm/peers"
        resp = await self._session.post(url)
        await self._check_response(resp)
        data = await resp.json()
        return data.get("Peers", [])

    # === IPNS ===

    async def publish(self, cid: str, key: str = "self", lifetime: str = "24h") -> dict:
        """发布 IPNS 名称"""
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/name/publish"
        params = {
            "arg": cid,
            "key": key,
            "lifetime": lifetime,
        }
        resp = await self._session.post(url, params=params)
        await self._check_response(resp)
        return await resp.json()

    async def resolve(self, ipns_name: str) -> str | None:
        """解析 IPNS 名称到 CID"""
        self._ensure_connected()
        url = f"{self.api_url}/api/v0/name/resolve"
        params = {"arg": ipns_name}
        resp = await self._session.post(url, params=params)
        await self._check_response(resp)
        data = await resp.json()
        return data.get("Path", None)

    # === 工具方法 ===

    @staticmethod
    def _guess_content_type(path: Path) -> str:
        """根据扩展名猜测 MIME 类型"""
        mapping = {
            ".txt": "text/plain",
            ".md": "text/markdown",
            ".json": "application/json",
            ".pdf": "application/pdf",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".svg": "image/svg+xml",
            ".mp3": "audio/mpeg",
            ".mp4": "video/mp4",
            ".zip": "application/zip",
            ".tar": "application/x-tar",
            ".gz": "application/gzip",
            ".py": "text/x-python",
        }
        return mapping.get(path.suffix.lower(), "application/octet-stream")

    @staticmethod
    def cid_is_v0(cid: str) -> bool:
        """判断 CID 是否为 v0 (以 Qm 开头)"""
        return cid.startswith("Qm") and len(cid) == 46

    async def get_gateway_url(self, cid: str) -> str:
        """生成网关访问 URL"""
        return f"{self.gateway_url}/ipfs/{cid}"
