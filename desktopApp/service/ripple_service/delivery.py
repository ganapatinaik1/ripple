"""Endpoint only. The caller must supply verified links and Security's envelope adapter."""

import secrets
from typing import Protocol

from .jobs import format_reply
from .wire import Frame, Kind, decode


class Identity(Protocol):
    def verified_question(self, frame: Frame) -> str: ...
    def receipt(self, request: Frame, created: int) -> bytes: ...
    def seal_reply(
        self, peer: bytes, mid: bytes, created: int, expires: int, text: str
    ) -> bytes: ...
    def verified_receipt(self, frame: Frame) -> bool: ...


class Delivery:
    def __init__(self, service, node, identity: Identity):
        self.service = service
        self.node = node
        self.identity = identity
        self.pending = {}

    def receive(self, raw):
        s = self.service
        now = int(s.clock())
        f = decode(raw, now)
        if f.destination != self.node or f.source == self.node:
            return
        if f.kind == Kind.DATA:
            q = self.identity.verified_question(f)
            ack = Frame(
                Kind.ACK,
                self.identity.receipt(f, now),
                self.node,
                f.source,
                f.message,
                secrets.token_bytes(16),
                now,
                f.expires,
            )
            ack.encode(now)
            return s.accept(f.source, f.message, q, ack)
        if f.kind == Kind.ACK:
            key = (f.source, f.message)
            row = s.rows(
                "SELECT created,expires FROM outbox WHERE peer=? AND mid=? AND kind=6",
                *key,
            ).fetchone()
            if (
                row
                and row[0] <= f.created
                and now < row[1]
                and f.expires <= row[1]
                and self.identity.verified_receipt(f)
            ):
                with s.db:
                    s.rows("DELETE FROM outbox WHERE peer=? AND mid=? AND kind=6", *key)
                    s.rows(
                        "UPDATE jobs SET state='done' WHERE sender=? AND reply=?", *key
                    )

    def dispatch(self, links):
        """Yield (attempt, endpoint, bytes). Call written only on transport success."""
        s = self.service
        now = int(s.clock())
        s.cleanup()
        self.pending = {k: v for k, v in self.pending.items() if v[-1] > now}
        if not links:
            return
        with s.db:
            count, size = s.rows(
                "SELECT count(*),coalesce(sum(length(payload)+79),0) FROM outbox WHERE kind=6"
            ).fetchone()
            for job in s.rows("SELECT * FROM jobs WHERE state='ready' ORDER BY id"):
                if count >= 200:
                    break
                peer, mid = job["sender"], job["reply"]
                expires = min(now + 600, job["received"] + 86400)
                text = format_reply(job["question"], job["answer"])
                payload = self.identity.seal_reply(peer, mid, now, expires, text)
                if not 1 <= len(payload) <= 8117:
                    raise ValueError("sealed size")
                size += len(payload) + 79
                if size > 1048576:
                    break
                s.rows(
                    "INSERT INTO outbox(peer,mid,kind,payload,created,expires) VALUES(?,?,6,?,?,?)",
                    peer,
                    mid,
                    payload,
                    now,
                    expires,
                )
                s.rows(
                    """UPDATE jobs SET state='sent',
                     question=CASE WHEN history=0 THEN '' ELSE question END,
                     answer=CASE WHEN history=0 THEN '' ELSE answer END WHERE id=?""",
                    job["id"],
                )
                count += 1
        busy = {v[:3] for v in self.pending.values()}
        for row in list(
            s.rows(
                "SELECT * FROM outbox WHERE due<=? AND sends<4 ORDER BY kind DESC,created",
                now,
            )
        ):
            key = row["peer"], row["mid"], row["kind"]
            if key in busy:
                continue
            attempt = secrets.token_bytes(16)
            raw = Frame(
                Kind(row["kind"]),
                row["payload"],
                self.node,
                row["peer"],
                row["mid"],
                attempt,
                row["created"],
                row["expires"],
            ).encode(now)
            self.pending[attempt] = (*key, min(now + 30, row["expires"]))
            for link in links:
                yield attempt, link, raw

    def written(self, attempt):
        item = self.pending.pop(attempt, None)
        s = self.service
        now = int(s.clock())
        if not item or now >= item[-1]:
            return
        key = item[:3]
        with s.db:
            if key[2] == Kind.ACK:
                s.rows("DELETE FROM outbox WHERE peer=? AND mid=? AND kind=?", *key)
            else:
                s.rows(
                    """UPDATE outbox SET sends=sends+1,
                  due=?+CASE sends WHEN 0 THEN 15 WHEN 1 THEN 30 ELSE 60 END
                  WHERE peer=? AND mid=? AND kind=? AND expires>?""",
                    now,
                    *key,
                    now,
                )
