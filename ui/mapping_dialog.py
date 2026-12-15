from __future__ import annotations
import os
import re

import cv2
import requests
from PIL import Image as PILImage
import io

import json
import urllib.parse
from html import unescape

from core.gemini_service import resolve_video_path, extract_tiktok_product_id

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QWidget, QFrame, QGridLayout, QComboBox, QMessageBox,
    QFileDialog
)
from PySide6.QtCore import Qt, Signal, QThread
from PySide6.QtGui import QPixmap, QImage, QColor, QPainter, QFont

# ─────────────────────────────────────────────────────────────────────
# Helpers: QImage from video / URL (thread-safe)
# NOTE: QPixmap CHỈ được tạo ở GUI thread. Worker thread chỉ trả về QImage.
# ─────────────────────────────────────────────────────────────────────

# Cache ảnh sản phẩm trong RAM — key: url gốc hoặc product_id, value: QImage
_PRODUCT_IMAGE_CACHE: dict = {}


def _qimage_placeholder(w: int, h: int, text: str, bg: str, fg: str) -> QImage:
    """Placeholder QImage an toàn khi gọi từ worker thread (không dùng QPixmap/QPainter)."""
    try:
        pil = PILImage.new("RGB", (w, h), bg)
        return _pil_to_qimage(pil, w, h)
    except Exception:
        img = QImage(w, h, QImage.Format_RGB888)
        img.fill(QColor(bg))
        return img


def _qpixmap_placeholder(w: int, h: int, text: str, bg: str, fg: str) -> QPixmap:
    """Create a colored placeholder pixmap with centered text (GUI thread only)."""
    pix = QPixmap(w, h)
    pix.fill(QColor(bg))
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QColor(fg))
    font = QFont("Segoe UI", 8, QFont.Bold)
    painter.setFont(font)
    painter.drawText(pix.rect(), Qt.AlignCenter, text)
    painter.end()
    return pix


def _pil_to_qimage(pil_img: PILImage.Image, w: int, h: int) -> QImage:
    """Resize PIL -> QImage (deep-copy, an toàn cho thread khác)."""
    pil_img = pil_img.convert("RGB")
    pil_img = pil_img.resize((w, h), PILImage.LANCZOS)
    data = pil_img.tobytes("raw", "RGB")
    qimg = QImage(data, w, h, 3 * w, QImage.Format_RGB888)
    return qimg.copy()  # deep copy: tách khỏi buffer python để tránh use-after-free


def _pil_to_qpixmap(pil_img: PILImage.Image, w: int, h: int) -> QPixmap:
    """Resize a PIL image and convert to QPixmap (GUI thread only)."""
    return QPixmap.fromImage(_pil_to_qimage(pil_img, w, h))


VIDEO_EXTS = ("mp4", "mov", "avi", "mkv", "webm", "flv", "wmv", "ts", "m4v")

# Kích thước thumbnail card (gọn để vừa màn hình nhỏ, vẫn nhìn rõ)
IMG_W, IMG_H = 72, 88

def load_video_thumbnail(folder: str, video_pattern: str, slot_index: int = 0,
                         w: int = 95, h: int = 115) -> QImage:
    """
    Extract first frame thumbnail from a video file (trả về QImage để gọi được
    từ worker thread).
    Strategy:
      1. Try exact pattern match: 01.mp4, 01.mov, etc.
      2. Try prefix match: any file starting with '01'
      3. Try by sort order: the Nth video file in the folder
    """
    if not folder:
        return _qimage_placeholder(w, h, "Chua chon thu muc", "#fef3c7", "#b45309")
    if not os.path.isdir(folder):
        return _qimage_placeholder(w, h, "Khong tim thay", "#fee2e2", "#b91c1c")

    # Dùng chung thuật toán tìm file với GeminiService (để AI và thumbnail
    # luôn chọn đúng CÙNG một video)
    video_path = resolve_video_path(folder, video_pattern, slot_index)

    if not video_path:
        return _qimage_placeholder(w, h, "Khong co video", "#e0f2fe", "#0369a1")
    try:
        cap = cv2.VideoCapture(video_path)
        ret, frame = cap.read()
        cap.release()
        if ret and frame is not None:
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            pil_img = PILImage.fromarray(frame_rgb)
            return _pil_to_qimage(pil_img, w, h)
    except Exception as exc:
        print(f"[VideoThumb] Error reading {video_path}: {exc}")

    return _qimage_placeholder(w, h, "Video", "#e0f2fe", "#0369a1")


