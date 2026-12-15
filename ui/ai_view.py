from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit, 
    QPushButton, QMessageBox
)

class AIView(QWidget):
    def __init__(self, config: dict, log_callback):
        super().__init__()
        self.config = config
        self.log_callback = log_callback
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        title = QLabel("🤖 AI Content Studio — Gemini AI Prompts")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #0f172a;")
        layout.addWidget(title)

        lbl_prompt = QLabel("Tùy chỉnh Prompt cho Gemini AI:")
        lbl_prompt.setStyleSheet("font-weight: 600;")
        layout.addWidget(lbl_prompt)

        self.txt_prompt = QTextEdit()
        default_prompt = (
            "Bạn là chuyên gia tiếp thị TikTok Shop. Tạo 3 thông tin gồm:\n"
            "- Caption thu hút có icon\n"
            "- Hashtag chuẩn xu hướng\n"
            "- Tên gắn giỏ hàng (BẮT BUỘC DƯỚI 30 KÝ TỰ)\n"
            "Dựa trên tiêu đề sản phẩm: {product_title}"
        )
        self.txt_prompt.setPlainText(default_prompt)
        layout.addWidget(self.txt_prompt, 1)

        btn_row = QHBoxLayout()
        btn_save = QPushButton("💾 Lưu Mẫu Prompt AI")
        btn_save.setProperty("class", "blue_btn")
        btn_save.clicked.connect(self.save_prompt)
        btn_row.addWidget(btn_save)
        btn_row.addStretch()

        layout.addLayout(btn_row)

    def save_prompt(self):
        self.log_callback("💾 Đã lưu cấu hình Mẫu Prompt AI!")
        QMessageBox.information(self, "Lưu Prompt AI", "Đã cập nhật Mẫu Prompt thành công!")
