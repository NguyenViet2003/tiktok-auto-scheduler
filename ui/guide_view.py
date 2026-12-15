from __future__ import annotations
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QTextBrowser

class GuideView(QWidget):
    def __init__(self):
        super().__init__()
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        title = QLabel("❓ Hướng Dẫn Sử Dụng TikTok Auto Scheduler")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #0f172a;")
        layout.addWidget(title)

        browser = QTextBrowser()
        browser.setHtml("""
        <h2>🚀 Hướng dẫn nhanh trong 4 bước:</h2>
        <ol>
            <li><b>Bước 1: Cấu hình Gemini AI API Key</b>
                <p>Nhập Gemini API Key ở ô phía trên, chọn model (ví dụ: <code>gemini-3.5-flash-lite</code>) và bấm <b>KÍỂM TRA API</b> để xác nhận key hoạt động.</p>
            </li>
            <li><b>Bước 2: Chuẩn bị Thư mục Video & Link Sản phẩm</b>
                <p>Chọn thư mục chứa 10 video (đặt tên 01.mp4, 02.mp4, ... 10.mp4). Dán 10 Link sản phẩm TikTok Shop từ Clipboard bằng nút <b>📋 DÁN 10 LINK SẢN PHẨM</b>.</p>
            </li>
            <li><b>Bước 3: Tạo Nội dung AI tự động</b>
                <p>Nhấn nút <b>✦ TẠO NỘI DUNG AI</b> để Gemini AI tự tạo Caption, Hashtag và Tên gắn giỏ hàng (BẮT BUỘC DƯỚI 30 KÝ TỰ).</p>
            </li>
            <li><b>Bước 4: Bắt đầu Đăng Video</b>
                <p>Chọn Ngày đăng & số account chạy đồng thời, sau đó ấn <b>▶ BẮT ĐẦU ĐĂNG</b> ở góc phải trên cùng để kích hoạt tiến trình tự động!</p>
            </li>
        </ol>
        <hr>
        <p><i>Phần mềm được phát triển bằng Python (PySide6 Qt) - Giao diện hiện đại, tối ưu hiệu năng cao.</i></p>
        """)
        layout.addWidget(browser, 1)
