import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import bencodepy

from common.metadata import build_metadata, read_torrent, torrent_bytes, validate_metadata
from tracker.errors import RequestError
from tracker.validation import validate_request


class MetadataTests(unittest.TestCase):
    def test_torrent_name_fallback_requires_absent_digest_and_unique_match(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "sample.bin"
            source.write_bytes(b"abcdef")
            metadata = build_metadata(source, 4)
            doc = bencodepy.decode(torrent_bytes(source, 4))
            torrent = source.with_suffix(".torrent")
            for digest in (b"", b"bad", b"F" * 64, b"0" * 64):
                doc[b"x-sha256"] = digest
                torrent.write_bytes(bencodepy.encode(doc))
                with self.subTest(digest=digest), self.assertRaises(ValueError):
                    read_torrent(torrent, [metadata])
            del doc[b"x-sha256"]
            torrent.write_bytes(bencodepy.encode(doc))
            self.assertEqual(read_torrent(torrent, [metadata])[0], metadata)
            with self.assertRaises(ValueError):
                read_torrent(torrent, [metadata, {**metadata, "file_id": "0" * 64}])

    def test_torrent_export_and_import_enforce_same_size_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "sample.bin"
            source.write_bytes(b"abcdef")
            with self.assertRaises(ValueError):
                torrent_bytes(source, True)
            torrent = source.with_suffix(".torrent")
            torrent.write_bytes(torrent_bytes(source, 4))
            with patch("common.metadata.MAX_TORRENT_BYTES", torrent.stat().st_size - 1):
                with self.assertRaises(ValueError):
                    torrent_bytes(source, 4)
                with self.assertRaises(ValueError):
                    read_torrent(torrent, [build_metadata(source, 4)])

    def test_cli_torrent_default_matches_workspace_and_checks_short_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "source.bin"
            data = b"x" * 131072 + b"tail"
            path.write_bytes(data)
            torrent = path.with_suffix(".torrent")
            subprocess.run([sys.executable, "-m", "common.metadata", str(path),
                            "--output", str(torrent)], check=True)
            catalog = [build_metadata(path, 131072)]
            match, pieces = read_torrent(torrent, catalog)
            self.assertEqual(match["file_id"], hashlib.sha256(data).hexdigest())
            self.assertEqual(pieces, hashlib.sha1(data[:-4]).digest() + hashlib.sha1(b"tail").digest())

    def test_cli_explicit_piece_size_and_legacy_json_default(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "source.bin"
            path.write_bytes(b"abcdef")
            torrent = path.with_suffix(".torrent")
            cli = [sys.executable, "-m", "common.metadata", str(path)]
            subprocess.run([*cli, "--chunk-size", "4", "--output", str(torrent)], check=True)
            self.assertEqual(read_torrent(torrent, [build_metadata(path, 4)])[0]["chunk_size"], 4)
            with self.assertRaises(ValueError):
                read_torrent(torrent, [build_metadata(path, 131072)])
            output = path.with_suffix(".torrent.json")
            subprocess.run([*cli, "--output", str(output)], check=True)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["chunk_size"], 1048576)

    def test_streamed_binary_full_file_and_short_final_chunk(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.bin"
            data = b"abc\x00def\xfftail"
            path.write_bytes(data)
            m = build_metadata(path, 4)
            self.assertEqual(m["file_id"], hashlib.sha256(data).hexdigest())
            self.assertEqual(m["file_size"], len(data))
            self.assertEqual(m["chunks"], [{"chunk_index": i // 4,
                              "chunk_hash": hashlib.sha256(data[i:i+4]).hexdigest()}
                              for i in range(0, len(data), 4)])

    def test_empty_and_exact_multiple(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "empty"
            path.touch()
            m = build_metadata(path, 4)
            self.assertEqual(m["total_chunks"], 0)
            self.assertEqual(m["chunks"], [])
            self.assertEqual(m["file_id"], hashlib.sha256(b"").hexdigest())
            path.write_bytes(b"12345678")
            self.assertEqual(build_metadata(path, 4)["total_chunks"], 2)
            for bad in (0, -1, True, 1.5):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    build_metadata(path, bad)

    def test_inconsistent_metadata_rejected(self):
        m = {"file_id": "a" * 64, "file_name": "x", "file_size": 5,
             "chunk_size": 3, "total_chunks": 2,
             "chunks": [{"chunk_index": 0, "chunk_hash": "b" * 64},
                        {"chunk_index": 1, "chunk_hash": "c" * 64}]}
        for change in ({"file_size": True}, {"total_chunks": 3}, {"file_id": "A" * 64},
                       {"chunks": [m["chunks"][0]] * 2}, {"file_name": "\0"},
                       {"chunks": [{"chunk_index": True, "chunk_hash": "b" * 64}] * 2}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_metadata({**m, **change})


class ValidationTests(unittest.TestCase):
    def test_windows_component_length_counts_utf16_units(self):
        request = {"type": "register_file", "request_id": "r", "file_id": "a" * 64,
                   "file_size": 1, "chunk_size": 4, "total_chunks": 1,
                   "chunks": [{"chunk_index": 0, "chunk_hash": "a" * 64}]}
        for name in ("x" * 255, "🔍" * 127 + "x"):
            with self.subTest(name=name):
                self.assertEqual(validate_request({**request, "file_name": name})["file_name"], name)
                with self.assertRaises(RequestError) as error:
                    validate_request({**request, "file_name": name + "a"})
                self.assertEqual(error.exception.code, "INVALID_REQUEST")

    def test_public_names_compatible_with_windows_downloader(self):
        request = {"type": "register_file", "request_id": "r", "file_id": "a" * 64,
                   "file_name": "Tài liệu 🔍.bin", "file_size": 1, "chunk_size": 1, "total_chunks": 1,
                   "chunks": [{"chunk_index": 0, "chunk_hash": "a" * 64}]}
        self.assertEqual(validate_request(request), request)
        for name in ("NUL.txt", "com1", "bad:name", "bad.", "bad ", "a\nb", "a?b", "\ud800"):
            with self.subTest(name=name), self.assertRaises(RequestError) as raised:
                validate_request({**request, "file_name": name})
            self.assertEqual(raised.exception.code, "INVALID_REQUEST")

    def test_reject_broadcast_and_non_unicast_mapped_peer_addresses(self):
        request = {"type": "register_peer", "request_id": "r", "peer_id": "peer", "port": 7001}
        for host in ("255.255.255.255", "::ffff:255.255.255.255", "::ffff:0.0.0.0", "::ffff:224.0.0.1"):
            with self.subTest(host=host), self.assertRaises(RequestError) as raised:
                validate_request({**request, "host": host})
            self.assertEqual(raised.exception.code, "INVALID_REQUEST")
        self.assertEqual(validate_request({**request, "host": "::1"})["host"], "::1")

    def test_bad_requests(self):
        requests = [{}, {"type": []}, {"type": "delete"},
                    {"type": "register_peer", "peer_id": "p", "host": "localhost", "port": 7},
                    {"type": "register_peer", "peer_id": "p", "host": "0.0.0.0", "port": 7},
                    {"type": "register_peer", "peer_id": "p", "host": "127.0.0.1", "port": True},
                    {"type": "heartbeat", "peer_id": []},
                    {"type": "get_peers", "file_id": "a" * 64, "chunk_indexes": [True]},
                    {"type": "announce_chunks", "peer_id": "p", "file_id": "a" * 64}]
        for request in requests:
            with self.subTest(request=request), self.assertRaises(RequestError) as error:
                validate_request({"request_id": "test", **request})
            self.assertEqual(error.exception.code, "INVALID_REQUEST")
        with self.assertRaises(RequestError):
            validate_request({"type": "list_files"})

    def test_chunk_indexes_normalized_without_mutating_input(self):
        r = {"type": "get_peers", "request_id": "test", "file_id": "a" * 64,
             "chunk_indexes": [2, 0, 2]}
        self.assertEqual(validate_request(r)["chunk_indexes"], [0, 2])
        self.assertEqual(r["chunk_indexes"], [2, 0, 2])
