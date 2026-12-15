from datetime import datetime
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, 
    QStackedWidget, QTextEdit, QFrame, QMessageBox
)

from ui.styles import QSS_STYLE
from ui.dashboard_view import DashboardView
from ui.accounts_view import AccountsView
from ui.schedules_view import SchedulesView
from ui.media_view import MediaView
from ui.ai_view import AIView
from ui.settings_view import SettingsView
from ui.logs_view import LogsView
from ui.guide_view import GuideView

from core.config_manager import ConfigManager
from core.scheduler import UploadWorker

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TikTok Auto Scheduler — Made by Đàm Duy Thái (Python v6.3.10)")
        self.resize(1360, 850)
        self.setMinimumSize(1100, 700)

        # Load persisted config
        self.config = ConfigManager.load_config()
        self.worker = None

        self.init_ui()
        self.setStyleSheet(QSS_STYLE)
        self.log("🚀 TikTok Auto Scheduler v6.3.10 Python đã khởi chạy thành công!")

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # -------------------------------------------------------------
        # LEFT SIDEBAR NAVIGATION
        # -------------------------------------------------------------
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(12, 16, 12, 16)
        sidebar_layout.setSpacing(6)

        # Logo / App Title Area
        logo_layout = QHBoxLayout()
        logo_icon = QLabel("🎵")
        logo_icon.setStyleSheet("font-size: 24px;")
        logo_layout.addWidget(logo_icon)

        title_v = QVBoxLayout()
        title_lbl = QLabel("TikTok", objectName="sidebar_title")
        sub_lbl = QLabel("Auto Scheduler", objectName="sidebar_subtitle")
        ver_lbl = QLabel("V6.3.10", objectName="version_tag")
        
        title_v.addWidget(title_lbl)
        title_v.addWidget(sub_lbl)
        title_v.addWidget(ver_lbl)
        logo_layout.addLayout(title_v)
        logo_layout.addStretch()

        sidebar_layout.addLayout(logo_layout)
        sidebar_layout.addSpacing(15)

        # Navigation Buttons List
        self.nav_buttons = []
        nav_items = [
            ("🏠  Trang chủ", 0),
            ("👤  Quản lý tài khoản", 1),
            ("📅  Lịch đăng", 2),
            ("🎬  Video & Sản phẩm", 3),
            ("🤖  AI Content (Gemini)", 4),
            ("⚙️  Cài đặt", 5),
            ("📜  Nhật ký hoạt động", 6),
            ("❓  Hướng dẫn", 7),
        ]

        for text, index in nav_items:
            btn = QPushButton(text)
            btn.setProperty("class", "nav_btn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked, idx=index: self.switch_page(idx))
            sidebar_layout.addWidget(btn)
            self.nav_buttons.append(btn)

        sidebar_layout.addStretch()

        # TikTok Shop Bottom Footer Card
        shop_card = QFrame()
        shop_card.setStyleSheet("background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px;")
        sc_layout = QVBoxLayout(shop_card)
        sc_layout.setContentsMargins(5, 5, 5, 5)
        sc_layout.setSpacing(4)
        
        lbl_shop_title = QLabel("🛍 TikTok Shop")
        lbl_shop_title.setStyleSheet("font-weight: bold; color: #1e293b; font-size: 12px;")
        sc_layout.addWidget(lbl_shop_title)

        lbl_shop_sub = QLabel("• Tự động - Nhanh chóng\n• Hiệu quả - Dễ sử dụng")
        lbl_shop_sub.setStyleSheet("color: #64748b; font-size: 11px;")
        sc_layout.addWidget(lbl_shop_sub)

        sidebar_layout.addWidget(shop_card)
        main_layout.addWidget(sidebar)

        # -------------------------------------------------------------
        # RIGHT MAIN CONTENT AREA
        # -------------------------------------------------------------
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # Pages Stack
        self.stacked_widget = QStackedWidget()

        # Build subviews
        self.dashboard_view = DashboardView(self.config, self.log)
        self.dashboard_view.start_all_signal.connect(self.start_all_scheduler)
        self.dashboard_view.run_single_account_signal.connect(self.run_single_account_scheduler)
        self.dashboard_view.test_single_video_signal.connect(self.test_single_video_scheduler)
        self.dashboard_view.stop_signal.connect(self.stop_scheduler)

        self.accounts_view = AccountsView(self.log)
        self.schedules_view = SchedulesView(self.log)
        self.media_view = MediaView(self.log)
        self.ai_view = AIView(self.config, self.log)
        self.settings_view = SettingsView(self.config, self.log)

        # Bottom Console Reference
        self.log_console = QTextEdit()
        self.log_console.setObjectName("log_console")
        self.log_console.setReadOnly(True)
        self.log_console.setFixedHeight(120)

        self.logs_view = LogsView(self.log_console)
        self.guide_view = GuideView()

        self.stacked_widget.addWidget(self.dashboard_view)
        self.stacked_widget.addWidget(self.accounts_view)
        self.stacked_widget.addWidget(self.schedules_view)
        self.stacked_widget.addWidget(self.media_view)
        self.stacked_widget.addWidget(self.ai_view)
        self.stacked_widget.addWidget(self.settings_view)
        self.stacked_widget.addWidget(self.logs_view)
        self.stacked_widget.addWidget(self.guide_view)

        right_layout.addWidget(self.stacked_widget, 1)

        # Activity Log Container Panel (Bottom of Main Window)
        log_panel = QWidget()
        log_layout = QVBoxLayout(log_panel)
        log_layout.setContentsMargins(15, 0, 15, 10)
        log_layout.setSpacing(4)

        lbl_log_header = QLabel("Nhật ký hoạt động")
        lbl_log_header.setStyleSheet("font-weight: bold; color: #475569; font-size: 12px;")
        log_layout.addWidget(lbl_log_header)
        log_layout.addWidget(self.log_console)

        right_layout.addWidget(log_panel)
        main_layout.addWidget(right_panel, 1)

        # Select initial page (Trang chủ)
        self.switch_page(0)

    def switch_page(self, index: int):
        self.stacked_widget.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)
            btn.setProperty("active", "true" if i == index else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        if index == 6:  # Logs page
            self.logs_view.refresh_logs()

    def log(self, message: str):
        now_str = datetime.now().strftime("%H:%M:%S")
        formatted = f"[{now_str}] {message}"
        self.log_console.append(formatted)
        # Scroll to bottom
        sb = self.log_console.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _save_settings(self) -> dict:
        """Lưu cấu hình global (ngày đăng, số luồng, nhạc nền) + danh sách account.
        Trả về dict thiết lập."""
        settings = self.dashboard_view.get_global_settings()
        self.config.update(settings)
        self.config["accounts"] = self.dashboard_view.get_all_accounts_data()
        ConfigManager.save_config(self.config)
        return settings

    def start_all_scheduler(self):
        st = self._save_settings()
        accs = self.config["accounts"]

        self.log("▶ [Bắt đầu] Kích hoạt đăng video TỰ ĐỘNG toàn bộ tài khoản (sẽ mở Chrome)...")
        self.run_worker(UploadWorker(accs, target_account_id=None, test_mode=False,
                                     publish_date=st.get("publish_date", ""),
                                     add_trending_sound=st.get("add_trending_sound", False)))

    def run_single_account_scheduler(self, acc_data: dict):
        st = self._save_settings()
        accs = [acc_data]
        self.log(f"▶ [Tài khoản] Bắt đầu chạy riêng tài khoản: {acc_data.get('alias')} (mở Chrome)")
        self.run_worker(UploadWorker(accs, target_account_id=acc_data.get("id"),
                                     test_mode=False, publish_date=st.get("publish_date", ""),
                                     add_trending_sound=st.get("add_trending_sound", False)))

    def test_single_video_scheduler(self, acc_data: dict):
        st = self._save_settings()
        accs = [acc_data]
        self.log(f"🧪 [Test] Đang test TẢI LÊN THẬT 1 video đầu tiên của tài khoản: {acc_data.get('alias')}")
        self.run_worker(UploadWorker(accs, target_account_id=acc_data.get("id"),
                                     test_mode=True, publish_date=st.get("publish_date", ""),
                                     add_trending_sound=st.get("add_trending_sound", False)))

    def stop_scheduler(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.log("⛔ [Dừng] Yêu cầu dừng — sẽ thoát sau bước hiện tại và đóng Chrome.")
        else:
            self.log("ℹ️ Hiện không có tiến trình nào đang chạy.")

    def run_worker(self, worker: UploadWorker):
        if self.worker and self.worker.isRunning():
            QMessageBox.warning(self, "Đang chạy", "Tiến trình đang chạy! Vui lòng đợi hoàn tất.")
            return

        self.worker = worker
        self.worker.progress_signal.connect(self.log)
        self.worker.all_finished_signal.connect(self.on_worker_finished)
        self.worker.start()

    def on_worker_finished(self):
        self.log("🏁 Tiến trình hoàn tất!")

    def closeEvent(self, event):
        # Dừng tiến trình đang chạy trước khi đóng
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.log("⛔ Đang dừng tiến trình trước khi thoát...")
        # Save config on window close
        self._save_settings()
        event.accept()
