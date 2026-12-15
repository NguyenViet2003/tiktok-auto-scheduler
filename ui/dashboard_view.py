from __future__ import annotations
import re
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, 
    QCheckBox, QComboBox, QSpinBox, QDateEdit, QTabWidget, QTableWidget, 
    QTableWidgetItem, QFileDialog, QHeaderView, QMessageBox, QFrame,
    QApplication
)
from PySide6.QtCore import Qt, QDate, Signal, QThread
from core.gemini_service import (GeminiService, resolve_video_path,
                                 extract_tiktok_product_id, fetch_product_info)
from ui.mapping_dialog import VisualMappingDialog


class _ProductInfoWorker(QThread):
    """Lấy Product ID + Tên sản phẩm THẬT từ link ở luồng nền (không treo UI)."""
    row_ready = Signal(int, int, str, str)   # gen, row, pid, title

    def __init__(self, gen: int, items: list, parent=None):
        super().__init__(parent)
        self.gen = gen
        self.items = list(items)             # [(row_index, link), ...]

    def run(self):
        for row, link in self.items:
            pid, title = "", ""
            try:
                pid = extract_tiktok_product_id(link) or ""
                if pid:
                    info = fetch_product_info(link) or {}
                    title = (info.get("title") or "").strip()
            except Exception:
                pass
            try:
                self.row_ready.emit(self.gen, row, pid, title)
            except Exception:
                pass


