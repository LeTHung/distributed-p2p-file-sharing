# TCP/JSON Protocol: Current Group Contract

This file records the current group contract in `04_Giao_thuc_TCP_JSON.docx` alongside the behavior implemented by the Tracker, Uploader, and Downloader in this repository. Differences are called out below and must not be treated as agreed API additions. The group rule in `05_Quy_tac_lam_viec_nhom.docx` requires both copies to stay aligned; protocol changes need a reviewed issue/PR and coordinated updates to dependent modules.

The group documents do not define a numeric semantic version, and the current wire format carries no `protocol_version` field or negotiation handshake. This document therefore identifies the contract by its source document and supplement date rather than introducing a version or wire field. A numeric versioning scheme must be agreed by the group before one is added.

## Transport and framing

- Control messages use TCP and UTF-8 JSON objects.
- Each JSON object is prefixed by an unsigned 4-byte big-endian byte length. The length counts the JSON bytes and excludes the prefix.
- Control JSON is limited to 1,048,576 bytes. The Tracker and peer programs process one request and one response per connection, then close it.
- A successful peer `get_chunk` response is a framed JSON header followed immediately by exactly `data_length` raw binary bytes. An error response has no binary body.
- The Tracker and standalone Uploader default to 5 seconds (`SOCKET_TIMEOUT_SECONDS`). The Downloader CLI uses 10 seconds for full downloads and 5 seconds for single chunks. Workspace passes 5 seconds to full downloads. A framed receive uses one deadline across partial reads.
- The Tracker defaults to at most 64 concurrent client handlers (`TRACKER_MAX_CLIENTS`). It closes excess connections; it does not queue them.

Every request contains `type` and `request_id`. Clients generate UUIDs as requested by the group. The Tracker accepts `request_id` and `peer_id` as UTF-8 strings of 1–256 characters with at least one non-whitespace character and no NUL or unpaired surrogate. Responses echo a valid request ID. An invalid or missing ID produces `INVALID_REQUEST` with `request_id: null`. A successful response has `ok: true`. An application error has `ok: false`, `error_code`, and a safe `message`.

The Tracker ignores unrecognized extra request properties today. Clients must not rely on that permissiveness; send only fields listed below. JSON property names and chunk numbering are shared contract and must not be changed by one module alone.

## Tracker requests

All rows also require `type` and `request_id`.

| `type` | Required properties | Optional properties | Successful response data |
|---|---|---|---|
| `register_peer` | `peer_id` (nonempty string, at most 256 chars), `host` (unicast IPv4/IPv6 literal), `port` (integer 1–65535) | — | `peer_id` |
| `register_file` | `file_id`, `file_name`, `file_size`, `chunk_size`, `total_chunks`, `chunks` | — | `file_id` |
| `announce_chunks` | `peer_id`, `file_id`, `chunk_indexes` (array of nonnegative integer indexes) | — | `peer_id`, `file_id` |
| `get_peers` | `file_id` | `chunk_indexes` (array; omission means all chunks, `[]` means no requested chunks), `peer_id` (implementation-only extension; exclude this peer) | complete file metadata and `peers` |
| `heartbeat` | `peer_id` | — | `peer_id` |
| `unregister_peer` | `peer_id` | — | `peer_id` |
| `list_files` | — | — | `files` |
| `network_status` | — | — | `ttl` in seconds and active `nodes` with `peer_id`, `host`, `port`, `age` in seconds, `files` and `chunks` counts |

`peer_id` and `file_id` are nonempty strings (the latter must be lowercase 64-character SHA-256 hex). `chunk_indexes` values must be JSON integers, not booleans; duplicates are normalized. An index outside registered file metadata is `INVALID_REQUEST`.

### Known implementation/contract differences

- The checked-in Tracker accepts optional `get_peers.peer_id` to exclude a peer from results, but the group protocol document lists only optional `chunk_indexes`. Treat this as an implementation extension, not a shared API promise, until the group approves and synchronizes it.
- The group document requires UUID request IDs. The Tracker accepts shorter example IDs under the string rules above.
- Workspace uses `network_status` for the live peer view. The Uploader implements bandwidth pacing and scheduling internally. It does not emit `RATE_LIMITED`.
- The source documents do not define a numeric semantic protocol version or a wire negotiation field.

