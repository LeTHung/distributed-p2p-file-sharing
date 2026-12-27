"""Seeder with a bounded worker pool: python -m peer.uploader --help."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import logging
from pathlib import Path
import socket
import socketserver
import signal
import threading
import time
import uuid

from common.framing import ProtocolError, recv_json, send_json
from peer.uploader_lifecycle import SeederRegistration
from peer.upload_policy import UploadPolicy
from peer.upload_metrics import UploadMetrics

LOG = logging.getLogger(__name__)


class SharedFile:
    """Index a file without loading the whole file into memory."""

    def __init__(self, path: str | Path, chunk_size: int = 1024 * 1024):
        if type(chunk_size) is not int or chunk_size <= 0:
            raise ValueError("chunk_size must be a positive integer")
        self.path = Path(path).resolve(strict=True)
        self.chunk_size = chunk_size
        digest = hashlib.sha256()
        self.chunks = []
        self.file_size = 0
        with self.path.open("rb") as source:
            while data := source.read(chunk_size):
                digest.update(data)
                self.file_size += len(data)
                self.chunks.append({"chunk_index": len(self.chunks),
                                    "chunk_hash": hashlib.sha256(data).hexdigest()})
        if not self.chunks:
            raise ValueError("Empty files are not supported by the current database schema")
        self.file_id = digest.hexdigest()

    def metadata(self) -> dict:
        return {"file_id": self.file_id, "file_name": self.path.name,
                "file_size": self.file_size, "chunk_size": self.chunk_size,
                "total_chunks": len(self.chunks), "chunks": self.chunks}

    def read_chunk(self, index: int) -> bytes:
        if type(index) is not int or not 0 <= index < len(self.chunks):
            raise IndexError("Chunk index is outside this file")
        with self.path.open("rb") as source:
            source.seek(index * self.chunk_size)
            data = source.read(self.chunk_size)
        if hashlib.sha256(data).hexdigest() != self.chunks[index]["chunk_hash"]:
            raise OSError("Source file changed after indexing; restart the Seeder")
        return data


def tracker_request(address: tuple[str, int], payload: dict, timeout: float) -> dict:
    request = {**payload, "request_id": str(uuid.uuid4())}
    try:
        with socket.create_connection(address, timeout=timeout) as connection:
            send_json(connection, request)
            response = recv_json(connection, timeout=timeout)
        if response.get("request_id") != request["request_id"]:
            raise ProtocolError("Tracker response request_id does not match")
        if response.get("ok") is not True:
            raise ProtocolError(f"Tracker rejected {payload['type']}: {response}")
        return response
    except (OSError, EOFError, ProtocolError):
        LOG.exception("Tracker request failed request_id=%s peer_id=%s",
                      request["request_id"], payload.get("peer_id"))
        raise


class ChunkHandler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(self.server.timeout_seconds)
        request_id = None
        try:
            request = recv_json(self.request, timeout=self.server.timeout_seconds)
            request_id = request.get("request_id")
            if (request.get("type") != "get_chunk" or
                    not isinstance(request_id, str) or not request_id or
                    not isinstance(request.get("file_id"), str) or
                    type(request.get("chunk_index")) is not int):
                self.error(request_id, "INVALID_REQUEST", "Expected get_chunk with request_id, file_id, chunk_index")
                return
            requester = request.get("peer_id", "anonymous")
            if not isinstance(requester, str) or not requester.isprintable() or not 1 <= len(requester) <= 256:
                self.error(request_id, "INVALID_REQUEST", "Invalid peer_id")
                return
            shared = self.server.shared_file
            if isinstance(shared, dict):
                shared = shared.get(request["file_id"])
            if shared is None or request["file_id"] != shared.file_id:
                self.error(request_id, "FILE_NOT_FOUND", "File is not shared by this Seeder")
                return
            try:
                data = shared.read_chunk(request["chunk_index"])
            except IndexError:
                self.error(request_id, "CHUNK_NOT_FOUND", "Chunk index is outside this file")
                return
            except OSError:
                LOG.exception("Chunk unavailable request_id=%s", request_id)
                self.error(request_id, "CHUNK_UNAVAILABLE", "Source file is unavailable or changed")
                return
            send_json(self.request, {"request_id": request_id, "ok": True,
                                    "file_id": shared.file_id, "chunk_index": request["chunk_index"],
                                    "data_length": len(data)})
            # recv_json uses a receive deadline and may leave a short timeout.
            self.request.settimeout(self.server.timeout_seconds)
            started = time.monotonic()
            LOG.info("Upload started chunk=%s bytes=%s request_id=%s", request["chunk_index"], len(data), request_id)
            self.server.upload_policy.send(self.request, data, requester)
            self.server.metrics.sent(len(data))
            LOG.info("Sent chunk=%s bytes=%s elapsed=%.3fs rate_limit=%sB/s request_id=%s",
                     request["chunk_index"], len(data), time.monotonic() - started,
                     self.server.upload_policy.rate, request_id)
        except ProtocolError as error:
            LOG.warning("Invalid frame request_id=%s: %s", request_id, error)
            try:
                self.error(request_id, "INVALID_REQUEST", str(error))
            except OSError:
                pass
        except (OSError, EOFError) as error:
            if self.server.stopping.is_set():
                self.server.metrics.increment("cancelled_connections")
                LOG.info("Upload cancelled during shutdown request_id=%s", request_id)
            else:
                self.server.metrics.increment("connection_errors")
                # Timeout/disconnect is expected under load; one correlated line
                # is enough. Unexpected worker exceptions still get traceback.
                LOG.warning("Peer connection failed request_id=%s error=%s",
                            request_id, type(error).__name__)

    def error(self, request_id, code, message):
        self.server.metrics.increment("error_responses")
        send_json(self.request, {"request_id": request_id, "ok": False,
                                "error_code": code, "message": message})


class UploaderServer(socketserver.TCPServer):
    """Dispatch connections to a fixed pool with a bounded waiting queue.

    Stop serve_forever (shutdown from another thread) before server_close.
    Closing cancels queued/active transfers and waits for workers to exit.
    """

    allow_reuse_address = True

    def __init__(self, address, shared_file: SharedFile, timeout_seconds: float = 5,
                 *, max_workers: int = 4, max_pending: int = 16, upload_rate: int = 0):
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if type(max_workers) is not int or max_workers <= 0:
            raise ValueError("max_workers must be a positive integer")
        if type(max_pending) is not int or max_pending < 0:
            raise ValueError("max_pending must be a nonnegative integer")
        self.shared_file = shared_file
        self.timeout_seconds = timeout_seconds
        self.stopping = threading.Event()
        self.upload_policy = UploadPolicy(upload_rate, stopping=self.stopping)
        self._connections = set()
        self._connection_lock = threading.Lock()
        self.metrics = UploadMetrics()
        # The TCP listen backlog is separate from the executor's bounded work
        # capacity. Size it for that capacity so bursts do not bottleneck at 5.
        self.request_queue_size = max(5, max_workers + max_pending)
        super().__init__(address, ChunkHandler)
        self._slots = threading.BoundedSemaphore(max_workers + max_pending)
        self._executor = ThreadPoolExecutor(max_workers=max_workers,
                                            thread_name_prefix="uploader")

    def process_request(self, request, client_address):
        # Never let a slow client block the accept loop or grow an unbounded queue.
        if self.stopping.is_set() or not self._slots.acquire(blocking=False):
            self.metrics.increment("rejected_connections")
            LOG.warning("Uploader capacity reached client=%s; closing connection", client_address)
            self.shutdown_request(request)
            return
        with self._connection_lock:
            if self.stopping.is_set():
                self.metrics.increment("rejected_connections")
                self._slots.release()
                self.shutdown_request(request)
                return
            self._connections.add(request)
            self.metrics.accepted()
        try:
            self._executor.submit(self._serve_request, request, client_address)
        except Exception:
            with self._connection_lock:
                self._connections.discard(request)
            self.metrics.finished(False)
            self._slots.release()
            self.shutdown_request(request)
            raise

    def _serve_request(self, request, client_address):
        active = False
        try:
            if not self.stopping.is_set():
                self.metrics.started()
                active = True
                self.finish_request(request, client_address)
            else:
                self.metrics.increment("cancelled_connections")
        except Exception:
            self.metrics.increment("connection_errors")
            self.handle_error(request, client_address)
        finally:
            try:
                self.shutdown_request(request)
            finally:
                with self._connection_lock:
                    self._connections.discard(request)
                self.metrics.finished(active)
                self._slots.release()

    def request_stop(self):
        """Interrupt pacing and socket I/O, including peers with partial frames."""
        self.stopping.set()
        with self._connection_lock:
            connections = list(self._connections)
        for connection in connections:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            # On Windows a timed recv may still be waiting in select after
            # shutdown alone. Close the descriptor as well so a partial frame
            # cannot hold the executor until its receive deadline expires.
            connection.close()

    def server_close(self):
        self.request_stop()
        super().server_close()
        # TCPServer.__init__ can call server_close before the executor exists.
        if hasattr(self, "_executor"):
            self._executor.shutdown(wait=True)
        LOG.info("Uploader summary %s", json.dumps(self.metrics.snapshot(), sort_keys=True))


def main():
    from common.config import load_settings

    settings = load_settings()
    parser = argparse.ArgumentParser(description="Share one file through the Seeder worker pool")
    parser.add_argument("file", type=Path)
    parser.add_argument("--peer-id", required=True)
    parser.add_argument("--host", default="127.0.0.1", help="Listen address")
    parser.add_argument("--advertise-host", help="Address reachable by other peers (required for wildcard binds)")
    parser.add_argument("--port", type=int, default=7001)
    parser.add_argument("--chunk-size", type=int, default=1024 * 1024)
    parser.add_argument("--workers", type=int, default=4, help="Maximum concurrent connections")
    parser.add_argument("--max-pending", type=int, default=16, help="Maximum waiting connections")
    parser.add_argument("--upload-rate", type=int, default=0,
                        help="Total binary payload bytes/second across all workers (0: unlimited)")
    parser.add_argument("--tracker-host", default=settings.tracker_host)
    parser.add_argument("--tracker-port", type=int, default=settings.tracker_port)
    parser.add_argument("--skip-tracker", action="store_true", help="Local peer testing only")
    args = parser.parse_args()
    if args.host in ("0.0.0.0", "::") and not args.advertise_host:
        parser.error("Wildcard bind requires --advertise-host")
    if not 1 <= args.port <= 65535 or not 1 <= args.tracker_port <= 65535:
        parser.error("Ports must be between 1 and 65535")
    if args.workers <= 0 or args.max_pending < 0 or args.upload_rate < 0:
        parser.error("--workers must be positive; --max-pending and --upload-rate must be nonnegative")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        shared = SharedFile(args.file, args.chunk_size)
        with UploaderServer((args.host, args.port), shared, settings.socket_timeout_seconds,
                            max_workers=args.workers, max_pending=args.max_pending,
                            upload_rate=args.upload_rate) as server, ExitStack() as lifecycle:
            if not args.skip_tracker:
                tracker = (args.tracker_host, args.tracker_port)
                lifecycle.enter_context(SeederRegistration(
                    lambda payload: tracker_request(tracker, payload, settings.socket_timeout_seconds),
                    shared, args.peer_id, args.advertise_host or args.host, args.port,
                    settings.heartbeat_interval_seconds))
            LOG.info("Seeder peer_id=%s listening=%s:%s file_id=%s chunks=%s workers=%s pending=%s rate=%sB/s",
                     args.peer_id, args.host, args.port, shared.file_id, len(shared.chunks),
                     args.workers, args.max_pending, args.upload_rate)
            # Stop the accept loop before leaving the context and unregistering.
            # shutdown must be called from another thread than serve_forever.
            def stop(signum, frame):
                server.request_stop()
                threading.Thread(target=server.shutdown, name="seeder-stop").start()

            signal.signal(signal.SIGINT, stop)
            signal.signal(signal.SIGTERM, stop)
            server.serve_forever()
    except KeyboardInterrupt:
        LOG.info("Seeder stopped peer_id=%s", args.peer_id)
    except (OSError, ValueError, EOFError, ProtocolError):
        LOG.exception("Seeder failed peer_id=%s", args.peer_id)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