import time

# ─── Shared requests.Session để TikTok không detect bot ───────────────
_TIKTOK_SESSION: requests.Session | None = None

def _get_tiktok_session() -> requests.Session:
    """Lấy session TikTok dùng chung (khởi tạo 1 lần, giữ cookies)."""
    global _TIKTOK_SESSION
    if _TIKTOK_SESSION is not None:
        return _TIKTOK_SESSION
    s = requests.Session()
    s.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept-Encoding": "gzip, deflate, br",
        "Sec-Ch-Ua": '"Chromium";v="124","Google Chrome";v="124","Not-A.Brand";v="99"',
        "Sec-Ch-Ua-Mobile": "?0",
        "Sec-Ch-Ua-Platform": '"Windows"',
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
        "Connection": "keep-alive",
    })
    # Warm-up: truy cập shop.tiktok.com để lấy cookies
    try:
        s.get("https://shop.tiktok.com/vn", timeout=6, allow_redirects=True)
        s.headers["Sec-Fetch-Site"] = "same-origin"
        s.headers["Referer"] = "https://shop.tiktok.com/vn"
    except Exception:
        pass
    _TIKTOK_SESSION = s
    return s


def _fetch_image_url_from_product(product_url: str) -> str | None:
    """
    Thử lấy URL ảnh từ trang sản phẩm.
    Retry tối đa 3 lần với delay 1.2s nếu bị Security Check.
    """
    pid = extract_tiktok_product_id(product_url)

    # Ưu tiên /vn/pdp/{pid} vì ít bị Security Check hơn /view/product/
    candidate_urls = []
    if pid and "/pdp/" not in product_url:
        candidate_urls.append(f"https://shop.tiktok.com/vn/pdp/{pid}")
    if product_url not in candidate_urls:
        candidate_urls.append(product_url)

    session = _get_tiktok_session()

    for cand_url in candidate_urls:
        for attempt in range(3):            # tối đa 3 lần mỗi URL
            try:
                res = session.get(cand_url, timeout=9, allow_redirects=True)
                if res.status_code != 200:
                    break                   # lỗi HTTP thật → thử URL kế

                # og_info trong redirect URL
                if "og_info=" in res.url:
                    try:
                        m = re.search(r"og_info=([^&]+)", res.url)
                        if m:
                            data = json.loads(urllib.parse.unquote(m.group(1)))
                            if data.get("image"):
                                return unescape(str(data["image"])).replace("\\u002F", "/")
                    except Exception:
                        pass

                html = res.text
                if "<title>Security Check</title>" in html:
                    time.sleep(1.2)        # đợi rồi thử lại
                    continue

                # og:image / twitter:image
                for p in (
                    r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\'](https?://[^"\']+)["\']',
                    r'<meta[^>]+content=["\'](https?://[^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']',
                ):
                    og = re.search(p, html, re.I)
                    if og:
                        return unescape(og.group(1)).replace("\\u002F", "/")

                # coverUrl
                m_cv = re.search(r'"coverUrl"\s*:\s*"(https?://[^"]+)"', html)
                if m_cv:
                    return unescape(m_cv.group(1)).replace("\\u002F", "/")

                # ảnh ibyteimg ở trong HTML (ảnh sản phẩm khổ 800x800)
                m_ib = re.search(
                    r'(https?://[a-zA-Z0-9.\-_]*ibyteimg[a-zA-Z0-9.\-_]*/[^\s"\'<>&]+800:800[^\s"\'<>&]*)',
                    html
                )
                if m_ib:
                    return unescape(m_ib.group(1)).replace("\\u002F", "/").replace("&amp;", "&")

                # bất kỳ ảnh ibyteimg nào nếu vẫn chưa có
                m_ib2 = re.search(
                    r'https?://[a-zA-Z0-9.\-_]*ibyteimg[a-zA-Z0-9.\-_]*/[^\s"\'<>]+',
                    html
                )
                if m_ib2:
                    return unescape(m_ib2.group(0)).replace("\\u002F", "/").replace("&amp;", "&")

                break   # lấy được đến đây nhưng không có ảnh → thử URL kế
            except Exception:
                time.sleep(0.8)
                continue
    return None


