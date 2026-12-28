"""Transport primitive only. Keys must come from a fresh verified Noise split."""

from time import monotonic

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305


class Session:
    def __init__(self, tx, rx, clock=monotonic):
        if tx == rx:
            raise ValueError("distinct directional keys required")
        self.tx = ChaCha20Poly1305(tx)
        self.rx = ChaCha20Poly1305(rx)
        self.clock = clock
        self.deadline = clock() + 86400
        self.sent = 0
        self.high = -1
        self.window = 0

    def check(self, n):
        if self.clock() >= self.deadline or n >= 2**32:
            raise ValueError("rekey required")

    def seal(self, plain, aad):
        self.check(self.sent)
        counter = self.sent.to_bytes(8, "little")
        self.sent += 1
        return counter + self.tx.encrypt(bytes(4) + counter, plain, aad)

    def open(self, packet, aad):
        if len(packet) < 24:
            raise ValueError("truncated")
        n = int.from_bytes(packet[:8], "little")
        self.check(n)
        try:
            plain = self.rx.decrypt(bytes(4) + packet[:8], packet[8:], aad)
        except InvalidTag as error:
            raise ValueError("invalid envelope") from error
        delta = self.high - n
        if delta >= 64 or (delta >= 0 and self.window & (1 << delta)):
            raise ValueError("replay")
        if delta < 0:
            self.window = (self.window << min(64, -delta)) & ((1 << 64) - 1)
            self.high = n
        self.window |= 1 << max(delta, 0)
        return plain
