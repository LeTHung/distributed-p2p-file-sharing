"""Validation of the existing Tracker wire contract (no database side effects)."""

from __future__ import annotations

import ipaddress
from typing import Any

from common.framing import ProtocolError, encode_json, is_valid_tracker_id
from common.metadata import HASH, is_safe_file_name, validate_metadata
from tracker.errors import RequestError

TYPES = {"register_peer", "register_file", "announce_chunks", "get_peers",
         "heartbeat", "unregister_peer", "list_files", "network_status"}


def _check_lookup_size(request: dict[str, Any]) -> None:
    """Reserve space for one complete source in the canonical get_peers reply."""
    metadata = {key: request[key] for key in
                ("file_id", "file_name", "file_size", "chunk_size", "total_chunks")}
    # Only persisted fields appear on the wire. Control characters can take
    # six bytes each in JSON, even for a 256-character request or peer ID.
    metadata["chunks"] = [{"chunk_index": c["chunk_index"], "chunk_hash": c["chunk_hash"]}
                          for c in request["chunks"]]
    longest_id = "\x01" * 256
    owner = {"peer_id": longest_id, "host": "ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff",
             "port": 65535, "chunk_indexes": list(range(metadata["total_chunks"]))}
    try:
        encode_json({"request_id": longest_id, "ok": True, "file_id": metadata["file_id"],
                     "file": metadata, "peers": [owner]})
    except ProtocolError as error:
        raise RequestError("INVALID_REQUEST", "Metadata too large for get_peers; use larger chunks") from error


def validate_request(request: dict[str, Any]) -> dict[str, Any]:
    def fail(message: str) -> None:
        raise RequestError("INVALID_REQUEST", message)

    def text(field: str) -> str:
        value = request.get(field)
        if not is_valid_tracker_id(value):
            fail(f"{field} must be a nonempty UTF-8 string of at most 256 characters")
        return value

    # IDs are echoed as strings; tolerate the abbreviated IDs in the original examples.
    text("request_id")
    kind = request.get("type")
    if not isinstance(kind, str) or kind not in TYPES:
        fail("Unsupported request type")
    if kind in {"register_peer", "announce_chunks", "heartbeat", "unregister_peer"}:
        text("peer_id")
    elif kind == "get_peers" and "peer_id" in request:
        text("peer_id")
    if kind == "register_peer":
        try:
            address = ipaddress.ip_address(text("host"))
            endpoint = getattr(address, "ipv4_mapped", None) or address
            if (endpoint.is_unspecified or endpoint.is_multicast or str(endpoint) == "255.255.255.255"
                    or getattr(address, "scope_id", None)):
                fail("host must be a unicast IP address reachable by peers")
        except ValueError:
            fail("host must be an IPv4 or IPv6 address (PostgreSQL INET)")
        port = request.get("port")
        if type(port) is not int or not 1 <= port <= 65535:
            fail("port must be an integer between 1 and 65535")
        request = {**request, "host": str(address)}
    if kind in {"register_file", "announce_chunks", "get_peers"}:
        if not HASH.fullmatch(text("file_id")):
            fail("file_id must be a lowercase SHA-256 hex string")
    if kind == "register_file":
        try:
            validate_metadata(request)
        except ValueError as error:
            fail(str(error))
        if request["file_size"] == 0:
            fail("Empty files are not supported by the current wire contract")
        if not is_safe_file_name(request["file_name"]):
            fail("file_name must be a safe base name")
        if [chunk["chunk_index"] for chunk in request["chunks"]] != list(range(request["total_chunks"])):
            fail("chunks must be ordered by chunk_index")
        _check_lookup_size(request)
    if kind == "announce_chunks" or (kind == "get_peers" and "chunk_indexes" in request):
        indexes = request.get("chunk_indexes")
        if not isinstance(indexes, list) or any(type(i) is not int or not 0 <= i < 2**31 for i in indexes):
            fail("chunk_indexes must be a list of nonnegative integers")
        # Duplicates are harmless and must not produce duplicate directory entries.
        request = {**request, "chunk_indexes": sorted(set(indexes))}
    return request
