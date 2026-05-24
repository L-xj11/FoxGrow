from collections.abc import Iterable as _Iterable
from collections.abc import Mapping as _Mapping
from typing import ClassVar as _ClassVar

from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from google.protobuf.internal import containers as _containers

DESCRIPTOR: _descriptor.FileDescriptor

class InstanceGetConfiguration(_message.Message):
    __slots__ = ()

    class Request(_message.Message):
        __slots__ = ()
        def __init__(self) -> None: ...

    class Reply(_message.Message):
        __slots__ = (
            "account_id",
            "display_name",
            "device_name",
            "peer_id",
            "creation_date",
            "is_initialized",
            "account_group_pk",
        )
        ACCOUNT_ID_FIELD_NUMBER: _ClassVar[int]
        DISPLAY_NAME_FIELD_NUMBER: _ClassVar[int]
        DEVICE_NAME_FIELD_NUMBER: _ClassVar[int]
        PEER_ID_FIELD_NUMBER: _ClassVar[int]
        CREATION_DATE_FIELD_NUMBER: _ClassVar[int]
        IS_INITIALIZED_FIELD_NUMBER: _ClassVar[int]
        ACCOUNT_GROUP_PK_FIELD_NUMBER: _ClassVar[int]
        account_id: str
        display_name: str
        device_name: str
        peer_id: str
        creation_date: int
        is_initialized: bool
        account_group_pk: str
        def __init__(
            self,
            account_id: str | None = ...,
            display_name: str | None = ...,
            device_name: str | None = ...,
            peer_id: str | None = ...,
            creation_date: int | None = ...,
            is_initialized: bool = ...,
            account_group_pk: str | None = ...,
        ) -> None: ...

    def __init__(self) -> None: ...

class SendMessage(_message.Message):
    __slots__ = ()

    class Request(_message.Message):
        __slots__ = ("group_pk", "message", "metadata")
        GROUP_PK_FIELD_NUMBER: _ClassVar[int]
        MESSAGE_FIELD_NUMBER: _ClassVar[int]
        METADATA_FIELD_NUMBER: _ClassVar[int]
        group_pk: bytes
        message: str
        metadata: bytes
        def __init__(
            self,
            group_pk: bytes | None = ...,
            message: str | None = ...,
            metadata: bytes | None = ...,
        ) -> None: ...

    class Reply(_message.Message):
        __slots__ = ("cid",)
        CID_FIELD_NUMBER: _ClassVar[int]
        cid: bytes
        def __init__(self, cid: bytes | None = ...) -> None: ...

    def __init__(self) -> None: ...

class ListMessages(_message.Message):
    __slots__ = ()

    class Request(_message.Message):
        __slots__ = ()
        def __init__(self) -> None: ...

    class Reply(_message.Message):
        __slots__ = ("messages",)
        MESSAGES_FIELD_NUMBER: _ClassVar[int]
        messages: _containers.RepeatedCompositeFieldContainer[MessageItem]
        def __init__(self, messages: _Iterable[MessageItem | _Mapping] | None = ...) -> None: ...

    def __init__(self) -> None: ...

class MessageItem(_message.Message):
    __slots__ = ("cid", "group_pk", "sender", "body", "metadata", "sent_date")
    CID_FIELD_NUMBER: _ClassVar[int]
    GROUP_PK_FIELD_NUMBER: _ClassVar[int]
    SENDER_FIELD_NUMBER: _ClassVar[int]
    BODY_FIELD_NUMBER: _ClassVar[int]
    METADATA_FIELD_NUMBER: _ClassVar[int]
    SENT_DATE_FIELD_NUMBER: _ClassVar[int]
    cid: bytes
    group_pk: bytes
    sender: bytes
    body: str
    metadata: bytes
    sent_date: int
    def __init__(
        self,
        cid: bytes | None = ...,
        group_pk: bytes | None = ...,
        sender: bytes | None = ...,
        body: str | None = ...,
        metadata: bytes | None = ...,
        sent_date: int | None = ...,
    ) -> None: ...

class ListConversations(_message.Message):
    __slots__ = ()

    class Request(_message.Message):
        __slots__ = ()
        def __init__(self) -> None: ...

    class Reply(_message.Message):
        __slots__ = ("groups",)
        GROUPS_FIELD_NUMBER: _ClassVar[int]
        groups: _containers.RepeatedCompositeFieldContainer[GroupItem]
        def __init__(self, groups: _Iterable[GroupItem | _Mapping] | None = ...) -> None: ...

    def __init__(self) -> None: ...

