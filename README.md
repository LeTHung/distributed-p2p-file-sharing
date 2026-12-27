# BitTorrent-Lite Hybrid P2P File Sharing

> Đồ án cuối kỳ môn **Các hệ thống phân tán (INT1405)** – Nhóm 6, Học viện Công nghệ Bưu chính Viễn thông.

Hệ thống chia sẻ tệp tin ngang hàng lai (**Hybrid P2P**) tách biệt hoàn toàn luồng điều khiển và luồng dữ liệu: **Tracker** trung tâm lưu metadata và danh bạ peer/chunk trong **PostgreSQL**, còn dữ liệu tệp được chia nhỏ thành từng **chunk** và truyền trực tiếp giữa các **Peer** qua TCP.

---

## Kiến trúc tổng thể

```text
                    +-------------------------------------+
                    |  Tracker (TCP/JSON, đa luồng <=64)  | <---> PostgreSQL
                    +-------------------------------------+       (peers, files,
                       ^               ^               ^           chunks, peer_chunks)
          register /   |   get_peers / |   register /  |
          heartbeat    |   list_files  |   heartbeat   |
                       v               v               v
                  +--------+      +--------+      +--------+
                  | Peer A | ===> | Peer C | <=== | Peer B |
                  +--------+      +--------+      +--------+
                       get_chunk (TCP nhị phân, kiểm tra SHA-256)
```

- **Kênh điều khiển (`Peer ↔ Tracker`):** Khung TCP với tiền tố độ dài 4 byte unsigned big-endian + JSON UTF-8 (tối đa 1 MiB). Hỗ trợ 8 RPC: `register_peer`, `register_file`, `announce_chunks`, `get_peers`, `heartbeat`, `unregister_peer`, `list_files`, `network_status`.
- **Kênh dữ liệu (`Peer ↔ Peer`):** Lệnh `get_chunk` trả về header JSON kèm dữ liệu nhị phân thô (`data_length` byte). Chỉ Tracker kết nối trực tiếp tới PostgreSQL.

## Tính năng chính

- **Quản lý danh bạ & vòng đời Peer:** Gửi `heartbeat` định kỳ (5 giây), tự ẩn peer quá hạn TTL (20 giây) ngay khi truy vấn và luồng nền dọn dẹp dây chuyền `peer_chunks` trong khi giữ nguyên metadata tệp.
- **Uploader đa luồng & Tit-for-Tat:** Mô hình Dispatcher/Worker Pool với hàng đợi giới hạn (`--workers`, `--max-pending`), bộ điều tốc tổng băng thông (`--upload-rate`) và lập lịch ưu tiên theo đóng góp trong cửa sổ trượt 30 giây (3 lượt `ranked` / 1 lượt `optimistic`).
- **Downloader song song & chịu lỗi:** Xoay vòng nguồn theo `chunk_index`, xác minh **SHA-256 hai lớp** (mức chunk và mức toàn tệp), tự động **failover** khi Seeder lỗi/ngắt kết nối, hỗ trợ **resume** từ các `.part` hợp lệ và chế độ **vừa tải vừa chia sẻ lại** trên cùng một cổng.
- **Metadata `.torrent` v1:** Hỗ trợ xuất/nhập tệp `.torrent` đơn tệp chuẩn bencode (mặc định 128 KiB/piece trên Workspace) kèm trường mở rộng `x-sha256` và xác minh thêm SHA-1 từng piece.
- **Ứng dụng desktop P2P Workspace (PySide6):** Giao diện tiếng Việt tách vai trò **Tracker** và **Peer** cho mạng LAN, hỗ trợ tự khởi tạo PostgreSQL 18 tạm trong phiên và đi kèm chế độ **Demo một máy** (`Demo-mot-may.cmd`).

## Yêu cầu & cài đặt

- **Python 3.11+**
- **PostgreSQL 18** (cần thiết trên máy chạy Tracker)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Tạo cơ sở dữ liệu `p2p_tracker`, cập nhật `.env` rồi khởi tạo lược đồ bảng:

```powershell
.\.venv\Scripts\python.exe -m tracker.server --init-db-only
```

### Cấu hình `.env`

| Biến môi trường | Mặc định | Ý nghĩa |
|---|---|---|
| `POSTGRES_HOST`, `POSTGRES_PORT` | `127.0.0.1`, `5432` | Địa chỉ và cổng máy chủ PostgreSQL |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `p2p_tracker`, `p2p_app` | Thông tin đăng nhập cơ sở dữ liệu Tracker |
| `TRACKER_HOST`, `TRACKER_PORT` | `127.0.0.1`, `9000` | Địa chỉ lắng nghe / kết nối của Tracker |
| `HEARTBEAT_INTERVAL_SECONDS` | `5` | Chu kỳ peer gửi `heartbeat` (giây) |
| `PEER_TTL_SECONDS` | `20` | Thời gian sống của peer trước khi hết hạn (giây) |
| `SOCKET_TIMEOUT_SECONDS` | `5` | Thời gian chờ đọc/ghi socket (giây) |
| `TRACKER_MAX_CLIENTS` | `64` | Số kết nối đồng thời tối đa tại Tracker |
| `TRACKER_CLEANUP_INTERVAL_SECONDS` | `5` | Chu kỳ luồng nền dọn dẹp peer hết hạn (giây) |

## Hướng dẫn sử dụng

### 1. Giao diện desktop (P2P Workspace)

