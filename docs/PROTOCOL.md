# Đặc tả giao thức TCP/JSON – BitTorrent-Lite

Tài liệu mô tả định dạng khung tin, các lệnh RPC giữa Peer và Tracker, lệnh truyền chunk giữa các Peer và quy tắc xử lý lỗi trong hệ thống.

## 1. Truyền vận và đóng khung (Framing)

- Mọi thông điệp điều khiển đều truyền qua **TCP** dưới dạng đối tượng **JSON mã hóa UTF-8**.
- Trước mỗi đối tượng JSON là **tiền tố độ dài 4 byte** kiểu số nguyên không dấu big-endian (`!I`), biểu thị số byte của phần JSON đi sau (không tính 4 byte tiền tố).
- Kích thước tối đa của một khung JSON điều khiển là **1 MiB (1.048.576 byte)**. Mỗi kết nối TCP xử lý một yêu cầu, trả một phản hồi rồi đóng.
- Riêng phản hồi thành công của lệnh `get_chunk` giữa các Peer gồm khung JSON header đi kèm ngay sau đó đúng `data_length` byte dữ liệu nhị phân thô. Phản hồi lỗi không có phần thân nhị phân.
- Timeout socket mặc định: **5 giây** (`SOCKET_TIMEOUT_SECONDS`) tại Tracker, Uploader và Workspace; Downloader CLI dùng 10 giây khi tải toàn tệp và 5 giây khi tải đơn chunk.
- Tracker giới hạn tối đa **64 kết nối đồng thời** (`TRACKER_MAX_CLIENTS`); kết nối vượt ngưỡng bị đóng ngay để tránh nghẽn luồng chấp nhận kết nối.

Mọi yêu cầu phải chứa `type` và `request_id` (chuỗi UTF-8 dài 1–256 ký tự, có ít nhất một ký tự khác khoảng trắng, không chứa NUL; client mặc định sinh UUID).
- Phản hồi thành công: `ok: true` kèm `request_id`.
- Phản hồi lỗi: `ok: false`, `error_code` và `message` ngắn gọn (không lộ thông tin nội bộ cơ sở dữ liệu). Nếu thiếu hoặc sai `request_id`, phản hồi dùng `request_id: null` và `error_code: "INVALID_REQUEST"`.

## 2. Các lệnh RPC giữa Peer và Tracker

Tất cả lệnh đều yêu cầu kèm `type` và `request_id`.

| Lệnh (`type`) | Trường bắt buộc | Trường tùy chọn | Dữ liệu trả về khi thành công |
|---|---|---|---|
| `register_peer` | `peer_id` (1–256 ký tự), `host` (IPv4/IPv6 unicast), `port` (1–65535) | — | `peer_id` |
| `register_file` | `file_id`, `file_name`, `file_size`, `chunk_size`, `total_chunks`, `chunks` | — | `file_id` |
| `announce_chunks` | `peer_id`, `file_id`, `chunk_indexes` (mảng số nguyên ≥ 0) | — | `peer_id`, `file_id` |
| `get_peers` | `file_id` | `chunk_indexes` (bỏ trống = mọi chunk), `peer_id` (loại trừ chính peer này) | Metadata đầy đủ trong `file` và danh sách `peers` |
| `heartbeat` | `peer_id` | — | `peer_id` |
| `unregister_peer` | `peer_id` | — | `peer_id` |
| `list_files` | — | — | Danh sách `files` đang có ít nhất một nguồn còn hạn |
| `network_status` | — | — | `ttl` (giây) và danh sách `nodes` (`peer_id`, `host`, `port`, `age`, `files`, `chunks`) |

## 3. Metadata tệp và chunk

Cấu trúc gửi trong `register_file`:

```json
{
  "file_id": "<SHA-256 chữ thường 64 ký tự của toàn bộ tệp>",
  "file_name": "example.bin",
  "file_size": 2049,
  "chunk_size": 1024,
  "total_chunks": 3,
  "chunks": [
    {"chunk_index": 0, "chunk_hash": "<SHA-256 của chunk 0>"},
    {"chunk_index": 1, "chunk_hash": "<SHA-256 của chunk 1>"},
    {"chunk_index": 2, "chunk_hash": "<SHA-256 của chunk 2>"}
  ]
}
```

