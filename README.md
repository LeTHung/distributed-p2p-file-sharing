# BitTorrent Lite Hybrid P2P File Sharing

Đồ án cuối kỳ môn Các hệ thống phân tán INT1405 - Nhóm 6.

Hệ thống cho phép nhiều peer cùng chia sẻ một file theo từng chunk. Tracker trung tâm chỉ quản lý metadata và directory peer/chunk bằng PostgreSQL; dữ liệu chunk truyền trực tiếp giữa các peer qua TCP.

## Đối chiếu Track A với giáo trình

Các số trang dưới đây theo bản in *Distributed Systems: Principles and Paradigms*, Tanenbaum và Van Steen, ấn bản 2.

| Nội dung | Cách nhóm triển khai | Bằng chứng |
|---|---|---|
| Mục 2.2.3, Hình 2-14, tr. 53–54 và Lecture 01, slide 16 | Peer hỏi Tracker để tìm nguồn theo `file_id` và chỉ số chunk. Peer kết nối trực tiếp đến nguồn để lấy dữ liệu. | `test_week2_get_peers_returns_nested_metadata_and_requested_intersections` và `test_tracker_e2e.py` |
| Bài thực hành 18, tr. 68 | Một Seeder ban đầu cung cấp file cho ba client cùng tải. Khi Seeder rời mạng, client đến sau lấy file từ các peer đã tải xong. | [Cách chạy bài 18](docs/DEMO_GUIDE.md#chapter-2-exercise-18) |
| Lecture 02, slide 12 và 19 | TCP truyền JSON UTF-8 với tiền tố độ dài 4 byte big-endian. Tracker trả địa chỉ hiện tại của nguồn. | `common/framing.py` và `tests/test_tracker_tcp.py` |
| Mục 3.1.2, Hình 3-3, tr. 77 và Lecture 04, slide 5 | Tracker giới hạn số luồng xử lý đồng thời. Uploader của Student 2 nhận kết nối rồi giao cho nhóm worker đọc và gửi chunk. | `test_real_tcp_concurrent_registration_heartbeat_and_queries` và `test_uploader_pool.py` |
| Mục 3.4, tr. 91 và Lecture 04, slide 8 | Peer gửi heartbeat mỗi 5 giây. Sau 20 giây không gia hạn, Tracker ẩn peer khỏi truy vấn. Tác vụ dọn dẹp xóa peer và quyền sở hữu chunk, giữ metadata file. | `test_expiry_during_row_lock_wait_rejects_heartbeat_and_announce` và `test_background_cleanup_cascades` |

**Điểm khác Hình 2-14.** Trong sách, tệp `.torrent` dẫn người dùng đến Tracker. Trong bản Lite, người dùng kết nối tới Tracker của nhóm trước khi nhập tệp. Workspace dùng danh mục `list_files` để đối chiếu metadata. Nhóm dùng Tracker TCP/JSON riêng thay cho máy chủ Web gợi ý trong bài 18. Khi demo, hãy dùng cùng địa chỉ Tracker trên các máy. Tệp `.torrent` xuất ra không cung cấp địa chỉ Tracker cho ứng dụng BitTorrent công cộng.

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
- Tracker hỗ trợ `register_peer`, `register_file`, `announce_chunks`, `get_peers`, `heartbeat`, `unregister_peer`, `list_files` và `network_status`.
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
Leecher ưu tiên metadata trong `file` và vẫn đọc được phản hồi cũ chỉ có metadata
ở cấp ngoài. Khi dùng `--chunk-index`, Leecher thử các nguồn đã nhận cho một chunk.
Bỏ tùy chọn này để tải song song, tìm lại nguồn và ghép toàn bộ file.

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

CLI xuất `.torrent` mặc định theo Workspace (128 KiB mỗi piece). Khi dùng
Seeder dòng lệnh với Workspace, đặt cùng cỡ chunk cho Seeder.

```powershell
python -m common.metadata FILE --output FILE.torrent
python -m peer.uploader FILE --peer-id seed-a --port 7001 --chunk-size 131072
```

Nếu file đã đăng ký với cỡ chunk khác, thêm `--chunk-size` đúng bằng giá trị đã đăng ký
khi xuất torrent. Seeder dòng lệnh và định dạng JSON (`.torrent.json`) vẫn mặc định
1 MiB. Địa chỉ Tracker được cấu hình riêng. Torrent v1 chứa SHA-1 từng piece và
`x-sha256` của toàn file, không chứa URL `announce`. Giới hạn 8 MiB áp dụng cho
tệp metadata `.torrent` khi xuất và nhập. Nếu trường `x-sha256` có mặt nhưng
rỗng hoặc sai định dạng, ứng dụng sẽ từ chối tệp. Chỉ khi thiếu hẳn trường này,
ứng dụng mới tìm theo tên, kích thước và cỡ piece, với đúng một kết quả.

Với file chỉ có một chunk, `chunk_hash` phải trùng `file_id` vì cả hai cùng băm
toàn bộ nội dung bằng SHA-256. Tên tệp giới hạn ở 255 đơn vị UTF-16 để tương thích
với Windows. Một số ký tự như emoji chiếm hai đơn vị. Tránh đường dẫn,
tên thiết bị như `NUL.txt`, ký tự cấm và tên kết thúc bằng dấu chấm hoặc khoảng trắng.

Khi đọc `get_peers`, dùng `file.chunks` để lấy đầy đủ hash. Tracker chỉ gửi thêm
bản sao metadata ở cấp ngoài khi phản hồi vừa khung 1 MiB. Nếu metadata cùng một
nguồn giữ đủ chunk đã vượt giới hạn, hãy tăng cỡ chunk trước khi đăng ký.
Xem [giao thức](docs/PROTOCOL.md) và [cách chạy thử](docs/DEMO_GUIDE.md).
