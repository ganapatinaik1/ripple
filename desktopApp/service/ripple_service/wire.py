"""F6. A routed frame seen on the first link already spent one hop."""

import secrets
from dataclasses import dataclass
from enum import IntEnum
from struct import Struct


class Kind(IntEnum):
    HELLO = 1
    AUTH = 2
    PING = 3
    PONG = 4
    LEAVE = 5
    DATA = 6
    ACK = 7


PREFIX = Struct(">IBB")
ROUTE = Struct(">16s16s16s16sIIB")


@dataclass(frozen=True)
class Frame:
    kind: Kind
    payload: bytes
    source: bytes = b""
    destination: bytes = b""
    message: bytes = b""
    attempt: bytes = b""
    created: int = 0
    expires: int = 0
    hops: int = 3

    def encode(self, now):
        body = self.payload
        if self.kind in (Kind.DATA, Kind.ACK):
            ids = self.source, self.destination, self.message, self.attempt
            if (
                any(len(i) != 16 for i in ids)
                or not 0 <= self.hops <= 3
                or not 0 <= self.created < self.expires <= 0xFFFFFFFF
            ):
                raise ValueError("invalid route")
            body = ROUTE.pack(*ids, self.created, self.expires, self.hops) + body
        if len(body) > 8190:
            raise ValueError("frame too large")
        wire = PREFIX.pack(len(body) + 2, 1, self.kind) + body
        decode(wire, now)
        return wire


def decode(raw, now):
    if not 6 <= len(raw) <= 8196:
        raise ValueError("size")
    length, version, k = PREFIX.unpack_from(raw)
    if version != 1 or length != len(raw) - 4:
        raise ValueError("prefix")
    kind = Kind(k)
    body = raw[6:]
    if kind in (Kind.DATA, Kind.ACK):
        if len(body) <= ROUTE.size:
            raise ValueError("empty route")
        frame = Frame(kind, body[ROUTE.size :], *ROUTE.unpack_from(body))
        if (
            frame.hops > 3
            or not 1 <= frame.expires - frame.created <= 600
            or frame.created > now + 60
            or frame.expires <= now
        ):
            raise ValueError("invalid lifetime or hops")
        return frame
    sizes = {Kind.HELLO: 33, Kind.PING: 4, Kind.PONG: 4, Kind.LEAVE: 0}
    if (kind == Kind.AUTH and not body) or len(body) != sizes.get(kind, len(body)):
        raise ValueError("control size")
    return Frame(kind, body)


def hello(node):
    if len(node) != 16:
        raise ValueError("peer ID")
    return Frame(Kind.HELLO, node + b"\x04" + secrets.token_bytes(16))
