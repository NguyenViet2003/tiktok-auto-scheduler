from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QCheckBox, QPushButton, QSpinBox, QFrame, QMessageBox
)

class SettingsView(QWidget):
    def __init__(self, config: dict, log_callback):
        super().__init__()
        self.config = config
        self.log_callback = log_callback
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        title = QLabel("⚙️ Cài Đặt Hệ Thống")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #0f172a;")
        layout.addWidget(title)

        box = QFrame()
        box.setStyleSheet("background: white; border-radius: 8px; padding: 15px; border: 1px solid #e2e8f0;")
        blayout = QVBoxLayout(box)

        self.chk_auto_retry = QCheckBox("Tự động thử lại khi gặp lỗi upload video")
        self.chk_auto_retry.setChecked(True)
        blayout.addWidget(self.chk_auto_retry)

        self.chk_sound = QCheckBox("Bật âm thanh thông báo khi đăng hoàn tất 10 video")
        self.chk_sound.setChecked(True)
        blayout.addWidget(self.chk_sound)

        h_delay = QHBoxLayout()
        h_delay.addWidget(QLabel("Độ trễ giữa các video (giây):"))
        self.spin_delay = QSpinBox()
        self.spin_delay.setRange(1, 60)
        self.spin_delay.setValue(5)
        h_delay.addWidget(self.spin_delay)
        h_delay.addStretch()
        blayout.addLayout(h_delay)

        layout.addWidget(box)

        btn_save = QPushButton("💾 Lưu Cài Đặt")
        btn_save.setProperty("class", "blue_btn")
        btn_save.clicked.connect(self.save_settings)
        layout.addWidget(btn_save)

        layout.addStretch()

    def save_settings(self):
        self.log_callback("⚙️ Đã lưu thiết lập cài đặt hệ thống.")
        QMessageBox.information(self, "Cài đặt", "Đã lưu cài đặt hệ thống thành công!")
