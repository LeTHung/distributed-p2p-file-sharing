# Nghiệm thu P2P Workspace trên ba laptop

Trạng thái ban đầu **chờ chạy thực tế**. Dùng ba laptop Windows riêng, cùng phiên bản ứng dụng. Mỗi máy giải nén ZIP vào thư mục có quyền ghi, giữ nguyên `_internal` cạnh `P2P-Workspace.exe`. Nhấp đúp **P2P-Workspace.exe** để chọn Tracker hoặc Peer. File **Demo-mot-may.cmd** chỉ dành cho kiểm thử tự động trên một máy có PostgreSQL 18. Chỉ dùng mạng LAN riêng có cho phép các máy kết nối trực tiếp. Giao thức demo dùng danh tính tự khai, truyền TCP không mã hóa. Chọn tệp mẫu không nhạy cảm.

## 1. Kết nối

| Người | Không gian | Các bước |
|---|---|---|
| Huỳnh | Tracker | Cài PostgreSQL 18 tại `C:\Program Files\PostgreSQL\18` với server và công cụ dòng lệnh. Chọn IPv4 Wi-Fi của máy mình, cổng 9000, tích PostgreSQL 18 tạm rồi bấm **Bật Tracker**. Chờ Trực tuyến. Gửi IP và cổng cho nhóm. |
| Tiến Hưng | Peer | Chọn IPv4 Wi-Fi của mình. Nhập IP Huỳnh, cổng Tracker 9000, tên Tiến Hưng, cổng peer 7001, tốc độ 256 KiB/s, 4 worker. Bấm **Kết nối**. |
| Bảo Hưng | Peer | Chọn IPv4 Wi-Fi của mình. Nhập IP Huỳnh, cổng Tracker 9000, tên Bảo Hưng, cổng peer 7003, tốc độ 256 KiB/s, 4 worker. Bấm **Kết nối**. |

Hai máy Peer chỉ cần bản đóng gói. Mỗi tên có hậu tố ngẫu nhiên để tránh trùng trong cùng phiên. Mỗi Peer sử dụng một cổng cho mọi tệp. Một máy có thể mở thêm cửa sổ với cổng khác. Giữ Tracker chạy trong suốt buổi. Database tạm chỉ tồn tại trong phiên Tracker. Muốn lưu lâu dài thì bỏ chọn, chuẩn bị database và .env theo README. Giữ PostgreSQL trên máy Tracker.

Nếu hệ thống hỏi quyền truy cập mạng, chỉ cho phép ứng dụng trên mạng riêng của nhóm. Kiểm tra đúng IP Wi-Fi thay vì VPN, máy ảo hoặc 127.0.0.1. Nếu thấy danh sách nhưng tải không được, kiểm tra cổng TCP đến máy Peer và chế độ cô lập thiết bị của Wi-Fi. Xem **Nhật ký** ở máy gặp lỗi.

## 2. Tải hai chiều và kiểm tra torrent

1. Tiến Hưng bấm **Chia sẻ nhiều tệp**, giữ Ctrl chọn X và Y (mỗi file khoảng 8 MiB). Bảo Hưng chia sẻ Z có nội dung khác. Đợi tên tệp xuất hiện. Không sửa file gốc khi đang chia sẻ.
2. Tiến Hưng bấm **Xuất .torrent** rồi chọn X và nơi lưu. Chỉ chuyển metadata này cho Bảo Hưng bằng USB. Bảo Hưng bấm **Nhập .torrent** và chọn metadata. Ứng dụng tự đối chiếu với Tracker và bắt đầu tải.
3. Khi X đang tải, Bảo Hưng chọn Y trong danh sách rồi bấm **Tải và seed**. Tiến Hưng tải Z cùng lúc. Chụp hàng tiến độ từng tệp. **Mở thư mục tải** để kiểm tra thư mục con `<file_id>/completed` sau khi ghép.
4. Mở **Tit-for-Tat & failover**. Quan sát điểm đóng góp, nguồn nhận chunk và số lượt ưu tiên. Để có tranh chấp thực, mở thêm Peer trên máy Huỳnh (7002) và cùng yêu cầu X từ Tiến Hưng sau khi Tiến Hưng nhận dữ liệu Z từ Bảo Hưng. Giữ giới hạn gửi dương. Điểm giảm theo hai cửa sổ 30 giây. Lượt ranked ưu tiên đóng góp cao, mỗi lượt thứ tư ưu tiên người đợi lâu nhất. Không kết luận ưu tiên từ một lượt tải đơn nguồn.
5. Nếu một tác vụ lỗi, xem nhật ký. Khi nguồn trở lại, chọn lại cùng tệp với đúng kiểu nhập trong phiên để thử lại. Để đổi metadata sau lỗi hash, dừng và kết nối lại. Dừng peer cũng dừng chia sẻ mọi tệp trong phiên.

## 3. Kiểm tra hai nguồn, failover, heartbeat

1. Dùng file W mới khoảng 16 MiB. Chép **cùng một bản** cho Tiến Hưng và Huỳnh. Huỳnh giữ cửa sổ Tracker, mở thêm Peer ở cổng 7002 nếu chưa mở. Cả hai chia sẻ W. Bảo Hưng tải W.
2. Chờ nhật ký bên nhận có chunk thành công từ hai ID. Khi tải khoảng 30–40%, ngắt Wi-Fi của **Tiến Hưng** để mô phỏng mất mạng bất ngờ. Không tắt Tracker. Chờ Bảo Hưng tải tiếp từ Huỳnh. Ghi lại sự kiện FAILOVER và nguồn thay thế. Nếu chỉ ngắt sau khi đã nhận xong, thử lại bằng file mới lớn hơn.
3. Huỳnh quan sát **Mạng & heartbeat**. Tuổi heartbeat của Tiến Hưng tăng rồi hàng biến mất sau TTL và lần làm mới tiếp theo. Cấu hình mặc định gửi heartbeat mỗi 5 giây, TTL 20 giây, giao diện hỏi mỗi 2 giây. Nút Dừng chủ động hủy đăng ký ngay nên không dùng nút này để đo TTL.
4. Sau khi tải xong, dừng Peer 7002, giữ Peer Bảo Hưng đang chạy. Tiến Hưng đóng phiên cũ, nối Wi-Fi, chọn lại IP rồi kết nối phiên mới. Tải W vào thư mục phiên mới. Kiểm tra nguồn duy nhất là Bảo Hưng.
5. Dừng các Peer trước, Tracker cuối cùng. Không xóa bằng chứng tải.

## 4. Biên bản

| Hạng mục | Kết quả và bằng chứng cần lưu |
|---|---|
| Ngày, phiên bản, ba laptop | Ghi tên máy, IP LAN và cổng từng phiên |
| Nhiều tệp hai chiều | Ảnh tiến độ và trạng thái đã ghép X, Y, Z |
| Torrent | Tên X, SHA-256 file gốc và file nhận, kết quả xác minh piece |
| Tit-for-Tat | Ảnh điểm hai peer và nhật ký TFT grant |
| Failover | Ảnh hai nguồn trước lỗi, thời điểm ngắt, chunk nhận lại, kết quả W |
| TTL | Ảnh peer trước và sau hết hạn |
| Chia sẻ lại | Nhật ký tải W từ Bảo Hưng khi hai nguồn ban đầu đã dừng |

Chỉ ghi đạt từng mục khi có bằng chứng thực tế. Đối chiếu SHA-256 độc lập nếu cần bằng PowerShell `Get-FileHash -Algorithm SHA256 -LiteralPath 'D:\DuongDan\W.bin'` trên máy nguồn và máy nhận.
