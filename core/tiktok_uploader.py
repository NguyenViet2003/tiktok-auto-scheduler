# -*- coding: utf-8 -*-
"""
Tự động hóa TikTok Creator Center bằng undetected-chromedriver.
- Mỗi tài khoản 1 Chrome profile riêng (giữ đăng nhập giữa các lần chạy).
- Upload video -> điền caption/hashtag -> gắn sản phẩm -> hẹn giờ đăng -> bấm Đăng.
Các bước đều có fallback và chụp ảnh màn hình khi lỗi để dễ chẩn đoán.
"""
from __future__ import annotations
import os
import re
import shutil
import subprocess
import time
import traceback
import unicodedata
from datetime import datetime

UC_AVAILABLE = True
UC_ERROR = ""
try:
    import undetected_chromedriver as uc
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
except Exception as _e:  # noqa: N806
    UC_AVAILABLE = False
    UC_ERROR = str(_e)


class UploadError(Exception):
    """Lỗi ở một bước upload cụ thể."""


# ─────────────────────────────────────────────────────────────────────
# Phát hiện phiên bản Chrome (uc tự tải chromedriver tương ứng)
# ─────────────────────────────────────────────────────────────────────
def detect_chrome_main() -> int | None:
    """Trả về major version của Chrome đang cài (vd. 142) hoặc None."""
    try:
        import winreg
        keys = [
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Google Chrome"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Google Chrome"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Google Chrome"),
        ]
        for root, path in keys:
            try:
                k = winreg.OpenKey(root, path)
                val, _ = winreg.QueryValueEx(k, "Version")
                major = int(str(val).split(".")[0])
                if major > 0:
                    return major
            except OSError:
                continue
    except Exception:
        pass

    for cand in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ):
        if os.path.exists(cand):
            try:
                import subprocess
                out = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     f"(Get-Item '{cand}').VersionInfo.ProductVersion"],
                    capture_output=True, text=True, timeout=20,
                ).stdout.strip()
                return int(out.split(".")[0])
            except Exception:
                continue
    return None


