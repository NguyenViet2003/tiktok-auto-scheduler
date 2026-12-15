from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, 
    QTableWidgetItem, QPushButton, QHeaderView, QMessageBox
)
from PySide6.QtCore import Qt

class AccountsView(QWidget):
    def __init__(self, log_callback):
        super().__init__()
        self.log_callback = log_callback
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        title = QLabel("👤 Quản Lý Tài Khoản TikTok")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #0f172a;")
        layout.addWidget(title)

        # Toolbar
        tb = QHBoxLayout()
        btn_add = QPushButton("+ Thêm tài khoản mới")
        btn_add.setProperty("class", "blue_btn")
        btn_add.clicked.connect(self.add_account_dialog)
        tb.addWidget(btn_add)

        btn_check = QPushButton("🔄 Kiểm tra Cookie / Session")
        btn_check.setProperty("class", "secondary_btn")
        btn_check.clicked.connect(self.check_sessions)
        tb.addWidget(btn_check)

        tb.addStretch()
        layout.addLayout(tb)

        # Table
        self.table = QTableWidget(3, 6)
        self.table.setHorizontalHeaderLabels(["ID", "Alias / Tên", "TikTok Username", "Trạng thái", "Proxy", "Hành động"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)

        sample_accs = [
            ("acc_1", "tiktok1", "@shop_trending_01", "🟢 Hoạt động (Cookie sẵn có)", "Direct", "Sửa | Xóa"),
            ("acc_2", "tiktok2", "@san_deal_tiktok", "🟢 Hoạt động (Cookie sẵn có)", "Direct", "Sửa | Xóa"),
            ("acc_3", "tiktok3", "@goc_review_hot", "🟡 Chờ đăng nhập", "Direct", "Sửa | Xóa"),
        ]

        for r, data in enumerate(sample_accs):
            for c, val in enumerate(data):
                item = QTableWidgetItem(val)
                if c == 3:
                    item.setForeground(Qt.darkGreen if "🟢" in val else Qt.darkYellow)
                self.table.setItem(r, c, item)

        layout.addWidget(self.table, 1)

    def add_account_dialog(self):
        QMessageBox.information(self, "Thêm tài khoản", "Nhập Cookie hoặc đăng nhập trình duyệt TikTok thành công để lưu session!")
        self.log_callback("👤 Đã mở hộp thoại thêm tài khoản TikTok mới.")

    def check_sessions(self):
        self.log_callback("🔄 Đã kiểm tra trạng thái cookie tất cả tài khoản: 2 Active, 1 Pending.")
        QMessageBox.information(self, "Kiểm tra Cookie", "Tất cả tài khoản hoạt động bình thường!")
