"""Streaming SHA-256 metadata using the team's JSON field names.

Usage: python -m common.metadata FILE --chunk-size 1048576 --output FILE.torrent.json
Use --output FILE.torrent for BitTorrent v1 metainfo (128 KiB pieces like Workspace).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import ntpath
from pathlib import Path, PureWindowsPath
import re
from typing import Any

HASH = re.compile(r"[0-9a-f]{64}\Z")
EMPTY_HASH = hashlib.sha256(b"").hexdigest()
WORKSPACE_PIECE_SIZE = 128 * 1024
DEFAULT_JSON_CHUNK_SIZE = 1024 * 1024
MAX_TORRENT_BYTES = 8 * 1024 * 1024


def is_safe_file_name(name: str) -> bool:
    """Use the same base-name constraints as the Windows Downloader."""
    if (not name.strip() or len(name) > 255 or name.endswith((".", " "))
            or re.search(r'[\x00-\x1f\ud800-\udfff<>:"/\\|?*]', name)):
        return False
    # The component limit counts UTF-16 units, so an emoji can take two.
    if len(name.encode("utf-16-le")) > 255 * 2:
        return False
    if hasattr(ntpath, "isreserved"):
        return not ntpath.isreserved(name)
    return not PureWindowsPath(name).is_reserved()  # Python 3.11–3.12


def validate_metadata(metadata: dict[str, Any]) -> None:
    """Validate structure; only a peer with the bytes can verify content hashes."""
    if not isinstance(metadata.get("file_id"), str) or not HASH.fullmatch(metadata["file_id"]):
        raise ValueError("file_id must be a lowercase SHA-256 hex string")
    name = metadata.get("file_name")
    if not isinstance(name, str) or not name.strip() or len(name) > 1024 or "\0" in name:
        raise ValueError("file_name must be a nonempty string of at most 1024 characters")
    for field, minimum, maximum in (("file_size", 0, 2**63 - 1),
                                    ("chunk_size", 1, 2**31 - 1),
                                    ("total_chunks", 0, 2**31 - 1)):
        value = metadata.get(field)
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f"{field} must be an integer between {minimum} and {maximum}")
    expected = (metadata["file_size"] + metadata["chunk_size"] - 1) // metadata["chunk_size"]
    if metadata["total_chunks"] != expected:
        raise ValueError("total_chunks does not match file_size and chunk_size")
    chunks = metadata.get("chunks")
    if not isinstance(chunks, list) or len(chunks) != expected:
        raise ValueError("chunks must contain exactly total_chunks entries")
    indexes = set()
    for chunk in chunks:
        if not isinstance(chunk, dict):
            raise ValueError("each chunk must be an object")
        index, digest = chunk.get("chunk_index"), chunk.get("chunk_hash")
        if type(index) is not int or not 0 <= index < expected or index in indexes:
            raise ValueError("chunk indexes must be unique and cover 0 through total_chunks - 1")
        if not isinstance(digest, str) or not HASH.fullmatch(digest):
            raise ValueError("chunk_hash must be a lowercase SHA-256 hex string")
        indexes.add(index)
    if expected == 0 and metadata["file_id"] != EMPTY_HASH:
        raise ValueError("empty file_id must be SHA-256 of empty bytes")
    if expected == 1 and chunks[0]["chunk_hash"] != metadata["file_id"]:
        raise ValueError("the only chunk must have the same SHA-256 as the entire file")


def build_metadata(path: str | Path, chunk_size: int = DEFAULT_JSON_CHUNK_SIZE) -> dict[str, Any]:
    if type(chunk_size) is not int or not 1 <= chunk_size <= 2**31 - 1:
        raise ValueError("chunk_size must be a positive PostgreSQL integer")
    source_path = Path(path)
    digest = hashlib.sha256()
    chunks = []
    size = 0
    with source_path.open("rb") as source:
        while data := source.read(chunk_size):
            digest.update(data)
            size += len(data)
            chunks.append({"chunk_index": len(chunks), "chunk_hash": hashlib.sha256(data).hexdigest()})
    metadata = {"file_id": digest.hexdigest(), "file_name": source_path.name,
                "file_size": size, "chunk_size": chunk_size, "total_chunks": len(chunks),
                "chunks": chunks}
    validate_metadata(metadata)
    return metadata


def torrent_bytes(path: Path, chunk_size: int = WORKSPACE_PIECE_SIZE) -> bytes:
    """Single-file v1 metainfo, trackerless. Project RPC uses separate SHA-256 metadata."""
    import bencodepy
    if type(chunk_size) is not int or not 1 <= chunk_size <= 2**31 - 1:
        raise ValueError("invalid piece length")
    if not is_safe_file_name(path.name):
        raise ValueError("Torrent requires a safe base name")
    digest = hashlib.sha256()
    pieces = bytearray()
    length = 0
    with path.open("rb") as source:
        while block := source.read(chunk_size):
            digest.update(block)
            pieces.extend(hashlib.sha1(block).digest())
            if len(pieces) > MAX_TORRENT_BYTES:
                raise ValueError("Torrent exceeds 8 MiB, use larger pieces")
            length += len(block)
    if not length:
        raise ValueError("Torrent requires a non-empty file")
    info = {b"length": length, b"name": path.name.encode("utf-8"),
            b"piece length": chunk_size, b"pieces": bytes(pieces)}
    encoded = bencodepy.encode({b"info": info, b"nodes": [], b"x-sha256": digest.hexdigest().encode()})
    if len(encoded) > MAX_TORRENT_BYTES:
        raise ValueError("Torrent exceeds 8 MiB, use larger pieces")
    return encoded


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--chunk-size", type=int, help="Bytes per piece (default: 131072 for .torrent, 1048576 for JSON)")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        torrent = args.output is not None and args.output.suffix.lower() == ".torrent"
        chunk_size = args.chunk_size
        if chunk_size is None:
            chunk_size = WORKSPACE_PIECE_SIZE if torrent else DEFAULT_JSON_CHUNK_SIZE
        if torrent:
            payload = torrent_bytes(args.file, chunk_size)
            with args.output.open("xb") as output:
                output.write(payload)
            return
        encoded = json.dumps(build_metadata(args.file, chunk_size), ensure_ascii=False, indent=2)
        if args.output:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(encoded + "\n")
        else:
            print(encoded)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Metadata error: {error}\n")


if __name__ == "__main__":
    main()

def read_torrent(path: Path, files: list[dict]):
    """Resolve one v1 file against the LAN catalog. Verify pieces during transfer."""
    import bencodepy
    with path.open("rb") as source:
        raw = source.read(MAX_TORRENT_BYTES + 1)
    if len(raw) > MAX_TORRENT_BYTES:
        raise ValueError("Metadata vượt 8 MiB")
    try:
        doc = bencodepy.decode(raw)
        info = doc[b"info"]
        name = info[b"name"].decode("utf8")
        size, block = info[b"length"], info[b"piece length"]
        pieces = info[b"pieces"]
        digest = None
        if b"x-sha256" in doc:
            digest = doc[b"x-sha256"].decode("ascii")
            if not HASH.fullmatch(digest):
                raise ValueError("Invalid x-sha256")
        if (b"files" in info or not is_safe_file_name(name) or type(size) is not int or size <= 0 or
                type(block) is not int or block <= 0 or not isinstance(pieces, bytes)
                or len(pieces) != 20 * ((size + block - 1) // block)
                or bencodepy.encode(doc) != raw):
            raise ValueError()
    except Exception as exc:
        raise ValueError("Cần .torrent v1 hợp lệ cho một tệp") from exc
    matches = [f for f in files if f["file_size"] == size and f["chunk_size"] == block
               and (f["file_id"] == digest if digest is not None else f["file_name"] == name)]
    if len(matches) != 1:
        raise ValueError("Không tìm được duy nhất một tệp cùng kích thước và cỡ piece trên Tracker")
    return matches[0], pieces
