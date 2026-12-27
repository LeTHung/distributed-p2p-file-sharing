"""A LAN peer shares one listener, heartbeat and upload budget across all files."""
import hashlib
import logging
import os
import threading
from pathlib import Path
from uuid import uuid4

from common.heartbeat import PeerHeartbeat
from common.metadata import validate_metadata
from peer.chunk_sharing import ChunkStore
from peer.downloader import download_full_file
from peer.uploader import SharedFile, UploaderServer, tracker_request


class Transfer:
    def __init__(self, node, store, metadata, pieces=None):
        self.node = node
        self.peer_id = node.peer_id
        self.server = node.server
        self.store = store
        self.metadata = metadata
        self.status = "Đang tải"
        self.pieces = pieces
        self.indexes = set()
        self.lock = threading.Lock()

    def check_active(self):
        if self.node.closed:
            raise InterruptedError("Đã dừng phiên")

    def verify_piece(self, index, data):
        self.check_active()
        if self.pieces is not None and hashlib.sha1(data).digest() != self.pieces[index*20:index*20+20]:
            raise ValueError(f"Sai SHA-1 .torrent tại piece {index}")

    def add_chunk(self, index):
        with self.lock:
            self.indexes.add(index)

    def available(self):
        with self.lock:
            return sorted(self.indexes)


class Node:
    def __init__(self, tracker, host, port, name, folder, rate=524288, workers=4, interval=5):
        if not name.strip() or not name.isprintable() or len(name) > 80:
            raise ValueError("Tên peer cần 1–80 ký tự hiển thị")
        self.peer_id = name.strip() + "-" + uuid4().hex[:8]
        self.tracker = tracker
        self.folder = Path(folder) / uuid4().hex[:10]
        self.stores = {}
        self.tasks = {}
        self.lock = threading.RLock()
        self.closed = False
        self.workers = workers
        self.server = UploaderServer((host, port), self.stores, max_workers=workers, upload_rate=rate)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.beat = PeerHeartbeat(tracker, self.peer_id, interval_seconds=interval,
                                  timeout_seconds=4, on_error=self.recover)
        try:
            self.register()
            self.beat.start()
        except Exception:
            self.server.request_stop()
            self.server.shutdown()
            self.server.server_close()
            raise

    def rpc(self, kind, **fields):
        return tracker_request(self.tracker, {"type": kind, **fields}, 5)

    def register(self):
        host, port = self.server.server_address
        self.rpc("register_peer", peer_id=self.peer_id, host=host, port=port)

    def publish(self, task):
        self.rpc("register_file", **task.metadata)
        self.rpc("announce_chunks", peer_id=self.peer_id, file_id=task.store.file_id,
                 chunk_indexes=task.available())

    def recover(self, error):
        with self.lock:
            if self.closed:
                return
            try:
                self.register()
                for task in self.tasks.values():
                    self.publish(task)
            except Exception:
                logging.warning("Đang chờ Tracker phục hồi")

    def attach(self, task):
        key = task.store.file_id
        with self.lock:
            if self.closed or key in self.tasks:
                raise ValueError("Peer đã dừng hoặc tệp đã có trong phiên")
            self.stores[key] = task.store
            try:
                self.publish(task)
            except Exception:
                self.stores.pop(key)
                raise
            self.tasks[key] = task

    def share(self, path):
        store = SharedFile(path, 131072)
        task = Transfer(self, store, store.metadata())
        task.status = "Chia sẻ nguồn"
        task.indexes.update(range(len(store.chunks)))
        self.attach(task)
        return task

    def download(self, key, pieces=None):
        meta = self.rpc("get_peers", file_id=key)["file"]
        validate_metadata(meta)
        name = meta["file_name"]
        if (key != meta["file_id"] or Path(name).name != name or any(c in name for c in "/\\:")
                or name in (".", "..") or (os.path.isreserved(name) if hasattr(os.path, "isreserved") else Path(name).is_reserved())):
            raise ValueError("Metadata không hợp lệ")
        task = Transfer(self, ChunkStore(meta, self.folder/key), meta, pieces)
        with self.lock:
            previous = self.tasks.get(key)
            if previous and previous.status.startswith("Lỗi"):
                if previous.pieces != pieces:
                    raise ValueError("Hãy kết nối lại để đổi metadata của tác vụ lỗi")
                task = previous
                task.status = "Đang tải"
            else:
                self.attach(task)
        try:
            result = download_full_file(key, self.folder, self.tracker, self.peer_id,
                                        self.workers, 5, sharing=task)
        except Exception:
            task.status = "Lỗi · xem nhật ký"
            raise
        task.status = "Đã ghép · chia sẻ"
        with self.lock:
            if not self.closed:
                self.publish(task)
        return result

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
        self.beat.stop()
        self.server.request_stop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        try:
            self.rpc("unregister_peer", peer_id=self.peer_id)
        except Exception:
            logging.warning("Tracker sẽ xóa peer khi hết TTL")
