import hashlib
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path
from unittest.mock import patch

import bencodepy
from common.metadata import torrent_bytes
from peer.upload_policy import UploadPolicy


class ReciprocityTests(unittest.TestCase):
    def test_ranked_optimistic_and_expiry(self):
        with patch("peer.upload_policy.time.monotonic", return_value=0) as clock:
            policy = UploadPolicy(65536)
            policy.record_verified("a", 100)
            policy.record_verified("b", 500)
            policy._waiting = [(object(), name) for name in ("new", "a", "b")]
            self.assertEqual(policy._next()[1], "b")
            policy._round = 3
            self.assertEqual(policy._next()[1], "new")
            clock.return_value = 31
            policy.record_verified("a", 450)
            policy._round = 4
            self.assertEqual(policy._next()[1], "a")
            clock.return_value = 91
            policy.record_verified("new", 1)
            self.assertEqual(policy._next()[1], "new")

    def test_verified_contributor_overtakes_waiting_newcomer(self):
        policy = UploadPolicy(100)
        policy.record_verified("helper", 100)
        entered, release = threading.Event(), threading.Event()
        order = []

        class Sink:
            def sendall(self, payload):
                if bytes(payload) == b"x":
                    entered.set()
                    release.wait(3)
                order.append(bytes(payload))

        with ThreadPoolExecutor(max_workers=3) as pool:
            first = pool.submit(policy.send, Sink(), b"x", "first")
            self.assertTrue(entered.wait(2))
            try:
                for count, name in enumerate(("new", "helper"), 1):
                    pool.submit(policy.send, Sink(), name.encode(), name)
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline:
                        with policy._turn:
                            if len(policy._waiting) == count:
                                break
                        time.sleep(.005)
                    else:
                        self.fail("Peer did not enter the upload queue")
            finally:
                release.set()
            first.result()
        self.assertEqual(order, [b"x", b"helper", b"new"])

    def test_v1_binary_piece_hashes_include_short_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "demo.bin"
            path.write_bytes(b"abcdef")
            info = bencodepy.decode(torrent_bytes(path, 4))[b"info"]
            self.assertEqual(info[b"length"], 6)
            self.assertEqual(info[b"piece length"], 4)
            self.assertEqual(info[b"name"], b"demo.bin")
            self.assertEqual(info[b"pieces"], hashlib.sha1(b"abcd").digest() +
                             hashlib.sha1(b"ef").digest())
