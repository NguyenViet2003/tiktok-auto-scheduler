from __future__ import annotations
import base64
import glob
import io
import json
import os
import re
import time
from html import unescape

import requests

VIDEO_EXTS = ("mp4", "mov", "avi", "mkv", "webm", "flv", "wmv", "ts", "m4v")

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}


# ─────────────────────────────────────────────────────────────────────
# Helpers: tìm file video trong thư mục (dùng chung với Visual Mapping)
# ─────────────────────────────────────────────────────────────────────
def _leading_int(s: str):
    """Số nguyên ở ĐẦU chuỗi ('02'→2, '10.mp4'→10, 'abc'→None)."""
    m = re.match(r"(\d+)", (s or "").strip())
    return int(m.group(1)) if m else None


def resolve_video_path(folder: str, video_pattern: str, slot_index: int = 0) -> str:
    """
    Tìm đường dẫn file video theo 3 chiến lược:
      1. Tên chính xác: 01.mp4, 01.mov, ... (+ biến thể số 0 đứng đầu: 02↔2)
      2. Tiền tố theo GIÁ TRỊ SỐ: pattern '02' khớp file '2.mp4' (trước đây
         '2'.startswith('02') sai → rớt nhầm sang chiến lược 3 gây trùng video)
      3. Theo thứ tự: video thứ N trong thư mục
    Trả về "" nếu không tìm thấy.
    """
    if not folder or not os.path.isdir(folder):
        return ""

    pattern_name = os.path.splitext(video_pattern or "")[0].replace(".*", "").strip()
    want_num = _leading_int(pattern_name)

    # Chiến lược 1 – tên chính xác (+ biến thể có/không số 0: '02' ↔ '2')
    matches: list[str] = []
    names_to_try = [pattern_name]
    if want_num is not None:
        names_to_try += [str(want_num), f"{want_num:02d}"]
    for nm in dict.fromkeys(n for n in names_to_try if n):
        for ext in VIDEO_EXTS:
            matches.extend(glob.glob(os.path.join(folder, f"{glob.escape(nm)}.{ext}")))
        if matches:
            break

    # Chiến lược 2 – tiền tố (so theo giá trị số ở đầu tên file)
    if not matches and pattern_name:
        for f in sorted(os.listdir(folder)):
            stem, ext = os.path.splitext(f)
            if ext.lstrip(".").lower() not in VIDEO_EXTS:
                continue
            if want_num is not None:
                if _leading_int(stem) == want_num:
                    matches.append(os.path.join(folder, f))
            elif stem.startswith(pattern_name):
                matches.append(os.path.join(folder, f))

    if matches:
        return matches[0]

    # Chiến lược 3 – video thứ N theo thứ tự sắp xếp
    all_vids = sorted(
        f for f in os.listdir(folder)
        if os.path.splitext(f)[1].lstrip(".").lower() in VIDEO_EXTS
    )
    if 0 <= slot_index < len(all_vids):
        return os.path.join(folder, all_vids[slot_index])
    return ""


