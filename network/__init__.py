"""
FoxGrow 网络传输层 - IPFS 文件分发、QRC 设备配对、分块传输协议

本层职责:
- IPFS 节点管理：添加/获取/固定/解固定 CID
- QRC (Quick Remote Connect)：扫码设备配对，基于 Berty 通道交换密钥
- ChunkedTransfer：大文件分块传输，支持断点续传、校验、并行下载
- GossipProtocol：设备发现与状态同步（基于 Berty 群聊广播）
"""

from .gossip import GossipProtocol, PeerInfo, PeerStatus
from .ipfs_client import IPFSClient, IPFSFileMetadata, IPFSPinStatus
from .qr_connect import QRCProtocol, QRCSession, QRCState
from .transfer import ChunkedTransfer, ChunkedTransferSession, TransferDirection

__all__ = [
    # IPFS
    "IPFSClient",
    "IPFSFileMetadata",
    "IPFSPinStatus",
    # QRC
    "QRCProtocol",
    "QRCSession",
    "QRCState",
    # Transfer
    "ChunkedTransfer",
    "ChunkedTransferSession",
    "TransferDirection",
    # Gossip
    "GossipProtocol",
    "PeerInfo",
    "PeerStatus",
]
