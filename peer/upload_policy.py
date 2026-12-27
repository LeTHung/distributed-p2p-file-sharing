"""Conservative aggregate payload pacing shared by every Seeder worker."""

import logging
import threading
import time

LOG = logging.getLogger(__name__)


class UploadPolicy:
    """Limit total binary bytes per second; JSON control frames are excluded.

    Each block is paced before sending. A shared scheduler serializes wait + send so
    concurrent workers cannot each consume the whole configured bandwidth.
    There is no startup burst or catch-up credit after an idle/slow socket.
    """

    def __init__(self, bytes_per_second=0, *, stopping=None):
        if type(bytes_per_second) is not int or bytes_per_second < 0:
            raise ValueError("upload rate must be a nonnegative integer (bytes/second)")
        self.rate = bytes_per_second
        self.stopping = stopping if stopping is not None else threading.Event()
        self._turn = threading.Condition()
        self._waiting = []
        self._busy = False
        self._round = 0
        self._received = {}
        self._epoch = int(time.monotonic() // 30)

    def _rotate(self):
        epoch = int(time.monotonic() // 30)
        if epoch != self._epoch:
            self._received = {key: (0, current) for key, (current, _) in self._received.items()
                              if current and epoch == self._epoch + 1}
            self._epoch = epoch

    def record_verified(self, peer_id, size):
        with self._turn:
            self._rotate()
            current, previous = self._received.get(peer_id, (0, 0))
            self._received[peer_id] = (current + size, previous)
            LOG.info("TFT credit peer=%s verified_bytes=%d", peer_id, current + previous + size)

    def scores(self):
        with self._turn:
            self._rotate()
            return {peer: sum(pair) for peer, pair in self._received.items()}

    def _next(self):
        # Every fourth block gives the oldest waiter a turn, even with zero credit.
        if self._round % 4 == 3:
            return self._waiting[0]
        return max(self._waiting, key=lambda item: sum(self._received.get(item[1], ())))

    def _acquire(self, peer_id):
        ticket = (object(), peer_id)
        with self._turn:
            self._waiting.append(ticket)
            while True:
                self._rotate()
                if self.stopping.is_set():
                    self._waiting.remove(ticket)
                    self._turn.notify_all()
                    raise OSError("Seeder upload stopped")
                if not self._busy and self._next() is ticket:
                    break
                self._turn.wait()
            self._waiting.remove(ticket)
            self._busy = True
            self._round += 1
            if self._waiting:
                LOG.info("TFT grant peer=%s bytes_received=%d mode=%s", peer_id,
                         sum(self._received.get(peer_id, ())),
                         "optimistic" if self._round % 4 == 0 else "ranked")

    def send(self, sock, data, peer_id="anonymous"):
        block_size = min(65536, max(1, self.rate // 10)) if self.rate else 65536
        for offset in range(0, len(data), block_size):
            block = memoryview(data)[offset:offset + block_size]
            if not self.rate:
                if self.stopping.is_set():
                    raise OSError("Seeder upload stopped")
                sock.sendall(block)
                continue
            self._acquire(peer_id)
            try:
                if self.stopping.wait(len(block) / self.rate):
                    raise OSError("Seeder upload stopped")
                sock.sendall(block)
            finally:
                with self._turn:
                    self._busy = False
                    self._turn.notify_all()
