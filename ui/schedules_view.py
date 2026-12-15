from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QHeaderView

class SchedulesView(QWidget):
    def __init__(self, log_callback):
        super().__init__()
        self.log_callback = log_callback
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        title = QLabel("📅 Quản Lý Lịch Đăng Video")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #0f172a;")
        layout.addWidget(title)

        table = QTableWidget(6, 6)
        table.setHorizontalHeaderLabels(["Thời gian hẹn", "Tài khoản", "Tên Video", "Tên Sản Phẩm", "Gắn giỏ", "Trạng thái"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.verticalHeader().setVisible(False)

        sample = [
            ("03/10/2026 08:00", "tiktok1", "01.mp4", "Áo thun polo nam", "Áo thun polo cao cấp", "⏳ Đã xếp hàng"),
            ("03/10/2026 09:00", "tiktok1", "02.mp4", "Giày sneaker unisex", "Giày Sneaker Trend", "⏳ Đã xếp hàng"),
            ("03/10/2026 08:00", "tiktok2", "01.mp4", "Nồi chiên không dầu", "Nồi chiên không dầu 5L", "⏳ Đã xếp hàng"),
            ("03/10/2026 09:00", "tiktok2", "02.mp4", "Máy sấy tóc ion", "Máy sấy tóc 2000W", "⏳ Đã xếp hàng"),
            ("03/10/2026 10:00", "tiktok3", "01.mp4", "Tai nghe bluetooth", "Tai nghe ko dây Bass", "⏳ Đã xếp hàng"),
            ("03/10/2026 11:00", "tiktok3", "02.mp4", "Sạc dự phòng 20000mAh", "Sạc sạc nhanh 22.5W", "⏳ Đã xếp hàng"),
        ]

        for r, row in enumerate(sample):
            for c, val in enumerate(row):
                table.setItem(r, c, QTableWidgetItem(val))

        layout.addWidget(table, 1)