- `total_chunks = ceil(file_size / chunk_size)`, chỉ số chunk bắt đầu từ `0`, liên tục và tăng dần; chỉ chunk cuối được phép ngắn hơn `chunk_size`.
- Không chấp nhận tệp rỗng. Nếu tệp chỉ có 1 chunk, `chunks[0].chunk_hash` bắt buộc trùng `file_id`.
- `file_name` phải là tên tệp đơn (không kèm đường dẫn), dài tối đa 255 đơn vị UTF-16, không dùng tên thiết bị cấm trên Windows (như `NUL.txt`), không chứa ký tự điều khiển hoặc kết thúc bằng dấu chấm/khoảng trắng.
- Phản hồi `get_peers` luôn đặt metadata đầy đủ trong `file.chunks`. Nếu phản hồi kèm bản sao cấp ngoài vượt quá 1 MiB, Tracker tự động rút gọn chỉ giữ `file` trước khi gửi.
- Tệp `.torrent` nội bộ tuân theo định dạng bencode v1 đơn tệp (mặc định piece 128 KiB), giới hạn kích thước tệp metadata **8 MiB**, chứa mã băm SHA-1 từng piece trong `info.pieces` và trường mở rộng `x-sha256` ở cấp ngoài.

## 4. Vòng đời Peer và quyền sở hữu chunk

- `register_peer` chỉ chấp nhận địa chỉ unicast (từ chối broadcast, multicast, `0.0.0.0` / `::`). Nếu peer còn hạn TTL gọi lại `register_peer` với cùng `peer_id`, cùng IP (`inet`) và cùng cổng, quyền sở hữu chunk cũ được giữ nguyên; nếu đã hết hạn hoặc đổi địa chỉ/cổng, quyền sở hữu cũ bị xóa để peer công bố lại.
- `heartbeat` (mặc định mỗi **5 giây**) và `announce_chunks` khóa hàng trên bảng `peers` (`SELECT ... FOR UPDATE`) trước khi kiểm tra TTL (**20 giây**) theo đồng hồ `clock_timestamp()` của PostgreSQL. Nếu peer đã hết hạn, Tracker trả `PEER_NOT_FOUND`.
- Luồng dọn dẹp nền chạy mỗi **5 giây**, xóa các peer hết hạn và xóa dây chuyền bảng `peer_chunks` (`ON DELETE CASCADE`), vẫn giữ nguyên metadata trong `files` và `chunks`.
- Khi peer dừng chủ động, `unregister_peer` xóa ngay peer và quyền sở hữu chunk của nó.

## 5. Truyền chunk giữa các Peer (`get_chunk`)

- **Yêu cầu:** `{"type": "get_chunk", "request_id": "...", "file_id": "...", "chunk_index": 0, "peer_id": "..."}` (`peer_id` tùy chọn, dùng cho lập lịch Tit-for-Tat).
- **Phản hồi thành công:** Khung JSON `{"request_id": "...", "ok": true, "file_id": "...", "chunk_index": 0, "data_length": 131072}` theo sau bởi đúng `data_length` byte nhị phân.
- **Mã lỗi:**
  - Tại Uploader: `INVALID_REQUEST`, `FILE_NOT_FOUND`, `CHUNK_NOT_FOUND`, `CHUNK_UNAVAILABLE`.
  - Tại Tracker: `INVALID_REQUEST`, `PEER_NOT_FOUND`, `FILE_NOT_FOUND`, `INTERNAL_ERROR`.

## 6. Xử lý khung tin lỗi và ngắt kết nối

- Khi nhận tiền tố/thân khung bị đứt đoạn, timeout, JSON sai cú pháp hoặc thiếu `request_id` hợp lệ, Tracker ghi log `INVALID_REQUEST` kèm địa chỉ nguồn, cố gắng gửi một phản hồi lỗi duy nhất với `request_id: null` rồi đóng kết nối.
- Nếu kết nối cơ sở dữ liệu hoặc lỗi nội bộ xảy ra, Tracker trả `INTERNAL_ERROR` với thông điệp chung mà không để lộ chuỗi kết nối hay chi tiết SQL.