### File and chunk metadata

`register_file` carries:

```json
{
  "file_id": "<lowercase SHA-256 of the complete file>",
  "file_name": "display-name.bin",
  "file_size": 2049,
  "chunk_size": 1024,
  "total_chunks": 3,
  "chunks": [
    {"chunk_index": 0, "chunk_hash": "<lowercase SHA-256 of chunk 0>"},
    {"chunk_index": 1, "chunk_hash": "<lowercase SHA-256 of chunk 1>"},
    {"chunk_index": 2, "chunk_hash": "<lowercase SHA-256 of chunk 2>"}
  ]
}
```

`total_chunks` equals `ceil(file_size / chunk_size)`. Chunk indexes start at zero, are contiguous and sorted in registration metadata, and each hash is lowercase SHA-256 hex. The last chunk may be shorter than `chunk_size`. The Tracker rejects empty files. A repeated `file_id` must match the stored size, chunk layout and hashes.

With one chunk, the entire file and chunk cover the same bytes. The Tracker rejects a mismatch between `file_id` and `chunks[0].chunk_hash` with `INVALID_REQUEST` before storing either value. For multiple chunks, only a peer holding the bytes can verify the full digest. The Downloader checks SHA-256 during reassembly.

`file_name` must be a single UTF-8 base name of at most 255 UTF-16 code units for Windows compatibility. The Tracker rejects paths, reserved device names such as `NUL.txt`, control characters, forbidden filename characters, and trailing spaces or dots. For older rows it returns just the base name or, if that is unsafe, `file_id`. This leaves stored metadata intact.

`get_peers` always returns `file_id`, complete metadata under `file`, and `peers` on success. Read hashes from `file.chunks`. Small responses also repeat metadata at the top level for legacy clients. When that copy would exceed 1 MiB, the Tracker omits it before sending any bytes. The compact response preserves every hash and every matching owner. `chunk_indexes` filters each peer’s ownership, not the metadata.

`register_file` checks that a compact lookup can fit one complete owner, allowing for maximum-length identifiers. If it cannot, the Tracker returns `INVALID_REQUEST` before writing metadata. Use larger chunks consistently across sources. Extra owners can still exceed the limit. If even the compact reply is too large, the Tracker returns `INTERNAL_ERROR` without silently dropping peers. A client can narrow the ownership query with `chunk_indexes`.

Each peer entry contains `peer_id`, `host`, `port`, and the matching `chunk_indexes`. A known file with no eligible source returns success with `peers: []`. An unknown file returns `FILE_NOT_FOUND`. `list_files` returns each file once if it has an active, unexpired owner.

### Local metainfo files

`python -m common.metadata FILE --output FILE.torrent` writes single-file bencoded v1 metadata with 131072-byte pieces by default, matching Workspace. `info.pieces` concatenates binary SHA-1 digests. Import and export both limit metainfo to 8 MiB. The application uses its configured TCP Tracker and requires a unique active catalog entry with matching file size and piece length. When present, `x-sha256` outside `info` must contain exactly 64 lowercase hexadecimal characters matching the whole file. An empty or malformed value is invalid. Only a missing field allows matching by name. There is no `announce` URL. The JSON exporter and standalone Uploader default to 1048576-byte chunks. Use `--chunk-size` to match an existing registration.

### Ownership and peer lifecycle

`register_peer` records a unicast endpoint and marks the peer active. The Tracker rejects unspecified, multicast and limited broadcast addresses, including their IPv4-mapped IPv6 forms. `register_file` stores metadata without creating ownership. `announce_chunks` adds ownership rows idempotently. Repeating it retains previous chunks.

When an active, unexpired peer repeats `register_peer` with the same ID, IP address and port, it keeps its chunk ownership. The Tracker compares PostgreSQL `inet` values, so equivalent IPv6 spellings identify the same address. If the IP address or port changes, or the old registration has expired or become inactive, the peer must announce its chunks again.

`heartbeat` and `announce_chunks` lock the peer row before checking activity and TTL against the database clock. Expiry while waiting for that lock returns `PEER_NOT_FOUND` without refreshing the peer or adding ownership. The shared `PeerHeartbeat` client checks both the request ID and the peer ID on success. A mismatched success reply raises `INVALID_RESPONSE` locally.