- **Chạy từ mã nguồn:** Mở `P2P-Studio.cmd` để chọn vai trò **Tracker** hoặc **Peer** trên mạng LAN, hoặc mở `Demo-mot-may.cmd` để chạy tự động kịch bản 4 nút (A, B, C, D) trên một máy.
- **Đóng gói ứng dụng Windows:** Cài `pyinstaller` trong `.venv` và chạy `./build-studio.ps1`. Gói thực thi nằm tại `dist/P2P-Workspace/P2P-Workspace.exe` (giữ thư mục `_internal` cùng cấp).
- **Hướng dẫn chạy đa máy (LAN / Radmin VPN):** Xem [LAN_DEMO.md](LAN_DEMO.md) và [KICH_BAN_DEMO.html](KICH_BAN_DEMO.html).

### 2. Dòng lệnh (CLI)

**Chạy Tracker:**
```powershell
python -m tracker.server
```

**Chạy Seeder (chia sẻ tệp, giới hạn băng thông 128 KiB/s):**
```powershell
python -m peer.uploader <FILE> --peer-id seed-a --port 7001 --chunk-size 131072 --workers 4 --upload-rate 131072
```

**Xuất tệp `.torrent`:**
```powershell
python -m common.metadata <FILE> --output <FILE>.torrent --chunk-size 131072
```

**Chạy Leecher (tải song song 4 worker, failover và tiếp tục chia sẻ lại tại cổng 7003):**
```powershell
python -m peer.downloader <FILE_ID> --workers 4 --peer-id leecher-a --serve-port 7003 --output-dir downloads
```
*(Bỏ `--peer-id` và `--serve-port` nếu chỉ tải xong rồi thoát; thêm `--chunk-index 0` để tải đơn lẻ một chunk.)*

**Đo hiệu năng Uploader (benchmark loopback):**
```powershell
python -m peer.uploader_bench --clients 24 --requests 256 --workers 4 --max-pending 64
python -m peer.uploader_bench --clients 4 --requests 8 --workers 2 --max-pending 8 --chunk-size 8192 --upload-rate 65536
```

## Kiểm thử tự động

Chạy các bài kiểm thử đơn vị và giao thức (không cần PostgreSQL):
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Chạy toàn bộ bộ kiểm thử (gồm PostgreSQL thật và E2E failover đa tiến trình):
```powershell
$env:TRACKER_TEST_DSN = 'host=127.0.0.1 port=5432 dbname=tracker_test user=tracker_test'
$env:TRACKER_UPLOADER_SOURCE = (Resolve-Path '.\peer\uploader.py').Path
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Cấu trúc mã nguồn

```text
common/        # Cấu hình (.env), framing TCP/JSON, luồng heartbeat và metadata .torrent
tracker/       # Máy chủ Tracker đa luồng, validation và lớp truy cập PostgreSQL
peer/          # Uploader, UploadPolicy (Tit-for-Tat), Downloader, Node hai chiều và benchmark
database/      # Lược đồ PostgreSQL (schema.sql)
gui/           # Giao diện P2P Workspace (PySide6) cho LAN và chế độ demo một máy
tests/         # Bộ kiểm thử tự động (unit, TCP, PostgreSQL, stress, E2E failover)
docs/          # Đặc tả giao thức (PROTOCOL.md), hướng dẫn kiểm chứng (DEMO_GUIDE.md) và báo cáo
samples/       # Tệp mẫu nhỏ dùng cho thử nghiệm
```

## Đối chiếu nội dung môn học INT1405

Tham chiếu theo *Distributed Systems: Principles and Paradigms* (Tanenbaum & Van Steen, ấn bản 2):

| Nội dung giáo trình | Triển khai trong hệ thống | Kiểm chứng |
|---|---|---|
| Mục 2.2.3, Hình 2-14 (tr. 53–54) | Peer tra cứu nguồn từ Tracker theo `file_id`/`chunk_index` và tải chunk trực tiếp từ peer sở hữu. | `tests/test_tracker_postgres.py`, `tests/test_tracker_e2e.py` |
| Bài thực hành 18 (tr. 68) | Một Seeder phân phối cho 3 client tải song song; sau khi Seeder rời mạng, client thứ 4 tải lại từ 3 peer đó. | [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md#chapter-2-exercise-18) |
| Lecture 02, slide 12 & 19 | Khung JSON UTF-8 tiền tố 4 byte big-endian trên TCP; Tracker trả địa chỉ hiện hành của nguồn. | `common/framing.py`, `tests/test_tracker_tcp.py` |
| Mục 3.1.2, Hình 3-3 (tr. 77) | Tracker giới hạn kết nối đồng thời; Uploader dùng Dispatcher/Worker Pool có hàng đợi giới hạn. | `tests/test_tracker_tcp.py`, `tests/test_uploader_pool.py` |
| Mục 3.4 (tr. 91) | Heartbeat 5 giây, TTL 20 giây; ẩn peer hết hạn ngay khi truy vấn và xóa dây chuyền `peer_chunks`. | `tests/test_tracker_postgres.py` |

## Nhóm thực hiện (Nhóm 6 – INT1405)

| Thành viên | Phân hệ phụ trách |
|---|---|
| **Lương Thị Như Huỳnh** | Tracker TCP/JSON, cơ sở dữ liệu PostgreSQL, metadata, heartbeat/TTL và kiểm thử tích hợp |
| **Lê Tiến Hưng** *(Nhóm trưởng)* | Chia chunk, SHA-256, Uploader pool, điều tốc Tit-for-Tat, `.torrent`, giao diện P2P Workspace |
| **Võ Nguyễn Bảo Hưng** | Downloader song song, xác minh SHA-256 hai lớp, failover, resume và chế độ chia sẻ lại |
