# Tin tức Discord cho TH True Meow

1. Tạo bot Discord cho luồng xuất bản. Bật [Message Content Intent](https://docs.discord.com/developers/events/gateway#message-content-intent) và cấp quyền **View Channel**, **Read Message History** trên các kênh công bố. Giới hạn quyền đăng bài ở các kênh này cho admin hoặc biên tập viên.
2. Thêm token bot vào GitHub Actions secret **DISCORD_BOT_TOKEN**. Thêm ít nhất một Actions variable trong bảng bên dưới với ID kênh tương ứng. Tuyệt đối tránh dùng kênh riêng chứa trao đổi nội bộ làm nguồn. Nội dung xuất bản vào news.json đọc được công khai.
3. Đưa workflow vào nhánh mặc định và chạy **Publish Discord news** từ tab Actions. Workflow đọc tối đa 50 tin gần nhất của mỗi kênh, xuất tối đa 32 bài mới nhất và chạy định kỳ hai lần mỗi giờ. GitHub có thể chạy muộn hơn lịch. Workflow cần quyền ghi vào nhánh chứa tệp dữ liệu. Nếu dùng repo dữ liệu riêng, giữ nguyên đường dẫn của workflow, script và launcher-data trong repo đó.
4. Đặt biến **TH_MEOW_NEWS_URL** khi chạy hoặc build launcher. Giá trị là URL Raw đến file news.json, ví dụ https://raw.githubusercontent.com/OWNER/REPO/main/launcher-data/news.json. Sau khi cấu hình URL lần đầu, thay đổi nội dung trên Discord có thể xuất bản mà không cần build lại app.

| Actions variable | Nội dung |
| --- | --- |
| NEWS_CHANNEL_ID | Tin tức cộng đồng |
| NOTICE_CHANNEL_ID | Thông báo |
| EVENT_CHANNEL_ID | Sự kiện |
| UPDATE_CHANNEL_ID | Cập nhật |
| MAINTENANCE_CHANNEL_ID | Thông báo bảo trì |

Admin đăng nội dung dạng văn bản trong kênh đã cấu hình:

```text
!launcher
Mở đăng ký sự kiện xây dựng
Đăng ký trong Discord trước 20 giờ thứ Sáu.
```

Dòng đầu là !launcher, tiếp theo là tiêu đề và nội dung. Giới hạn tiêu đề 100 ký tự và nội dung 2.000 ký tự. Bot và webhook không được xuất bản. Launcher chỉ hiển thị văn bản, không nhúng ảnh, HTML hay dữ liệu tài khoản từ Discord.

Launcher kiểm tra khi đăng nhập và làm mới định kỳ khoảng hai phút. Nếu không tải được hoặc dữ liệu mới không hợp lệ, launcher dùng tệp hợp lệ gần nhất của nguồn đó. Nếu chưa có nguồn hoặc bộ nhớ đệm, launcher hiển thị các bài hướng dẫn tích hợp sẵn.
