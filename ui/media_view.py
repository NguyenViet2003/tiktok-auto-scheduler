from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QFileDialog, QListWidget, QMessageBox
)

class MediaView(QWidget):
    def __init__(self, log_callback):
        super().__init__()
        self.log_callback = log_callback
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        title = QLabel("🎬 Quản Lý Video & Sản Phẩm / Ghép Video")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #0f172a;")
        layout.addWidget(title)

        ctrl_row = QHBoxLayout()
        btn_open = QPushButton("📁 Mở thư mục chứa Video")
        btn_open.setProperty("class", "blue_btn")
        btn_open.clicked.connect(self.select_folder)
        ctrl_row.addWidget(btn_open)

        btn_merge = QPushButton("🎬 Ghép nhạc / Chèn Intro TikTok")
        btn_merge.setProperty("class", "ai_gradient_btn")
        btn_merge.clicked.connect(self.merge_video_demo)
        ctrl_row.addWidget(btn_merge)

        ctrl_row.addStretch()
        layout.addLayout(ctrl_row)

        self.list_videos = QListWidget()
        self.list_videos.addItems([
            "01.mp4 - [Duration: 00:35] - [Resolution: 1080x1920 Full HD 9:16]",
            "02.mp4 - [Duration: 00:42] - [Resolution: 1080x1920 Full HD 9:16]",
            "03.mp4 - [Duration: 00:28] - [Resolution: 1080x1920 Full HD 9:16]",
            "04.mov - [Duration: 00:55] - [Resolution: 1080x1920 Full HD 9:16]",
            "05.mp4 - [Duration: 00:30] - [Resolution: 1080x1920 Full HD 9:16]",
        ])
        layout.addWidget(self.list_videos, 1)

    def select_folder(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Chọn thư mục Video")
        if dir_path:
            self.log_callback(f"🎬 Đã mở thư mục video: {dir_path}")

    def merge_video_demo(self):
        self.log_callback("🎬 Đang xử lý ghép nhạc & tối ưu định dạng chuẩn TikTok 9:16...")
        QMessageBox.information(self, "Ghép Video", "Đã ghép nhạc nền & tối ưu 9:16 cho các video thành công!")
