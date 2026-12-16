# Rà soát BitTorrent-Lite · Nhóm 6 · 17/12/2026

**Đủ chức năng cơ bản để diễn tập. Chờ nghiệm thu ba máy.** Phạm vi là đề Track A trong ảnh và mã nguồn c992ef1 trên feature/separate-demo-launcher. Bản nền develop 612bd8e có giao diện LAN. Commit c992ef1 tách nút demo thành file chạy riêng. Bản main chưa phát hành. Dùng ZIP Workspace đi cùng kịch bản.

| Tiêu chí | Kết quả và nơi kiểm tra |
|---|---|
| Tracker, metadata, thư mục chunk | common/metadata.py, tracker/server.py, tracker/database.py. Có metainfo, đăng ký, truy vấn nguồn, xử lý đồng thời, heartbeat và TTL. Nêu rõ thư viện tạo metadata phía máy giữ file. Tracker lưu và tra cứu. |
| Uploader | peer/uploader.py và peer/upload_policy.py. Dispatcher, worker, giới hạn hàng đợi, đọc block, kiểm tra hash và ưu tiên theo đóng góp khi có cạnh tranh. |
| Downloader | peer/downloader.py, peer/node.py. Xoay nguồn theo chỉ số chunk, tải song song, kiểm tra trước khi công bố, ghép và đối chiếu SHA-256, chuyển nguồn khi có bản sao. |
| Peer hai chiều | Một ID và một cổng cho nhiều tệp, giới hạn gửi dùng chung, worker tải áp dụng theo tệp. |
| Giao diện | gui/workspace.py và gui/main.py. Workspace dùng hai vai trò, kịch bản một máy có bộ khởi chạy riêng. Sơ đồ hiển thị đăng ký, nhật ký nhận từng chunk mới chứng minh đường dữ liệu. |

## Bằng chứng và giới hạn

- Chạy lại 116 kiểm thử bằng unittest với PostgreSQL tạm và uploader thật. 116 đạt trong 186,253 giây, gồm nhiều tệp hai chiều, sai hash, hết TTL, restart, tải đồng thời, xếp lịch và mất nguồn giữa chunk. Kết quả demo tự động đã lưu trước đó cho thấy verified và failover đều true.
- Chưa có kết quả chạy thật trên ba laptop cùng LAN hoặc Radmin VPN. Đánh dấu riêng từng môi trường khi thực hiện. Không dùng cùng một laptop mở nhiều cửa sổ để kết luận mạng liên máy đã đạt.
- Ưu tiên kiểm tra trước khi bảo vệ: cổng Peer truy cập được giữa các máy, W có hai nguồn trước lúc bắt đầu và nguồn còn lại giữ đủ chunk, tốc độ không đặt 0 khi chứng minh Tit-for-Tat.
- Với lỗi giữa lúc tải, ứng dụng thử số lần hữu hạn. Tệp lỗi có thể thử lại trong phiên. Khi Tracker hỏng, không có Tracker dự phòng. Heartbeat mặc định của Workspace là 5 giây, TTL 20 giây. Kịch bản tự động rút ngắn hai mốc này.
- Torrent v1 một tệp đã có nguồn trên Tracker nội bộ. Giới hạn đọc .torrent 8 MiB, khung JSON điều khiển tối đa 1 MiB. File lớn với nhiều hash có thể vượt giới hạn khung. Không suy rộng kết quả file mẫu cho file nhiều GB.
- Điểm Tit-for-Tat dựa trên ID tự khai trong phiên. Mạng tin cậy và tệp mẫu phù hợp phạm vi bài tập. Bộ test không chứng minh khả năng chống giả mạo hay bảo mật sản phẩm.
- Khi nhiều file tải đồng thời, thông báo failover trên GUI đối chiếu theo số chunk. Để bằng chứng rõ ràng, chờ X, Y, Z hoàn thành rồi mới thử lỗi với riêng W. Chụp log đúng thời điểm vì số dòng trên màn hình có giới hạn.
- Tiêu chí hoàn thiện cuối: lưu bằng chứng theo kịch bản, ghi kết quả ba laptop, chỉ phát hành main sau khi nhóm nghiệm thu.