def load_product_image_from_url(product_url: str, w: int = 95, h: int = 115) -> QImage:
    """
    Download product image từ TikTok Shop (trả về QImage để gọi từ worker thread).
    - Cache bộ nhớ — không crawl lại cùng URL/PID.
    - Dùng shared session với full Chrome headers để tránh bị Security Check.
    - Retry 3 lần nếu bị chặn tạm thời.
    """
    if not product_url or not product_url.startswith("http"):
        return _qimage_placeholder(w, h, "Chua co link", "#fef3c7", "#b45309")

    cache_key = product_url.strip()
    pid = extract_tiktok_product_id(product_url)
    if cache_key in _PRODUCT_IMAGE_CACHE:
        return _PRODUCT_IMAGE_CACHE[cache_key]
    if pid and pid in _PRODUCT_IMAGE_CACHE:
        return _PRODUCT_IMAGE_CACHE[pid]

    img_url = None

    # Ưu tiên: đọc og_info trực tiếp từ URL gốc (không cần crawl)
    if "og_info=" in product_url:
        try:
            m = re.search(r"og_info=([^&]+)", product_url)
            if m:
                data = json.loads(urllib.parse.unquote(m.group(1)))
                if data.get("image"):
                    img_url = unescape(str(data["image"])).replace("\\u002F", "/")
        except Exception:
            pass

    if not img_url:
        img_url = _fetch_image_url_from_product(product_url)

    if img_url:
        try:
            img_url = unescape(img_url).replace("\\u002F", "/").replace("&amp;", "&")
            session = _get_tiktok_session()
            img_res = session.get(img_url, timeout=8)
            if img_res.status_code == 200 and img_res.content:
                pil_img = PILImage.open(io.BytesIO(img_res.content))
                qimg = _pil_to_qimage(pil_img, w, h)
                _PRODUCT_IMAGE_CACHE[cache_key] = qimg
                if pid:
                    _PRODUCT_IMAGE_CACHE[pid] = qimg
                return qimg
        except Exception as exc:
            print(f"[ProductImage] Error downloading image: {exc}")

    return _qimage_placeholder(w, h, "Khong tai duoc anh", "#fef3c7", "#b45309")





# ─────────────────────────────────────────────────────────────────────
# Background image loader thread
# ─────────────────────────────────────────────────────────────────────
class ImageLoaderThread(QThread):
    """Load images in background for a card slot (emit QImage, GUI chuyển sang QPixmap)."""
    video_loaded = Signal(int, QImage)
    product_loaded = Signal(int, QImage)

    def __init__(self, index: int, folder: str, video_pattern: str, product_url: str):
        super().__init__()
        self.index = index
        self.folder = folder
        self.video_pattern = video_pattern
        self.product_url = product_url

    def run(self):
        # Tránh gửi dồn dập 10 request cùng 1 lúc lên server TikTok
        if self.index > 0:
            time.sleep(self.index * 0.15)

        try:
            vid_img = load_video_thumbnail(self.folder, self.video_pattern, slot_index=self.index)
            self.video_loaded.emit(self.index, vid_img)
        except Exception as exc:
            print(f"[ImageLoader] video slot {self.index}: {exc}")

        try:
            prod_img = load_product_image_from_url(self.product_url)
            self.product_loaded.emit(self.index, prod_img)
        except Exception as exc:
            print(f"[ImageLoader] product slot {self.index}: {exc}")


