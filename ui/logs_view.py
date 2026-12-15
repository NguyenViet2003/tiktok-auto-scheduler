from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit, QPushButton, QMessageBox, QFileDialog
)

class LogsView(QWidget):
    def __init__(self, log_console_ref):
        super().__init__()
        self.log_console_ref = log_console_ref
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        title = QLabel("📜 Nhật Ký Hoạt Động Chi Tiết")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #0f172a;")
        layout.addWidget(title)

        tb = QHBoxLayout()
        btn_copy = QPushButton("📋 Sao chép Nhật ký")
        btn_copy.setProperty("class", "secondary_btn")
        btn_copy.clicked.connect(self.copy_logs)
        tb.addWidget(btn_copy)

        btn_export = QPushButton("💾 Xuất Tệp .TXT")
        btn_export.setProperty("class", "blue_btn")
        btn_export.clicked.connect(self.export_logs)
        tb.addWidget(btn_export)

        btn_clear = QPushButton("🗑 Xóa Nhật ký")
        btn_clear.setProperty("class", "danger_btn")
        btn_clear.clicked.connect(self.clear_logs)
        tb.addWidget(btn_clear)

        tb.addStretch()
        layout.addLayout(tb)

        self.txt_full_logs = QTextEdit()
        self.txt_full_logs.setReadOnly(True)
        self.txt_full_logs.setObjectName("log_console")
        layout.addWidget(self.txt_full_logs, 1)

    def refresh_logs(self):
        if self.log_console_ref:
            self.txt_full_logs.setPlainText(self.log_console_ref.toPlainText())

    def copy_logs(self):
        self.txt_full_logs.selectAll()
        self.txt_full_logs.copy()
        QMessageBox.information(self, "Nhật ký", "Đã sao chép nhật ký vào Clipboard!")

    def export_logs(self):
        path, _ = QFileDialog.getSaveFileName(self, "Xuất nhật ký", "tiktok_scheduler_log.txt", "Text Files (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.txt_full_logs.toPlainText())
            QMessageBox.information(self, "Xuất tệp", f"Đã lưu log tại: {path}")

    def clear_logs(self):
        if self.log_console_ref:
            self.log_console_ref.clear()
        self.txt_full_logs.clear()