class AccountTabWidget(QWidget):
    """Widget representing a single TikTok Account setup tab."""
    run_account_signal = Signal(dict)
    test_account_signal = Signal(dict)

    def __init__(self, acc_data: dict, log_callback):
        super().__init__()
        self.acc_data = acc_data
        self.log_callback = log_callback
        self._paste_gen = 0
        self._info_workers = []
        self._auto_title_by_row = {}
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # 1. Top Account Config Row
        cfg_row = QHBoxLayout()
        cfg_row.setSpacing(10)

        self.chk_enable = QCheckBox("Bật")
        self.chk_enable.setChecked(self.acc_data.get("enabled", True))
        self.chk_enable.setStyleSheet("font-weight: bold;")
        cfg_row.addWidget(self.chk_enable)

        lbl_alias = QLabel("Alias:")
        lbl_alias.setStyleSheet("font-weight: 600;")
        cfg_row.addWidget(lbl_alias)

        self.txt_alias = QLineEdit(self.acc_data.get("alias", "tiktok1"))
        self.txt_alias.setFixedWidth(100)
        cfg_row.addWidget(self.txt_alias)

        lbl_folder = QLabel("Folder 10 video:")
        lbl_folder.setStyleSheet("font-weight: 600;")
        cfg_row.addWidget(lbl_folder)

        self.txt_folder = QLineEdit(self.acc_data.get("folder", "C:/Users/PC/Desktop/Today"))
        cfg_row.addWidget(self.txt_folder, 1)

        btn_browse = QPushButton("Chọn thư mục")
        btn_browse.setProperty("class", "secondary_btn")
        btn_browse.clicked.connect(self.browse_folder)
        cfg_row.addWidget(btn_browse)

        self.cbo_music = QComboBox()
        self.cbo_music.addItems(["Không thêm nhạc", "Nhạc hot tiktok 1", "Nhạc nền trending", "Nhạc chill lofi", "Nhạc mua sắm vui tươi"])
        self.cbo_music.setCurrentText(self.acc_data.get("music", "Không thêm nhạc"))
        cfg_row.addWidget(self.cbo_music)

        layout.addLayout(cfg_row)

        # 2. Action Buttons Bar
        act_row = QHBoxLayout()
        act_row.setSpacing(8)

        btn_paste_links = QPushButton("📋 DÁN 10 LINK SẢN PHẨM")
        btn_paste_links.setProperty("class", "secondary_btn")
        btn_paste_links.clicked.connect(self.paste_10_links)
        act_row.addWidget(btn_paste_links)

        btn_clear_text = QPushButton("🗑 XÓA TOÀN BỘ TEXT")
        btn_clear_text.setProperty("class", "danger_btn")
        btn_clear_text.clicked.connect(self.clear_all_text)
        act_row.addWidget(btn_clear_text)

        self.btn_gen_ai = QPushButton("✦ TẠO NỘI DUNG AI")
        self.btn_gen_ai.setProperty("class", "ai_gradient_btn")
        self.btn_gen_ai.setToolTip("Dùng Gemini AI (truy vấn API thực tế) tạo Caption ngắn (~1 dòng, ≤80 ký tự), Hashtag & Tên gắn giỏ (<30 ký tự)")
        act_row.addWidget(self.btn_gen_ai)

        btn_view_video = QPushButton("👁 XEM / GHÉP VIDEO & VISUAL MAPPING")
        btn_view_video.setProperty("class", "secondary_btn")
        btn_view_video.clicked.connect(self.open_visual_mapping)
        act_row.addWidget(btn_view_video)

        lbl_hint = QLabel("💡 1 nút: lấy Title/ảnh ➔ Gemini caption/hashtag ➔ mở Mapping")
        lbl_hint.setStyleSheet("color: #64748b; font-size: 11px; font-style: italic;")
        act_row.addWidget(lbl_hint, 1)

        layout.addLayout(act_row)

        # 3. Table Grid (10 Rows)
        self.table = QTableWidget(10, 9)
        headers = ["#", "Giờ", "Video", "Link sản phẩm", "Product ID", "Title sản phẩm", "Caption", "Hashtag", "Tên gắn giỏ (<30)"]
        self.table.setHorizontalHeaderLabels(headers)
        
        header_view = self.table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 35)
        header_view.setSectionResizeMode(1, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 65)
        header_view.setSectionResizeMode(2, QHeaderView.Fixed)
        self.table.setColumnWidth(2, 60)
        header_view.setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.setColumnWidth(3, 140)
        header_view.setSectionResizeMode(4, QHeaderView.Fixed)
        self.table.setColumnWidth(4, 90)
        header_view.setSectionResizeMode(5, QHeaderView.Stretch)
        header_view.setSectionResizeMode(6, QHeaderView.Stretch)
        header_view.setSectionResizeMode(7, QHeaderView.Interactive)
        self.table.setColumnWidth(7, 130)
        header_view.setSectionResizeMode(8, QHeaderView.Interactive)
        self.table.setColumnWidth(8, 140)

        self.table.verticalHeader().setVisible(False)
        for r in range(10):
            self.table.setRowHeight(r, 32)

        # Fill table data from acc_data
        rows_data = self.acc_data.get("rows", [])
        for row_idx in range(10):
            rdata = rows_data[row_idx] if row_idx < len(rows_data) else {}
            
            item_idx = QTableWidgetItem(rdata.get("idx", f"{row_idx+1:02d}"))
            item_idx.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            item_idx.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row_idx, 0, item_idx)

            item_time = QTableWidgetItem(rdata.get("time", f"{8+row_idx:02d}:00"))
            item_time.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row_idx, 1, item_time)

            item_vid = QTableWidgetItem(rdata.get("video", f"{row_idx+1:02d}.*"))
            item_vid.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row_idx, 2, item_vid)

            item_link = QTableWidgetItem(rdata.get("link", ""))
            self.table.setItem(row_idx, 3, item_link)

            item_pid = QTableWidgetItem(rdata.get("product_id", ""))
            item_pid.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row_idx, 4, item_pid)

            item_title = QTableWidgetItem(rdata.get("title", ""))
            self.table.setItem(row_idx, 5, item_title)

            item_cap = QTableWidgetItem(rdata.get("caption", ""))
            self.table.setItem(row_idx, 6, item_cap)

            item_tag = QTableWidgetItem(rdata.get("hashtag", ""))
            self.table.setItem(row_idx, 7, item_tag)

            item_cart = QTableWidgetItem(rdata.get("cart_name", ""))
            self.table.setItem(row_idx, 8, item_cart)

        self.table.cellChanged.connect(self.on_cell_changed)
        layout.addWidget(self.table, 1)

        # 4. Account Tab Footer Actions
        ftr_row = QHBoxLayout()
        btn_run_account = QPushButton("▶ CHẠY NGAY TÀI KHOẢN NÀY")
        btn_run_account.setProperty("class", "primary_btn")
        btn_run_account.clicked.connect(self.run_this_account)
        ftr_row.addWidget(btn_run_account)

        btn_test_video = QPushButton("TEST 1 VIDEO")
        btn_test_video.setProperty("class", "secondary_btn")
        btn_test_video.clicked.connect(self.test_one_video)
        ftr_row.addWidget(btn_test_video)

        ftr_row.addStretch()
        layout.addLayout(ftr_row)

    def browse_folder(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Chọn thư mục chứa 10 Video", self.txt_folder.text())
        if dir_path:
            self.txt_folder.setText(dir_path)
            self.log_callback(f"📁 Đã chọn thư mục video cho {self.txt_alias.text()}: {dir_path}")

    def paste_10_links(self):
        clipboard_text = QApplication.clipboard().text().strip()
        if not clipboard_text:
            QMessageBox.information(self, "Clipboard rỗng", "Vui lòng copy 10 link sản phẩm trước khi dán!")
            return

        # Bóc TẤT CẢ link trong clipboard bằng regex — không dùng splitlines
        # (nếu 2 link nằm cùng 1 dòng, splitlines sẽ làm mất link thứ 2).
        urls = re.findall(r"https?://[^\s\"'<>]+", clipboard_text)
        lines = [u.rstrip(".,;:)]}\"'") for u in urls] if urls else []
        if not lines:
            lines = [line.strip() for line in clipboard_text.splitlines() if line.strip()]
        if not lines:
            lines = [clipboard_text]

        n = min(10, len(lines))
        self._paste_gen += 1
        gen = self._paste_gen
        self.table.blockSignals(True)
        for idx in range(n):
            self.table.setItem(idx, 3, QTableWidgetItem(lines[idx]))
            self.table.setItem(idx, 4, QTableWidgetItem("…"))   # đang lấy
            cur = self.table.item(idx, 5)
            cur_text = cur.text().strip() if cur else ""
            if (not cur_text or cur_text.startswith("Sản phẩm TikTok #")
                    or cur_text == self._auto_title_by_row.get(idx)):
                self.table.setItem(idx, 5, QTableWidgetItem(""))
                self._auto_title_by_row.pop(idx, None)
        self.table.blockSignals(False)

        self.log_callback(
            f"📋 Đã dán {n} link sản phẩm vào bảng {self.txt_alias.text()} "
            f"— đang lấy Product ID + Tên sản phẩm...")
        self._start_info_worker(gen, [(i, lines[i]) for i in range(n)], n)

    # ── lấy ID + tên sản phẩm thật từ link (luồng nền) ──────────────
    def _start_info_worker(self, gen: int, items: list, total: int = 0):
        w = _ProductInfoWorker(gen, items, self)
        w.row_ready.connect(self._on_product_info)
        w.finished.connect(lambda w=w, g=gen, t=total: self._finish_info(w, g, t))
        self._info_workers.append(w)
        w.start()

    def _finish_info(self, w, gen: int, total: int):
        self._cleanup_worker(w)
        if gen != self._paste_gen:
            return
        if total:
            self.log_callback(
                f"   ✅ Đã lấy xong Product ID + Tên sản phẩm cho {total} dòng.")

    def _cleanup_worker(self, w):
        if w in self._info_workers:
            self._info_workers.remove(w)

    def _on_product_info(self, gen: int, row: int, pid: str, title: str):
        if gen != self._paste_gen:
            return
        self.table.blockSignals(True)
        self.table.setItem(row, 4, QTableWidgetItem(pid))
        cur = self.table.item(row, 5)
        cur_text = cur.text().strip() if cur else ""
        if (not cur_text or cur_text.startswith("Sản phẩm TikTok #")
                or cur_text == self._auto_title_by_row.get(row)):
            new_title = title or (f"Sản phẩm TikTok #{pid}" if pid else "")
            self.table.setItem(row, 5, QTableWidgetItem(new_title))
            if title:
                self._auto_title_by_row[row] = title
            else:
                self._auto_title_by_row.pop(row, None)
        self.table.blockSignals(False)

    def extract_product_id(self, url: str) -> str:
        """Trích xuất ID sản phẩm TikTok từ link (hỗ trợ mọi dạng URL, kể cả link share rút gọn)."""
        return extract_tiktok_product_id(url)

    def on_cell_changed(self, row: int, col: int):
        if col != 3:  # chỉ xử lý cột Link sản phẩm
            return
        link_item = self.table.item(row, 3)
        link = link_item.text().strip() if link_item else ""
        if not link:
            return
        # Xóa ID + Title cũ (Title chỉ xóa nếu do tool tự điền) rồi lấy lại từ link mới
        self.table.blockSignals(True)
        self.table.setItem(row, 4, QTableWidgetItem("…"))
        cur = self.table.item(row, 5)
        cur_text = cur.text().strip() if cur else ""
        if (not cur_text or cur_text.startswith("Sản phẩm TikTok #")
                or cur_text == self._auto_title_by_row.get(row)):
            self.table.setItem(row, 5, QTableWidgetItem(""))
            self._auto_title_by_row.pop(row, None)
        self.table.blockSignals(False)
        self._start_info_worker(self._paste_gen, [(row, link)])

    def clear_all_text(self):
        reply = QMessageBox.question(self, "Xác nhận xóa", f"Bạn có chắc muốn xóa toàn bộ thông tin bảng của tài khoản {self.txt_alias.text()}?",
                                     QMessageBox.Yes | QMessageBox.No)
        if reply == QMessageBox.Yes:
            self.table.blockSignals(True)
            for r in range(10):
                self.table.setItem(r, 3, QTableWidgetItem(""))
                self.table.setItem(r, 4, QTableWidgetItem(""))
                self.table.setItem(r, 5, QTableWidgetItem(""))
                self.table.setItem(r, 6, QTableWidgetItem(""))
                self.table.setItem(r, 7, QTableWidgetItem(""))
                self.table.setItem(r, 8, QTableWidgetItem(""))
            self.table.blockSignals(False)
            self.log_callback(f"🗑 Đã xóa toàn bộ nội dung trong bảng {self.txt_alias.text()}")

    def open_visual_mapping(self):
        """Open Visual Mapping dialog to review & edit 10 product-video cards."""
        rows_data = self.get_data().get("rows", [])
        folder = self.txt_folder.text().strip()
        dlg = VisualMappingDialog(self.txt_alias.text(), rows_data, folder=folder, parent=self)
        if dlg.exec():
            updated_rows = dlg.get_updated_rows()
            self.update_table_from_rows(updated_rows)
            self.log_callback(f"👁 [Visual Mapping] Đã lưu và cập nhật {len(updated_rows)} cặp sản phẩm cho tài khoản {self.txt_alias.text()}!")

    def update_table_from_rows(self, rows_list: list[dict]):
        """Update table grid cells from Visual Mapping dialog output."""
        self.table.blockSignals(True)
        for r in range(min(10, len(rows_list))):
            rdata = rows_list[r]
            self.table.setItem(r, 1, QTableWidgetItem(rdata.get("time", f"{8+r:02d}:00")))
            self.table.setItem(r, 2, QTableWidgetItem(rdata.get("video", f"{r+1:02d}.*")))
            self.table.setItem(r, 3, QTableWidgetItem(rdata.get("link", "")))
            self.table.setItem(r, 4, QTableWidgetItem(rdata.get("product_id", "")))
            self.table.setItem(r, 5, QTableWidgetItem(rdata.get("title", "")))
            self.table.setItem(r, 6, QTableWidgetItem(rdata.get("caption", "")))
            self.table.setItem(r, 7, QTableWidgetItem(rdata.get("hashtag", "")))
            self.table.setItem(r, 8, QTableWidgetItem(rdata.get("cart_name", "")))
        self.table.blockSignals(False)

    def update_time_slots(self, time_list: list):
        self.table.blockSignals(True)
        for idx in range(min(10, len(time_list))):
            t_item = QTableWidgetItem(time_list[idx])
            t_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(idx, 1, t_item)
        self.table.blockSignals(False)

    def get_data(self) -> dict:
        rows = []
        for r in range(10):
            rows.append({
                "idx": self.table.item(r, 0).text() if self.table.item(r, 0) else f"{r+1:02d}",
                "time": self.table.item(r, 1).text() if self.table.item(r, 1) else f"{8+r:02d}:00",
                "video": self.table.item(r, 2).text() if self.table.item(r, 2) else f"{r+1:02d}.*",
                "link": self.table.item(r, 3).text() if self.table.item(r, 3) else "",
                "product_id": self.table.item(r, 4).text() if self.table.item(r, 4) else "",
                "title": self.table.item(r, 5).text() if self.table.item(r, 5) else "",
                "caption": self.table.item(r, 6).text() if self.table.item(r, 6) else "",
                "hashtag": self.table.item(r, 7).text() if self.table.item(r, 7) else "",
                "cart_name": self.table.item(r, 8).text() if self.table.item(r, 8) else "",
            })
        return {
            "id": self.acc_data.get("id", "acc_1"),
            "enabled": self.chk_enable.isChecked(),
            "alias": self.txt_alias.text(),
            "folder": self.txt_folder.text(),
            "music": self.cbo_music.currentText(),
            "rows": rows
        }

    def run_this_account(self):
        self.run_account_signal.emit(self.get_data())

    def test_one_video(self):
        self.test_account_signal.emit(self.get_data())


class DashboardView(QWidget):
    """Main Dashboard View containing top global bar, AI bar, quick slots, and account tabs."""
    start_all_signal = Signal()
    run_single_account_signal = Signal(dict)
    test_single_video_signal = Signal(dict)
    stop_signal = Signal()

    def __init__(self, config: dict, log_callback):
        super().__init__()
        self.config = config
        self.log_callback = log_callback
        self.account_widgets = []
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(12)

        # -------------------------------------------------------------
        # 1. Top Header Cards Bar
        # -------------------------------------------------------------
        top_bar = QHBoxLayout()
        top_bar.setSpacing(12)

        # Card 1: Ngày đăng
        card_date = QFrame()
        card_date.setProperty("class", "stat_card")
        l_date = QHBoxLayout(card_date)
        l_date.setContentsMargins(8, 6, 8, 6)
        l_date.addWidget(QLabel("📅"))
        v_date = QVBoxLayout()
        v_date.addWidget(QLabel("Ngày đăng", objectName="stat_lbl"))
        pd = self.config.get("publish_date", "")
        qd = QDate.fromString(pd, "dd/MM/yyyy")
        if not qd.isValid() or qd < QDate.currentDate():
            qd = QDate.currentDate()   # ngày lưu đã qua/rỗng → tự nhảy về hôm nay
        self.date_picker = QDateEdit(qd)
        self.date_picker.setDisplayFormat("dd/MM/yyyy")
        self.date_picker.setFixedWidth(110)
        v_date.addWidget(self.date_picker)
        l_date.addLayout(v_date)
        top_bar.addWidget(card_date)

        # Card 2: Số account chạy đồng thời
        card_threads = QFrame()
        card_threads.setProperty("class", "stat_card")
        l_thr = QHBoxLayout(card_threads)
        l_thr.setContentsMargins(8, 6, 8, 6)
        l_thr.addWidget(QLabel("⚡"))
        v_thr = QVBoxLayout()
        v_thr.addWidget(QLabel("Số account chạy đồng thời", objectName="stat_lbl"))
        self.spin_threads = QSpinBox()
        self.spin_threads.setRange(1, 10)
        self.spin_threads.setValue(self.config.get("concurrent_accounts", 2))
        self.spin_threads.setFixedWidth(60)
        v_thr.addWidget(self.spin_threads)
        l_thr.addLayout(v_thr)
        top_bar.addWidget(card_threads)

        # Card 3: Lịch đăng nhanh preset
        card_quick = QFrame()
        card_quick.setProperty("class", "stat_card")
        l_q = QHBoxLayout(card_quick)
        l_q.setContentsMargins(8, 6, 8, 6)
        l_q.addWidget(QLabel("🕒"))
        v_q = QVBoxLayout()
        v_q.addWidget(QLabel("Lịch đăng nhanh", objectName="stat_lbl"))
        btn_paste_hours = QPushButton("DÁN 10 GIỜ TỪ CLIPBOARD")
        btn_paste_hours.setProperty("class", "secondary_btn")
        btn_paste_hours.clicked.connect(self.paste_hours_from_clipboard)
        v_q.addWidget(btn_paste_hours)
        l_q.addLayout(v_q)
        top_bar.addWidget(card_quick)

        # Card 4: Nhạc tab Yêu thích + tắt tiếng gốc
        card_sound = QFrame()
        card_sound.setProperty("class", "stat_card")
        l_s = QHBoxLayout(card_sound)
        l_s.setContentsMargins(8, 6, 8, 6)
        l_s.addWidget(QLabel("🎵"))
        v_s = QVBoxLayout()
        v_s.addWidget(QLabel("Nhạc nền", objectName="stat_lbl"))
        self.check_sound = QCheckBox("Nhạc Yêu thích + tắt tiếng gốc")
        self.check_sound.setChecked(bool(self.config.get("add_trending_sound", False)))
        self.check_sound.setToolTip(
            "Bật: mỗi video sẽ mở Editor gắn bài nhạc đầu ở tab Yêu thích (Favorites) "
            "và kéo âm lượng tiếng gốc về 0 trước khi hẹn giờ.")
        v_s.addWidget(self.check_sound)
        l_s.addLayout(v_s)
        top_bar.addWidget(card_sound)

        top_bar.addStretch()

        # Top Right Big Action Button
        btn_start_all = QPushButton("▶ BẮT ĐẦU ĐĂNG\nTự động lên lịch 10 video / account")
        btn_start_all.setProperty("class", "primary_btn")
        btn_start_all.clicked.connect(self.start_all_posting)
        top_bar.addWidget(btn_start_all)

        # Nút dừng khẩn cấp (đóng Chrome + dừng sau bước hiện tại)
        btn_stop_all = QPushButton("■ DỪNG")
        btn_stop_all.setProperty("class", "danger_btn")
        btn_stop_all.setToolTip("Dừng quy trình đang chạy (Chrome sẽ đóng sau bước hiện tại)")
        btn_stop_all.clicked.connect(self.stop_signal.emit)
        top_bar.addWidget(btn_stop_all)

        main_layout.addLayout(top_bar)

        # -------------------------------------------------------------
        # 2. Gemini AI Configuration Banner Bar
        # -------------------------------------------------------------
        ai_banner = QFrame()
        ai_banner.setProperty("class", "ai_banner")
        ai_layout = QVBoxLayout(ai_banner)
        ai_layout.setContentsMargins(10, 8, 10, 8)
        ai_layout.setSpacing(6)

        lbl_ai_title = QLabel("✨ Gemini AI — Tạo Caption, Hashtag và Tên gắn giỏ hàng (Gọi API thực tế)")
        lbl_ai_title.setStyleSheet("font-weight: bold; font-size: 13px; color: #1e293b;")
        ai_layout.addWidget(lbl_ai_title)

        ai_inputs = QHBoxLayout()
        ai_inputs.setSpacing(8)

        ai_inputs.addWidget(QLabel("API Key:"))
        self.txt_api_key = QLineEdit(self.config.get("api_key", ""))
        self.txt_api_key.setEchoMode(QLineEdit.Password)
        self.txt_api_key.setPlaceholderText("Nhập API Key Gemini từ Google AI Studio...")
        self.txt_api_key.setMinimumWidth(250)
        ai_inputs.addWidget(self.txt_api_key)

        self.chk_show_key = QCheckBox("Hiện")
        self.chk_show_key.toggled.connect(self.toggle_show_api_key)
        ai_inputs.addWidget(self.chk_show_key)

        self.chk_save_key = QCheckBox("Lưu Key trên máy")
        self.chk_save_key.setChecked(self.config.get("save_api_key", True))
        ai_inputs.addWidget(self.chk_save_key)

        ai_inputs.addWidget(QLabel("Model:"))
        self.cbo_model = QComboBox()
        self.cbo_model.addItems(["gemini-3.1-flash-lite", "gemini-3.5-flash-lite",
                                 "gemini-3.5-flash", "gemini-3.8-flash"])
        self.cbo_model.setCurrentText(self.config.get("model", "gemini-3.1-flash-lite"))
        ai_inputs.addWidget(self.cbo_model)

        btn_save_key = QPushButton("LƯU KEY")
        btn_save_key.setProperty("class", "blue_btn")
        btn_save_key.clicked.connect(self.save_api_key)
        ai_inputs.addWidget(btn_save_key)

        btn_test_api = QPushButton("KIỂM TRA API")
        btn_test_api.setProperty("class", "secondary_btn")
        btn_test_api.clicked.connect(self.test_gemini_api)
        ai_inputs.addWidget(btn_test_api)

        btn_clear_key = QPushButton("XÓA KEY")
        btn_clear_key.setProperty("class", "danger_btn")
        btn_clear_key.clicked.connect(self.clear_api_key)
        ai_inputs.addWidget(btn_clear_key)

        ai_inputs.addStretch()
        ai_layout.addLayout(ai_inputs)

        lbl_ai_notice = QLabel("ℹ AI sẽ tạo Caption ngắn (~1 dòng, ≤ 80 ký tự) + Hashtag + Tên gắn giỏ (< 30 ký tự) trực tiếp qua Gemini API (Không dùng văn bản tạo sẵn).")
        lbl_ai_notice.setStyleSheet("color: #64748b; font-size: 11px;")
        ai_layout.addWidget(lbl_ai_notice)

        main_layout.addWidget(ai_banner)

        # -------------------------------------------------------------
        # 3. Quick Schedule Preset Slots
        # -------------------------------------------------------------
        quick_slot_row = QHBoxLayout()
        quick_slot_row.setSpacing(6)

        lbl_qs = QLabel("Lịch nhanh:")
        lbl_qs.setStyleSheet("font-weight: bold; color: #475569; font-size: 12px;")
        quick_slot_row.addWidget(lbl_qs)

        hours_presets = ["08:00", "09:00", "10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00"]
        for h in hours_presets:
            btn_h = QPushButton(h)
            btn_h.setProperty("class", "quick_slot_btn")
            btn_h.clicked.connect(lambda checked, time_str=h: self.apply_quick_slot(time_str))
            quick_slot_row.addWidget(btn_h)

        btn_apply_default_10 = QPushButton("⏱ Áp dụng 10 khung giờ chuẩn")
        btn_apply_default_10.setProperty("class", "secondary_btn")
        btn_apply_default_10.clicked.connect(lambda: self.apply_10_time_slots(hours_presets))
        quick_slot_row.addWidget(btn_apply_default_10)

        quick_slot_row.addStretch()
        main_layout.addLayout(quick_slot_row)

        # -------------------------------------------------------------
        # 4. Multi-Account Tabs Workspace
        # -------------------------------------------------------------
        tabs_container = QVBoxLayout()
        self.tab_widget = QTabWidget()
        
        # Load account tabs from config
        accounts = self.config.get("accounts", [])
        for acc in accounts:
            self.add_account_tab(acc)

        tabs_container.addWidget(self.tab_widget, 1)

        # Bottom row for Tab control (+ THÊM ACCOUNT)
        tab_ctrl_row = QHBoxLayout()
        btn_add_acc = QPushButton("+ THÊM ACCOUNT")
        btn_add_acc.setProperty("class", "blue_btn")
        btn_add_acc.clicked.connect(self.create_new_account_tab)
        tab_ctrl_row.addWidget(btn_add_acc)
        tab_ctrl_row.addStretch()

        tabs_container.addLayout(tab_ctrl_row)
        main_layout.addLayout(tabs_container, 1)

    def toggle_show_api_key(self, checked: bool):
        if checked:
            self.txt_api_key.setEchoMode(QLineEdit.Normal)
        else:
            self.txt_api_key.setEchoMode(QLineEdit.Password)

    def save_api_key(self):
        key = self.txt_api_key.text().strip()
        self.config["api_key"] = key
        self.config["save_api_key"] = self.chk_save_key.isChecked()
        self.config["model"] = self.cbo_model.currentText()
        self.log_callback("🔑 Đã lưu cấu hình API Key & Gemini Model thành công!")
        QMessageBox.information(self, "Lưu API Key", "Đã lưu Gemini API Key thành công!")

    def test_gemini_api(self):
        key = self.txt_api_key.text().strip()
        model = self.cbo_model.currentText()
        if not key:
            QMessageBox.warning(self, "Chưa nhập API Key", "Vui lòng nhập API Key Gemini trước khi kiểm tra!")
            return
        self.log_callback(f"🧪 Đang kiểm tra kết nối API Key Gemini với model '{model}'...")
        success, msg = GeminiService.test_api_key(key, model)
        if success:
            self.log_callback(f"✅ {msg}")
            QMessageBox.information(self, "Kiểm tra Gemini API", msg)
        else:
            self.log_callback(f"❌ {msg}")
            QMessageBox.warning(self, "Kiểm tra Gemini API", msg)

    def clear_api_key(self):
        self.txt_api_key.clear()
        self.config["api_key"] = ""
        self.log_callback("🧹 Đã xóa API Key!")

    def paste_hours_from_clipboard(self):
        clipboard_text = QApplication.clipboard().text().strip()
        if not clipboard_text:
            QMessageBox.information(self, "Clipboard rỗng", "Vui lòng copy danh sách 10 giờ (ví dụ 08:00, 09:00...)!")
            return
        lines = [line.strip() for line in clipboard_text.replace(",", "\n").splitlines() if line.strip()]
        if len(lines) >= 1:
            curr_widget = self.tab_widget.currentWidget()
            if isinstance(curr_widget, AccountTabWidget):
                curr_widget.update_time_slots(lines)
                self.log_callback(f"🕒 Đã dán {len(lines)} khung giờ từ clipboard vào tài khoản hiện tại!")

    def apply_quick_slot(self, time_str: str):
        curr_widget = self.tab_widget.currentWidget()
        if isinstance(curr_widget, AccountTabWidget):
            curr_widget.update_time_slots([time_str]*10)
            self.log_callback(f"⏱ Đã đặt giờ tất cả video thành {time_str}")

    def apply_10_time_slots(self, time_list: list):
        curr_widget = self.tab_widget.currentWidget()
        if isinstance(curr_widget, AccountTabWidget):
            curr_widget.update_time_slots(time_list)
            self.log_callback(f"⏱ Đã áp dụng 10 khung giờ chuẩn từ 08:00 đến 17:00!")

    def add_account_tab(self, acc_data: dict):
        alias = acc_data.get("alias", f"tiktok{self.tab_widget.count()+1}")
        tab_widget = AccountTabWidget(acc_data, self.log_callback)
        tab_widget.run_account_signal.connect(self.run_single_account_signal.emit)
        tab_widget.test_account_signal.connect(self.test_single_video_signal.emit)
        tab_widget.btn_gen_ai.clicked.connect(lambda: self.generate_ai_for_tab(tab_widget))
        self.account_widgets.append(tab_widget)
        self.tab_widget.addTab(tab_widget, alias)

    def create_new_account_tab(self):
        new_idx = self.tab_widget.count() + 1
        acc_data = {
            "id": f"acc_{new_idx}",
            "alias": f"tiktok{new_idx}",
            "enabled": True,
            "folder": "C:/Users/PC/Desktop/Today",
            "music": "Không thêm nhạc",
            "rows": [
                {
                    "idx": f"{i+1:02d}",
                    "time": f"{8+i:02d}:00",
                    "video": f"{i+1:02d}.*",
                    "link": "",
                    "product_id": "",
                    "title": "",
                    "caption": "",
                    "hashtag": "",
                    "cart_name": ""
                } for i in range(10)
            ]
        }
        self.add_account_tab(acc_data)
        self.tab_widget.setCurrentIndex(self.tab_widget.count() - 1)
        self.log_callback(f"➕ Đã thêm tài khoản mới: tiktok{new_idx}")

    def generate_ai_for_tab(self, tab_widget: AccountTabWidget):
        api_key = self.txt_api_key.text().strip()
        model = self.cbo_model.currentText()
        alias = tab_widget.txt_alias.text()

        if not api_key:
            QMessageBox.warning(
                self, 
                "Chưa nhập API Key Gemini", 
                "Vui lòng nhập API Key Gemini ở ô phía trên trước khi nhấn tạo nội dung AI!"
            )
            self.log_callback("⚠️ [Gemini AI] Lỗi: Chưa nhập API Key Gemini!")
            return

        self.log_callback(f"✨ [Gemini API] Đang kết nối trực tiếp Gemini API để tạo nội dung cho {alias}...")

        folder = tab_widget.txt_folder.text().strip()
        table = tab_widget.table
        count = 0
        has_error = False
        table.blockSignals(True)

        for r in range(10):
            title_item = table.item(r, 5)
            link_item = table.item(r, 3)
            title = title_item.text().strip() if title_item else ""
            link = link_item.text().strip() if link_item else ""

            if not title and not link:
                continue

            # Tìm file video THẬT của dòng này (01.mp4, 02.mp4, ...) để AI xem khung hình
            vid_item = table.item(r, 2)
            video_pattern = vid_item.text().strip() if vid_item and vid_item.text().strip() else f"{r+1:02d}.*"
            video_path = resolve_video_path(folder, video_pattern, slot_index=r)

            prod_name = title if title else f"Sản phẩm TikTok #{r+1}"
            res = GeminiService.generate_tiktok_content(
                api_key, model, prod_name, link, video_path=video_path
            )

            if res.get("error"):
                self.log_callback(f"❌ [Gemini API] Lỗi ở dòng #{r+1}: {res.get('message')}")
                QMessageBox.warning(self, "Lỗi Gemini API", res.get("message"))
                has_error = True
                break

            table.setItem(r, 6, QTableWidgetItem(res["caption"]))
            table.setItem(r, 7, QTableWidgetItem(res["hashtag"]))
            table.setItem(r, 8, QTableWidgetItem(res["cart_name"]))
            count += 1
            self.log_callback(f"  📎 [{alias}] Dòng #{r+1}: {res.get('source', '')}")

        table.blockSignals(False)

        if not has_error and count > 0:
            self.log_callback(f"🎉 [Gemini API] Hoàn tất tạo nội dung AI cho {count} dòng trong tài khoản {alias}!")
            # Auto-open Visual Mapping for review
            rows_data = tab_widget.get_data().get("rows", [])
            from ui.mapping_dialog import VisualMappingDialog
            dlg = VisualMappingDialog(alias, rows_data, folder=folder, parent=self)
            if dlg.exec():
                tab_widget.update_table_from_rows(dlg.get_updated_rows())
                self.log_callback(f"👁 [Visual Mapping] Đã lưu cập nhật sau khi kiểm tra cho {alias}!")
        elif not has_error and count == 0:
            QMessageBox.information(
                self, 
                "Thông báo", 
                "Vui lòng nhập Title hoặc Link sản phẩm vào bảng trước khi tạo nội dung AI!"
            )

    def get_all_accounts_data(self) -> list:
        accounts = []
        for i in range(self.tab_widget.count()):
            w = self.tab_widget.widget(i)
            if isinstance(w, AccountTabWidget):
                accounts.append(w.get_data())
        return accounts

    def get_global_settings(self) -> dict:
        """Các thiết lập ở thanh trên: ngày đăng + số account đồng thời + nhạc nền."""
        return {
            "publish_date": self.date_picker.date().toString("dd/MM/yyyy"),
            "concurrent_accounts": int(self.spin_threads.value()),
            "add_trending_sound": bool(self.check_sound.isChecked()),
        }

    def start_all_posting(self):
        self.start_all_signal.emit()