The current defaults are a 5-second heartbeat (`HEARTBEAT_INTERVAL_SECONDS`), 20-second peer TTL (`PEER_TTL_SECONDS`), and 5-second background cleanup interval (`TRACKER_CLEANUP_INTERVAL_SECONDS`). The TTL must be greater than the heartbeat interval. `get_peers` and `list_files` filter expired peers immediately. Cleanup deletes expired peers and cascades their ownership rows; file and chunk metadata remain. A heartbeat for an expired or unknown peer returns `PEER_NOT_FOUND`. The returning peer must register again and announce all chunks it currently owns; old ownership is intentionally cleared on re-registration after expiry.

Normal `unregister_peer` removes the peer and its ownership immediately. Calling it for an unknown peer returns `PEER_NOT_FOUND`. Hard process loss is handled by TTL cleanup.

The shared `common.heartbeat.PeerHeartbeat` sends heartbeats, classifies Tracker/transport errors, and invokes its callback; it does not re-register or know file ownership. The checked-in Uploader's `SeederRegistration` handles an RPC failure by retrying registration, file metadata, and all chunk announcements on its next lifecycle tick.

## Peer-to-peer `get_chunk`

The request contains `type: "get_chunk"`, `request_id`, `file_id`, and integer `chunk_index`. Optional `peer_id` identifies the requester for upload scheduling. On success the Uploader returns a framed header containing `request_id`, `ok: true`, `file_id`, `chunk_index`, and `data_length`, followed by exactly that many bytes. When using Tracker metadata the Downloader checks the request ID, file/index, expected length and SHA-256 before saving a `.part` file.

The Uploader can return `INVALID_REQUEST`, `FILE_NOT_FOUND`, `CHUNK_NOT_FOUND`, and `CHUNK_UNAVAILABLE`. The Tracker can return `INVALID_REQUEST`, `PEER_NOT_FOUND`, `FILE_NOT_FOUND`, and `INTERNAL_ERROR`.

## Timeouts, malformed frames, and connection failures

For malformed frames the Tracker logs `INVALID_REQUEST` and attempts a single error reply with `request_id: null`. A valid JSON object with an invalid application field retains its usable request ID. An incomplete prefix or body that reaches EOF or its deadline is logged with the remote endpoint and exception type. Database and unexpected internal failures return `INTERNAL_ERROR` without exposing database details.

### T01: incomplete or invalid request frame

The Tracker classifies incomplete prefixes/bodies, malformed complete JSON, invalid frame lengths, and parsed requests without a usable `request_id` as `INVALID_REQUEST`. For incomplete input it includes the remote endpoint and cause type in the log. It makes one attempt to send an error response with `request_id: null`, `ok: false`, `error_code: "INVALID_REQUEST"`, and a short generic message, then closes the connection. If the client has disconnected or the socket cannot send, the send failure is logged and absorbed; the server does not retry the response. A malformed complete JSON frame uses the same error structure. A parsed object with a missing or invalid request ID also receives `request_id: null`.

This resolves T01 by combining the test plan's required safe close and `INVALID_REQUEST` log with the protocol document's null request ID rule. No request fields or RPC meanings were changed. Tests cover a short prefix followed by EOF, a valid prefix with a payload timeout, malformed JSON, missing request ID, client disconnect during frame reading, and a subsequent valid request.

## Compatibility and scope

There is no negotiated wire version. For compatible evolution, keep existing names, types, required fields, framing, hash rules, and response meanings unchanged. Any incompatible change needs a coordinated group decision, updates to `04_Giao_thuc_TCP_JSON.docx` and this file in the same reviewed PR, and corresponding changes/tests in Tracker, Uploader, and Downloader. Do not infer new fields from this document.

The Downloader supports one chunk with `--chunk-index` and parallel full-file download otherwise. It can refresh sources, retry failed chunks, verify the assembled SHA-256 and serve verified chunks in sharing mode. The Uploader uses a bounded worker pool. A positive upload rate enables aggregate pacing and contribution-based priority under contention. A zero rate disables both.