class GroupItem(_message.Message):
    __slots__ = ("public_key", "group_type", "name")
    PUBLIC_KEY_FIELD_NUMBER: _ClassVar[int]
    GROUP_TYPE_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    public_key: bytes
    group_type: int
    name: str
    def __init__(
        self, public_key: bytes | None = ..., group_type: int | None = ..., name: str | None = ...
    ) -> None: ...

class MultiMemberGroupCreate(_message.Message):
    __slots__ = ()

    class Request(_message.Message):
        __slots__ = ("name", "members", "group_type")
        NAME_FIELD_NUMBER: _ClassVar[int]
        MEMBERS_FIELD_NUMBER: _ClassVar[int]
        GROUP_TYPE_FIELD_NUMBER: _ClassVar[int]
        name: str
        members: _containers.RepeatedScalarFieldContainer[bytes]
        group_type: int
        def __init__(
            self,
            name: str | None = ...,
            members: _Iterable[bytes] | None = ...,
            group_type: int | None = ...,
        ) -> None: ...

    class Reply(_message.Message):
        __slots__ = ("group_pk",)
        GROUP_PK_FIELD_NUMBER: _ClassVar[int]
        group_pk: bytes
        def __init__(self, group_pk: bytes | None = ...) -> None: ...

    def __init__(self) -> None: ...

class MultiMemberGroupInvitationCreate(_message.Message):
    __slots__ = ()

    class Request(_message.Message):
        __slots__ = ("group_pk", "member_pk")
        GROUP_PK_FIELD_NUMBER: _ClassVar[int]
        MEMBER_PK_FIELD_NUMBER: _ClassVar[int]
        group_pk: bytes
        member_pk: bytes
        def __init__(self, group_pk: bytes | None = ..., member_pk: bytes | None = ...) -> None: ...

    class Reply(_message.Message):
        __slots__ = ()
        def __init__(self) -> None: ...

    def __init__(self) -> None: ...

class ServiceInstanceShareableBertyID(_message.Message):
    __slots__ = ()

    class Request(_message.Message):
        __slots__ = ("display_name",)
        DISPLAY_NAME_FIELD_NUMBER: _ClassVar[int]
        display_name: str
        def __init__(self, display_name: str | None = ...) -> None: ...

    class Reply(_message.Message):
        __slots__ = ("berty_id", "account_id")
        BERTY_ID_FIELD_NUMBER: _ClassVar[int]
        ACCOUNT_ID_FIELD_NUMBER: _ClassVar[int]
        berty_id: str
        account_id: str
        def __init__(self, berty_id: str | None = ..., account_id: str | None = ...) -> None: ...

    def __init__(self) -> None: ...

class ListPeers(_message.Message):
    __slots__ = ()

    class Request(_message.Message):
        __slots__ = ()
        def __init__(self) -> None: ...

    class Reply(_message.Message):
        __slots__ = ("peers",)
        PEERS_FIELD_NUMBER: _ClassVar[int]
        peers: _containers.RepeatedCompositeFieldContainer[PeerItem]
        def __init__(self, peers: _Iterable[PeerItem | _Mapping] | None = ...) -> None: ...

    def __init__(self) -> None: ...

class PeerItem(_message.Message):
    __slots__ = ("peer_id", "name", "online", "last_seen")
    PEER_ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    ONLINE_FIELD_NUMBER: _ClassVar[int]
    LAST_SEEN_FIELD_NUMBER: _ClassVar[int]
    peer_id: bytes
    name: str
    online: bool
    last_seen: int
    def __init__(
        self,
        peer_id: bytes | None = ...,
        name: str | None = ...,
        online: bool = ...,
        last_seen: int | None = ...,
    ) -> None: ...

class EventStream(_message.Message):
    __slots__ = ()

    class Request(_message.Message):
        __slots__ = ()
        def __init__(self) -> None: ...

    def __init__(self) -> None: ...

class StreamEvent(_message.Message):
    __slots__ = ("type", "payload")
    TYPE_FIELD_NUMBER: _ClassVar[int]
    PAYLOAD_FIELD_NUMBER: _ClassVar[int]
    type: str
    payload: MessageItem
    def __init__(
        self, type: str | None = ..., payload: MessageItem | _Mapping | None = ...
    ) -> None: ...