def extract_video_frame_b64(video_path: str, quality: int = 80) -> str | None:
    """Lấy 1 khung hình (ở giữa video) -> base64 JPEG. Trả về None nếu lỗi."""
    if not video_path or not os.path.isfile(video_path):
        return None
    try:
        import cv2

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return None

        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        frame = None
        ret = False

        if total > 1:  # lấy khung giữa để phản ánh nội dung thật
            cap.set(cv2.CAP_PROP_POS_FRAMES, total // 2)
            ret, frame = cap.read()
        if not ret:    # fallback: khung đầu tiên
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ret, frame = cap.read()
        cap.release()

        if not ret or frame is None:
            return None

        # Thu nhỏ khung 4K về max 1024px để payload nhẹ (API vẫn thấy đủ chi tiết)
        h0, w0 = frame.shape[:2]
        max_side = max(h0, w0)
        if max_side > 1024:
            scale = 1024.0 / max_side
            frame = cv2.resize(frame, (int(w0 * scale), int(h0 * scale)), interpolation=cv2.INTER_AREA)

        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ok:
            return None
        return base64.b64encode(buf.tobytes()).decode("ascii")
    except Exception:
        return None


def _extract_pid_raw(u: str) -> str:
    """Trích ID sản phẩm từ 1 URL (regex, KHÔNG gọi mạng)."""
    # 1. ec_search_share_params (chứa ID sản phẩm thật của TikTok Shop)
    if "ec_search_share_params" in u:
        try:
            import urllib.parse
            m = re.search(r"ec_search_share_params=([^&]+)", u)
            if m:
                raw_json = urllib.parse.unquote(m.group(1))
                data = json.loads(raw_json)
                pid = data.get("product_id") or data.get("share_material_id")
                if pid and re.match(r"^\d{10,25}$", str(pid)):
                    return str(pid)
        except Exception:
            pass

    # 2. Tham số query tường minh: product_id, productId, share_material_id, item_id
    m_param = re.search(r"[?&](?:product_id|productId|share_material_id|item_id)=(\d{10,25})", u, re.I)
    if m_param:
        return m_param.group(1)

    # 3. Định dạng đường dẫn phổ biến của TikTok Shop: /product/123, /pdp/123, /item/123
    m_path = re.search(r"/(?:product|pdp|item)/(\d{10,25})", u, re.I)
    if m_path:
        return m_path.group(1)

    # 4. Fallback: dãy 10-25 chữ số đầu tiên tìm thấy
    m_any = re.search(r"(\d{10,25})", u)
    if m_any:
        return m_any.group(1)

    return ""


# Link rút gọn TikTok (không chứa ID) → cần theo redirect mới lấy được ID.
_SHORT_LINK_MARKERS = ("vt.tiktok.com/", "vm.tiktok.com/", "tiktok.com/t/")
_SHORT_LINK_CACHE: dict = {}


def resolve_tiktok_link(url: str, timeout: int = 8) -> str:
    """Theo redirect link rút gọn (vt/vm.tiktok.com, /t/...) → URL cuối.
    Trả về "" nếu không phải link rút gọn hoặc lỗi mạng."""
    u = (url or "").strip()
    low = u.lower()
    if not u.startswith("http") or not any(m in low for m in _SHORT_LINK_MARKERS):
        return ""
    if u in _SHORT_LINK_CACHE:
        return _SHORT_LINK_CACHE[u]
    final = ""
    try:
        res = requests.get(u, headers=BROWSER_HEADERS, timeout=timeout,
                           allow_redirects=True)
        final = res.url or ""
    except Exception:
        final = ""
    if final and final != u:
        _SHORT_LINK_CACHE[u] = final
    return final


def extract_tiktok_product_id(url: str) -> str:
    """Trích xuất ID sản phẩm TikTok Shop (10-25 chữ số) từ link dán vào.

    Hỗ trợ cả link rút gọn (vt.tiktok.com / vm.tiktok.com / tiktok.com/t/...):
    tự theo redirect rồi lấy ID từ URL cuối.
    """
    if not url or not str(url).strip():
        return ""
    u = str(url).strip()
    pid = _extract_pid_raw(u)
    if pid:
        return pid
    final = resolve_tiktok_link(u)
    if final and final != u:
        return _extract_pid_raw(final)
    return ""


# ─────────────────────────────────────────────────────────────────────
# Helpers: lấy thông tin SẢN PHẨM THẬT từ link
# ─────────────────────────────────────────────────────────────────────
def _meta_content(html: str, prop: str) -> str:
    """Đọc thẻ <meta property="..." content="..."> (hỗ trợ 2 thứ tự thuộc tính)."""
    esc = re.escape(prop)
    patterns = [
        rf'<meta[^>]+(?:property|name)=["\']{esc}["\'][^>]+content=["\']([^"\']+)["\']',
        rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{esc}["\']',
    ]
    for p in patterns:
        m = re.search(p, html, re.I)
        if m and m.group(1).strip():
            return unescape(m.group(1).strip())
    return ""


def fetch_product_info(url: str) -> dict:
    """
    Crawl trang sản phẩm để lấy mô tả THẬT (không phải title bịa trong code).
    Trả về: {"title", "description", "price", "image"} — rỗng nếu không lấy được.
    """
    info = {"title": "", "description": "", "price": "", "image": ""}
    if not url or not url.startswith("http"):
        return info

    import urllib.parse

    # 0. Kiểm tra og_info trong query URL (nếu có thì lấy ngay title & ảnh không cần crawl)
    if "og_info=" in url:
        try:
            m = re.search(r"og_info=([^&]+)", url)
            if m:
                data = json.loads(urllib.parse.unquote(m.group(1)))
                if data.get("title"):
                    info["title"] = unescape(str(data["title"]).strip())
                if data.get("image"):
                    info["image"] = unescape(str(data["image"]).strip()).replace("\\u002F", "/")
        except Exception:
            pass

    pid = extract_tiktok_product_id(url)
    candidate_urls = []
    # Nếu link dạng view/product thì thêm /vn/pdp/ (vì TikTok VN ưu tiên /vn/pdp/ ít bị Security Check)
    if pid and "/pdp/" not in url:
        candidate_urls.append(f"https://shop.tiktok.com/vn/pdp/{pid}")
    if url not in candidate_urls:
        candidate_urls.append(url)

    for cand_url in candidate_urls:
        try:
            res = requests.get(cand_url, headers=BROWSER_HEADERS, timeout=8, allow_redirects=True)
            if res.status_code != 200:
                continue

            # Kiểm tra og_info trên URL sau redirect
            if not info["image"] and "og_info=" in res.url:
                try:
                    m = re.search(r"og_info=([^&]+)", res.url)
                    if m:
                        data = json.loads(urllib.parse.unquote(m.group(1)))
                        if not info["title"] and data.get("title"):
                            info["title"] = unescape(str(data["title"]).strip())
                        if data.get("image"):
                            info["image"] = unescape(str(data["image"]).strip()).replace("\\u002F", "/")
                except Exception:
                    pass

            html = res.text
            if "<title>Security Check</title>" in html:
                continue

            # Tên sản phẩm
            if not info["title"]:
                info["title"] = (
                    _meta_content(html, "og:title")
                    or _meta_content(html, "twitter:title")
                    or (lambda m: unescape(m.group(1).strip()) if m else "")(
                        re.search(r"<title[^>]*>([^<]+)</title>", html, re.I)
                    )
                )
                if info["title"] and "TikTok Shop" in info["title"]:
                    info["title"] = re.sub(r"\s*-\s*TikTok Shop.*$", "", info["title"]).strip()

            # Mô tả sản phẩm
            if not info["description"]:
                info["description"] = (
                    _meta_content(html, "og:description")
                    or _meta_content(html, "description")
                    or _meta_content(html, "twitter:description")
                )

            # Giá sản phẩm
            if not info["price"]:
                info["price"] = _meta_content(html, "product:price:amount") or _meta_content(html, "og:price:amount")
                if not info["price"]:
                    for p in (
                        r'"productPrice"\s*:\s*"?([\d][\d.,]*)',
                        r'"price"\s*:\s*"?([\d][\d.,]*)',
                        r'"salePrice"\s*:\s*"?([\d][\d.,]*)',
                    ):
                        m = re.search(p, html)
                        if m:
                            info["price"] = m.group(1).strip()
                            break

            # Ảnh sản phẩm
            if not info["image"]:
                info["image"] = _meta_content(html, "og:image") or _meta_content(html, "twitter:image")
                if not info["image"]:
                    m = re.search(r'"coverUrl"\s*:\s*"(https?://[^"]+)"', html)
                    if m:
                        info["image"] = m.group(1).replace("\\u002F", "/")
                if not info["image"]:
                    m_ibyte = re.search(r'https?://[a-zA-Z0-9.\-_]*ibyteimg[a-zA-Z0-9.\-_]*/[^\s"\'<>]+', html)
                    if m_ibyte:
                        info["image"] = m_ibyte.group(0).replace("\\u002F", "/")

            if info["image"]:
                info["image"] = unescape(info["image"])

            if info["title"] or info["image"]:
                break
        except Exception:
            continue

    for k in ("title", "description", "price", "image"):
        info[k] = str(info[k]).strip()
    return info


def download_image_b64(url: str) -> str | None:
    """Tải ảnh sản phẩm về -> base64 JPEG. Trả về None nếu lỗi."""
    if not url or not url.startswith("http"):
        return None
    try:
        res = requests.get(url, headers=BROWSER_HEADERS, timeout=8)
        if res.status_code != 200 or not res.content:
            return None

        from PIL import Image as PILImage

        img = PILImage.open(io.BytesIO(res.content)).convert("RGB")
        # Giới hạn kích thước để không làm phình payload
        max_side = 768
        if max(img.size) > max_side:
            ratio = max_side / max(img.size)
            img = img.resize((int(img.width * ratio), int(img.height * ratio)), PILImage.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=82)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


# ─────────────────────────────────────────────────────────────────────
# Parse kết quả trả về từ Gemini
# ─────────────────────────────────────────────────────────────────────
def _no_accent(s: str) -> str:
    """Bỏ dấu tiếng Việt + hạ chữ thường để so khớp an toàn."""
    import unicodedata
    s = unicodedata.normalize("NFD", str(s or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D").lower()


# Hashtag nhạy cảm (giá / khuyến mãi / ngoài sàn / hàng nhái) — so khớp CHÍNH XÁC
_TAG_BLOCKLIST = {
    "sale", "saleoff", "flashsale", "giare", "giatot", "giasoc", "giamgia",
    "giamsoc", "deal", "dealhot", "dealhott", "khuyenmai", "uudai", "uudaihot",
    "freeship", "free", "mienphi", "xahang", "xakho", "thanhly", "donggia",
    "sieuxit", "re", "giahot", "khuyenmaihot", "saleho", "apcode", "code",
    "shopee", "lazada", "tiki", "zalo", "facebook", "telegram", "fake",
    "replica", "hanghieu", "hangauth", "auth", "hangnhai", "bansichay",
    "wholesale", "sishop", "cod", "chotdon", "inbox",
}


def _tag_is_bad(tag: str) -> bool:
    body = _no_accent(str(tag or "").lstrip("#")).replace(" ", "")
    if not body:
        return True
    if body in _TAG_BLOCKLIST:
        return True
    # hashtag chứa giá tiền / phần trăm (vd: #199k, #giam50, #199d)
    if re.search(r"\d+\s*(?:k|d|vnd|trieu|nghin|%)", body):
        return True
    return False


def _parse_hashtag(raw) -> str:
    """
    Chuẩn hóa hashtag về chuỗi: "#a #b #c"
    Hỗ trợ: list thật | JSON array | "['#a', '#b']" (chuỗi rác cũ) | chuỗi tự do.
    """
    items: list = []
    if isinstance(raw, list):
        items = raw
    else:
        s = str(raw or "").strip()
        if not s:
            return ""
        parsed = None
        try:
            parsed = json.loads(s)
        except Exception:
            try:
                import ast
                parsed = ast.literal_eval(s)
            except Exception:
                parsed = None
        if isinstance(parsed, list):
            items = parsed
        elif isinstance(parsed, str):
            items = re.findall(r"#\w+", parsed) or [parsed]
        else:
            items = re.findall(r"#\w+", s) or [s]

    tags, seen = [], set()
    for it in items:
        t = str(it).strip().strip(",").strip('"').strip("'")
        if not t:
            continue
        if not t.startswith("#"):
            t = "#" + t.lstrip("#")
        key = t.lower()
        if key in seen:
            continue
        if _tag_is_bad(t):          # bỏ hashtag giá/khuyến mãi/ngoài sàn
            continue
        seen.add(key)
        tags.append(t)
        if len(tags) >= 5:          # TikTok chỉ cho tối đa 5 hashtag
            break
    return " ".join(tags)


# ─────────────────────────────────────────────────────────────────────
# Lọc caption: tránh nội dung TikTok Shop hạn chế —
#   (1) GIÁ / chiết khấu, (2) CHẤT LIỆU / CHẤT VẢI, (3) từ & claim bị cấm.
# Đây là LƯỚI AN TOÀN sau prompt (prompt mới là chính).
# ─────────────────────────────────────────────────────────────────────
_CAPTION_PRICE_PATTERNS = [
    # "chỉ 199k", "chỉ từ 199.000đ", "từ 99 nghìn"
    r"\b(?:chỉ|chỉ còn|chỉ từ|chỉ với|từ)\s*[\d][\d.,]*\s*"
    r"(?:k|đ|vnđ|vnd|nghìn|ngàn|triệu|tr)\b",
    # số tiền trần: "199k", "199.000đ", "1tr2"
    r"\b[\d][\d.,]*\s*(?:k|đ|vnđ|vnd|nghìn|ngàn|triệu)\b",
    # phần trăm giảm: "50%", "giảm 30%"
    r"\b\d{1,3}\s*%(?:\s*(?:off|giảm|giảm giá))?",
    # số điện thoại VN
    r"(?<!\d)(?:\+?84|0)\d{8,10}(?!\d)",
    # link ngoài sàn
    r"(?:https?://|www\.)\S+",
    # từ ngữ giá/khuyến mãi
    r"\b(?:giảm giá|giảm sốc|xả hàng|thanh lý|xả kho|khuyến mãi|ưu đãi|"
    r"sale(?:\s*off)?|deal(?:\s*hot)?|freeship|free\s*ship|"
    r"miễn phí vận chuyển|miễn phí ship|đồng giá|giá sốc|giá rẻ|"
    r"giá tốt|giá hời|giá gốc|giá bán|giá niêm yết|rẻ nhất|"
    r"mua\s*\d+\s*tặng|combo|1\s*\+\s*1)\b[^,.!?\n]*",
    r"\bgiá\s*(?:chỉ|từ|sốc|rẻ|tốt|hời|gốc|bán|niêm yết)?\s*:",
    # chữ "giá" trần (giữ lại "đánh giá" và "giá trị")
    r"(?<!đánh )\bgiá\b(?!\s*trị)",
]

_CAPTION_MATERIAL_PATTERNS = [
    # "chất vải ...", "chất liệu ..."
    r"\bchất\s*(?:vải|liệu)\b[^,.!?\n]*",
    # "100% cotton", "99% len"  (chạy TRƯỚC mẫu giá để không tách rời)
    r"\b(?:100|99|98)\s*%\s*(?:cotton|len|da|thun|lụa|vải|kaki|jean|nỉ)\b",
    # chất liệu + tính từ chất lượng
    r"\b(?:vải|len|cotton|kaki|jean|jeans|thun|lụa|voan|gấm|nỉ|da bò)\s+"
    r"(?:cao cấp|xịn|tốt|đẹp|dày|mỏng|mềm|mịn|thoáng|mát|ấm|"
    r"co giãn|không nhăn|thấm hút|chống thấm|chống nắng)\b[^,.!?\n]*",
    # "co giãn 4 chiều", "co giãn 4 way"
    r"\bco\s*giãn\s*(?:\d\s*(?:chiều|way))\b",
    # "da bò thật", "lông thú thật"
    r"\b(?:da bò|da thật|lông thú|len)\s+(?:thật|tự nhiên|nguyên chất)\b",
    # tính từ chất lượng đứng rời
    r"\b(?:không nhăn|thấm hút|chống thấm|chống nắng|thoáng mát|"
    r"mềm mại|dày dặn|co giãn)\b[^,.!?\n]*",
    # tên chất liệu trần còn sót
    r"\b(?:cotton|kaki|jean|jeans|thun|lụa|voan|gấm|nỉ|cashmere|"
    r"polyester|spandex|len)\b",
]

# Từ / claim bị TikTok Shop hạn chế: so sánh nhất & tuyệt đối, y tế,
# hàng hiệu/nhái, thông tin ngoài sàn.
_CAPTION_BANNED_WORDS = [
    # so sánh nhất / tuyệt đối
    "tốt nhất", "đẹp nhất", "rẻ nhất", "số 1", "số một", "duy nhất",
    "tuyệt đối", "hoàn hảo", "vô địch", "siêu phẩm", "thần thánh",
    "an toàn 100%", "cam kết 100%", "chính hãng 100%", "hiệu quả 100%",
    "uy tín số 1", "chất lượng số 1",
    # y tế / sức khỏe
    "chữa bệnh", "trị bệnh", "chữa khỏi", "giảm cân", "thần dược",
    "cấp tốc", "thay thế thuốc", "điều trị",
    # hàng hiệu / nhái
    "hàng hiệu", "hàng auth", "hàng authentic", "fake", "replica",
    "hàng nhái", "hàng giả", "super fake", "siêu cấp",
    # thông tin ngoài sàn
    "zalo", "facebook", "fb", "telegram", "liên hệ", "inbox",
    "số điện thoại", "sđt", "hotline", "website", "link ngoài",
    "chốt đơn qua", "cọc trước",
    # cam kết quá mức
    "cam kết hoàn tiền", "bao đổi trả", "bảo hành vĩnh viễn",
]

_CAPTION_BANNED_RE = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(w) for w in _CAPTION_BANNED_WORDS)
    + r")(?!\w)", flags=re.I)


def _sanitize_caption(text: str) -> str:
    """
    Loại khỏi caption mọi nội dung TikTok Shop hạn chế:
    giá/chiết khấu, chất liệu/chất vải, từ & claim bị cấm.
    Dọn khoảng trắng/dấu câu thừa sau khi lọc.
    """
    s = str(text or "")
    if not s:
        return ""
    for pat in _CAPTION_MATERIAL_PATTERNS + _CAPTION_PRICE_PATTERNS:
        s = re.sub(pat, " ", s, flags=re.I)
    s = _CAPTION_BANNED_RE.sub(" ", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\s+([,.!?])", r"\1", s)
    s = re.sub(r"([,.!?])\s*\1+", r"\1", s)
    s = re.sub(r"^[\s,.;:\-]+", "", s)
    s = re.sub(r"[\s,.;:\-]+$", "", s)
    return s.strip()


_CAPTION_MAX_CHARS = 80


def _limit_caption(text: str, max_chars: int = _CAPTION_MAX_CHARS) -> str:
    """
    Ép caption còn khoảng 1 dòng (mặc định 80 ký tự):
    cắt ở dấu câu / khoảng trắng gần nhất để không bị đứt giữa từ.
    """
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= max_chars:
        return s
    cut = s[:max_chars + 1]
    # ưu tiên kết thúc trọn câu
    for sep in (". ", "! ", "? "):
        i = cut.rfind(sep)
        if i >= 45:
            return cut[:i + 1].strip()
    # rồi đến mệnh đề (dấu phẩy/chấm phẩy)
    for sep in ("; ", ", "):
        i = cut.rfind(sep)
        if i >= 45:
            return cut[:i].strip(" ,;:-") + "…"
    # cuối cùng: cắt ở khoảng trắng
    i = cut.rfind(" ")
    if i >= 45:
        cut = cut[:i]
    return cut.rstrip(" ,;:-.!?") + "…"


def _extract_json(text: str) -> dict:
    """Lấy object JSON từ text (kể cả khi bị bọc ```json hay có chữ thừa)."""
    cleaned = re.sub(r"```(?:json)?", "", text, flags=re.I).strip()
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    m = re.search(r"\{.*\}", cleaned, re.S)
    if m:
        try:
            data = json.loads(m.group(0))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _first_text(payload: dict) -> str:
    try:
        parts = payload["candidates"][0]["content"]["parts"]
        return "".join(str(p.get("text", "")) for p in parts)
    except Exception:
        return ""


class GeminiService:
    @staticmethod
    def test_api_key(api_key: str, model: str = "gemini-3.1-flash-lite") -> tuple[bool, str]:
        """Verify if the Gemini API Key is valid."""
        if not api_key or not api_key.strip():
            return False, "Vui lòng nhập API Key Gemini!"

        model_clean = model.strip() if model else "gemini-3.1-flash-lite"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_clean}:generateContent?key={api_key.strip()}"
        headers = {"Content-Type": "application/json"}
        payload = {
            "contents": [{
                "parts": [{"text": "Xin chào! Hãy trả lời 'OK' nếu bạn hoạt động."}]
            }]
        }

        try:
            res = requests.post(url, headers=headers, json=payload, timeout=10)
            if res.status_code == 200:
                return True, "Kiểm tra API thành công! Key hợp lệ."
            else:
                try:
                    err_msg = res.json().get("error", {}).get("message", res.text)
                except Exception:
                    err_msg = res.text
                return False, f"Lỗi API ({res.status_code}): {err_msg}"
        except Exception as e:
            return False, f"Lỗi kết nối API: {str(e)}"

    @staticmethod
    def generate_tiktok_content(
        api_key: str,
        model: str,
        product_title: str,
        product_link: str = "",
        video_path: str = "",
    ) -> dict:
        """
        Tạo Caption / Hashtag / Cart Name (<30 ký tự) bằng Gemini API.
        - Crawl thông tin SẢN PHẨM THẬT từ product_link (og:title/description/price)
        - Gửi kèm KHUNG HÌNH VIDEO + ẢNH SẢN PHẨM (multimodal) để AI viết khớp nội dung
        Không trả về nội dung tạo sẵn trong code.
        """
        if not api_key or not api_key.strip():
            return {
                "error": True,
                "message": "Chưa nhập API Key! Vui lòng nhập Gemini API Key ở khung cấu hình phía trên.",
                "caption": "",
                "hashtag": "",
                "cart_name": "",
                "source": "",
            }

        clean_title = product_title.strip() if product_title else "Sản phẩm TikTok Shop"
        link = (product_link or "").strip()

        # ── 1. Lấy thông tin sản phẩm THẬT từ link ──
        info = {"title": "", "description": "", "price": "", "image": ""}
        sources: list[str] = []
        if link.startswith("http"):
            info = fetch_product_info(link)
            got = [k for k in ("title", "description", "price") if info.get(k)]
            if got:
                sources.append("📦 Thông tin SP thật từ link: " + ", ".join(got))
            else:
                sources.append("⚠️ Không crawl được mô tả SP (trang JS), dùng title bạn nhập")
        else:
            sources.append("⚠️ Dòng này không có link sản phẩm")

        real_title = info.get("title") or clean_title

        # ── 2. Lấy khung hình VIDEO ──
        frame_b64 = None
        if video_path:
            frame_b64 = extract_video_frame_b64(video_path)
            if frame_b64:
                sources.append(f"🎬 Frame video: {os.path.basename(video_path)}")

        # ── 3. Tải ảnh sản phẩm ──
        img_b64 = None
        if info.get("image"):
            img_b64 = download_image_b64(info["image"])
            if img_b64:
                sources.append("🖼 Ảnh sản phẩm (og:image)")

        # ── 4. Xây prompt dựa trên dữ liệu THẬT ──
        detail_lines = [f'- Tên sản phẩm: "{real_title}"']
        if info.get("description"):
            detail_lines.append(f'- Mô tả từ trang bán hàng: "{info["description"][:600]}"')
        if info.get("price"):
            detail_lines.append(f'- Giá: "{info["price"]}"')
        if link:
            detail_lines.append(f'- Link: "{link}"')
        if clean_title and clean_title != real_title:
            detail_lines.append(f'- Tiêu đề người dùng tự nhập: "{clean_title}"')
        details = "\n".join(detail_lines)

        media_notes = []
        if frame_b64:
            media_notes.append('- Hình ĐẦU TIÊN là **khung hình video** bán sản phẩm này → caption/phong cách phải khớp với nội dung video thấy được')
        if img_b64:
            media_notes.append('- Hình kế tiếp là **ảnh sản phẩm** → dùng màu sắc, kiểu dáng, chi tiết thật của sản phẩm')
        if not media_notes:
            media_notes.append('- Không có hình ảnh, hãy dựa hoàn toàn vào thông tin sản phẩm bên trên')
        media_block = "\n".join(media_notes)

        prompt = f"""
        Bạn là một chuyên gia sáng tạo nội dung tiếp thị TikTok Shop hàng đầu.
        Thông tin SẢN PHẨM THẬT (đã lấy từ trang bán hàng):
{details}

        Hình ảnh đính kèm:
{media_block}

        Yêu cầu:
        Tạo 3 thông tin chính dưới dạng JSON chuẩn, NỘI DUNG PHẢI THUỘC VỀ SẢN PHẨM VÀ VIDEO NÀY (không dùng câu chung chung):
        1. "caption": Caption TikTok NGẮN GỌN — CHỈ 1 CÂU, khoảng 1 dòng trên điện thoại
           (TỐI ĐA 80 ký tự, khoảng 12–15 từ), tối đa 1 icon biểu cảm, KHÔNG xuống dòng.
           Chỉ nêu 1–2 điểm nổi bật thật (kiểu dáng / màu sắc / dịp mặc), viết tự nhiên,
           không lan man, không liệt kê dài, không mở bài dài dòng.
        2. "hashtag": ĐÚNG 5 hashtag (không nhiều hơn, không ít hơn), tách nhau bằng khoảng trắng
           (ví dụ: "#tiktokshop #xuhuong #thoitrangnu #outfit #vayxinh"),
           liên quan chặt đến danh mục sản phẩm thật.
           TUYỆT ĐỐI KHÔNG viết hashtag lẫn trong "caption" — hashtag chỉ để ở mục này.
           TikTok chỉ cho phép tối đa 5 hashtag.
        3. "cart_name": Tên hiển thị trên giỏ hàng TikTok Shop, NGẮN GỌN, thu hút
           và BẮT BUỘC DƯỚI 30 KÝ TỰ (tính cả khoảng trắng), liên quan đến sản phẩm thật.

        ⛔ QUY ĐỊNH BẮT BUỘC CỦA TIKTOK SHOP — TUYỆT ĐỐI KHÔNG ĐƯỢC VI PHẠM
        (áp dụng cho cả caption, hashtag và cart_name):
        A. KHÔNG đề cập GIÁ / CHIẾT KHẤU / KHUYẾN MÃI: không số tiền (k, đ, VNĐ, nghìn, triệu...),
           không "%", không các từ "giá", "giá sốc", "giá rẻ", "giá tốt", "sale", "giảm giá",
           "khuyến mãi", "ưu đãi", "freeship", "đồng giá", "combo mua kèm", "rẻ nhất"...
        B. KHÔNG cam kết hay mô tả CHẤT LIỆU / CHẤT VẢI: không "100% cotton", "chất vải cao cấp",
           "vải xịn", "co giãn 4 chiều", "da bò thật", "không nhăn", "thấm hút tốt"...
        C. KHÔNG dùng từ / claim bị cấm:
           - từ so sánh nhất hoặc tuyệt đối: "tốt nhất", "số 1", "duy nhất", "hoàn hảo",
             "tuyệt đối", "an toàn 100%", "cam kết 100%"...
           - từ y tế / sức khỏe: "chữa bệnh", "trị bệnh", "giảm cân", "thần dược", "cấp tốc"...
           - từ hàng hiệu / hàng nhái: "hàng auth", "fake", "replica", "hàng nhái"...
           - thông tin liên hệ ngoài sàn: số điện thoại, Zalo, Facebook, link ngoài...
        → Thay vào đó hãy mô tả KIỂU DÁNG, MÀU SẮC, CÔNG DỤNG, PHONG CÁCH, DỊP MẶC và
          cảm xúc khi mặc/dùng — trung thực, không phóng đại.

        Chỉ trả về JSON hợp lệ theo cấu trúc:
        {{
            "caption": "...",
            "hashtag": "...",
            "cart_name": "..."
        }}
        """

        model_clean = model.strip() if model else "gemini-3.1-flash-lite"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_clean}:generateContent?key={api_key.strip()}"
        headers = {"Content-Type": "application/json"}

        parts: list = [{"text": prompt}]
        if frame_b64:
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": frame_b64}})
        if img_b64:
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": img_b64}})

        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "response_mime_type": "application/json",
                "temperature": 0.7
            }
        }

        # Thử lại tối đa 4 lần khi lỗi mạng / 429 / 503 (Google quá tải tạm thời).
        # Backoff tăng dần 3s → 8s → 15s. Lỗi 4xx rõ ràng (sai key, sai model...)
        # thì không thử lại cho tốn thời gian.
        res = None
        last_exc: Exception | None = None
        for attempt, wait_s in enumerate([0, 3, 8, 15]):
            if attempt > 0:
                time.sleep(wait_s)
            try:
                res = requests.post(url, headers=headers, json=payload, timeout=45)
                if res.status_code == 200 or (res.status_code not in (429, 503)
                                              and res.status_code < 500):
                    break
            except Exception as e:
                last_exc, res = e, None

        try:
            if res is None:
                raise ConnectionError(str(last_exc) if last_exc else "Không kết nối được tới Gemini API")
            if res.status_code == 200:
                data = res.json()
                text = _first_text(data)
                if not text:
                    return {
                        "error": True,
                        "message": "Gemini trả về rỗng (không có nội dung).",
                        "caption": "",
                        "hashtag": "",
                        "cart_name": "",
                        "source": " | ".join(sources),
                    }

                content = _extract_json(text)
                if not content:
                    return {
                        "error": True,
                        "message": f"Không parse được JSON từ Gemini: {text[:200]}",
                        "caption": "",
                        "hashtag": "",
                        "cart_name": "",
                        "source": " | ".join(sources),
                    }

                cart_name = _sanitize_caption(str(content.get("cart_name", "") or ""))
                if not cart_name:
                    cart_name = _sanitize_caption(real_title[:28]) or real_title[:28]
                if len(cart_name) > 30:
                    cart_name = cart_name[:29]

                # AI có thể viết lẫn hashtag trong caption → tách ra, gộp với mục
                # hashtag rồi giới hạn còn ĐÚNG tối đa 5 (TikTok chỉ cho 5).
                caption_raw = str(content.get("caption", "") or "")
                cap_tags = re.findall(r"#\w+", caption_raw)
                if cap_tags:
                    caption_raw = re.sub(r"#\w+", " ", caption_raw)
                hashtag = _parse_hashtag(
                    (str(content.get("hashtag", "") or "") + " " + " ".join(cap_tags)).strip())

                return {
                    "error": False,
                    "caption": _limit_caption(_sanitize_caption(caption_raw)),
                    "hashtag": hashtag,
                    "cart_name": cart_name,
                    "source": " | ".join(sources),
                }
            else:
                try:
                    err_msg = res.json().get("error", {}).get("message", res.text)
                except Exception:
                    err_msg = res.text
                if res.status_code == 503:
                    err_msg = ("Google Gemini đang quá tải tạm thời (503) — "
                               "thường hết sau 1–2 phút. Hãy bấm tạo lại, "
                               f"chi tiết: {err_msg}")
                return {
                    "error": True,
                    "message": f"Lỗi Gemini API ({res.status_code}): {err_msg}",
                    "caption": "",
                    "hashtag": "",
                    "cart_name": "",
                    "source": " | ".join(sources),
                }
        except Exception as e:
            return {
                "error": True,
                "message": f"Lỗi kết nối Gemini API: {str(e)}",
                "caption": "",
                "hashtag": "",
                "cart_name": "",
                "source": " | ".join(sources),
            }
