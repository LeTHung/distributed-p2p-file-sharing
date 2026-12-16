# BitTorrent Lite Hybrid P2P File Sharing

Đồ án cuối kỳ môn Các hệ thống phân tán INT1405 - Nhóm 6.

Hệ thống cho phép nhiều peer cùng chia sẻ một file theo từng chunk. Tracker trung tâm chỉ quản lý metadata và directory peer/chunk bằng PostgreSQL; dữ liệu chunk truyền trực tiếp giữa các peer qua TCP.

## Bộ demo Windows cho nhóm

Tải [P2P-Workspace.zip và Bo-demo-Nhom6.zip](https://github.com/LeTHung/distributed-p2p-file-sharing/releases/tag/demo-2026-12-17) từ mục Assets của bản thử nghiệm. Giải nén cả hai. Mở `KICH_BAN_DEMO.html` trong bộ mẫu bằng trình duyệt để chọn một laptop, ba laptop cùng LAN hoặc ba laptop qua Radmin VPN. Chạy `P2P-Workspace.exe` để thao tác thủ công hoặc `Demo-mot-may.cmd` để chạy tự động trên máy có PostgreSQL 18.

- [Kịch bản và phân công từng thành viên](KICH_BAN_DEMO.html)
- [Đánh giá chức năng và các mục cần nghiệm thu](REVIEW_NGHIEM_THU.md)

## Chạy trên mạng LAN

Xem [hướng dẫn và biên bản nghiệm thu ba laptop](LAN_DEMO.md). Chọn **Tracker** hoặc **Peer** trên thanh đầu. Mỗi Peer sử dụng một ID và cổng cho nhiều tệp đồng thời. Muốn chạy thử A/B/C/D trên một máy, nhấp đúp **Demo-mot-may.cmd** cạnh ứng dụng.

RPC `network_status` dùng cùng khung JSON với `list_files`. Kết quả có `ttl` tính bằng giây và `nodes` với peer_id, host, port, age, files, chunks. Age là tuổi lần cập nhật gần nhất, files và chunks là số tệp và chunk đã công bố. Sơ đồ hiển thị tối đa 6 peer đăng ký, bảng hiển thị toàn bộ danh sách trả về. Lưu lượng và quyết định Tit-for-Tat lấy từ phiên Peer cục bộ.

**Nhập .torrent** hỗ trợ một file v1 đã có nguồn trên Tracker nội bộ, cỡ piece bằng cỡ chunk (mặc định 128 KiB). Trường mở rộng x-sha256 nằm ngoài info. Nếu thiếu, ứng dụng tìm bản ghi duy nhất theo tên, kích thước và cỡ piece. Peer dùng SHA-256 của hệ thống và kiểm tra thêm SHA-1 từng piece trước khi ghi. Giới hạn metadata nhập 8 MiB. Không hỗ trợ torrent nhiều file, DHT hoặc tracker BitTorrent công cộng.

## Phân công

| Thành viên | Vai trò | Phạm vi chính |
|---|---|---|
| Lương Thị Như Huỳnh | Student 1 - Tracker | Tracker, PostgreSQL, metadata, heartbeat, directory và tích hợp |
| Lê Tiến Hưng | Student 2 - Seeder/Uploader | Chia file, hash, đăng ký file/chunk, peer server, worker và throttling |
| Võ Nguyễn Bảo Hưng | Student 3 - Leecher/Downloader | Truy vấn peer, tải song song, xác minh hash, failover và ghép file |

Tài liệu kế hoạch, quy tắc, giao thức và demo được lưu trên [Google Drive của nhóm](https://drive.google.com/drive/u/0/folders/1eXti4kdNvFuTGrBXi3ccLNkYgyXzfiJ6). GitHub là nguồn chính của code, issue và pull request.

## Công nghệ đã chốt

- Python 3.11+
- TCP socket, JSON UTF-8 và length prefix 4 byte
- `threading` cho xử lý đồng thời
- PostgreSQL và `psycopg`
- Nhiều tiến trình chạy trên cùng một máy khi demo

## Cấu trúc code

```text
common/      # framing TCP, cấu hình và các tiện ích dùng chung
tracker/     # Student 1 triển khai Tracker và lớp truy cập PostgreSQL
peer/        # Student 2 và Student 3 triển khai Seeder và Leecher
database/    # Schema PostgreSQL
tests/       # Test tự động cho các thành phần dùng chung
samples/     # Chỉ file mẫu nhỏ, vô hại
```

## Khởi động môi trường

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Tạo database `p2p_tracker`, điền thông tin vào `.env`, rồi chạy `database/schema.sql`. Không commit `.env`, password, token hoặc file demo lớn.

## Hợp đồng kỹ thuật không được tự ý đổi

- `file_id` là SHA-256 hex chữ thường của toàn bộ nội dung file.
- `chunk_index` bắt đầu từ `0`; chunk cuối có thể ngắn hơn `chunk_size`.
- Header của mọi thông điệp TCP là 4 byte unsigned big-endian, biểu diễn độ dài JSON UTF-8 đi sau.
- Request Tracker: `register_peer`, `register_file`, `announce_chunks`, `get_peers`, `heartbeat`, `unregister_peer`, `list_files`.
- Request giữa peer: `get_chunk`.
- Chỉ Tracker được kết nối PostgreSQL. Peer không truy cập database trực tiếp.

## Cách làm việc

1. Lấy issue được giao theo tuần trên GitHub.
2. Cập nhật `develop` bằng `git pull --ff-only origin develop`, rồi tạo nhánh `feature/<vai-tro>-week<N>` cho phần việc mới; không push trực tiếp lên `develop`.
3. Chạy kiểm tra liên quan; commit ghi rõ phần việc và issue, push nhánh feature rồi tạo PR có nhánh đích `develop`. Fetch lại để tránh đè thay đổi của thành viên khác; không force-push.
4. Nhóm trưởng Lê Tiến Hưng review và quyết định merge PR vào `develop`, hoặc yêu cầu thực hiện merge cụ thể. Không tạo thêm nhánh tích hợp tạm cho từng tuần.
5. Chỉ đưa bản hoàn chỉnh từ `develop` lên `main` sau khi nhóm trưởng xác nhận riêng. Không push code đang phát triển lên `main`.

Mốc tuần 1 là: Leecher hỏi Tracker, tải được một chunk từ Seeder và kiểm tra SHA-256 đúng.

## Leecher tuần 1

Sau khi Tracker và Seeder đã chạy, lấy `file_id` từ log Seeder rồi tải một chunk:

```powershell
python -m peer.downloader <file_id> --chunk-index 0 --output-dir downloads
```

Kết quả nằm ở `downloads/<file_id>/0.part`, chỉ lưu sau khi đúng độ dài và SHA-256.
Leecher nhận được cả metadata top-level của Tracker hiện tại lẫn trường `file`
theo hợp đồng Drive. Nếu nguồn lỗi hoặc hash sai, thử peer tiếp theo trong danh
sách đã nhận; chưa có tải song song/ghép toàn file hoặc hỏi lại Tracker khi hết nguồn.

Thử riêng với Seeder bằng `--peer-host 127.0.0.1 --peer-port 7001`
và bắt buộc `--expected-hash <chunk_hash>`; thiếu hash sẽ bị từ chối.
Seeder gửi heartbeat theo cấu hình (mặc định 5 giây), nên vẫn được tìm thấy
sau TTL 20 giây khi đang chạy. Ctrl+C dừng phục vụ và unregister; nếu bị tắt
cưỡng bức, Tracker loại peer theo TTL. Khi heartbeat lỗi, Seeder thử đăng ký
và announce lại toàn bộ nguồn. Không xem test tải một chunk là nghiệm thu đa nguồn.

Xem [kịch bản nghiệm thu tuần 1](WEEK1_DEMO.md) để chạy ba terminal và lưu log.

## Leecher tuần 2

Tải song song toàn bộ file từ nhiều Seeder, tự động ghép file và kiểm tra SHA-256:

```powershell
python -m peer.downloader <file_id> --workers 4 --output-dir downloads
```

Kết quả file hoàn chỉnh được lưu tại `downloads/<file_id>/completed/<file_name>`
sau khi mã băm khớp với `file_id`. File `.part` được giữ khi thất bại để resume,
chỉ dọn sau khi ghép thành công. Tên file chỉ là basename, không được chỉ định
đường dẫn. Đầu ra được ghi tạm và thay thế nguyên tử sau kiểm tra hash.

Seeder tuần 2 có `--workers` (mặc định 4), `--max-pending` (mặc định 16).
Chạy hai Seeder cùng file và chunk_size, khác peer_id/port; Leecher xoay nguồn
theo index để sử dụng cả hai kể cả khi cả hai giữ đầy đủ file. Xem
[hướng dẫn tích hợp tuần 2](WEEK2_DEMO.md).

## Tuần 3

Seeder giới hạn tổng payload bytes/giây qua `--upload-rate` (0: unlimited),
giữ giới hạn worker/queue. Ví dụ chunk 64 KiB ở tổng rate 128 KiB/s:

```powershell
python -m peer.uploader FILE --peer-id seeder-a --port 7001 --chunk-size 65536 --workers 4 --upload-rate 131072
```

Leecher thử nguồn dự phòng khi socket/hash lỗi, hỏi lại Tracker tối đa hai
vòng sau danh sách ban đầu, không tự chọn mình làm nguồn. Không có nguồn
thì báo chờ và giữ .part hợp lệ để chạy lại/resume. Để vừa tải vừa phục vụ
chunk hợp lệ và tiếp tục chia sẻ file sau khi tải xong:

```powershell
python -m peer.downloader FILE_ID --peer-id leecher-a --serve-port 7003 --workers 2
```

Lệnh này giữ tiến trình chạy đến Ctrl+C. Địa chỉ thực được register trước
khi announce; heartbeat duy trì nguồn. Chỉ chunk đã kiểm tra mới được công
bố; serve từ .part hoặc completed/ sau ghép. Chỉ dùng --peer-id riêng cho
từng tiến trình. Không có --peer-id thì chỉ tải và thoát. Alias --peer_id
vẫn được hỗ trợ. Xem [kịch bản demo tuần 3](WEEK3_DEMO.md).

## Seeder tuần 4

Chạy workload TCP nhiều client, xác minh hash và ghi report JSON/log:

```powershell
python -m peer.uploader_bench --clients 24 --requests 256 --workers 4 --max-pending 64
python -m peer.uploader_bench --clients 4 --requests 8 --workers 2 --max-pending 8 --chunk-size 8192 --upload-rate 65536
```

Mỗi lần tạo thư mục riêng trong `data/week4-evidence/`; `report.json` có
kết quả từng request, latency p50/p95, throughput và counters của worker pool.
Exit code 0 chỉ khi mọi request đúng hash và các kiểm tra capacity đều đạt.
Đây là benchmark uploader trên loopback; không thay thế bài demo Tracker–peer
thật hoặc video bảo vệ. Xem [hướng dẫn trình bày Seeder tuần 4](peer/UPLOADER_WEEK4.md)
và [kết quả đã đo](docs/UPLOADER_WEEK4_RESULTS.md).

## P2P Studio trên Windows

Mở **P2P-Studio.cmd** sau khi tạo .venv và cài requirements.txt.
Để đóng gói, cài PyInstaller 6.22.3 trong .venv, chạy `./build-studio.ps1`
từ PowerShell, rồi mở `dist/P2P-Workspace/P2P-Workspace.exe`. Giữ thư mục
`_internal` cạnh exe khi sao chép. Thư mục ứng dụng cần cho phép ghi dữ liệu.

**Demo-mot-may.cmd** mở cửa sổ riêng và tự chạy kịch bản trên máy này. Khi chạy từ mã nguồn, dùng file cùng tên ở thư mục gốc sau khi cài môi trường. Kịch bản tự tạo tệp 2 MiB, khởi động PostgreSQL 18 tạm (cần cài trong
Program Files), Tracker và hai Seeder. Peer C tải từ hai nguồn. Khoảng 40%,
ứng dụng ngắt A và kiểm tra C chuyển sang B. Khi C ghép xong, B dừng và ứng dụng
chờ hết TTL trước khi D tải từ C. Kết quả yêu cầu cả hai SHA-256 khớp nguồn.
Mở **Tệp chia sẻ → Mở kết quả** để xem demo.json, events.log và hai bản tải.
Bấm **Dừng tất cả** trước khi chạy lại. Đóng cửa sổ sẽ dừng các tiến trình
và dọn cụm PostgreSQL tạm. File tải nằm dưới downloads của ứng dụng.

**Thao tác thủ công trong cửa sổ Demo một máy**

1. Vào Tệp chia sẻ, chọn file hoặc tạo mẫu 8 MiB. Vào Quản lý peer, chỉnh cổng,
   rate và worker trước khi bật. Bỏ chọn PostgreSQL tạm nếu dùng database đã
   cấu hình trong .env cạnh ứng dụng. Bật Tracker rồi chờ trạng thái trực tuyến.
2. Bật A và B, chờ đăng ký rồi bấm Tải và seed ở C hoặc D. Truyền dữ liệu hiển thị
   các chunk đã xác minh theo nguồn, mỗi ô có thể gộp nhiều chunk với file lớn.
3. Tổng quan hiển thị tốc độ theo byte gửi xong và byte đã xác minh trong từng
   khoảng lấy mẫu. Đường chuyển động là sự kiện nhận chunk thành công.
4. Tit-for-Tat hiển thị điểm ở lần cập nhật gần nhất và các lượt cấp khi có
   cạnh tranh. Nhật ký hỗ trợ lọc theo peer, heartbeat, FAILOVER, TFT và lưu ra tệp.

### Chính sách trao đổi

Peer vừa tải vừa chia sẻ gửi peer_id trong get_chunk. Trường này tùy chọn,
dùng danh tính tự khai trong môi trường demo. Mỗi peer cộng số byte nhận từ
từng nguồn sau khi kiểm tra hash và ghi chunk thành công. Điểm là tổng byte
của cửa sổ 30 giây hiện tại và cửa sổ ngay trước đó, lưu trong bộ nhớ theo phiên.
Khi giới hạn upload dương, ba trong bốn lượt gửi block ưu tiên điểm cao nhất,
lượt thứ tư chọn người đợi lâu nhất. Đồng điểm dùng FIFO. Rate 0 bỏ pacing
và ưu tiên. Peer chỉ seed từ file gốc thường có điểm bằng nhau.
Log TFT credit thể hiện đóng góp và TFT grant thể hiện quyết định khi tranh chấp.
Để kiểm tra xếp hạng, chạy python -m unittest discover -s tests -p test_reciprocity.py.

### Metadata

Xuất .torrent tạo metainfo BitTorrent v1 dạng bencode cho một tệp, dùng SHA-1
từng piece, không cấu hình tracker công cộng. CLI tương đương là
python -m common.metadata FILE --chunk-size 131072 --output FILE.torrent.
Đuôi .torrent.json vẫn dùng SHA-256 và giao thức Tracker TCP riêng của nhóm.
Dashboard dùng file nguồn và Tracker nội bộ để truyền dữ liệu. Việc xuất
metainfo không cung cấp kết nối tới swarm BitTorrent bên ngoài.