class TikTokUploader:
    UPLOAD_URL = "https://www.tiktok.com/creator-center/upload?from=page&lang=vi"
    HOME_URL = "https://www.tiktok.com/"

    def __init__(self, profile_dir: str, log=None, should_stop=None, screenshot_dir: str = ""):
        self.profile_dir = profile_dir
        self.log = log or (lambda m: None)
        self.should_stop = should_stop or (lambda: False)
        self.screenshot_dir = screenshot_dir
        self.driver = None
        self._chrome_main = None

    # ── tiện ích ────────────────────────────────────────────────────
    def _check_stop(self):
        if self.should_stop():
            raise UploadError("Người dùng đã dừng tiến trình")

    def _shot(self, name: str = "error") -> str:
        """Chụp ảnh màn hình khi lỗi; trả về đường dẫn ('' nếu không chụp được)."""
        try:
            if not self.driver:
                return ""
            if not self.screenshot_dir:
                return ""
            os.makedirs(self.screenshot_dir, exist_ok=True)
            path = os.path.join(
                self.screenshot_dir,
                f"{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png",
            )
            self.driver.save_screenshot(path)
            return path
        except Exception:
            return ""

    def _page_text(self) -> str:
        try:
            return self.driver.find_element(By.TAG_NAME, "body").text or ""
        except Exception:
            return ""

    # ── tìm element ─────────────────────────────────────────────────
    def _wait_css(self, selectors, timeout=20, visible=True):
        """Thử lần lượt nhiều CSS selector cho tới khi thấy element."""
        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            for sel in selectors:
                try:
                    for el in self.driver.find_elements(By.CSS_SELECTOR, sel):
                        if not visible or el.is_displayed():
                            return el
                except Exception:
                    pass
            time.sleep(0.4)
        return None

    @staticmethod
    def _norm(s: str) -> str:
        import unicodedata
        s = unicodedata.normalize("NFC", s or "")
        return re.sub(r"\s+", " ", s).strip().lower()

    def _click_label_js(self, label: str) -> bool:
        """Bấm theo văn bản bằng JS (so sánh NFC) — xử lý được dấu tiếng Việt khác dạng."""
        try:
            return bool(self.driver.execute_script(
                """
                const target = arguments[0].normalize('NFC').trim().toLowerCase();
                let found = false;
                document.querySelectorAll('label,button,a,div,span,li').forEach(e => {
                    if (found) return;
                    const t = (e.innerText || '').normalize('NFC').trim().toLowerCase();
                    if (t === target && (e.offsetWidth || e.offsetHeight)) { e.click(); found = true; }
                });
                return found;""",
                label,
            ))
        except Exception:
            return False

    def _find_label(self, label: str, mode: str = "exact"):
        """Tìm element theo văn bản (exact hoặc contains), chỉ lấy element hiển thị."""
        clean = label.replace("'", "").strip()
        low = self._norm(clean)
        if not low:
            return None
        upper = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        lower = "abcdefghijklmnopqrstuvwxyz"
        if mode == "exact":
            xp = f"//*[translate(normalize-space(.),'{upper}','{lower}')='{low}']"
        else:
            xp = f"//*[contains(translate(normalize-space(.),'{upper}','{lower}'), '{low}')]"
        try:
            els = self.driver.find_elements(By.XPATH, xp)
        except Exception:
            return None
        for el in els:
            try:
                if el.is_displayed() and el.is_enabled():
                    tag = (el.tag_name or "").lower()
                    # ưu tiên nút/bộ chọn, tránh text div mỏng không bấm được
                    if tag in ("html", "body", "script", "style"):
                        continue
                    return el
            except Exception:
                continue
        return None

    def _click_label(self, labels, timeout=12) -> bool:
        """Bấm nút theo danh sách nhãn (ưu tiên thứ tự), có exact + contains + JS click."""
        if isinstance(labels, str):
            labels = [labels]
        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            for label in labels:
                for mode in ("exact", "contains"):
                    el = self._find_label(label, mode)
                    if not el:
                        continue
                    try:
                        el.click()
                        return True
                    except Exception:
                        try:
                            self.driver.execute_script("arguments[0].click();", el)
                            return True
                        except Exception:
                            continue
                if self._click_label_js(label):
                    return True
            time.sleep(0.4)
        return False

    def _find_clickable_by_labels(self, labels, timeout=15):
        """Trả về element nút có thể bấm (để kiểm tra enabled) hoặc None."""
        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            for label in labels:
                el = self._find_label(label, "exact") or self._find_label(label, "contains")
                if el:
                    return el
            time.sleep(0.4)
        return None

    def _type(self, element, text: str):
        """Gõ text (kể cả emoji) vào input/contenteditable."""
        if not text:
            return
        try:
            element.send_keys(text)
            return
        except Exception:
            pass
        # Fallback: execCommand('insertText') — hoạt động với ProseMirror của TikTok
        try:
            self.driver.execute_script(
                "arguments[0].focus(); document.execCommand('insertText', false, arguments[1]);",
                element, text,
            )
        except Exception as e:
            raise UploadError(f"Không gõ được text: {e}")

    # ── trạng thái đăng nhập ────────────────────────────────────────
    def _has_login_cookie(self) -> bool:
        try:
            names = {c.get("name") for c in self.driver.get_cookies()}
            return "sessionid" in names or "sessionid_ss" in names
        except Exception:
            return False

    # ── vòng đời ────────────────────────────────────────────────────
    @staticmethod
    def _clean_profile_lock(profile_dir: str):
        """Xóa file khóa còn sót (Singleton*) của lần chạy Chrome trước."""
        for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
            p = os.path.join(profile_dir, name)
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass

    @staticmethod
    def _clean_huge_preferences(profile_dir: str, limit_mb: int = 50) -> list:
        """File Preferences phình quá to (thật: 2–3 GB sau nhiều lần tắt Chrome
        đột ngột) làm Chrome khởi động treo → backup rồi xóa để Chrome tạo mới.
        Cookie/đăng nhập nằm ở file khác (Cookies/Local State) nên không mất login."""
        cleaned = []
        for name in ("Preferences", "Secure Preferences"):
            p = os.path.join(profile_dir, "Default", name)
            try:
                if os.path.exists(p) and os.path.getsize(p) > limit_mb * 1024 * 1024:
                    bak = p + ".huge.bak"
                    try:
                        if os.path.exists(bak):
                            os.remove(bak)
                    except Exception:
                        pass
                    os.rename(p, bak)
                    cleaned.append(name)
            except Exception:
                pass
        return cleaned

    @staticmethod
    def _trim_profile_cache(profile_dir: str) -> float:
        """Dọn cache/IndexedDB blob sinh ra sau mỗi phiên Chrome.
        Cookie, Login Data, Local State, Local Storage giữ nguyên → không mất login."""
        targets = [
            "Default/IndexedDB", "Default/Cache", "Default/Code Cache",
            "Default/GPUCache", "Default/DawnCache", "Default/DawnGraphiteCache",
            "Default/DawnWebGPUCache", "Default/GraphiteDawnCache", "Default/GrShaderCache",
            "Default/ShaderCache", "Default/Media Cache", "Default/Service Worker",
            "Default/Sessions", "Default/Session Storage",
            "component_crx_cache", "Safe Browsing", "Crashpad", "BrowserMetrics",
            "WasmTtsEngine", "WidevineCdm", "optimization_guide_model_store",
            "ShaderCache", "GrShaderCache", "GraphiteDawnCache",
        ]
        freed = 0.0
        for rel in targets:
            p = os.path.join(profile_dir, *rel.split("/"))
            if not os.path.isdir(p):
                continue
            for r, _d, files in os.walk(p):
                for name in files:
                    fp = os.path.join(r, name)
                    try:
                        freed += os.path.getsize(fp)
                    except OSError:
                        pass
            shutil.rmtree(p, ignore_errors=True)
        for name in ("Default/Preferences.huge.bak", "Default/Secure Preferences.huge.bak",
                     "Preferences.huge.bak"):
            p = os.path.join(profile_dir, *name.split("/"))
            try:
                if os.path.exists(p):
                    freed += os.path.getsize(p)
                    os.remove(p)
            except OSError:
                pass
        return freed / (1024 * 1024)

    def _kill_profile_processes(self):
        """Chỉ dọn Chrome dùng ĐÚNG profile này (lần chạy trước còn treo giữ)."""
        try:
            q = (self.profile_dir.replace("'", "''"))
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
                 f"Where-Object {{ $_.CommandLine -like '*{q}*' }} | "
                 "Select-Object -ExpandProperty ProcessId"],
                capture_output=True, text=True, timeout=25,
                encoding="utf-8", errors="replace")
            pids = [int(x) for x in str(out.stdout or "").replace("\n", " ").split()
                    if x.strip().isdigit()]
            for pid in pids:
                try:
                    subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                                   capture_output=True, timeout=15)
                except Exception:
                    pass
            if pids:
                self.log(f"  🧹 Đã dọn {len(pids)} tiến trình Chrome còn sót của profile này.")
                time.sleep(2)
        except Exception:
            pass

    def start(self):
        if not UC_AVAILABLE:
            raise UploadError(f"Thiếu thư viện undetected-chromedriver: {UC_ERROR}")
        os.makedirs(self.profile_dir, exist_ok=True)
        self._kill_profile_processes()
        self._clean_profile_lock(self.profile_dir)
        freed = self._trim_profile_cache(self.profile_dir)
        if freed >= 1:
            self.log(f"  🧹 Dọn cache profile: giải phóng {freed:,.0f} MB (giữ nguyên đăng nhập).")
        huge = self._clean_huge_preferences(self.profile_dir)
        if huge:
            self.log(f"  🧹 File {', '.join(huge)} phình quá to gây treo Chrome — "
                     f"đã backup (.huge.bak) để Chrome tạo mới (không mất đăng nhập).")

        self._chrome_main = detect_chrome_main()
        self.log(f"🌐 Đang mở Chrome (profile: {os.path.basename(self.profile_dir)})"
                 + (f", Chrome {self._chrome_main}" if self._chrome_main else "") + "...")
        t0 = time.time()
        last_err = None
        for attempt in range(1, 4):
            # ChromeOptions chỉ dùng được 1 lần → tạo mới mỗi lần thử
            opts = uc.ChromeOptions()
            opts.add_argument("--lang=vi")
            opts.add_argument("--start-maximized")
            opts.add_argument(f"--user-data-dir={self.profile_dir}")
            opts.add_argument("--disable-notifications")
            opts.add_argument("--disable-popup-blocking")
            kwargs = {"options": opts}
            if self._chrome_main:
                kwargs["version_main"] = self._chrome_main
            try:
                self.driver = uc.Chrome(**kwargs)
                last_err = None
                break
            except Exception as e:  # lỗi mạng / profile bận → thử lại
                last_err = e
                self.log(f"   ⚠️ Lần thử {attempt} mở Chrome thất bại: {str(e)[:100]}")
                self.driver = None
                self._kill_profile_processes()
                self._clean_profile_lock(self.profile_dir)
                time.sleep(4)
        if last_err is not None or self.driver is None:
            raise UploadError(f"Không mở được Chrome: {last_err}")
        self.driver.set_page_load_timeout(90)
        self.log(f"✅ Chrome đã mở sau {time.time()-t0:.1f}s — cửa sổ hiện trên màn hình.")

    def ensure_logged_in(self, timeout: int = 300):
        """Mở trang upload; nếu chưa đăng nhập thì chờ người dùng quét QR."""
        self._check_stop()
        self.driver.get(self.UPLOAD_URL)
        if self._has_login_cookie():
            self.log("🔑 Đã đăng nhập TikTok (lưu sẵn trong profile).")
            return True

        self.log("🔑 CHƯA ĐĂNG NHẬP TikTok — hãy quét QR / đăng nhập ngay trong cửa sổ Chrome.")
        self.log(f"   (Lần đầu mất ~1 phút; các lần sau dùng lại profile nên tự đăng nhập. Chờ tối đa {timeout}s)")

        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            if self._has_login_cookie():
                time.sleep(2)
                self.driver.get(self.UPLOAD_URL)
                time.sleep(4)
                if self._has_login_cookie():
                    self.log("✅ Đăng nhập thành công! Tiếp tục upload.")
                    return True
            time.sleep(2)

        raise UploadError(f"Chưa đăng nhập TikTok sau {timeout}s (bỏ qua)")

    # ── các bước upload ─────────────────────────────────────────────
    def _select_file(self, video_path: str):
        abs_path = os.path.abspath(video_path)
        if not os.path.isfile(abs_path):
            raise UploadError(f"Không tìm thấy file video: {abs_path}")

        el = self._wait_css(['input[type="file"]'], timeout=40, visible=False)
        if el is None:
            raise UploadError("Không tìm thấy ô chọn file (input[type=file]) trên trang upload")

        # input thường bị ẩn → hiện ra rồi mới send_keys
        try:
            self.driver.execute_script(
                "arguments[0].style.display='block'; arguments[0].style.visibility='visible';"
                "arguments[0].style.opacity='1';", el)
        except Exception:
            pass

        self.log(f"  📤 Đang tải tệp lên TikTok: {os.path.basename(abs_path)} "
                 f"({os.path.getsize(abs_path)/1024/1024:.1f} MB)")
        try:
            el.send_keys(abs_path)
        except Exception as e:
            raise UploadError(f"Gửi file vào trình duyệt thất bại: {e}")

    def _is_upload_ready(self) -> bool:
        """Kiểm tra 1 lần (không chờ): TikTok đã xử lý xong video trong tab hiện tại chưa."""
        try:
            cap = self._wait_css(['div[contenteditable="true"]'], timeout=1, visible=True)
            btn = None
            try:
                cands = [b for b in self.driver.find_elements(
                    By.CSS_SELECTOR, '[data-e2e="post_video_button"]') if b.is_displayed()]
                btn = cands[0] if cands else None
            except Exception:
                btn = None
            if cap is not None and btn is not None:
                try:
                    return bool(btn.is_enabled())
                except Exception:
                    return False
        except Exception:
            pass
        return False

    def _wait_until_processed(self, timeout: int = 900):
        """Chờ TikTok xử lý xong video (ô caption hiện + nút Đăng bật)."""
        self.log("  ⏳ Chờ TikTok xử lý video (có thể mất vài phút với video lớn)...")
        end = time.time() + timeout
        last_log = 0.0
        while time.time() < end:
            self._check_stop()

            if self._is_upload_ready():
                self.log("  ✅ Video đã xử lý xong — sẵn sàng đăng.")
                return

            if time.time() - last_log > 15:
                last_log = time.time()
                # báo % nếu thấy trên màn hình
                txt = self._page_text()
                m = re.search(r"(\d{1,3})\s*%", txt)
                if m:
                    self.log(f"   … đang tải lên {m.group(1)}%")
        raise UploadError(f"Video không xử lý xong trong {timeout}s")

    def _fill_caption(self, caption: str, hashtags: str):
        el = self._wait_css(['div[contenteditable="true"]'], timeout=30, visible=True)
        if el is None:
            raise UploadError("Không tìm thấy ô nhập Caption (contenteditable)")

        cap = (caption or "").strip()
        # Caption cũ có thể viết lẫn hashtag trong câu → tách ra để tổng không quá 5.
        cap_tags = re.findall(r"#\w+", cap)
        if cap_tags:
            cap = re.sub(r"\s+", " ", re.sub(r"#\w+", " ", cap)).strip()
        tags = (hashtags or "").strip().split()
        for t in cap_tags:               # gộp hashtag trong caption, bỏ trùng
            if t.lower() not in [x.lower() for x in tags]:
                tags.append(t)
        if len(tags) > 5:                # TikTok chỉ cho tối đa 5 hashtag
            self.log(f"  ℹ️ TikTok chỉ cho 5 hashtag — giữ 5 cái đầu, bỏ {len(tags) - 5} cái thừa.")
            tags = tags[:5]
        if not cap and not tags:
            self.log("  ⚠️ Dòng này không có caption/hashtag — bỏ qua ô mô tả.")
            return

        # Cách điền đã TEST THẬT, ổn định với editor TikTok (ProseMirror rất mong manh):
        #  - XÓA SẠCH ô trước (TikTok tự điền tên file; gõ đè gây hỏng: caption mất).
        #  - Caption (có emoji → send_keys của chromedriver KHÔNG gõ được ký tự
        #    ngoài BMP) → insertText từng đoạn 40 ký tự.
        #  - Hashtag: gõ 1 phát cả cụm làm SẬP editor → xuống dòng rồi gõ từng
        #    hashtag riêng lẻ bằng send_keys.
        # Điền xong ĐỌC LẠI xác minh (đủ caption + đủ hashtag), thiếu thì thử lại 3 lần.
        # (TikTok hay re-render ô mô tả → tìm lại ô mỗi lần thử, không giữ element cũ.)
        def _box(timeout=15):
            return self._wait_css(['div[contenteditable="true"]'],
                                  timeout=timeout, visible=True)

        def _verify():
            box = _box(timeout=5)
            if box is None:
                return False
            try:
                got = self.driver.execute_script(
                    "return (arguments[0].innerText||'');", box) or ""
            except Exception:
                return False
            got_n = re.sub(r"\s+", " ", got).strip()
            if cap and re.sub(r"\s+", " ", cap).strip() not in got_n:
                return False
            low = got_n.lower()
            return all(t.lstrip("#").lower() in low for t in tags)

        ok = False
        for attempt in range(1, 4):
            if "Đã xảy ra lỗi" in (self._page_text() or ""):
                break                       # trang TikTok đã sập → retry vô ích
            box = _box()
            if box is None:
                self.log(f"   … lần {attempt}/3: không thấy ô mô tả → thử lại")
                time.sleep(1)
                continue
            try:
                box.click()
                time.sleep(0.5)
                self.driver.execute_script(
                    "arguments[0].focus();"
                    "document.execCommand('selectAll', false, null);"
                    "document.execCommand('delete', false, null);", box)
                time.sleep(0.5)
                for i in range(0, len(cap), 40):       # pha 1: caption từng đoạn
                    self.driver.execute_script(
                        "arguments[0].focus();"
                        "document.execCommand('insertText', false, arguments[1]);",
                        box, cap[i:i + 40])
                    time.sleep(0.6)
                if tags:                               # pha 2: từng hashtag
                    box.send_keys("\n")
                    time.sleep(0.5)
                    for t in tags:
                        box.send_keys(t + " ")
                        time.sleep(1.0)
                try:    # đóng dropdown gợi ý hashtag nếu hiện
                    self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
                except Exception:
                    pass
                time.sleep(1)
            except Exception:
                time.sleep(1)
                continue
            if _verify():
                ok = True
                break
            self.log(f"   … điền mô tả chưa đủ (lần {attempt}/3) → thử lại")
            time.sleep(1)
        if not ok:
            self._shot("caption_mismatch")
            raise UploadError(
                "Điền mô tả thất bại sau 3 lần — DỪNG để tránh đăng sai mô tả.")
        total = len(cap) + (sum(len(t) + 1 for t in tags) if tags else 0)
        self.log(f"  ✍️ Đã điền caption + hashtag ({total} ký tự, đã xác minh).")

    # ── helpers cho modal của TikTok (TUXModal) ─────────────────────
    @staticmethod
    def _visible_modals(driver):
        """Các modal đang hiển thị (ưu tiên .TUXModal; fallback [role=dialog])."""
        try:
            mods = [m for m in driver.find_elements(By.CSS_SELECTOR, '.TUXModal')
                    if m.is_displayed()]
            if mods:
                return mods
            return [m for m in driver.find_elements(By.CSS_SELECTOR, '[role="dialog"]')
                    if m.is_displayed()]
        except Exception:
            return []

    @staticmethod
    def _as_labels(label) -> tuple:
        return (label,) if isinstance(label, str) else tuple(label)

    def _modal_button(self, label, enabled_only: bool = True):
        """Nút có đúng văn bản `label` (str hoặc list, VN/EN) trong modal đang mở."""
        labels = self._as_labels(label)
        modals = self._visible_modals(self.driver)
        for scope in list(reversed(modals)):
            try:
                btns = scope.find_elements(By.CSS_SELECTOR, 'button, [role="button"]')
            except Exception:
                continue
            for b in btns:
                try:
                    t = unicodedata.normalize("NFC", b.text or "")
                    t = t.replace("\u00a0", " ").strip().lower()
                    if t not in labels:
                        continue
                    if enabled_only and not b.is_enabled():
                        continue
                    return b
                except Exception:
                    continue
        return None

    def _modal_summary(self) -> str:
        try:
            txts = [(m.text or "").replace("\n", " ")[:130]
                    for m in self._visible_modals(self.driver)]
            return " | ".join(txts) or "(không có modal)"
        except Exception:
            return "(không đọc được modal)"

    def _click_modal_button(self, label, timeout: int = 15, enabled_only: bool = True) -> bool:
        """Bấm nút trong modal. Ưu tiên click THẬT của Selenium (JS click bị TikTok bỏ qua)."""
        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            b = self._modal_button(label, enabled_only)
            if b is not None:
                try:
                    b.click()
                    return True
                except Exception:
                    try:
                        self.driver.execute_script(
                            "arguments[0].scrollIntoView({block:'center'}); arguments[0].click();", b)
                        return True
                    except Exception:
                        pass
            time.sleep(0.5)
        return False

    def _close_modals(self, tries: int = 4) -> bool:
        """Đóng các modal đang mở bằng nút Hủy (hoặc ESC)."""
        for _ in range(tries):
            try:
                done = self.driver.execute_script("""
                  const ms=[...document.querySelectorAll('.TUXModal,[role=dialog]')]
                    .filter(e=>(e.offsetWidth||e.offsetHeight));
                  if(!ms.length) return true;
                  const m=ms[ms.length-1];
                  const b=[...m.querySelectorAll('button')].find(x=>
                    ['hủy','huỷ','huỹ','hủy bỏ','cancel'].includes((x.innerText||'').trim().toLowerCase()));
                  if(b){ b.click(); return false; }
                  return false;""")
            except Exception:
                done = False
            if done:
                return True
            time.sleep(1.5)
        try:
            self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
        except Exception:
            pass
        time.sleep(1)
        return False

    def _js_set_search(self, text: str) -> bool:
        """
        Điền ô tìm kiếm sản phẩm BẰNG JS thay cho send_keys (KHÔNG gõ chữ):
        gọi native value setter của input + dispatch input/change/Enter →
        React của TikTok nhận giá trị nguyên vẹn, không rơi/bị xóa ký tự.
        """
        for attempt in range(1, 4):
            try:
                ok = self.driver.execute_script("""
                    const txt=arguments[0];
                    const ms=[...document.querySelectorAll('.TUXModal')]
                      .filter(e=>(e.offsetWidth||e.offsetHeight));
                    if(!ms.length) return false;
                    const m=ms[ms.length-1];
                    const inp=[...m.querySelectorAll('input')]
                      .find(x=>(x.offsetWidth||x.offsetHeight)
                            && !!(x.placeholder||'').match(/earch|Tìm|搜索/i));
                    if(!inp) return false;
                    const setter=Object.getOwnPropertyDescriptor(
                        window.HTMLInputElement.prototype,'value').set;
                    setter.call(inp, txt);
                    inp.dispatchEvent(new Event('input',{bubbles:true}));
                    inp.dispatchEvent(new Event('change',{bubbles:true}));
                    inp.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
                    inp.dispatchEvent(new KeyboardEvent('keyup',{key:'Enter',bubbles:true}));
                    return true;""", text)
            except Exception:
                ok = False
            if not ok:
                time.sleep(1.5)
                continue
            time.sleep(2.5)
            try:
                val = self.driver.execute_script("""
                    const ms=[...document.querySelectorAll('.TUXModal')]
                      .filter(e=>(e.offsetWidth||e.offsetHeight));
                    if(!ms.length) return null;
                    const m=ms[ms.length-1];
                    const inp=[...m.querySelectorAll('input')]
                      .find(x=>(x.offsetWidth||x.offsetHeight)
                            && !!(x.placeholder||'').match(/earch|Tìm|搜索/i));
                    return inp ? (inp.value||'') : null;""")
            except Exception:
                val = None
            if val == text:
                self.log(f"   … đã điền ô tìm kiếm bằng JS (không gõ chữ): '{text[:45]}'")
                return True
            self.log(f"   … lần {attempt}: giá trị ô tìm kiếm bị đổi thành "
                     f"{val!r} — thử lại.")
        return False

    # ── dọn KÝ TỰ KHÔNG HỢP LẺ ở ô TÊN SP (bước xác nhận gắn) ─────
    @staticmethod
    def _parse_invalid_chars(texts) -> list:
        """
        Đọc thông báo TikTok báo ký tự bị cấm → danh sách ký tự cần xóa.
        Hỗ trợ EN và TIẾNG VIỆT (mọi biến thể có 'ký tự'/'character' + dấu ':'):
          EN: 'Remove invalid characters: +'   /  'Invalid characters: & < >'
          VN: 'Các ký tự không hợp lệ: +'      /  'Vui lòng xóa ký tự: + &'
        Lấy TOÀN BỘ token ký tự bị báo (chỉ dừng ở token có chữ/số như '30/30',
        'Cancel') — báo bao nhiêu ký tự thì xóa sạch ngần đó trong 1 lần.
        """
        pats = (
            r"invalid (?:characters?|symbols?)\s*:\s*(.+)",     # EN
            r"(?:characters?|symbols?)\s[^:]{0,30}:\s*(.+)",    # EN biến thể
            r"ký tự[^:]{0,40}:\s*(.+)",                         # VN (mọi biến thể)
        )
        norm = lambda s: re.sub(r"\s+", " ", s or "").strip()
        for t in texts or []:
            tt = norm(t)
            for p in pats:
                m = re.search(p, tt, flags=re.I)
                if not m:
                    continue
                toks = m.group(1).split()
                chars = []
                for tok in toks:
                    if tok and all(not ch.isalnum() for ch in tok):
                        chars += [c for c in tok if not c.isspace()]   # '&', '<', '+', '😀'
                        continue
                    break                        # gặp '30/30'/'Cancel' → hết phần ký tự
                if not chars and toks:
                    first = toks[0]
                    # token có CHỮ bị báo (vd 'abc') — chấp nhận, trừ khi có số ('30/30')
                    if len(first) <= 6 and not any(c.isdigit() for c in first):
                        chars = list(first)
                if chars:
                    return chars
        # Có báo lỗi ký tự nhưng KHÔNG liệt kê (phụ thuộc ngôn ngữ) → dọn bộ mặc định
        for t in texts or []:
            tt = norm(t).lower()
            loi_vn = ("ký tự" in tt and any(w in tt for w in
                     ("không hợp lệ", "không được phép", "không cho phép", "bị cấm")))
            loi_en = ("invalid character" in tt or "invalid symbol" in tt
                      or ("not allowed" in tt and "character" in tt))
            if loi_vn or loi_en:
                return list("+&<>\"'#%@!?~`|\\/[]{}^$")
        return []

    def _name_invalid_chars(self) -> list:
        """Đọc cảnh báo lỗi ký tự từ toast LẪN text modal (TikTok hiện inline
        trong modal đặt tên) — xử lý được cả bản EN lẫn bản tiếng Việt."""
        return self._parse_invalid_chars(self._notice_texts())

    def _product_name_box(self):
        """Ô nhập TÊN SẢN PHẨM ở modal đặt tên (KHÔNG nhầm ô tìm kiếm).

        Ô này thường KHÔNG có placeholder, không có maxlength (label 'Product name'
        là chữ cố định) → nhận ô input hiển thị duy nhất sau khi loại ô tìm kiếm.
        """
        try:
            return self.driver.execute_script("""
                const ms=[...document.querySelectorAll('.TUXModal')]
                  .filter(e=>(e.offsetWidth||e.offsetHeight));
                if(!ms.length) return null;
                const m=ms[ms.length-1];
                const ins=[...m.querySelectorAll('input')]
                  .filter(x=>(x.offsetWidth||x.offsetHeight));
                if(!ins.length) return null;
                const byPh = ins.find(x=>!!(x.placeholder||'')
                    .match(/product name|tên sản|ten san/i));
                if(byPh) return byPh;
                const notSearch = ins.filter(x=>!(x.placeholder||'')
                    .match(/earch|tìm kiếm|search|搜索/i));
                if(notSearch.length===1) return notSearch[0];   // modal đặt tên
                if(notSearch.length>1) return notSearch[notSearch.length-1];
                return null;                                   // vẫn đang ở ô tìm kiếm
                """)
        except Exception:
            return None

    def _js_set_input_value(self, el, text) -> bool:
        """Set value cho input bằng native setter (React nhận, không gõ chữ)."""
        try:
            return bool(self.driver.execute_script(
                """
                const inp=arguments[0], txt=arguments[1];
                if(!inp) return false;
                const setter=Object.getOwnPropertyDescriptor(
                    window.HTMLInputElement.prototype,'value').set;
                setter.call(inp, txt);
                inp.dispatchEvent(new Event('input',{bubbles:true}));
                inp.dispatchEvent(new Event('change',{bubbles:true}));
                return (inp.value||'')===txt;""", el, text))
        except Exception:
            return False

    def _fix_product_name_input(self, chars) -> bool:
        """Tự xóa ký tự không hợp lệ (vd '+') khỏi ô TÊN SP rồi verify bằng JS."""
        el = self._product_name_box()
        if not el:
            return False
        try:
            val = el.get_attribute("value") or ""
        except Exception:
            return False
        drop = {c for c in (chars or []) if c and not c.isspace()}
        if not drop:
            return False
        new = "".join(c for c in val if c not in drop).strip()
        if not new:
            new = self._first_id(val) or "San pham"
        if new == val:
            return False
        ok = self._js_set_input_value(el, new)
        if ok:
            self.log(f"   … đã tự xóa ký tự không hợp lệ {sorted(drop)} ở ô tên SP: "
                     f"'{val[:35]}' → '{new[:35]}'")
            time.sleep(1)
        return bool(ok)

    def _notice_texts(self) -> list:
        """Đọc text các toast/cảnh báo + text modal đang mở (nguồn thông báo lỗi)."""
        try:
            return self.driver.execute_script("""
                const out=[];
                document.querySelectorAll('[class*=toast],[class*=Toast],[role=alert],'
                  +'[class*=error],[class*=Error],[class*=message],[class*=Message]')
                  .forEach(e=>{
                    const t=(e.innerText||'').replace(/\\s+/g,' ').trim();
                    if(t && (e.offsetWidth||e.offsetHeight)) out.push(t);
                  });
                const ms=[...document.querySelectorAll('.TUXModal')]
                  .filter(e=>(e.offsetWidth||e.offsetHeight));
                if(ms.length) out.push((ms[ms.length-1].innerText||'').slice(0,500));
                return out.slice(0,16);""") or []
        except Exception:
            return []

    @staticmethod
    def _is_banned_words_error(texts) -> bool:
        """
        Có thông báo lỗi TỪ BỊ CẤM không?
        VN: 'Tên sản phẩm không được chứa các từ bị cấm' | EN: '...banned/prohibited words'.
        (Khác lỗi KÝ TỰ — loại này TikTok KHÔNG liệt kê từ nào.)
        """
        pats = (r"từ\s*(bị\s*)?cấm", r"\btu\s*bi\s*cam\b",
                r"banned\s+words?", r"prohibited\s+words?", r"forbidden\s+words?",
                r"sensitive\s+words?")
        for t in texts or []:
            tt = re.sub(r"\s+", " ", t or "").strip()
            for p in pats:
                if re.search(p, tt, flags=re.I):
                    return True
        return False

    def _has_banned_words_error(self) -> bool:
        """Modal/toast đang báo lỗi từ bị cấm?"""
        return self._is_banned_words_error(self._notice_texts())

    def _confirm_product_name(self, display_name: str = "") -> str:
        """
        Bước cuối modal ĐẶT TÊN SP:
        0) nếu có TÊN HIỂN THỊ NGẮN (cart_name) → ghi đè ô tên, tránh tiêu đề dài
           bị TikTok cắt cụt + chứa từ bị cấm (vd 'ngực' trong tiêu đề shop);
        1) tự xóa KÝ TỰ bị cấm theo thông báo (EN 'Remove invalid characters: x' /
           VN '...ký tự không hợp lệ: x') rồi bấm Thêm/Add;
        2) nếu báo TỪ BỊ CẤM (VN '...chứa các từ bị cấm' — KHÔNG liệt kê từ nào)
           → loại dần từng từ (từ cuối lên đầu, mỗi lần chỉ bỏ 1 từ) rồi bấm lại.
        Trả về TÊN CUỐI CÙNG đã đặt (để xác minh giỏ hàng) hoặc "" nếu không bấm
        được nút Thêm/Add.
        """
        box = None
        for _ in range(6):                      # chờ modal đặt tên render xong
            box = self._product_name_box()
            if box is not None:
                break
            time.sleep(1)
        # 0) ưu tiên tên ngắn do người dùng đặt (cart_name)
        if box is not None and (display_name or "").strip():
            try:
                if self._js_set_input_value(box, display_name.strip()):
                    self.log(f"   … đặt tên hiển thị giỏ hàng: '{display_name.strip()[:60]}'")
                    time.sleep(1)
            except Exception:
                pass
        hint = self._name_invalid_chars()
        if not self._fix_product_name_input(hint or ["+"]):
            self.log("   … (không thấy ô tên SP hoặc ô tên đã sạch ký tự lạ)")

        def _cur_name() -> str:
            el = self._product_name_box()
            if el is None:
                return ""
            try:
                return (el.get_attribute("value") or "").strip()
            except Exception:
                return ""

        final_name = _cur_name()
        if not self._click_modal_button(["thêm", "add"], timeout=12):
            self.log(f"  ⚠️ Không bấm được nút 'Thêm/Add' ở bước xác nhận gắn sản phẩm. "
                     f"Trong hộp thoại: {self._modal_summary()}")
            return ""

        base_words, tried_drop = None, set()
        for _ in range(12):                     # còn báo lỗi → sửa → bấm lại
            time.sleep(1.5)
            more = self._name_invalid_chars()
            if more:
                self.log(f"   … TikTok báo ký tự bị cấm {more} → tự xóa rồi bấm lại")
                if not self._fix_product_name_input(more):
                    break
                final_name = _cur_name() or final_name
                if not self._click_modal_button(["thêm", "add"], timeout=8):
                    break
                base_words, tried_drop = None, set()   # tên đổi → reset baseline
                continue
            if not self._has_banned_words_error():
                break
            # LỖI TỪ BỊ CẤM: thử bỏ 1 từ (từ cuối lên đầu) so với baseline —
            # từ vô tội tự được khôi phục vì mỗi ứng viên chỉ bỏ đúng 1 từ gốc.
            el = self._product_name_box()
            if el is None:
                break
            if base_words is None:
                try:
                    base_words = (el.get_attribute("value") or "").split()
                except Exception:
                    break
            cand, drop_w = None, ""
            for i in range(len(base_words) - 1, -1, -1):
                if i in tried_drop:
                    continue
                c = " ".join(w for j, w in enumerate(base_words) if j != i)
                if len(c.strip()) < 2:
                    continue
                tried_drop.add(i)
                cand, drop_w = c, base_words[i]
                break
            if cand is None:
                self.log("   … đã thử bỏ hết các từ mà TikTok vẫn báo từ bị cấm → chịu.")
                break
            self.log(f"   … TikTok báo từ bị cấm → thử bỏ từ '{drop_w}' rồi bấm lại")
            self._js_set_input_value(el, cand)
            final_name = cand
            time.sleep(1)
            if not self._click_modal_button(["thêm", "add"], timeout=8):
                break
        return final_name

    # ── làm sạch chuỗi sản phẩm (tự xóa ký tự/từ lỗi) ──────────────
    @staticmethod
    def _first_id(text: str):
        """Lấy ID sản phẩm (chuỗi số 10–25 chữ số) trong link hoặc tên SP."""
        m = re.search(r"(\d{10,25})", text or "")
        return m.group(1) if m else None

    @staticmethod
    def _clean_product_query(text: str) -> str:
        """Tự xóa ký tự lỗi/emoji/ký tự đặc biệt + tiền tố rác, gộp khoảng trắng."""
        s = unicodedata.normalize("NFC", text or "")
        s = re.sub(r"[\U00010000-\U0010ffff]", " ", s)              # emoji
        s = re.sub(r"[#@/\\|<>{}\[\]^~*_=`+\"'“”‘’]", " ", s)        # ký tự lạ
        s = re.sub(r"[^\w\s\-.,():%₫$]", " ", s)                    # lạ khác (giữ chữ/số)
        s = re.sub(r"\s+", " ", s).strip()
        s = re.sub(r"^(sản phẩm tiktok|product)\s*#?\s*", "", s, flags=re.I)  # tiền tố rác
        return s.strip(" -.,()")

    def _product_queries(self, pid, title) -> list:
        """
        Danh sách từ khóa cần thử (đã dọn ký tự lỗi):
        ID sản phẩm (nếu có) → tên sản phẩm đã làm sạch.
        KHÔNG bỏ dần từ lỗi — tìm thấy mới chọn, không thấy là thất bại sạch.
        """
        out = []
        if pid:
            out.append(pid)
        t = self._clean_product_query(title)
        if t and t != pid:
            out.append(t)
        return out

    def _pick_product_row(self, pid: str, key: str, timeout: int = 12):
        """
        Chọn dòng sản phẩm trong bảng (KHÔNG gõ chữ):
        1) khớp theo ID SP (chính xác nhất) → 2) khớp theo tên đã BỎ DẤU/hoa-thường
        → 3) chỉ 1 dòng trong bảng thì chọn (nếu khớp ID hoặc 2 từ đầu).
        KHÔNG bỏ dần từ lỗi để thử — thất bại sạch, không gắn nhầm sản phẩm.
        """
        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            picked = self.driver.execute_script("""
                const pid=arguments[0]||'', key=arguments[1]||'';
                const norm = s => (s||'').toLowerCase().normalize('NFD')
                    .replace(/[\\u0300-\\u036f]/g,'').replace(/đ/g,'d')
                    .replace(/\\s+/g,' ').trim();
                const ms=[...document.querySelectorAll('.TUXModal')]
                  .filter(e=>(e.offsetWidth||e.offsetHeight));
                if(!ms.length) return null;
                const m=ms[ms.length-1];
                // CHỈ tính dòng SẢN PHẨM: có radio, hoặc có ID dài (≥10 chữ số).
                // Loại dòng tiêu đề bảng "Product name | Product ID | ..." (chọn nhầm).
                const rows=[...m.querySelectorAll('tr,[class*=product-tb-row]')]
                    .filter(r=>{
                        const t=(r.innerText||'').trim();
                        return r.querySelector('input[type=radio]') || /\\d{10,}/.test(t);
                    });
                if(!rows.length) return null;
                let hit = null;
                if(pid) hit = rows.find(r=>(r.innerText||'').includes(pid));
                if(!hit && key && !pid){
                    const nk = norm(key);
                    hit = rows.find(r=>norm(r.innerText).includes(nk));
                }
                if(!hit && rows.length===1){
                    // 1 dòng duy nhất: chỉ nhận nếu khớp ID hoặc ít nhất 2 từ ĐẦU
                    // của chuỗi tìm (tránh gán nhầm sản phẩm khi search trả về 1 SP khác).
                    // CÓ pid mà dòng này không chứa pid → KHÔNG nhận (thà bỏ dòng
                    // còn hơn gắn nhầm sản phẩm).
                    const w = norm(key||'').split(' ').filter(x=>x.length>1).slice(0,2).join(' ');
                    if(!pid && (!w || norm(rows[0].innerText).includes(w))) hit = rows[0];
                }
                if(!hit) return null;
                hit.scrollIntoView({block:'center'});
                const rd = hit.querySelector('input[type=radio]');
                const label = (hit.innerText||'').replace(/\\s+/g,' ').slice(0,70);
                // SP 'Không khả dụng' / hết hàng / bị khóa → radio bị disable,
                // KHÔNG thể gắn giỏ hàng → báo rõ để bỏ dòng, không thử vô ích.
                const bad = /không khả dụng|khong kha dung|unavailable|hết hàng|het hang|out of stock|ngừng bán|ngung ban/i
                    .test(hit.innerText||'');
                if(bad || (rd && rd.disabled)) return 'unavailable: ' + label;
                if(rd){ rd.click(); return 'radio: ' + label; }
                hit.click(); return 'row: ' + label;""",
                pid or "", key or "")
            if picked:
                return picked
            time.sleep(1)
        return None

    @staticmethod
    def _squash_name(s: str) -> str:
        """Bỏ dấu câu/ký tự đặc biệt để so tên SP (TikTok tự xóa '+'...)."""
        s = unicodedata.normalize("NFC", s or "").lower()
        return re.sub(r"[^0-9a-zà-ỹ]+", "", s)

    def _attach_product(self, product_link: str, product_title: str,
                        product_name: str = "") -> bool:
        """
        Luồng THẬT đã khảo sát:
        'Thêm liên kết' [data-e2e=anchor_container] → Loại liên kết = Sản phẩm → Tiếp
        → ô 'Tìm kiếm sản phẩm' (search theo ID lấy từ link) → chọn radio dòng → Tiếp
        → modal đặt tên hiển thị → Thêm.
        product_name: tên NGẮN hiển thị trên giỏ hàng (cart_name). Nếu có, ghi đè
        tên dài của shop — tránh bị TikTok cắt cụt / dính từ bị cấm ('ngực'...).
        """
        link = (product_link or "").strip()
        title = (product_title or "").strip()
        display_name = (product_name or "").strip()
        self._product_error = ""
        if not link and not title:
            self._product_error = "no_link"
            self.log("  ⚠️ Không có link/tên sản phẩm → bỏ qua gắn giỏ hàng.")
            return False

        btn = self._wait_css(['div[data-e2e="anchor_container"] button'], timeout=8, visible=True)
        if btn is None:
            self._product_error = "no_shop"
            self.log("  ⚠️ Trang không có mục 'Thêm liên kết' (tài khoản chưa bật TikTok Shop) "
                     "→ bỏ qua gắn giỏ hàng.")
            return False

        # bấm 'Thêm liên kết' → chờ modal hiện. Thử lại tới 4 lần (~20s)
        # vì TikTok có lúc render hộp thoại chậm / nút bị re-render (không bấm dính).
        opened = False
        for _ in range(4):
            if self._visible_modals(self.driver):
                opened = True
                break
            btn = self._wait_css(['div[data-e2e="anchor_container"] button'],
                                 timeout=3, visible=True)
            if btn is None:
                break
            try:
                btn.click()
            except Exception:
                self.driver.execute_script("arguments[0].click();", btn)
            for _ in range(5):
                time.sleep(1)
                if self._visible_modals(self.driver):
                    opened = True
                    break
            if opened:
                break

        if not opened:
            self._product_error = "modal"
            self.log("  ⚠️ Không mở được hộp thoại 'Thêm liên kết'.")
            self._shot("product_modal_missing")
            return False

        # bước 1: Loại liên kết (mặc định đã là 'Sản phẩm') → Tiếp/Next
        if not self._click_modal_button(["tiếp", "next"], timeout=10):
            self._product_error = "step1"
            self.log(f"  ⚠️ Không bấm được 'Tiếp/Next' ở bước chọn loại liên kết. "
                     f"Trong hộp thoại: {self._modal_summary()}")
            self._shot("product_step1")
            return False
        time.sleep(4)

        # bước 2: lọc sản phẩm — KHÔNG gõ chữ vào ô tìm kiếm
        # (gõ nhanh 1 lần hay bị TikTok tự xóa ký tự). Set giá trị bằng JS →
        # React lọc danh sách ngay, chữ giữ nguyên tuyệt đối.
        # Tên/link có ký tự lỗi → chỉ dọn sạch ký tự, KHÔNG bỏ dần từ.
        # Link rút gọn (vt.tiktok.com/...) không chứa ID → tự theo redirect lấy ID
        from core.gemini_service import extract_tiktok_product_id
        pid = extract_tiktok_product_id(link) or self._first_id(link) or self._first_id(title)
        variants = self._product_queries(pid, title)

        box = self._wait_css([
            '.TUXModal input[placeholder*="Tìm kiếm sản phẩm"]',
            '.TUXModal input[placeholder*="earch product"]',
            '.TUXModal input[placeholder*="earch"]'], timeout=15)
        if box is None:
            self._product_error = "no_search_box"
            self.log("  ⚠️ Không thấy ô tìm kiếm trong hộp thoại sản phẩm.")
        if not variants:
            self._product_error = "bad_query"
            self.log("  ⚠️ Link/tên sản phẩm toàn lỗi ký tự, làm sạch vẫn rỗng → không tìm được.")
            self._shot("product_bad_query")
            self._close_modals()
            return False
        if variants[0] != (title or "").strip():
            self.log(f"   … đã tự dọn chuỗi tìm: '{(title or link)[:55]}' → '{variants[0][:55]}'")

        picked = None
        used_q = variants[0]
        for i, q in enumerate(variants, 1):
            if i > 1:
                self.log(f"   … chưa khớp, thử từ khóa khác ({i}/{len(variants)}): '{q[:55]}'")
            if not self._js_set_search(q):
                continue
            time.sleep(3)
            picked = self._pick_product_row(pid or "", q, timeout=12)
            if picked:
                used_q = q
                break

        if not picked:
            self._product_error = "row_missing"
            self.log("  ⚠️ Không tìm thấy sản phẩm trong shop. "
                     f"Đã thử: {' | '.join(v[:35] for v in variants)}")
            self._shot("product_row_missing")
            self._close_modals()
            return False
        if picked.startswith("unavailable:"):
            self._product_error = "unavailable"
            self.log("  ⚠️ Sản phẩm đang 'Không khả dụng' trên TikTok Shop "
                     "(hết hàng / bị khóa / ngừng bán) → không thể gắn giỏ hàng. "
                     "BỎ QUA dòng này — hãy cập nhật link sản phẩm còn bán.")
            self._shot("product_unavailable")
            self._close_modals()
            return False
        self.log(f"   … đã chọn dòng sản phẩm (từ khóa '{used_q[:45]}'): {picked[:65]}")
        time.sleep(1.5)

        # bước 3: Tiếp/Next (bảng sản phẩm)
        if not self._click_modal_button(["tiếp", "next"], timeout=12):
            self._product_error = "step3"
            self.log(f"  ⚠️ Không bấm được 'Tiếp/Next' sau khi chọn sản phẩm. "
                     f"Trong hộp thoại: {self._modal_summary()}")
            self._shot("product_step3")
            self._close_modals()
            return False
        time.sleep(3)

        # bước 4: modal ĐẶT TÊN SP → ưu tiên cart_name ngắn, dọn ký tự/từ bị cấm
        # rồi bấm Thêm/Add (xem _confirm_product_name)
        final_name = self._confirm_product_name(display_name)
        if not final_name:
            self._product_error = "name"
            self._shot("product_step4")
            self._close_modals()
            return False

        # xác minh (chờ modal đóng + anchor cập nhật, thử lại tới ~12s)
        # TikTok hiển thị tên SP SAU cụm 'Add link Add'/'Thêm liên kết'; vùng trống
        # 'Add link Add' = CHƯA gắn. Modal đặt tên phải ĐÓNG (còn modal = lỗi, không
        # bao giờ nhận là thành công).
        anchor = ""
        ok = False
        want = title[:20]
        want_n = re.sub(r"\s+", " ", (want or "")).lower()
        pick_norm = ""
        if picked and ":" in picked:
            pick_norm = re.sub(r"\s+", " ", picked.split(":", 1)[1]).strip().lower()
        # TikTok tự xóa ký tự lạ ('+') trong tên SP → so sánh đã "làm phẳng"
        # để không báo nhầm "chưa gắn" (rồi tải lại video nhiều lần).
        want_sq = self._squash_name(want_n)
        pick_sq = self._squash_name(pick_norm)
        # Tên HIỂN THỊ cuối cùng (có thể là cart_name ngắn hoặc tên bị TikTok cắt)
        # — xác minh theo chính tên này để không báo nhầm khi tên dài bị rút gọn.
        final_sq = self._squash_name(final_name)
        for _ in range(6):
            time.sleep(2)
            anchor = self.driver.execute_script("""
                const a=document.querySelector('[data-e2e="anchor_container"]');
                return a ? (a.innerText||'').replace(/\\s+/g,' ').trim() : '';""") or ""
            na = re.sub(r"\s+", " ", anchor).lower().strip()
            na_sq = self._squash_name(na)
            no_modal = not bool(self._visible_modals(self.driver))
            # phần TÊN SP hiển thị sau cụm 'Add link Add'/'Thêm liên kết'
            name_part = na
            for pre in ("add link add", "add link",
                        "thêm liên kết thêm", "thêm liên kết"):
                if na.startswith(pre):
                    name_part = na[len(pre):].strip()
                    break
            ok = bool(na) and no_modal and (
                (pid and pid in anchor)
                or (pick_sq and pick_sq[:15] in na_sq)
                or (want_sq and want_sq[:15] in na_sq)
                or (final_sq and final_sq[:15] in na_sq))
            if ok:
                break
        if ok:
            self.log(f"  🛒 Đã gắn sản phẩm vào video: "
                     f"{(final_name or title or pid or '')[:70]}")
            return True
        self._product_error = "unverified"
        self.log(f"  ⚠️ Đã bấm 'Thêm' nhưng chưa xác nhận được sản phẩm đã gắn "
                 f"(vùng liên kết hiện: '{anchor[:60]}'). "
                 f"Modal: {self._modal_summary()[:150]}")
        self._shot("product_unverified")
        return False


    # ── hẹn giờ bằng picker thật của TikTok (UI combobox 2026) ─────
    _VIET_MONTHS = {
        "một": 1, "hai": 2, "ba": 3, "bốn": 4, "năm": 5, "sáu": 6,
        "bảy": 7, "tám": 8, "chín": 9, "mười một": 11, "mười hai": 12, "mười": 10,
    }
    _EN_MONTHS = {
        "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
        "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
        "december": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
    }

    @staticmethod
    def _month_from_text(text: str):
        """Đọc tên tháng kiểu Việt/Anh → số tháng (1-12)."""
        low = (text or "").lower()
        for name in sorted(TikTokUploader._VIET_MONTHS, key=len, reverse=True):
            if name in low:
                return TikTokUploader._VIET_MONTHS[name]
        for tok in re.split(r"[^a-zà-ỹ]+", low):
            if tok in TikTokUploader._EN_MONTHS:
                return TikTokUploader._EN_MONTHS[tok]
        return None

    def _picker_text(self, which: str) -> str:
        """Đọc chữ đang hiện trên ô chọn ngày/giờ ('24 tháng 10, 2026' / '08:00')."""
        try:
            return (self.driver.execute_script("""
                const t=[...document.querySelectorAll('[role=combobox][aria-label="Select '+arguments[0]+'"]')]
                  .find(e=>e.offsetWidth||e.offsetHeight);
                if(!t) return '';
                const v=t.querySelector('.Picker__value');
                return ((v?v.innerText:t.innerText)||'').replace(/\\s+/g,' ').trim();""",
                which) or "")
        except Exception:
            return ""

    def _picker_open(self) -> bool:
        """Có popup lịch/giờ đang mở không."""
        try:
            return bool(self.driver.execute_script("""
                return [...document.querySelectorAll('[role=dialog]')]
                  .some(e=>(e.offsetWidth||e.offsetHeight));"""))
        except Exception:
            return False

    def _open_picker(self, which: str) -> bool:
        """Bấm mở picker ngày/giờ. which = 'date' | 'time'."""
        try:
            ok = bool(self.driver.execute_script("""
                const t=[...document.querySelectorAll('[role=combobox][aria-label="Select '+arguments[0]+'"]')]
                  .find(e=>e.offsetWidth||e.offsetHeight);
                if(!t) return false;
                t.scrollIntoView({block:'center'});
                t.click();
                return true;""", which))
        except Exception:
            return False
        if ok:
            time.sleep(0.8)
        return ok

    def _parse_picker_date(self, text: str):
        """'24 tháng 10, 2026' / 'October 24, 2026' / '24/10/2026' → (year, month, day)."""
        s = re.sub(r"\s+", " ", (text or "")).strip()
        m = re.search(r"(\d{1,2})\s*tháng\s*(\d{1,2})\D{0,4}(\d{4})", s, re.I)
        if m:
            return (int(m.group(3)), int(m.group(2)), int(m.group(1)))
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
        if m:
            return (int(m.group(3)), int(m.group(2)), int(m.group(1)))
        m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
        if m:
            return (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = re.search(r"([A-Za-zà-ỹ]+)\s+(\d{1,2}),?\s+(\d{4})", s)
        if m:
            mon = self._month_from_text(m.group(1))
            if mon:
                return (int(m.group(3)), mon, int(m.group(2)))
        return None

    def _pick_time_option(self, label: str, column: str = "minute", timeout: int = 15) -> bool:
        """
        Chọn 1 mục trong picker giờ mới của TikTok: 2 cột
        [role=listbox][aria-label='Hours'|'Minutes'] → option aria-label='Hours 08'.
        """
        box = "Hours" if column == "hour" else "Minutes"
        aria = f"{box} {label}"
        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            try:
                res = self.driver.execute_script("""
                    const aria=arguments[0], box=arguments[1];
                    const vis=e=>(e.offsetWidth||e.offsetHeight);
                    const panel=[...document.querySelectorAll('[role=dialog]')].filter(vis).pop();
                    if(!panel) return 'nopanel';
                    const lb=[...panel.querySelectorAll('[role=listbox]')]
                      .find(e=>(e.getAttribute('aria-label')||'')===box);
                    if(!lb) return 'nolist';
                    const it=[...lb.querySelectorAll('[role=option]')]
                      .find(e=>(e.getAttribute('aria-label')||'')===aria);
                    if(!it) return 'noopt';
                    it.scrollIntoView({block:'center'});
                    it.click();
                    return 'ok';""", aria, box)
            except Exception:
                res = None
            if res == "ok":
                time.sleep(0.4)
                return True
            # dự phòng: bấm bằng Selenium nếu JS không ăn
            try:
                for e in self.driver.find_elements(
                        By.CSS_SELECTOR,
                        f'[role=listbox][aria-label="{box}"] '
                        f'[role=option][aria-label="{aria}"]'):
                    if e.is_displayed():
                        self.driver.execute_script(
                            "arguments[0].scrollIntoView({block:'center'});", e)
                        e.click()
                        time.sleep(0.4)
                        return True
            except Exception:
                pass
            time.sleep(0.4)
        return False

    def _calendar_month_year(self):
        """Đọc 'Tháng Mười' + '2026' trong lịch → (năm, tháng)."""
        try:
            d = self.driver.execute_script("""
                const vis=e=>(e.offsetWidth||e.offsetHeight);
                const p=[...document.querySelectorAll('.DatePicker__panel')].filter(vis).pop();
                if(!p) return null;
                const mo=p.querySelector('.DatePicker__titleMonth');
                const yr=p.querySelector('.DatePicker__titleYear');
                return {m:(mo?mo.innerText:'').trim(), y:(yr?yr.innerText:'').trim()};""")
        except Exception:
            return None
        if not d:
            return None
        m = re.search(r"(\d{4})", d.get("y") or "")
        mon = self._month_from_text(d.get("m") or "")
        if not m or not mon:
            return None
        return (int(m.group(1)), mon)

    def _goto_month(self, target) -> bool:
        """Điều hướng lịch tới (năm, tháng) bằng nút Previous/Next month."""
        want = (target.year, target.month)
        cur = self._calendar_month_year()
        if cur is None:
            return False
        for _ in range(14):
            if cur == want:
                return True
            aria = "Next month" if want > cur else "Previous month"
            try:
                ok = bool(self.driver.execute_script("""
                    const vis=e=>(e.offsetWidth||e.offsetHeight);
                    const p=[...document.querySelectorAll('.DatePicker__panel')].filter(vis).pop();
                    if(!p) return false;
                    const b=p.querySelector('button[aria-label="'+arguments[0]+'"]');
                    if(!b) return false;
                    b.click(); return true;""", aria))
            except Exception:
                ok = False
            if not ok:
                return False
            time.sleep(0.7)
            new = self._calendar_month_year()
            if new is None or new == cur:
                return False
            cur = new
        return cur == want

    def _pick_calendar_day(self, target, timeout: int = 10) -> bool:
        """Chọn đúng ngày trong lịch; True CHỈ KHI ô ngày đổi đúng."""
        want = (target.year, target.month, target.day)
        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            try:
                res = self.driver.execute_script("""
                    const d=arguments[0], m=arguments[1], y=arguments[2];
                    const vis=e=>(e.offsetWidth||e.offsetHeight);
                    const p=[...document.querySelectorAll('.DatePicker__panel')].filter(vis).pop();
                    if(!p) return 'nopanel';
                    const hit=[...p.querySelectorAll('button.DatePicker__day')].find(b=>{
                        if(b.getAttribute('data-disabled')==='true') return false;
                        if(b.getAttribute('data-outside')==='true') return false;
                        if((b.innerText||'').trim()!==String(d)) return false;
                        const a=(b.getAttribute('aria-label')||'').toLowerCase();
                        const mm=a.match(/(\\d{1,2})\\s*tháng\\s*(\\d{1,2})/);
                        if(mm) return parseInt(mm[2],10)===m && a.indexOf(String(y))>=0;
                        return true;
                    });
                    if(!hit) return 'noopt';
                    hit.scrollIntoView({block:'center'});
                    hit.click();
                    return 'ok';""", target.day, target.month, target.year)
            except Exception:
                res = None
            if res == "ok":
                time.sleep(0.8)
                if self._parse_picker_date(self._picker_text("date")) == want:
                    return True
            time.sleep(0.4)
        return False

    def _close_picker(self):
        try:
            self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
        except Exception:
            pass
        time.sleep(0.4)
        if self._picker_open():
            try:
                from selenium.webdriver.common.actions.action_builder import ActionBuilder
                acts = ActionBuilder(self.driver)
                acts.pointer_action.move_to_location(5, 5)
                acts.pointer_action.click()
                acts.perform()
            except Exception:
                pass
        time.sleep(0.5)

    def _has_new_picker(self) -> bool:
        """TikTok A/B test 2 giao diện: combobox (mới) hay input readonly (cũ)."""
        try:
            return bool(self.driver.execute_script("""
                return [...document.querySelectorAll(
                    '[role=combobox][aria-label="Select date"],'
                  + '[role=combobox][aria-label="Select time"]')]
                  .some(e=>(e.offsetWidth||e.offsetHeight));"""))
        except Exception:
            return False

    def _enable_schedule_radio(self) -> bool:
        """Bật 'Lên lịch' + xử lý các hộp thoại xin phép/không bắt buộc."""
        clicked = False
        try:
            clicked = bool(self.driver.execute_script("""
                const r=document.querySelector('input[value=schedule]');
                if(r){ r.click(); return true; } return false;"""))
        except Exception:
            clicked = False
        if not clicked:
            clicked = self._click_label(["lên lịch"], timeout=6) or self._click_label_js("Lên lịch")
        if not clicked:
            self.log("  ⚠️ Không tìm thấy tùy chọn 'Lên lịch' → không hẹn giờ được.")
            self._shot("schedule_radio")
            return False
        time.sleep(1.5)

        # TikTok hiện hộp xin phép "Cho phép lưu video của bạn để đăng theo lịch
        # đã lên?" ngay sau khi bật Lên lịch — phải bấm Cho phép thì ô ngày/giờ
        # mới hiện ra (không bấm = kẹt ở đây, fail cả loạt).
        if self._visible_modals(self.driver):
            self.log("   … xuất hiện hộp xin phép lưu video chờ đăng → bấm 'Cho phép'.")
            self._click_modal_button(["cho phép", "allow"], timeout=8)
            time.sleep(1.2)
        # Hộp phụ ("Bật kiểm tra nội dung tự động?") — không bắt buộc nhưng
        # che mất picker, phải đóng thì mới bấm được giờ.
        if self._visible_modals(self.driver):
            if not self._click_modal_button(
                    ["bây giờ không", "không phải bây giờ", "để sau", "bỏ qua",
                     "not now", "later", "skip", "hủy", "cancel"], timeout=4):
                try:
                    self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
                except Exception:
                    pass
                time.sleep(0.8)
        if self._visible_modals(self.driver):
            self.log(f"   … hộp thoại vẫn còn: {self._modal_summary()[:120]}")
        return True

    def _set_schedule(self, date_str: str, time_str: str) -> bool:
        """
        Bật 'Lên lịch' rồi đặt ngày (dd/mm/yyyy) + giờ (HH:MM) bằng picker thật.
        Hỗ trợ CẢ 2 giao diện TikTok (combobox mới / input readonly cũ).
        Trả về True CHỈ KHI xác minh được cả ngày lẫn giờ đã đúng.
        """
        try:
            target = datetime.strptime(date_str, "%d/%m/%Y")
        except ValueError:
            self.log(f"  ⚠️ Ngày hẹn giờ không hợp lệ ('{date_str}').")
            return False
        try:
            t = datetime.strptime(time_str, "%H:%M")
            hh = f"{t.hour:02d}"
            m5 = min(55, (t.minute + 2) // 5 * 5)             # picker chỉ có bước 5 phút
            mm = f"{m5:02d}"
            if mm != f"{t.minute:02d}":
                self.log(f"   ℹ️ Giờ {time_str} không phải bội số của 5 phút → dùng {hh}:{mm}.")
        except ValueError:
            hh, mm = "08", "30"

        if not self._enable_schedule_radio():
            return False

        if not self._has_new_picker():
            self.log("   ℹ️ Tài khoản này dùng giao diện hẹn giờ cũ — chuyển chế độ tương thích.")
            return self._set_schedule_old(date_str, time_str)

        return self._set_schedule_new(target, hh, mm)

    def _set_schedule_new(self, target, hh: str, mm: str) -> bool:
        """Giao diện mới: combobox Select date / Select time."""
        # 2) giờ (mở combobox Select time → chọn cột Giờ rồi cột Phút)
        time_ok = False
        if self._open_picker("time"):
            if not self._pick_time_option(hh, "hour"):
                self.log(f"  ⚠️ Không chọn được giờ '{hh}' trong picker.")
                self._shot("time_picker_hour")
            time.sleep(0.4)
            if not self._picker_open():                       # popup tự đóng sau khi chọn giờ
                self._open_picker("time")
            if not self._pick_time_option(mm, "minute"):
                self.log(f"  ⚠️ Không chọn được phút '{mm}' trong picker.")
                self._shot("time_picker_minute")
            time.sleep(0.5)
            self._close_picker()
            got = self._picker_text("time")
            time_ok = (got == f"{hh}:{mm}")
            if time_ok:
                self.log(f"  🕐 Đã đặt giờ đăng: {got}")
            else:
                self.log(f"  ⚠️ Giờ đăng chưa đúng (muốn {hh}:{mm}, hiện '{got}').")
                self._shot("time_verify")
        else:
            self.log("  ⚠️ Không tìm thấy ô chọn giờ hẹn đăng.")

        # 3) ngày (mở combobox Select date → chọn ngày trong lịch)
        date_ok = False
        if self._open_picker("date"):
            if self._goto_month(target):
                time.sleep(0.4)
                if self._pick_calendar_day(target):
                    date_ok = True
                else:
                    self.log(f"  ⚠️ Không chọn được ngày {target.day} trong lịch.")
                    self._shot("date_picker")
            else:
                self.log("  ⚠️ Không điều hướng được lịch tới tháng cần hẹn.")
                self._shot("calendar_nav")
            self._close_picker()
            got = self._parse_picker_date(self._picker_text("date"))
            date_ok = (got == (target.year, target.month, target.day))
            if date_ok:
                self.log(f"  📅 Đã đặt ngày đăng: {target.strftime('%d/%m/%Y')}")
            else:
                self.log(f"  ⚠️ Ngày đăng chưa đúng (muốn {target.strftime('%d/%m/%Y')}, "
                         f"hiện '{self._picker_text('date')}').")
                self._shot("date_verify")
        else:
            self.log("  ⚠️ Không tìm thấy ô chọn ngày hẹn đăng.")

        if time_ok and date_ok:
            self.log(f"  ✅ Hẹn giờ đăng: {target.strftime('%d/%m/%Y')} {hh}:{mm}")
            return True
        return False


    # ── hẹn giờ bằng picker thật của TikTok ────────────────────────
    _VIET_MONTHS = {
        "một": 1, "hai": 2, "ba": 3, "bốn": 4, "năm": 5, "sáu": 6,
        "bảy": 7, "tám": 8, "chín": 9, "mười một": 11, "mười hai": 12, "mười": 10,
    }
    _EN_MONTHS = {
        "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
        "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
        "december": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
    }

    def _old_sched_values(self) -> list:
        try:
            return self.driver.execute_script("""
                return [...document.querySelectorAll('input.TUXTextInputCore-input')]
                  .filter(e=>(e.offsetWidth||e.offsetHeight)).map(e=>e.value);""") or []
        except Exception:
            return []

    @staticmethod
    def _old_norm_value(vals, pattern):
        for v in vals or []:
            if re.fullmatch(pattern, str(v or "")):
                return str(v)
        return None

    def _old_click_sched_input(self, pattern: str) -> bool:
        """Click vào ô ngày (ISO yyyy-mm-dd) hoặc giờ (HH:MM) để mở picker."""
        for e in self.driver.find_elements(By.CSS_SELECTOR, 'input.TUXTextInputCore-input'):
            try:
                if e.is_displayed() and re.fullmatch(pattern, e.get_attribute("value") or ""):
                    try:
                        e.click()
                    except Exception:
                        self.driver.execute_script("arguments[0].click();", e)
                    return True
            except Exception:
                continue
        return False

    def _old_pick_time_option(self, label: str, column: str = "minute", timeout: int = 15) -> bool:
        """
        Chon 1 muc trong picker gio.
        Picker co 2 cot doc: GIO (trai) va PHUT (phai) — trung so nhau (00,05,10...)
        → `column` quyet dinh COT NAO (container trai/phai nhat). Tim + click
        NGUYEN TU trong 1 lenh JS (bang ao re-render lien tuc → giu element
        Selenium rat hay bi stale/click nham cot con lai).
        Thieu phan tu thi cuon dung cot do (muc nua cuoi nhay thang xuong cuoi).
        """
        try:
            num = int(label)
        except ValueError:
            num = 0
        to_end = num >= 30 or (column == "hour" and num >= 12)
        end = time.time() + timeout
        n_try = 0
        while time.time() < end:
            self._check_stop()
            n_try += 1
            try:
                res = self.driver.execute_script("""
                    const col = arguments[0], lab = arguments[1],
                          ntry = arguments[2], toEnd = arguments[3];
                    const cons = [...document.querySelectorAll(
                        '[class*=timepicker] [class*=scroll],'
                        + '[class*=timepicker] [class*=option-list]')]
                        .filter(c => (c.offsetWidth || c.offsetHeight)
                            && (c.scrollHeight - c.clientHeight) > 40);
                    if (!cons.length) return 'nocont';
                    const xs = [...new Set(cons.map(
                        c => Math.round(c.getBoundingClientRect().x)))].sort((a,b)=>a-b);
                    let targets = cons;
                    if (xs.length > 1) {
                        const edge = col === 'minute' ? xs[xs.length-1] : xs[0];
                        const f = cons.filter(
                            c => Math.round(c.getBoundingClientRect().x) === edge);
                        if (f.length) targets = f;
                    }
                    const c = targets[0];
                    const items = [...c.querySelectorAll('.tiktok-timepicker-option-item')]
                        .filter(e => (e.offsetWidth || e.offsetHeight));
                    const hit = items.find(e => (e.innerText || '').trim() === lab);
                    if (hit) {
                        hit.scrollIntoView({block: 'center'});
                        const r2 = hit.getBoundingClientRect();
                        const W = window.innerWidth, H = window.innerHeight;
                        // KHONG click o day: picker TikTok chi nhan DOUBLE-click —
                        // tra toa do (clamp trong viewport) ve Python double-click
                        const px = Math.min(Math.max(2, Math.round(r2.x + r2.width/2)), W - 2);
                        const py = Math.min(Math.max(2, Math.round(r2.y + r2.height/2)), H - 2);
                        return 'dbl:' + px + ',' + py;
                    }
                    const max = Math.max(0, c.scrollHeight - c.clientHeight);
                    if (ntry % 5 === 0) {
                        c.scrollTop = toEnd ? max : 0;
                    } else {
                        c.scrollTop = Math.min(max, (c.scrollTop || 0) + 160);
                    }
                    c.dispatchEvent(new Event('scroll', {bubbles: true}));
                    return 'scrolled';
                """, column, label, n_try, to_end)
            except Exception:
                time.sleep(0.5)
                continue
            if isinstance(res, str) and res.startswith("dbl:"):
                try:
                    from selenium.webdriver.common.actions.action_builder import ActionBuilder
                    x, y = res[4:].split(",")
                    acts = ActionBuilder(self.driver)
                    acts.pointer_action.move_to_location(int(x), int(y))
                    acts.pointer_action.click()
                    acts.pointer_action.click()
                    acts.perform()
                    return True
                except Exception:
                    time.sleep(0.5)
                    continue
            time.sleep(0.5)
        return False

    def _old_calendar_month_year(self):
        """Đọc 'Tháng Mười / 2026' HOẶC 'October / 2026' trong lịch → (năm, tháng)."""
        try:
            head = self.driver.execute_script("""
                const p=[...document.querySelectorAll('[class*=calendar]')]
                  .find(e=>(e.offsetWidth||e.offsetHeight));
                if(!p) return '';
                return ((p.innerText||'').split('\\n')[0] || '');""")
        except Exception:
            return None
        if not head:
            return None
        m = re.search(r"(\d{4})", head)
        if not m:
            return None
        year = int(m.group(1))
        low = head.lower()
        month = None
        # 1) tiếng Việt ('mười một' phải trước 'mười')
        for name in sorted(self._VIET_MONTHS, key=len, reverse=True):
            if name in low:
                month = self._VIET_MONTHS[name]
                break
        # 2) tiếng Anh (so khớp theo token, tránh 'may' khớp lẫn trong từ khác)
        if month is None:
            tokens = re.split(r"[^a-zà-ỹ]+", low)
            for tok in tokens:
                if tok in self._EN_MONTHS:
                    month = self._EN_MONTHS[tok]
                    break
        if month is None:
            return None
        return (year, month)

    def _old_goto_month(self, target) -> bool:
        """Điều hướng lịch tới (năm, tháng) mong muốn bằng 2 nút mũi tên .arrow."""
        want = (target.year, target.month)
        cur = self._old_calendar_month_year()
        if cur is None:
            return False
        for _ in range(14):
            if cur == want:
                return True
            forward = want > cur
            try:
                arrows = self.driver.execute_script("""
                    const p=[...document.querySelectorAll('[class*=calendar]')]
                      .find(e=>(e.offsetWidth||e.offsetHeight));
                    if(!p) return [];
                    return [...p.querySelectorAll('span.arrow,[class*=arrow]')]
                      .filter(e=>(e.offsetWidth||e.offsetHeight))
                      .map(e=>({el:e, x:e.getBoundingClientRect().x}));""")
            except Exception:
                arrows = []
            if not arrows:
                return False
            arrows = sorted(arrows, key=lambda a: a["x"])     # trái = tháng trước
            idx = 1 if forward else 0
            if len(arrows) <= idx:
                idx = 0 if forward else len(arrows) - 1
            el = arrows[idx]["el"]
            try:
                el.click()                                    # click THẬT
            except Exception:
                try:
                    self.driver.execute_script("arguments[0].click();", el)
                except Exception:
                    return False
            time.sleep(1.0)
            new = self._old_calendar_month_year()
            if new is None or new == cur:
                return False
            cur = new
        return cur == want

    def _old_pick_calendar_day(self, target, timeout: int = 10) -> bool:
        """Chọn ngày `target` (datetime) trong lịch; True CHỈ KHI ô ngày đổi đúng."""
        day = target.day
        want_iso = target.strftime("%Y-%m-%d")
        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            try:
                self.driver.execute_script("""
                    const d=arguments[0];
                    const p=[...document.querySelectorAll('[class*=calendar]')]
                      .find(e=>(e.offsetWidth||e.offsetHeight));
                    if(!p) return;
                    const cells=[...p.querySelectorAll('*')].filter(e=>
                      (e.className||'').toString().includes('day') &&
                      (e.innerText||'').trim()===d && (e.offsetWidth||e.offsetHeight));
                    if(cells.length) cells[cells.length-1].scrollIntoView({block:'center'});""",
                    str(day))
            except Exception:
                pass
            time.sleep(0.3)
            cands = []
            for e in self.driver.find_elements(By.CSS_SELECTOR, '[class*=calendar] *'):
                try:
                    cls = (e.get_attribute("class") or "")
                    if "day" not in cls or not e.is_displayed():
                        continue
                    if (e.text or "").strip() != str(day):
                        continue
                    cands.append(e)
                except Exception:
                    continue
            for e in cands:
                try:
                    e.click()
                except Exception:
                    continue
                time.sleep(1.0)
                got = self._old_norm_value(self._old_sched_values(), r"\d{4}-\d{2}-\d{2}")
                if got == want_iso:
                    return True
                # sai ngày -> thử ứng viên kế tiếp
            time.sleep(0.8)
        return False

    def _old_close_picker(self):
        try:
            self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
        except Exception:
            pass
        try:
            self.driver.execute_script("document.body.click();")
        except Exception:
            pass
        time.sleep(1)

    def _set_schedule_old(self, date_str: str, time_str: str) -> bool:
        """
        Bật 'Lên lịch' rồi đặt ngày (dd/mm/yyyy) + giờ (HH:MM) bằng picker thật.
        Trả về True CHỈ KHI xác minh được cả ngày lẫn giờ đã đúng trên ô nhập.
        """
        try:
            target = datetime.strptime(date_str, "%d/%m/%Y")
        except ValueError:
            self.log(f"  ⚠️ Ngày hẹn giờ không hợp lệ ('{date_str}').")
            return False
        try:
            t = datetime.strptime(time_str, "%H:%M")
            hh = f"{t.hour:02d}"
            m5 = min(55, (t.minute + 2) // 5 * 5)             # picker chỉ có bước 5 phút
            mm = f"{m5:02d}"
            if mm != f"{t.minute:02d}":
                self.log(f"   ℹ️ Giờ {time_str} không phải bội số của 5 phút → dùng {hh}:{mm}.")
        except ValueError:
            hh, mm = "08", "30"

        # 1) bật radio 'Lên lịch'
        clicked = False
        try:
            clicked = bool(self.driver.execute_script("""
                const r=document.querySelector('input[value=schedule]');
                if(r){ r.click(); return true; } return false;"""))
        except Exception:
            clicked = False
        if not clicked:
            clicked = self._click_label(["lên lịch"], timeout=6) or self._click_label_js("Lên lịch")
        if not clicked:
            self.log("  ⚠️ Không tìm thấy tùy chọn 'Lên lịch' → không hẹn giờ được.")
            self._shot("schedule_radio")
            return False
        time.sleep(1.5)

        # TikTok hiện hộp xin phép "Cho phép lưu video của bạn để đăng theo lịch
        # đã lên?" ngay sau khi bật Lên lịch — phải bấm Cho phép thì ô ngày/giờ
        # mới hiện ra (không bấm = kẹt ở đây, fail cả loạt).
        if self._visible_modals(self.driver):
            self.log("   … xuất hiện hộp xin phép lưu video chờ đăng → bấm 'Cho phép'.")
            self._click_modal_button(["cho phép", "allow"], timeout=8)
            time.sleep(1.5)
            if self._visible_modals(self.driver):
                self.log(f"   … hộp thoại vẫn còn: {self._modal_summary()[:120]}")

        # 2) giờ (chọn từng cột + kiểm tra lại từng bước)
        time_ok = False
        if self._old_click_sched_input(r"\d{1,2}:\d{2}"):
            time.sleep(1.5)

            def _cur_time():
                return self._old_norm_value(self._old_sched_values(), r"\d{1,2}:\d{2}")

            if not self._old_pick_time_option(hh, "hour"):
                self.log(f"  ⚠️ Không chọn được giờ '{hh}' trong picker.")
                self._shot("time_picker_hour")
            time.sleep(0.6)
            cur = _cur_time()
            if not (cur and cur.split(":")[0].zfill(2) == hh):     # chưa đúng → thử lại
                self._old_pick_time_option(hh, "hour")
                time.sleep(0.6)
                cur = _cur_time()

            if not self._old_pick_time_option(mm, "minute"):
                self.log(f"  ⚠️ Không chọn được phút '{mm}' trong picker.")
                self._shot("time_picker_minute")
            time.sleep(0.8)
            cur = _cur_time()
            if not (cur and cur.split(":")[1] == mm):              # chưa đúng → thử lại
                self._old_pick_time_option(mm, "minute")
                time.sleep(0.8)
                cur = _cur_time()

            self._old_close_picker()
            got = _cur_time()
            time_ok = (got == f"{hh}:{mm}")
            if time_ok:
                self.log(f"  🕐 Đã đặt giờ đăng: {got}")
            else:
                self.log(f"  ⚠️ Giờ đăng chưa đúng (muốn {hh}:{mm}, hiện {got}).")
                self._shot("time_verify")
        else:
            self.log("  ⚠️ Không tìm thấy ô nhập giờ hẹn đăng.")

        # 3) ngày
        date_ok = False
        if self._old_click_sched_input(r"\d{4}-\d{2}-\d{2}"):
            time.sleep(1.5)
            if self._old_goto_month(target):
                time.sleep(0.6)
                if self._old_pick_calendar_day(target):
                    date_ok = True
                else:
                    self.log(f"  ⚠️ Không chọn được ngày {target.day} trong lịch.")
                    self._shot("date_picker")
            else:
                self.log("  ⚠️ Không điều hướng được lịch tới tháng cần hẹn.")
                self._shot("calendar_nav")
            self._old_close_picker()
            got = self._old_norm_value(self._old_sched_values(), r"\d{4}-\d{2}-\d{2}")
            date_ok = (got == target.strftime("%Y-%m-%d"))
            if date_ok:
                self.log(f"  📅 Đã đặt ngày đăng: {got}")
            else:
                self.log(f"  ⚠️ Ngày đăng chưa đúng (muốn {target.strftime('%Y-%m-%d')}, hiện {got}).")
                self._shot("date_verify")
        else:
            self.log("  ⚠️ Không tìm thấy ô nhập ngày hẹn đăng.")

        if time_ok and date_ok:
            self.log(f"  ✅ Hẹn giờ đăng: {target.strftime('%d/%m/%Y')} {hh}:{mm}")
            return True
        return False




    CONTENT_URL = "https://www.tiktok.com/tiktokstudio/content?from=page&lang=vi"
    _ERR_KEYS = ("đã xảy ra lỗi", "something went wrong", "không thể đăng",
                 "không thành công", "vi phạm chính sách", "cannot post",
                 "failed to post", "policy violation", "chưa thể đăng")

    @staticmethod
    def _norm_text(s: str) -> str:
        """Bỏ nháy thặng dư/ghép chữ để so khớp tiếng Việt không phụ thuộc font."""
        s = unicodedata.normalize("NFC", s or "")
        s = s.replace("​", " ")
        return re.sub(r"\s+", " ", s).strip().lower()

    def _wait_confirm_dialog(self, timeout: int = 10) -> str:
        """Trả về text của hộp thoại xác nhận nếu xuất hiện, ngược lại ''."""
        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            mods = self._visible_modals(self.driver)
            if mods:
                try:
                    txt = (mods[-1].text or "").strip()
                except Exception:
                    txt = ""
                if txt:
                    return txt
            time.sleep(0.5)
        return ""

    def _confirm_dialog(self, timeout: int = 8) -> bool:
        """Bấm nút đồng ý TRONG hộp thoại (KHÔNG bấm bừa)."""
        good = ["xác nhận", "confirm", "đăng", "post", "tiếp tục", "continue",
                "đồng ý", "agree", "ok", "yes", "có", "đăng ngay"]
        bad = ["hủy", "huỷ", "huỹ", "cancel", "không", "no", "lần sau", "later",
               "trở lại", "back", "sửa", "edit"]
        end = time.time() + timeout
        while time.time() < end:
            self._check_stop()
            for label in good:
                if any(x in label for x in bad):
                    continue
                b = self._modal_button(label)
                if b is None:
                    continue
                try:
                    b.click()
                except Exception:
                    try:
                        self.driver.execute_script("arguments[0].click();", b)
                    except Exception:
                        continue
                return True
            time.sleep(0.5)
        return False

    def _submit(self, verify_text: str = "") -> bool:
        # 1) tìm nút submit THẬT (data-e2e), chờ tới khi nó bật
        btn = None
        end = time.time() + 60
        while time.time() < end and btn is None:
            self._check_stop()
            try:
                cands = [b for b in self.driver.find_elements(
                    By.CSS_SELECTOR, '[data-e2e="post_video_button"]') if b.is_displayed()]
                btn = next((b for b in cands if b.is_enabled()), None)
            except Exception:
                btn = None
            if btn is None:
                time.sleep(1)
        if btn is None:
            btn = self._find_clickable_by_labels(
                ["đặt lịch", "lên lịch", "xác nhận", "đăng video", "đăng", "post"], timeout=15)
        if btn is None:
            raise UploadError("Không tìm thấy nút Đăng / Đặt lịch")

        try:
            btn.click()
        except Exception:
            self.driver.execute_script("arguments[0].click();", btn)
        self.log("  🖱️ Đã bấm nút đăng/đặt lịch — chờ TikTok xử lý...")

        # 2) hộp thoại xác nhận (nếu có): chỉ bấm nút đồng ý đã nhận diện
        dlg = self._wait_confirm_dialog(timeout=10)
        if dlg:
            self.log(f"   … xuất hiện hộp thoại: {dlg[:120]}")
            if not self._confirm_dialog():
                shot = self._shot("confirm_unknown")
                raise UploadError(
                    f"Hộp thoại chưa nhận diện được nút đồng ý — KHÔNG bấm bừa. "
                    f"Nội dung: {dlg[:150]} | Ảnh: {shot or 'không chụp được'}")
            self.log("   … đã xác nhận hộp thoại phụ.")
        time.sleep(3)

        # 3) chờ UI báo xong (URL đổi hoặc form bị reset) rồi xác minh trên trang Bài đăng
        end_wait = time.time() + 30
        done_ui = False
        while time.time() < end_wait:
            self._check_stop()
            url = (self.driver.current_url or "").lower()
            on_upload_page = "/upload" in url or "login" in url
            if not on_upload_page and url.startswith("http"):
                # TikTok đã tự chuyển sang trang Bài đăng = đã nhận bài.
                # KHÔNG quét lỗi trên trang này: danh sách chứa bài cũ
                # ("Đăng không thành công" của lần trước) gây báo nhầm.
                done_ui = True
                break
            # Chỉ quét lỗi khi còn ở trang upload (lỗi của LẦN ĐĂNG NÀY).
            # Trang upload không có danh sách bài cũ nên không báo nhầm.
            low = self._norm_text(self._page_text())
            if any(k in low for k in self._ERR_KEYS):
                shot = self._shot("submit_error")
                raise UploadError(f"TikTok báo lỗi khi đăng. Ảnh chụp: {shot or 'không chụp được'}")
            try:
                n = self.driver.execute_script(
                    "const e=document.querySelector('div[contenteditable=\"true\"]');"
                    "return e ? (e.innerText||'').trim().length : -1;")
            except Exception:
                n = -1
            if n == 0:          # form bị xóa = TikTok đã nhận bài
                done_ui = True
                break
            time.sleep(2)

        return self._verify_posted(verify_text, done_ui=done_ui, timeout=150)

    def _verify_posted(self, verify_text: str, done_ui: bool, timeout: int = 150) -> bool:
        """Xác minh THẬT bằng cách mở trang 'Bài đăng' và tìm đoạn mô tả của video."""
        key = self._norm_text(verify_text)[:40]
        if not key:
            self.log("  ⚠️ Không có đoạn mô tả để đối chiếu — chỉ xác nhận được trạng thái "
                     "trang upload (không chắc video đã lên lịch).")
            return bool(done_ui)

        end = time.time() + timeout
        attempt = 0
        while time.time() < end:
            self._check_stop()
            attempt += 1
            try:
                self.driver.get(self.CONTENT_URL)
            except Exception:
                time.sleep(3)
                continue
            time.sleep(7)
            body = self._norm_text(self._page_text())
            if key in body:
                self.log("  ✅ Xác minh: video đã xuất hiện trong danh sách 'Bài đăng' của TikTok Studio.")
                return True
            self.log(f"   … chưa thấy video trong danh sách (lần {attempt}) — thử lại...")
            time.sleep(4)

        shot = self._shot("verify_failed")
        self.log(f"  ❌ KHÔNG xác nhận được video đã lên TikTok (đã chụp ảnh: {shot or 'không'}). "
                 f"Kiểm tra thủ công tại trang 'Bài đăng'.")
        return False

    # ── nhạc trending + tắt tiếng gốc (TikTok Studio Editor) ──────
    def _editor_js(self, script, *args):
        """Chạy JS trong editor (thử lại 3 lần vì editor hay bận khi tải nhạc)."""
        for _ in range(3):
            try:
                return self.driver.execute_script(script, *args)
            except Exception:
                time.sleep(2)
        return None

    def _setup_trending_sound(self, exclude=None) -> bool:
        """
        Mở Editor TikTok → mở tab Âm thanh → chuyển sang tab YÊU THÍCH (EN: Favorites)
        → thêm MỘT BÀI NGẪU NHIÊN trong tab đó (bỏ qua các bài trong `exclude`)
        → tắt hẳn TIẾNG GỐC (kéo Âm lượng về min) → Lưu → về trang upload.
        Trả False nếu bất kỳ bước nào thất bại (fail sạch, không đăng sai nhạc).
        Giả định: đang ở trang upload, video đã xử lý xong.
        """
        from selenium.webdriver.common.actions.action_builder import ActionBuilder
        js = self._editor_js
        self._check_stop()

        # 1) mở Editor (nút này Selenium-click không tác dụng → dùng JS click)
        editor = False
        for _ in range(3):
            js("""const t=[...document.querySelectorAll('button,[role=button]')]
                .filter(b=>(b.offsetWidth||b.offsetHeight))
                .find(b=>/chỉnh sửa|edit/i.test((b.innerText||'').trim()));
                if(t){t.scrollIntoView({block:'center'});t.click();}""")
            for _ in range(20):
                time.sleep(1)
                ed = js("""if((document.body.innerText||'').includes('Phone mode'))return true;
                    return [...document.querySelectorAll('button,[role=button],div[role=button],li,div')]
                    .filter(e=>(e.offsetWidth||e.offsetHeight))
                    .some(e=>/^âm thanh$/i.test(((e.innerText||'').trim().split('\\n')[0]||''))
                    && e.getBoundingClientRect().x<100);""")
                if ed:
                    editor = True
                    break
            if editor:
                break
        if not editor:
            self.log("  ⚠️ Không mở được Editor 'Chỉnh sửa' để gắn nhạc.")
            self._shot("sound_no_editor")
            return False
        time.sleep(1.5)
        # đóng popup 'Đã hiểu' (chỉ hiện lần đầu)
        js("""const t=[...document.querySelectorAll('button')]
            .filter(b=>(b.offsetWidth||b.offsetHeight))
            .find(b=>/đã hiểu|da hieu/i.test((b.innerText||'').trim())); if(t)t.click();""")
        time.sleep(1)

        # 2) TẮT TIẾNG GỐC TRƯỚC (lúc này timeline chỉ có 1 track video
        # → click đâu cũng trúng, không sợ nhầm sang track nhạc)
        import re as _re
        # chờ video vào editor thật (track timeline phải có nội dung —
        # track xám trống = chưa vào, click không tác dụng).
        # Đếm element CON có kích thước trong track (không đoán thẻ gì).
        ready = False
        for _ in range(120):
            time.sleep(1)
            try:
                n = self.driver.execute_script(
                    "const vh=window.innerHeight;"
                    "const tracks=[...document.querySelectorAll('div')].filter(e=>{"
                    "const r=e.getBoundingClientRect();"
                    "return r.y>vh*0.55&&r.width>300&&r.height>20&&r.height<100"
                    "&&(e.offsetWidth||e.offsetHeight);});"
                    "let best=0;"
                    "for(const t of tracks){"
                    "const k=[...t.querySelectorAll('*')].filter(x=>{"
                    "const r=x.getBoundingClientRect();"
                    "return r.width>5&&r.height>5;}).length;"
                    "if(k>best)best=k;}"
                    "return best;")
            except Exception:
                n = 0
            if (n or 0) >= 10:
                ready = True
                break
        if not ready:
            self.log("  ⚠️ Timeline editor chưa tải xong video.")
            self._shot("sound_timeline_not_ready")
            return False
        # chờ preview load hình (preview trắng = click không ăn): poll tới khi
        # thấy preview ở trung tâm, tối đa ~30s thay vì ngủ cứng 30s
        for _ in range(15):
            self._check_stop()
            has_preview = js("""const W=window.innerWidth,H=window.innerHeight;
                return [...document.querySelectorAll('video,canvas')]
                    .some(e=>{const r=e.getBoundingClientRect();
                        return (e.offsetWidth||e.offsetHeight)
                            && r.x>W*0.25&&r.x<W*0.7&&r.y>H*0.08&&r.y<H*0.6
                            &&r.width>200&&r.height>200;});""")
            if has_preview:
                break
            time.sleep(2)
        muted = ""
        for att in range(1, 5):
            frac = (0.5, 0.25, 0.75, 0.4)[att - 1]
            # click VUNG PREVIEW (element lớn nhất ở trung tâm — preview render
            # bằng canvas, không phải thẻ video). Fallback: track timeline.
            pt = js("""const W=window.innerWidth,H=window.innerHeight;
                const c=[...document.querySelectorAll('video,canvas,div')]
                    .filter(e=>(e.offsetWidth||e.offsetHeight))
                    .map(e=>{const r=e.getBoundingClientRect();return {e,r};})
                    .filter(o=>o.r.x>W*0.25&&o.r.x<W*0.7&&o.r.y>H*0.08&&o.r.y<H*0.6
                        &&o.r.width>200&&o.r.height>200);
                if(c.length){
                    c.sort((a,b)=>b.r.width*b.r.height-a.r.width*a.r.height);
                    const r=c[0].r;
                    return {x:Math.round(r.x+r.width/2), y:Math.round(r.y+r.height/2)};
                }
                const FRAC=%s;
                const t=[...document.querySelectorAll('div')].filter(e=>{
                    const r=e.getBoundingClientRect();
                    return r.y>H*0.55&&r.width>300&&r.height>20&&r.height<90
                        &&(e.offsetWidth||e.offsetHeight);
                });
                if(!t.length)return null;
                t.sort((a,b)=>a.getBoundingClientRect().y-b.getBoundingClientRect().y);
                const r=t[0].getBoundingClientRect();
                return {x:Math.round(r.x+r.width*FRAC), y:Math.round(r.y+4)};""" % frac)
            if pt:
                try:
                    acts = ActionBuilder(self.driver)
                    acts.pointer_action.move_to_location(pt["x"], pt["y"])
                    acts.pointer_action.click()
                    acts.perform()
                    time.sleep(2)
                    # click lần 2 (lần 1 chỉ focus timeline, lần 2 mới chọn track)
                    acts = ActionBuilder(self.driver)
                    acts.pointer_action.move_to_location(pt["x"], pt["y"])
                    acts.pointer_action.click()
                    acts.perform()
                    time.sleep(3)
                except Exception:
                    pass
            else:
                self.log(f"   … lần {att}/4: không tìm thấy track video")
            # chờ panel Âm lượng hiện (TikTok render chậm) thay vì kiểm tra 1 lần
            drag = None
            for _ in range(8):
                drag = js("""const W=window.innerWidth;
                    const rows=[...document.querySelectorAll('div')].filter(e=>{
                        const r=e.getBoundingClientRect();
                        return r.x>W*0.6&&r.width>100&&r.height>10&&r.height<60&&(e.offsetWidth||e.offsetHeight)
                            &&/dB/.test(e.innerText||'');
                    });
                    if(!rows.length)return null;
                    rows.sort((a,b)=>a.getBoundingClientRect().y-b.getBoundingClientRect().y);
                    const r=rows[0].getBoundingClientRect();
                    return {left:Math.round(r.x+3), y:Math.round(r.y+r.height/2)};""")
                if drag:
                    break
                time.sleep(1)
            if drag:
                try:
                    # click đầu trái thanh slider (slider custom nhảy về điểm click)
                    acts = ActionBuilder(self.driver)
                    acts.pointer_action.move_to_location(drag["left"], drag["y"])
                    acts.pointer_action.click()
                    acts.perform()
                    time.sleep(3)
                except Exception:
                    pass
            else:
                self.log(f"   … lần {att}/4: không thấy slider Âm lượng")
            db = ""
            for _ in range(5):
                time.sleep(1)
                # verify bằng TỌA ĐỘ handle (đáng tin hơn đọc số dB):
                # handle về sát đầu trái thanh (<20px) = đã tắt tiếng
                pos = js("""const W=window.innerWidth;
                    const rows=[...document.querySelectorAll('div')].filter(e=>{
                        const r=e.getBoundingClientRect();
                        return r.x>W*0.6&&r.width>100&&r.height>10&&r.height<60
                            &&(e.offsetWidth||e.offsetHeight)&&/dB/.test(e.innerText||'');
                    });
                    if(!rows.length)return null;
                    rows.sort((a,b)=>a.getBoundingClientRect().y-b.getBoundingClientRect().y);
                    const r=rows[0].getBoundingClientRect();
                    const kids=[...rows[0].querySelectorAll('div')].filter(d=>{
                        const q=d.getBoundingClientRect();
                        return q.width>8&&q.width<28&&q.height>8&&q.height<28;});
                    if(!kids.length)return null;
                    const q=kids[0].getBoundingClientRect();
                    return {gap:Math.round(q.x-r.x)};
                """)
                if pos and pos.get("gap") is not None and pos["gap"] < 20:
                    muted = "tắt (handle về đầu trái)"
                    break
                db = js("""const W=window.innerWidth;
                    const t=[...document.querySelectorAll('div,span')]
                        .filter(e=>e.getBoundingClientRect().x>W*0.6&&(e.offsetWidth||e.offsetHeight))
                        .map(e=>(e.innerText||'').trim()).join(' ');
                    return t.slice(0,600);""") or ""
                nums = [int(x.group(1)) for x in _re.finditer(r"(-?\d+)\s*dB", db)]
                if nums and min(nums) <= -20:
                    muted = f"{min(nums)} dB"
                    break
            nums = [int(x.group(1)) for x in _re.finditer(r"(-?\d+)\s*dB", db)]
            if nums and min(nums) <= -20:
                muted = f"{min(nums)} dB"
                break
            self.log(f"   … chưa tắt được tiếng gốc (lần {att}/4) → thử lại")
        if not muted:
            self.log("  ⚠️ Không tắt được tiếng gốc sau 4 lần.")
            self._shot("sound_mute_failed")
            return False
        self.log(f"  🔇 Đã tắt tiếng gốc ({muted}).")

        # 3) mở tab Âm thanh (click ứng viên NHỎ nhất tới khi panel nhạc hiện —
        # vì nhiều element bọc nhau, click container không tác dụng)
        for _ in range(6):
            opened = bool(js("return [...document.querySelectorAll('input')].some(i=>"
                             "(i.offsetWidth||i.offsetHeight)"
                             " && (i.placeholder||'').includes('Tìm kiếm âm thanh'));"))
            if opened:
                break
            js("""const cs=[...document.querySelectorAll('button,[role=button],div[role=button],li,div')]
                .filter(e=>(e.offsetWidth||e.offsetHeight)
                && /^âm thanh$/i.test(((e.innerText||'').trim().split('\\n')[0]||''))
                && e.getBoundingClientRect().x<100 && !e.dataset.tried);
                cs.sort((a,b)=>(a.offsetWidth*a.offsetHeight)-(b.offsetWidth*b.offsetHeight));
                if(cs[0]){cs[0].dataset.tried='1';cs[0].click();}""")
            time.sleep(1.5)
        if not opened:
            self.log("  ⚠️ Không mở được tab 'Âm thanh' trong Editor.")
            self._shot("sound_no_panel")
            return False
        time.sleep(2)

        # 3b) chuyển sang tab "Yêu thích" (EN: "Favorites") — mặc định TikTok
        # mở tab "Đề xuất", nên phải bấm chọn tab Yêu thích trước khi lấy nhạc.
        fav_ok = False
        for _ in range(8):
            self._check_stop()
            st = js(r"""
                const norm = s => (s||'').replace(/\s+/g,' ').trim().toLowerCase();
                const isFav = t => /^(yêu thích|yeu thich|đã thích|favorites?|liked)(\s|$)/.test(t);
                const inp = [...document.querySelectorAll('input')]
                    .find(i => (i.offsetWidth||i.offsetHeight)
                        && (i.placeholder||'').includes('Tìm kiếm âm thanh'));
                let root = inp || document.body;
                for (let i=0; i<8 && root.parentElement; i++) {
                    root = root.parentElement;
                    if (root.querySelectorAll('button,[role=tab],[role=button]').length >= 2) break;
                }
                const cands = [...root.querySelectorAll('button,[role=tab],[role=button],li,div,span,a')]
                    .filter(e => (e.offsetWidth||e.offsetHeight))
                    .filter(e => isFav(norm(e.innerText)));
                if (!cands.length) return 'none';
                // tab thật là phần tử NHỎ nhất (tránh container bọc chứa cả danh sách)
                cands.sort((a,b)=>(a.offsetWidth*a.offsetHeight)-(b.offsetWidth*b.offsetHeight));
                const t = cands[0];
                if (t.getAttribute('aria-selected') === 'true') return 'selected';
                t.scrollIntoView({block:'center'});
                t.click();
                return 'clicked';
            """)
            if st == 'selected':
                fav_ok = True
                break
            if st == 'clicked':
                fav_ok = True
                time.sleep(2)
                break
            time.sleep(1)
        if not fav_ok:
            self.log("  ⚠️ Không tìm thấy tab 'Yêu thích' (Favorites) trong bảng âm thanh.")
            self._shot("sound_no_favorites")
            return False
        self.log("  ⭐ Đã chọn tab 'Yêu thích' (Favorites).")
        time.sleep(2)

        # 3c) chọn MỘT BÀI NGẪU NHIÊN trong tab Yêu thích — kể cả bài ở GIỮA/CUỐI:
        # TikTok chỉ render dần các hàng trong tầm nhìn, nên phải CUỘN hết danh sách
        # để nạp đủ, rồi dừng ở vị trí ngẫu nhiên trước khi bấm +.
        # Lưu ý: KHÔNG lọc theo toạ độ x>300 — trong panel còn nút tìm kiếm/lọc cũng
        # là nút tròn. Phải chọn nút + nằm trong HÀNG có tên bài + "mm:ss ·".
        scroll_pct = 0
        try:
            # tìm vùng danh sách cuộn được (xuất phát từ nút + của 1 hàng nhạc)
            info = js(r"""const DUR=/\d{2}:\d{2}\s*·/;
                const nameOf = b => {
                    let box=b.parentElement;
                    for(let i=0;i<8&&box;i++){
                        const t=(box.innerText||'').replace(/\s+/g,' ').trim();
                        if(DUR.test(t)) return t;
                        box=box.parentElement;
                    }
                    return '';
                };
                const row=[...document.querySelectorAll('button')]
                    .filter(b=>(b.offsetWidth||b.offsetHeight)
                        && (b.className||'').includes('shape-rounded') && nameOf(b))[0];
                if(!row) return null;
                let sc=row.parentElement;
                while(sc && sc!==document.body){
                    const st=getComputedStyle(sc);
                    if(sc.scrollHeight-sc.clientHeight>60
                        && /(auto|scroll)/.test(st.overflowY)) break;
                    sc=sc.parentElement;
                }
                if(!sc || sc===document.body) sc=null;
                window.__favSc = sc;
                return sc ? [sc.scrollHeight, sc.clientHeight] : null;""")
            if info:
                last_h = -1
                stable = 0
                # cuộn xuống đáy theo từng bước để TikTok nạp hết danh sách
                # (chỉ dừng khi chiều cao KHÔNG đổi 2 lần liên tiếp — tránh
                # dừng sớm lúc TikTok còn đang tải thêm bài)
                for _ in range(12):
                    self._check_stop()
                    hh = js("""if(!window.__favSc) return null;
                        window.__favSc.scrollTop = window.__favSc.scrollHeight;
                        return [window.__favSc.scrollHeight, window.__favSc.clientHeight];""")
                    time.sleep(1.0)
                    if not hh:
                        break
                    if hh[0] == last_h:
                        stable += 1
                        if stable >= 2:
                            break
                    else:
                        stable = 0
                    last_h = hh[0]
                # dừng ở vị trí NGẪU NHIÊN: đầu / giữa / cuối danh sách
                pos = js("""if(!window.__favSc) return null;
                    const m = window.__favSc.scrollHeight - window.__favSc.clientHeight;
                    const t = Math.floor(Math.random() * (m + 1));
                    window.__favSc.scrollTop = t;
                    return [m, t];""")
                if pos and pos[0] > 0:
                    scroll_pct = round(pos[1] * 100.0 / pos[0])
                time.sleep(1.2)
        except Exception:
            pass

        song = ""
        total = 0
        idx = 0
        # các bài KHÔNG được chọn lại (đã thử ở lần trước / video trước)
        tried = list(exclude or [])
        last_name = getattr(self, "_last_sound_name", "")
        if last_name and last_name not in tried:
            tried.append(last_name)
        for _ in range(10):
            self._check_stop()
            res = js(r"""const DUR=/\d{2}:\d{2}\s*·/;
                const nameOf = b => {
                    let box=b.parentElement;
                    for(let i=0;i<8&&box;i++){
                        const t=(box.innerText||'').replace(/\s+/g,' ').trim();
                        if(DUR.test(t)) return t;
                        box=box.parentElement;
                    }
                    return '';
                };
                const list=[...document.querySelectorAll('button')]
                    .filter(b=>(b.offsetWidth||b.offsetHeight)
                        && (b.className||'').includes('shape-rounded'))
                    .map(b=>({b:b, name:nameOf(b)}))
                    .filter(o=>o.name);
                if(!list.length) return '';
                const tried = arguments[0] || [];
                let pool = list.filter(o => tried.indexOf(o.name) < 0);
                if(!pool.length) pool = list;   // đã thử hết → cho phép lặp lại
                const pick = pool[Math.floor(Math.random()*pool.length)];
                pick.b.click();
                return [list.length, list.indexOf(pick), pick.name];""", tried)
            if res and len(res) >= 3 and res[2]:
                total, idx, song = int(res[0]), int(res[1]), res[2]
                break
            time.sleep(1.5)
        if not song:
            self.log("  ⚠️ Không bấm được nút + thêm nhạc trong tab Yêu thích.")
            self._shot("sound_no_add")
            return False
        # tên bài = phần trước "mm:ss ·" (bỏ thời lượng/artist) để kiểm tra timeline
        title = _re.split(r"\s*\d{2}:\d{2}\s*·", song)[0].strip() or song[:40]
        self._last_sound_name = song
        self._last_sound_title = title
        self.log(f"  🎲 Chọn ngẫu nhiên bài {idx+1}/{total} trong tab Yêu thích"
                 f" (vị trí cuộn {scroll_pct}%): '{title[:50]}'")
        # chờ track nhạc vào timeline (nhãn track KHÔNG chứa "mm:ss ·",
        # khác với hàng trong danh sách nhạc → dùng để phân biệt)
        added = False
        key = title[:12]
        for _ in range(15):
            time.sleep(1)
            hit = js("""const key=arguments[0];
                return [...document.querySelectorAll('div,span')]
                    .filter(e=>(e.offsetWidth||e.offsetHeight))
                    .some(e=>{
                        const t=(e.innerText||'').replace(/\\s+/g,' ').trim();
                        return t.includes(key) && t.indexOf('·')<0;
                    });""", key)
            if hit:
                added = True
                break
        if not added:
            self.log("  ⚠️ Nhạc chưa vào timeline sau khi bấm +.")
            self._shot("sound_not_added")
            return False
        self.log("  ✅ Nhạc Yêu thích đã vào timeline.")

        # 5) Lưu editor → chờ về trang upload
        js("""const t=[...document.querySelectorAll('button')]
            .filter(b=>(b.offsetWidth||b.offsetHeight))
            .find(b=>(b.innerText||'').trim()==='Lưu');
            if(t)t.click();""")
        for _ in range(40):
            time.sleep(1)
            try:
                back = self.driver.execute_script(
                    "return !!document.querySelector('div[data-e2e=\"anchor_container\"]');")
            except Exception:
                back = False
            if back:
                break
        if not back:
            self.log("  ⚠️ Lưu editor xong nhưng không về trang upload.")
            self._shot("sound_no_back")
            return False
        self.log("  ✅ Đã gắn nhạc Yêu thích + tắt tiếng gốc, quay lại form đăng.")
        return True

    # ── luồng chính cho 1 video ─────────────────────────────────────
    # CHỈ thử lại khi lỗi thực sự liên quan tới NHẠC. Lỗi sản phẩm thuần
    # (không tìm thấy SP, chưa xác minh...) mà tải lại video nhiều lần chỉ
    # làm video bị tải lặp vô ích → dừng dòng đó luôn.
    _PRODUCT_RETRY_WITH_OTHER_SOUND = {"music_blocked"}

    # mẫu thông báo "nhạc/âm thanh không dùng được cho video gắn sản phẩm" (VN/EN)
    _MUSIC_BLOCK_PATTERNS = [
        r"âm thanh[^.\n]{0,80}(không|chặn|vi phạm|bị khóa|bị khoá)",
        r"(không|không thể|không được|bị chặn)[^.\n]{0,60}âm thanh",
        r"nhạc[^.\n]{0,60}(không được phép|không hợp lệ|bị chặn|vi phạm)",
        r"(không thể|không được|chặn)[^.\n]{0,40}(gắn|thêm|đính kèm)[^.\n]{0,30}"
        r"(sản phẩm|giỏ hàng|liên kết)",
        r"(sản phẩm|giỏ hàng)[^.\n]{0,40}(không thể|không được)[^.\n]{0,30}"
        r"(âm thanh|nhạc)",
        r"sound[^.\n]{0,80}(not allowed|not available|cannot|can't|blocked|"
        r"restricted|unavailable)",
        r"(cannot|can't|not allowed|unable)[^.\n]{0,60}sound",
        r"commercial[^.\n]{0,40}(not|unavailable|restricted)",
    ]

    def _page_has_music_cart_warning(self) -> bool:
        """True nếu trang đang hiện thông báo nhạc/âm thanh không hợp lệ với giỏ hàng."""
        try:
            text = self.driver.execute_script(
                "return (document.body.innerText||'').slice(0,20000);") or ""
        except Exception:
            return False
        t = re.sub(r"\s+", " ", text).lower()
        for p in self._MUSIC_BLOCK_PATTERNS:
            if re.search(p, t):
                return True
        return False

    def upload_video(self, video_path: str, caption: str = "", hashtags: str = "",
                     schedule_date: str = "", schedule_time: str = "",
                     product_link: str = "", product_title: str = "",
                     product_name: str = "",
                     add_trending_sound: bool = False,
                     dry_run: bool = False) -> bool:
        """
        Upload 1 video. Trả về True nếu thành công.
        schedule_date dạng dd/mm/yyyy, schedule_time dạng HH:MM.
        product_name: tên ngắn hiển thị trên giỏ hàng (cart_name) — nếu trống thì
        dùng tiêu đề sản phẩm của shop.
        add_trending_sound: mở Editor gắn nhạc tab Yêu thích + tắt tiếng gốc
        (thất bại → DỪNG video đó, không đăng sai nhạc).
        dry_run: đi hết các bước (upload/xử lý/nhạc/caption/giỏ/hẹn giờ) nhưng
        KHÔNG bấm nút Đăng — form nháp bị hủy, không tạo bài đăng nào.
        """
        self._check_stop()
        if self.driver is None:
            raise UploadError("Chrome chưa được mở (gọi start() trước)")

        self.driver.get(self.UPLOAD_URL)
        time.sleep(3)

        self._select_file(video_path)
        self._wait_until_processed()

        # 0-1) nhạc + caption + giỏ hàng, có THỬ LẠI khi nhạc chặn giỏ hàng.
        # TikTok có bài nhạc không cho gắn sản phẩm → phải tải lại video và chọn
        # bài nhạc KHÁC rồi gắn lại. Tối đa 3 lần (chỉ khi có SP + bật nhạc).
        has_product = bool((product_link or "").strip() or (product_title or "").strip())
        max_attempts = 3 if (add_trending_sound and has_product) else 1
        used_songs = set()
        attached = False

        for attempt in range(1, max_attempts + 1):
            if attempt > 1:
                self.log(f"  🔁 Thử lại với bài nhạc khác ({attempt}/{max_attempts}) — "
                         f"tải lại video để form sạch…")
                self.driver.get(self.UPLOAD_URL)
                time.sleep(3)
                self._select_file(video_path)
                self._wait_until_processed()

            # 0) nhạc tab Yêu thích + tắt tiếng gốc (làm TRƯỚC khi điền caption/giỏ
            # hàng vì Editor Lưu xong quay lại form — điền sau cho chắc không mất)
            if add_trending_sound:
                if not self._setup_trending_sound(exclude=used_songs):
                    raise UploadError(
                        "Không gắn được nhạc Yêu thích/tắt tiếng gốc — DỪNG để tránh "
                        "đăng video sai âm thanh (xem ảnh trong logs/screenshots).")
                if getattr(self, "_last_sound_name", ""):
                    used_songs.add(self._last_sound_name)

            self._fill_caption(caption, hashtags)

            # 1) gắn sản phẩm — có link/tên mà gắn thất bại → thử nhạc khác,
            # hết lượt vẫn lỗi thì DỪNG dòng này (tránh đăng thiếu giỏ hàng)
            try:
                attached = self._attach_product(product_link, product_title, product_name)
            finally:
                # chắc chắn không còn modal nào che form hẹn giờ
                self._close_modals()

            if attached or not has_product:
                break

            # gắn thất bại → kiểm tra có phải do NHẠC không
            music_warn = add_trending_sound and self._page_has_music_cart_warning()
            if music_warn:
                self._product_error = "music_blocked"
                self.log("  ⚠️ TikTok báo nhạc này không hợp lệ cho video gắn sản phẩm.")
            err = getattr(self, "_product_error", "")
            if (attempt < max_attempts
                    and (music_warn or err in self._PRODUCT_RETRY_WITH_OTHER_SOUND)):
                self.log(f"  🔁 Lỗi giỏ hàng ({err or 'không rõ'}) → đổi bài nhạc rồi gắn lại.")
                continue
            raise UploadError(
                "Không gắn được sản phẩm vào video — BỎ QUA dòng này để tránh "
                "đăng thiếu giỏ hàng (xem ảnh trong logs/screenshots).")

        if has_product and not attached:
            raise UploadError(
                "Không gắn được sản phẩm vào video — BỎ QUA dòng này để tránh "
                "đăng thiếu giỏ hàng (xem ảnh trong logs/screenshots).")

        # 2) hẹn giờ — nếu YÊU CẦU hẹn giờ mà không đặt được → DỪNG, tránh đăng sai giờ
        if schedule_date and schedule_time:
            if not self._set_schedule(schedule_date, schedule_time):
                raise UploadError(
                    f"Không hẹn giờ được {schedule_date} {schedule_time} — DỪNG để tránh "
                    f"đăng sai thời điểm (xem ảnh trong logs/screenshots).")
        else:
            self.log("  ⚠️ Không có ngày/giờ hẹn đăng → sẽ đăng ngay lập tức.")

        # đoạn mô tả THẬT trên form (nguồn đối chiếu xác minh)
        try:
            verify = self.driver.execute_script(
                "const e=document.querySelector('div[contenteditable=\"true\"]');"
                "return e ? (e.innerText||'').trim() : '';") or ""
        except Exception:
            verify = ""
        verify = verify or (caption or "").strip() or (product_title or "").strip()

        if dry_run:
            self.log("  🧪 TEST KHÔ: mọi bước OK — BỎ QUA nút Đăng, hủy form nháp.")
            try:
                self.driver.get(self.UPLOAD_URL)  # tải lại trang = hủy nháp, không tạo bài
                time.sleep(3)
            except Exception:
                pass
            return True

        return self._submit(verify_text=verify[:60])

    # ── đăng song song nhiều tab (THÍ ĐIỂM) ──────────────────────────
    def _switch_tab(self, handle: str):
        try:
            self.driver.switch_to.window(handle)
        except Exception as e:
            raise UploadError(f"Không chuyển được sang tab: {e}")

    def _close_tab(self, handle: str, main_handle: str):
        try:
            self._switch_tab(handle)
            self.driver.close()
        except Exception:
            pass
        try:
            self.driver.switch_to.window(main_handle)
        except Exception:
            pass

    def upload_batch_parallel(self, items: list, max_tabs: int = 3,
                              process_timeout: int = 900) -> list:
        """
        Đăng song song tối đa `max_tabs` video bằng nhiều tab trong cùng Chrome profile.
        items: list dict {"video_path", "caption", "hashtags", "schedule_date",
               "schedule_time", "product_link", "product_title",
               "add_trending_sound", "label"}.
        Trả về list bool cùng thứ tự items.
        Cách chạy theo từng cụm N tab: mở N tab → chọn file từng tab → chờ TikTok
        xử lý CHỒNG nhau (poll xoay vòng — đây là khoảng tiết kiệm được) → hoàn
        thiện từng tab (nhạc/caption/giỏ/hẹn giờ/đăng/xác minh).
        LƯU Ý: các tab chung 1 session; nếu TikTok đá form ở tab nền thì tab đó
        fail riêng, các tab còn lại vẫn chạy tiếp.
        """
        self._check_stop()
        if self.driver is None:
            raise UploadError("Chrome chưa được mở (gọi start() trước)")
        if not items:
            return []

        try:
            main_handle = self.driver.current_window_handle
        except Exception:
            main_handle = None

        results: list = [False] * len(items)

        for chunk_start in range(0, len(items), max_tabs):
            self._check_stop()
            chunk = items[chunk_start:chunk_start + max_tabs]
            self.log(f"🗂️ Cụm {chunk_start // max_tabs + 1}: mở {len(chunk)} tab song song...")

            # 1) mở tab + chọn file từng tab
            active: list = []  # (global_idx, handle, item)
            for j, it in enumerate(chunk):
                gidx = chunk_start + j
                label = it.get("label", f"#{gidx + 1}")
                try:
                    self.driver.switch_to.new_window("tab")
                    handle = self.driver.current_window_handle
                except Exception as e:
                    self.log(f"  ❌ [{label}] Không mở được tab mới: {e}")
                    continue
                try:
                    self.driver.get(self.UPLOAD_URL)
                    time.sleep(3)
                    self._select_file(it["video_path"])
                    active.append((gidx, handle, it))
                    self.log(f"  📤 [{label}] đã chọn file, TikTok bắt đầu xử lý...")
                except UploadError as e:
                    self.log(f"  ❌ [{label}] {e}")
                    if main_handle:
                        self._close_tab(handle, main_handle)
                except Exception as e:
                    self.log(f"  ❌ [{label}] Lỗi chọn file: {e}")
                    if main_handle:
                        self._close_tab(handle, main_handle)

            # 2) chờ xử lý CHỒNG nhau: poll xoay vòng các tab
            pending = list(active)
            end = time.time() + process_timeout
            last_log = 0.0
            while pending and time.time() < end:
                self._check_stop()
                for entry in list(pending):
                    gidx, handle, it = entry
                    label = it.get("label", f"#{gidx + 1}")
                    try:
                        self._switch_tab(handle)
                    except UploadError:
                        pending.remove(entry)
                        continue
                    try:
                        if self._is_upload_ready():
                            self.log(f"  ✅ [{label}] TikTok xử lý xong.")
                            pending.remove(entry)
                    except Exception:
                        pass
                if pending and time.time() - last_log > 30:
                    last_log = time.time()
                    self.log(f"   … còn {len(pending)} tab đang chờ TikTok xử lý...")
                if pending:
                    time.sleep(3)
            for gidx, handle, it in pending:  # quá hạn → fail riêng tab đó
                label = it.get("label", f"#{gidx + 1}")
                self.log(f"  ❌ [{label}] Video không xử lý xong trong {process_timeout}s.")
                try:
                    self._switch_tab(handle)
                    self._shot(f"parallel_timeout_{gidx}")
                except Exception:
                    pass
            ready = [e for e in active if e not in pending]
            for gidx, handle, it in pending:
                if main_handle:
                    self._close_tab(handle, main_handle)

            # 3) hoàn thiện từng tab (tuần tự — driver chỉ thao tác 1 tab tại 1 thời điểm)
            for gidx, handle, it in ready:
                label = it.get("label", f"#{gidx + 1}")
                try:
                    self._check_stop()
                    self._switch_tab(handle)

                    if it.get("add_trending_sound"):
                        if not self._setup_trending_sound():
                            raise UploadError("Không gắn được nhạc Yêu thích/tắt tiếng gốc.")

                    self._fill_caption(it.get("caption", ""), it.get("hashtags", ""))

                    try:
                        self._attach_product(it.get("product_link", ""),
                                             it.get("product_title", ""),
                                             it.get("product_name", ""))
                    finally:
                        self._close_modals()

                    if it.get("schedule_date") and it.get("schedule_time"):
                        if not self._set_schedule(it["schedule_date"], it["schedule_time"]):
                            raise UploadError(
                                f"Không hẹn giờ được {it['schedule_date']} "
                                f"{it['schedule_time']}.")
                    else:
                        self.log("  ⚠️ Không có ngày/giờ hẹn đăng → sẽ đăng ngay lập tức.")

                    try:
                        verify = self.driver.execute_script(
                            "const e=document.querySelector('div[contenteditable=\"true\"]');"
                            "return e ? (e.innerText||'').trim() : '';") or ""
                    except Exception:
                        verify = ""
                    verify = (verify or (it.get("caption") or "").strip()
                              or (it.get("product_title") or "").strip())
                    results[gidx] = bool(self._submit(verify_text=verify[:60]))
                    if results[gidx]:
                        self.log(f"  ✅ [{label}] lên lịch THÀNH CÔNG!")
                    else:
                        self.log(f"  ⚠️ [{label}] chưa nhận được xác nhận từ TikTok.")
                except UploadError as e:
                    if str(e) == "Người dùng đã dừng tiến trình":
                        try:
                            if main_handle:
                                self._close_tab(handle, main_handle)
                        except Exception:
                            pass
                        raise
                    self.log(f"  ❌ [{label}] {e}")
                    try:
                        self._switch_tab(handle)
                        self._shot(f"parallel_error_{gidx}")
                    except Exception:
                        pass
                except Exception as e:
                    self.log(f"  ❌ [{label}] Lỗi hệ thống: {e}")
                finally:
                    try:
                        if main_handle and handle != main_handle:
                            self._close_tab(handle, main_handle)
                    except Exception:
                        pass

            try:
                if main_handle:
                    self.driver.switch_to.window(main_handle)
            except Exception:
                pass

        return results

    def quit(self):
        if self.driver is not None:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None
            self.log("🛑 Đã đóng cửa sổ Chrome.")
            # chắc chắn không còn Chrome treo giữ profile cho lần chạy sau
            self._kill_profile_processes()
    