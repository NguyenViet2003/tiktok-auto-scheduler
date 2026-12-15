# TikTok Auto Scheduler

Tool desktop (PySide6) tự động đăng video lên TikTok Shop: quản lý nhiều tài khoản, lên lịch theo giờ, tự sinh caption/hashtag bằng Gemini, upload qua trình duyệt tự động (Selenium + undetected-chromedriver).

## Thành phần

```
main.py                  # entry point, khởi tạo QApplication
core/
  config_manager.py      # load/save app_config.json, default config
  gemini_service.py      # Gemini API: caption, hashtag, mapping sản phẩm
  scheduler.py           # UploadWorker: hàng đợi đăng bài theo lịch
  tiktok_uploader.py     # automation trình duyệt: login, upload, gắn giỏ hàng
ui/
  main_window.py         # khung chính, tabs
  dashboard_view.py      # bảng điều khiển: tài khoản, lịch, bài đăng
  mapping_dialog.py      # gán sản phẩm cho video
  accounts_view.py / schedules_view.py / media_view.py / logs_view.py /
  ai_view.py / settings_view.py / guide_view.py / styles.py
build.spec               # cấu hình PyInstaller (one-file, windowed)
run.bat                  # chạy nhanh trên Windows
```

## Yêu cầu

- Windows 10/11, Python 3.10+
- Google Chrome (undetected-chromedriver tự lo driver)
- Các gói: `PySide6`, `selenium`, `undetected-chromedriver`, `pillow`, `opencv-python`, `requests`

```bash
pip install PySide6 selenium undetected-chromedriver pillow opencv-python requests
python main.py
```

## Cấu hình

App đọc `app_config.json` (tự sinh khi lưu trong app, có default sẵn khi chưa có file):

- `api_key` / `model` — Gemini API key và model dùng cho sinh nội dung.
- `accounts[]` — mỗi tài khoản: `alias`, `folder` chứa video, `music`, và danh sách `rows` (giờ đăng, file video, link sản phẩm, caption, hashtag...).
- `chrome_profiles/acc_*` — profile Chrome riêng cho từng tài khoản, đăng nhập một lần rồi dùng lại.
- `publish_date`, `concurrent_accounts` — ngày đăng và số tài khoản chạy song song.

## Build EXE

```bash
pyinstaller build.spec
```

Ra `dist/TikTokAutoScheduler.exe` (one-file, windowed, đã prune các module Qt nặng).

## Ghi chú

- `app_config.json`, `chrome_profiles/`, `logs/`, EXE build ra đều nằm trong `.gitignore` — chứa API key và session đăng nhập.
- Tool điều khiển trình duyệt thật; TikTok có thể đổi UI nên selector trong `tiktok_uploader.py` có thể cần cập nhật theo thời điểm.