# ─────────────────────────────────────────────────────────────────────
# Single Mapping Card Widget
# ─────────────────────────────────────────────────────────────────────
class VisualMappingCard(QFrame):
    swap_requested_signal = Signal(int, int)

    def __init__(self, index: int, data: dict, total_slots: int = 10):
        super().__init__()
        self.index = index
        self.data = data
        self.total_slots = total_slots
        self.init_ui()

    def init_ui(self):
        self.setObjectName("mapping_card")
        self.setStyleSheet("""
            QFrame#mapping_card {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
                padding: 4px;
            }
            QFrame#mapping_card:hover { border-color: #3b82f6; }
            QLabel { font-size: 11px; }
            QLineEdit {
                font-size: 11px;
                padding: 3px 5px;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                background-color: #f8fafc;
            }
            QLineEdit:focus { border-color: #2563eb; background-color: #fff; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(3)

        # Header: slot number + swap selector
        hdr = QHBoxLayout()
        lbl_num = QLabel(f"<b>VIDEO {self.index + 1:02d}</b>")
        lbl_num.setStyleSheet("color:#1e293b; font-size:12px;")
        hdr.addWidget(lbl_num)
        hdr.addStretch()

        lbl_swap = QLabel("= Đổi vị trí:")
        lbl_swap.setStyleSheet("color:#64748b; font-size:10px;")
        hdr.addWidget(lbl_swap)

        self.cbo_swap = QComboBox()
        self.cbo_swap.setFixedWidth(70)
        self.cbo_swap.setStyleSheet("font-size:10px; padding:2px;")
        for i in range(self.total_slots):
            self.cbo_swap.addItem(f"{i+1:02d}", i)
        self.cbo_swap.setCurrentIndex(self.index)
        self.cbo_swap.currentIndexChanged.connect(self.on_swap_changed)
        hdr.addWidget(self.cbo_swap)
        layout.addLayout(hdr)

        # Dual image row: Video | ⇄ | Product (dùng kích thước gọn chung)
        img_row = QHBoxLayout()
        img_row.setSpacing(4)

        # Left: video thumbnail
        left_col = QVBoxLayout()
        self.lbl_left_img = QLabel()
        self.lbl_left_img.setFixedSize(IMG_W, IMG_H)
        self.lbl_left_img.setAlignment(Qt.AlignCenter)
        self.lbl_left_img.setStyleSheet("border:1px solid #e2e8f0; border-radius:4px; background:#e0f2fe;")
        self.lbl_left_img.setPixmap(
            _qpixmap_placeholder(IMG_W, IMG_H, "⏳\nĐang tải\nVideo...", "#e0f2fe", "#0369a1")
        )
        left_col.addWidget(self.lbl_left_img)
        lbl_left_name = QLabel("Bên trái (Video 🎬)")
        lbl_left_name.setStyleSheet("color:#0369a1; font-size:9px; font-weight:bold;")
        lbl_left_name.setAlignment(Qt.AlignCenter)
        left_col.addWidget(lbl_left_name)
        img_row.addLayout(left_col)

        lbl_arrow = QLabel("⇄")
        lbl_arrow.setStyleSheet("font-size:18px; color:#94a3b8; font-weight:bold;")
        img_row.addWidget(lbl_arrow)

        # Right: product image
        right_col = QVBoxLayout()
        self.lbl_right_img = QLabel()
        self.lbl_right_img.setFixedSize(IMG_W, IMG_H)
        self.lbl_right_img.setAlignment(Qt.AlignCenter)
        self.lbl_right_img.setStyleSheet("border:1px solid #e2e8f0; border-radius:4px; background:#fef3c7;")
        self.lbl_right_img.setPixmap(
            _qpixmap_placeholder(IMG_W, IMG_H, "⏳\nĐang tải\nSP...", "#fef3c7", "#b45309")
        )
        right_col.addWidget(self.lbl_right_img)
        lbl_right_name = QLabel("Bên phải (Sản phẩm 🛒)")
        lbl_right_name.setStyleSheet("color:#b45309; font-size:9px; font-weight:bold;")
        lbl_right_name.setAlignment(Qt.AlignCenter)
        right_col.addWidget(lbl_right_name)
        img_row.addLayout(right_col)

        layout.addLayout(img_row)

        # Product name & ID labels
        sp_code = f"SP {self.index + 1:02d}"
        lbl_sp = QLabel(f"<b>{sp_code}</b>")
        lbl_sp.setAlignment(Qt.AlignCenter)
        lbl_sp.setStyleSheet("color:#0f172a; font-size:11px;")
        layout.addWidget(lbl_sp)

        prod_title = self.data.get("title", f"Sản phẩm TikTok #{self.index + 1}")
        if len(prod_title) > 40:
            prod_title = prod_title[:37] + "..."
        lbl_title = QLabel(prod_title)
        lbl_title.setWordWrap(True)
        lbl_title.setAlignment(Qt.AlignCenter)
        lbl_title.setStyleSheet("color:#334155; font-size:10px;")
        layout.addWidget(lbl_title)

        # Ưu tiên product_id; nếu thiếu → lấy ID từ link bằng hàm chuẩn (xử lý mọi dạng URL TikTok)
        pid = self.data.get("product_id", "") or extract_tiktok_product_id(self.data.get("link", "") or "")
        lbl_pid = QLabel(f"ID: {pid if pid else 'Chưa có ID'}")
        lbl_pid.setAlignment(Qt.AlignCenter)
        lbl_pid.setStyleSheet("color:#64748b; font-size:10px;")
        layout.addWidget(lbl_pid)

        # Editable fields: Caption / Hashtag / Tên giỏ
        for label_text, attr, placeholder in [
            ("Caption:", "txt_caption", "Nhập caption..."),
            ("Hashtag:", "txt_hashtag", "#xuhuong #tiktokshop..."),
            ("Tên giỏ:", "txt_cart_name", "Tên gắn giỏ (<30 ký tự)"),
        ]:
            row = QHBoxLayout()
            lbl = QLabel(label_text)
            lbl.setFixedWidth(50)
            lbl.setStyleSheet("font-weight:bold; color:#475569;")
            row.addWidget(lbl)

            field_value = ""
            if attr == "txt_caption":
                field_value = self.data.get("caption", "")
            elif attr == "txt_hashtag":
                field_value = self.data.get("hashtag", "")
            elif attr == "txt_cart_name":
                field_value = self.data.get("cart_name", "")

            txt = QLineEdit(field_value)
            txt.setPlaceholderText(placeholder)
            if attr == "txt_cart_name":
                txt.setMaxLength(30)
            setattr(self, attr, txt)
            row.addWidget(txt)
            layout.addLayout(row)

    def set_video_pixmap(self, pix: QPixmap):
        if pix is None or pix.isNull():
            return
        self.lbl_left_img.setPixmap(pix.scaled(
            self.lbl_left_img.width(), self.lbl_left_img.height(),
            Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        ))

    def set_product_pixmap(self, pix: QPixmap):
        if pix is None or pix.isNull():
            return
        self.lbl_right_img.setPixmap(pix.scaled(
            self.lbl_right_img.width(), self.lbl_right_img.height(),
            Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        ))

    def on_swap_changed(self, new_index: int):
        if new_index != self.index:
            self.swap_requested_signal.emit(self.index, new_index)

    def get_data(self) -> dict:
        d = self.data.copy()
        d["caption"] = self.txt_caption.text().strip()
        d["hashtag"] = self.txt_hashtag.text().strip()
        d["cart_name"] = self.txt_cart_name.text().strip()
        return d


# ─────────────────────────────────────────────────────────────────────
# Main Visual Mapping Dialog
# ─────────────────────────────────────────────────────────────────────
class VisualMappingDialog(QDialog):
    def __init__(self, account_alias: str, rows_data: list, folder: str = "", parent=None):
        super().__init__(parent)
        self.account_alias = account_alias
        # Guard: đảm bảo mỗi phần tử là dict (tránh crash khi rows_data chứa string)
        safe_rows = []
        for i, r in enumerate(rows_data or []):
            if isinstance(r, dict):
                safe_rows.append(r.copy())
            else:
                # Trường hợp r là string hoặc type khác → tạo dict mặc định
                safe_rows.append({
                    "slot": i + 1, "folder": folder,
                    "video_pattern": f"{i+1:02d}.*",
                    "link": "", "product_id": "", "title": "",
                    "caption": "", "hashtags": "", "cart_name": "",
                    "schedule_date": "", "schedule_time": "",
                    "schedule_enabled": False,
                })
        self.rows_data = safe_rows
        self.initial_rows_data = [r.copy() for r in safe_rows]

        self.folder = folder
        self.cards: list[VisualMappingCard] = []
        self._loader_threads: list[ImageLoaderThread] = []

        self.setWindowTitle(f"Visual Mapping — Xem 10 cặp một lần ({self.account_alias})")
        # Vừa màn hình nhỏ: thu gọn + không vượt quá vùng hiển thị khả dụng
        try:
            from PySide6.QtGui import QGuiApplication
            avail = QGuiApplication.primaryScreen().availableGeometry()
            w = min(1080, max(760, avail.width() - 60))
            h = min(700, max(500, avail.height() - 80))
        except Exception:
            w, h = 1080, 700
        self.resize(w, h)
        self.setMinimumSize(760, 500)
        self.init_ui()
        self.start_image_loading()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)

        # Header info bar
        hdr_box = QFrame()
        hdr_box.setStyleSheet("background:#f8fafc; border:1px solid #cbd5e1; border-radius:8px; padding:6px;")
        hl = QVBoxLayout(hdr_box)
        hl.setContentsMargins(6, 4, 6, 4)
        hl.addWidget(QLabel("👁 <b>Visual Mapping — xem 10 cặp một lần</b>",
                            styleSheet="font-size:13px; color:#0f172a;"))
        hl.addWidget(QLabel(
            "📌 <b>10 cặp Video — Sản phẩm</b> | Kéo/chọn đổi vị trí sản phẩm sang card khác để hoán đổi "
            "| Chỉnh sửa trực tiếp Caption, Hashtag & Tên gắn giỏ (<30 ký tự)",
            styleSheet="color:#475569; font-size:11px;"
        ))

        # Folder selector row inside dialog
        folder_row = QHBoxLayout()
        folder_row.setSpacing(8)
        lbl_folder_title = QLabel("📁 Thư mục Video:")
        lbl_folder_title.setStyleSheet("font-weight:bold; color:#1e293b; font-size:12px;")
        folder_row.addWidget(lbl_folder_title)

        self.txt_folder_display = QLineEdit(self.folder)
        self.txt_folder_display.setReadOnly(True)
        self.txt_folder_display.setStyleSheet(
            "border:1px solid #cbd5e1; border-radius:5px; padding:4px 8px; "
            "background:#ffffff; font-size:12px; color:#334155;"
        )
        self.txt_folder_display.setPlaceholderText("Chưa chọn thư mục chứa video...")
        folder_row.addWidget(self.txt_folder_display, 1)

        btn_browse = QPushButton("📂 Chọn thư mục")
        btn_browse.setStyleSheet(
            "QPushButton { background:#2563eb; color:white; font-weight:bold; "
            "border:none; border-radius:5px; padding:6px 14px; }"
            "QPushButton:hover { background:#1d4ed8; }"
        )
        btn_browse.clicked.connect(self.browse_video_folder)
        folder_row.addWidget(btn_browse)

        btn_reload = QPushButton("🔄 Tải lại thumbnail")
        btn_reload.setStyleSheet(
            "QPushButton { background:#0f766e; color:white; font-weight:bold; "
            "border:none; border-radius:5px; padding:6px 14px; }"
            "QPushButton:hover { background:#0d6b63; }"
        )
        btn_reload.clicked.connect(self.start_image_loading)
        folder_row.addWidget(btn_reload)

        hl.addLayout(folder_row)
        main_layout.addWidget(hdr_box)

        # Scroll + 2-row × 5-col card grid
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border:none; background:transparent; }")

        self.grid_widget = QWidget()
        self.grid_layout = QGridLayout(self.grid_widget)
        self.grid_layout.setSpacing(6)
        self.grid_layout.setContentsMargins(2, 2, 2, 2)

        self.rebuild_cards()
        scroll.setWidget(self.grid_widget)
        main_layout.addWidget(scroll, 1)

        # Footer buttons
        ftr = QHBoxLayout()
        btn_reset = QPushButton("↺ ĐẶT LẠI 01 → 10")
        btn_reset.setStyleSheet("""
            QPushButton { background:#f1f5f9; color:#334155; font-weight:bold;
                border:1px solid #cbd5e1; border-radius:6px; padding:8px 16px; }
            QPushButton:hover { background:#e2e8f0; }
        """)
        btn_reset.clicked.connect(self.reset_order)
        ftr.addWidget(btn_reset)
        ftr.addStretch()

        btn_save = QPushButton("💾 LƯU & ĐÓNG")
        btn_save.setStyleSheet("""
            QPushButton { background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #2563eb,stop:1 #1d4ed8);
                color:white; font-weight:bold; font-size:13px; border:none;
                border-radius:6px; padding:10px 24px; }
            QPushButton:hover { background:#1d4ed8; }
        """)
        btn_save.clicked.connect(self.save_and_close)
        ftr.addWidget(btn_save)
        main_layout.addLayout(ftr)

    def rebuild_cards(self):
        """Clear and re-add 10 cards to grid."""
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.cards = []

        for idx in range(min(10, len(self.rows_data))):
            card = VisualMappingCard(idx, self.rows_data[idx], total_slots=10)
            card.swap_requested_signal.connect(self.swap_slots)
            self.cards.append(card)
            self.grid_layout.addWidget(card, idx // 5, idx % 5)

    def browse_video_folder(self):
        """Let user pick the video folder from inside the dialog."""
        chosen = QFileDialog.getExistingDirectory(
            self, "Chọn thư mục chứa 10 Video", self.folder or ""
        )
        if chosen:
            self.folder = chosen
            self.txt_folder_display.setText(chosen)
            self.start_image_loading()

    def start_image_loading(self):
        """Spawn a background thread per card to load video frame + product image."""
        for thread in list(self._loader_threads):
            try:
                thread.finished.disconnect()
            except Exception:
                pass
            if thread.isRunning():
                # run() không có event-loop nên quit() không đủ; chờ tối đa 3s
                thread.wait(3000)
        self._loader_threads.clear()

        # Reset all thumbnails to loading state (GUI thread -> QPixmap OK)
        for card in self.cards:
            card.lbl_left_img.setPixmap(
                _qpixmap_placeholder(IMG_W, IMG_H, "Dang tai Video...", "#e0f2fe", "#0369a1")
            )
            card.lbl_right_img.setPixmap(
                _qpixmap_placeholder(IMG_W, IMG_H, "Dang tai SP...", "#fef3c7", "#b45309")
            )

        for idx, row in enumerate(self.rows_data[:10]):
            if not isinstance(row, dict):
                continue
            video_pattern = row.get("video", f"{idx+1:02d}.*")
            product_url = row.get("link", "")
            thread = ImageLoaderThread(idx, self.folder, video_pattern, product_url)
            thread.video_loaded.connect(self.on_video_loaded)
            thread.product_loaded.connect(self.on_product_loaded)
            thread.finished.connect(lambda t=thread: self._on_thread_finished(t))
            self._loader_threads.append(thread)
            thread.start()

    def _on_thread_finished(self, thread):
        try:
            if thread in self._loader_threads:
                self._loader_threads.remove(thread)
            thread.deleteLater()
        except Exception:
            pass

    def on_video_loaded(self, index: int, img: QImage):
        if 0 <= index < len(self.cards) and img is not None and not img.isNull():
            self.cards[index].set_video_pixmap(QPixmap.fromImage(img))

    def on_product_loaded(self, index: int, img: QImage):
        if 0 <= index < len(self.cards) and img is not None and not img.isNull():
            self.cards[index].set_product_pixmap(QPixmap.fromImage(img))

    def swap_slots(self, from_idx: int, to_idx: int):
        if from_idx == to_idx or not (0 <= from_idx < len(self.rows_data)
                                      and 0 <= to_idx < len(self.rows_data)
                                      and to_idx < 10):
            return
        # Save current edits
        for i, card in enumerate(self.cards):
            self.rows_data[i] = card.get_data()
        # GIỮ NGUYÊN theo VỊ TRÍ: video, giờ hẹn, idx (chỉ SẢN PHẨM mới hoán đổi)
        keep = {i: {"idx": self.rows_data[i].get("idx", f"{i+1:02d}"),
                    "time": self.rows_data[i].get("time", ""),
                    "video": self.rows_data[i].get("video", f"{i+1:02d}.*")}
                for i in (from_idx, to_idx)}
        # Swap (toàn bộ dữ liệu sản phẩm: link/title/caption/hashtag/cart đi cùng nhau)
        self.rows_data[from_idx], self.rows_data[to_idx] = self.rows_data[to_idx], self.rows_data[from_idx]
        # Fix schedule bindings — KHÔNG ghi đè giờ hẹn bằng công thức 08+i:00 nữa
        for i in (from_idx, to_idx):
            self.rows_data[i].update(keep[i])
        self.rebuild_cards()
        self.start_image_loading()

    def reset_order(self):
        self.rows_data = [r.copy() for r in self.initial_rows_data]
        self.rebuild_cards()
        self.start_image_loading()

    def save_and_close(self):
        updated = [card.get_data() for card in self.cards]
        # GIỮ các dòng nằm ngoài 10 card (không bị cắt mất khi lưu)
        self.rows_data = updated + list(self.rows_data[len(updated):])
        for thread in list(self._loader_threads):
            if thread.isRunning():
                thread.wait(2000)
        self._loader_threads.clear()
        self.accept()

    def get_updated_rows(self) -> list:
        return self.rows_data

    def closeEvent(self, event):
        for thread in list(self._loader_threads):
            if thread.isRunning():
                thread.wait(2000)
        self._loader_threads.clear()
        super().closeEvent(event)
