# BangBang iOS

Chơi **BangBang Offline** ([VuongGiaKayn98/BangBang_Offline](https://github.com/VuongGiaKayn98/BangBang_Offline)) trên iPhone/iPad, không cần PC.

## Cài đặt

1. Vào mục **Releases**, tải file `BangBang-1.0.x.ipa` mới nhất.
2. Cài bằng eSign / TrollStore / Sideloadly.
3. Mở app. Lần đầu bấm **Tải dữ liệu**, app tự tải khoảng 2,9 GB dữ liệu game (nên dùng Wi-Fi). Bị mất mạng thì app sẽ tải tiếp từ chỗ đang dở.
4. Đăng nhập tài khoản mẫu: `html5_m5_xayda` / `nxAZXXe5MzepFg`.

## Điều khiển

- **Cần điều khiển** (góc trái dưới): di chuyển tank.
- **Chạm hoặc giữ ngón tay trên bản đồ**: ngắm và bắn.
- **R / E / Space / Q** trên thanh kỹ năng của game: dùng kỹ năng.
- **AUTO**: bật/tắt bắn thường tự động.
- **☰**: menu gồm ẩn/hiện nút điều khiển, web buff (tạo tài khoản, gửi đồ), tải lại trang, xem log.

Save game lưu trong máy. Log nằm trong app **Tệp → Trên iPhone → BangBang → logs**.

## Cách hoạt động

- App nhúng Python 3.13 (BeeWare Python-Apple-support) và chạy nguyên server Python của game trên `127.0.0.1`.
- Client HTML5 của game chạy trong WKWebView. `touch.js` thêm điều khiển cảm ứng và thu trang về khung 1000×600 cho vừa màn hình.
- Dữ liệu `www/` (~3 GB) quá giới hạn 2 GB của một file Release, nên được chia thành nhiều gói zip đặt ở release `res-<commit>`. App tải các gói này ở lần mở đầu tiên.

## Build

GitHub Actions (`.github/workflows/build.yml`) tự build mỗi khi push lên `main`:

1. Job `packs` (Ubuntu): lấy game gốc theo commit cố định, đóng gói `www/` và đưa lên release `res-...`.
2. Job `ipa` (macOS): XcodeGen + xcodebuild, xuất IPA ad-hoc và tạo release `v1.0.<số lần chạy>`.
