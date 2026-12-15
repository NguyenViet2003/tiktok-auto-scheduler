from __future__ import annotations
import os
import traceback
from datetime import datetime

from PySide6.QtCore import QThread, Signal

from core.config_manager import BASE_DIR
from core.gemini_service import resolve_video_path
from core.tiktok_uploader import TikTokUploader, UploadError


def _normalize_date(publish_date: str) -> str:
    """Đưa ngày đăng về định dạng dd/mm/yyyy; mặc định là hôm nay."""
    publish_date = (publish_date or "").strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            d = datetime.strptime(publish_date, fmt)
            today = datetime.now().date()
            if d.date() < today:
                # hẹn giờ quá khứ → TikTok sẽ từ chối, dùng hôm nay
                return today.strftime("%d/%m/%Y")
            return d.strftime("%d/%m/%Y")
        except ValueError:
            continue
    return datetime.now().strftime("%d/%m/%Y")


class UploadWorker(QThread):
    """Chạy THẬT: mở Chrome (profile riêng từng TK) và upload lên TikTok Creator Center."""

    progress_signal = Signal(str)              # log message
    account_finished_signal = Signal(str)      # alias khi xong 1 tài khoản
    all_finished_signal = Signal()             # khi kết thúc cả lượt chạy

    def __init__(self, accounts_data: list, target_account_id: str | None = None,
                 test_mode: bool = False, publish_date: str = "",
                 login_timeout: int = 300, add_trending_sound: bool = False,
                 parallel_tabs: int = 1, dry_run: bool = False):
        super().__init__()
        self.accounts_data = accounts_data
        self.target_account_id = target_account_id
        self.test_mode = test_mode
        self.publish_date = publish_date
        self.login_timeout = login_timeout
        self.add_trending_sound = add_trending_sound
        # Số tab song song khi đăng nhiều video 1 tài khoản (1 = tuần tự như cũ)
        self.parallel_tabs = max(1, int(parallel_tabs or 1))
        # dry_run: đi hết các bước nhưng KHÔNG bấm Đăng (không tạo bài nào)
        self.dry_run = bool(dry_run)
        self.is_running = True
        self.uploader: TikTokUploader | None = None

    def stop(self):
        """Yêu cầu dừng: các vòng l chờ sẽ thoát ngay sau bước hiện tại."""
        self.is_running = False

    # ── tiện ích log ────────────────────────────────────────────────
    def _log(self, msg: str):
        self.progress_signal.emit(msg)

    def run(self):
        self._log("🚀 [Hệ thống] Khởi tạo quy trình đăng video TikTok TỰ ĐỘNG (mở Chrome thật)...")

        if self.target_account_id:
            active = [a for a in self.accounts_data if a.get("id") == self.target_account_id]
        else:
            active = [a for a in self.accounts_data if a.get("enabled", True)]

        if not active:
            self._log("⚠️ Không có tài khoản nào được bật để chạy!")
            self.all_finished_signal.emit()
            return

        date_str = _normalize_date(self.publish_date)
        self._log(f"📅 Ngày hẹn đăng áp dụng: {date_str}"
                  + ("  (chế độ TEST: chỉ 1 video đầu tiên)" if self.test_mode else "")
                  + ("  🧪 TEST KHÔ: không bấm Đăng" if self.dry_run else "")
                  + ("  🎵 + nhạc Yêu thích & tắt tiếng gốc" if self.add_trending_sound else ""))

        for acc in active:
            if not self.is_running:
                break

            alias = acc.get("alias", "Tài khoản")
            folder = acc.get("folder", "")
            rows = acc.get("rows", [])

            self._log("--------------------------------------------------")
            self._log(f"📌 [Bắt đầu] Tài khoản: {alias} | Thư mục video: '{folder}'")

            valid_rows = [r for r in rows if r.get("video") or r.get("link") or r.get("title")]
            if self.test_mode:
                valid_rows = valid_rows[:1]

            if not valid_rows:
                self._log(f"⚠️ Tài khoản {alias} không có thông tin video nào để tải lên!")
                continue

            profile_dir = os.path.join(BASE_DIR, "chrome_profiles",
                                       str(acc.get("id", "acc_default")))
            shot_dir = os.path.join(BASE_DIR, "logs", "screenshots")

            uploader = TikTokUploader(
                profile_dir,
                log=self._log,
                should_stop=lambda: not self.is_running,
                screenshot_dir=shot_dir,
            )
            self.uploader = uploader

            ok_count = 0
            fail_count = 0

            try:
                uploader.start()
                uploader.ensure_logged_in(self.login_timeout)

                if self.parallel_tabs > 1 and not self.test_mode and not self.dry_run:
                    self._log(f"🗂️ [{alias}] Chế độ {self.parallel_tabs} tab song song.")
                    ok_count, fail_count = self._run_parallel(
                        uploader, alias, folder, valid_rows, date_str)
                else:
                    ok_count, fail_count = self._run_sequential(
                        uploader, alias, folder, valid_rows, date_str)

                if not self.is_running:
                    self._log(f"⛔ [Dừng] Đã dừng tài khoản {alias} theo yêu cầu.")

            except UploadError as e:
                self._log(f"❌ [{alias}] {e}")
            except Exception as e:
                self._log(f"❌ [{alias}] Lỗi không mong muốn: {e}")
                self._log(traceback.format_exc(limit=3))
            finally:
                try:
                    uploader.quit()
                except Exception:
                    pass
                self.uploader = None

            self._log(f"✅ [Hoàn tất] {alias}: {ok_count} video thành công, {fail_count} lỗi.")
            self.account_finished_signal.emit(alias)

        self._log("🎉 [Tổng kết] Đã kết thúc quy trình đăng video!")
        self.all_finished_signal.emit()

    # ── đăng tuần tự 1 tab (ổn định, dùng cho TEST) ──────────────────
    def _run_sequential(self, uploader, alias: str, folder: str,
                        valid_rows: list, date_str: str) -> tuple:
        ok_count = 0
        fail_count = 0
        for row in valid_rows:
            if not self.is_running:
                break
            idx = row.get("idx", "01")
            post_time = row.get("time", "08:00")
            video_path = resolve_video_path(folder, row.get("video", f"{idx}.*"),
                                             slot_index=int(idx) - 1 if idx.isdigit() else 0)
            cart_name = row.get("cart_name", "")
            title = row.get("title", "")
            link = row.get("link", "")

            self._log(f"  ⏳ [{alias}] Video #{idx} | hẹn đăng {date_str} {post_time}")

            if not video_path:
                self._log(f"  ❌ [{alias}] Không tìm thấy file video cho dòng #{idx} "
                          f"(mẫu '{row.get('video', '')}' trong '{folder}') — BỎ QUA.")
                fail_count += 1
                continue

            self._log(f"  🎬 [{alias}] File: {os.path.basename(video_path)}")
            if cart_name:
                self._log(f"  🛒 [{alias}] Gắn sản phẩm: '{cart_name}'")

            try:
                success = uploader.upload_video(
                    video_path=video_path,
                    caption=row.get("caption", ""),
                    hashtags=row.get("hashtag", ""),
                    schedule_date=date_str,
                    schedule_time=post_time,
                    product_link=link,
                    product_title=title or cart_name,
                    product_name=cart_name,
                    add_trending_sound=self.add_trending_sound,
                    dry_run=self.dry_run,
                )
            except UploadError as e:
                fail_count += 1
                if str(e) == "Người dùng đã dừng tiến trình":
                    self._log(f"  ⛔ [{alias}] Đã dừng theo yêu cầu.")
                    break
                shot = uploader._shot(f"error_{idx}")
                self._log(f"  ❌ [{alias}] Lỗi video #{idx}: {e}")
                if shot:
                    self._log(f"     📸 Ảnh chụp lỗi: {shot}")
                continue
            except Exception as e:  # lỗi không lường trước → vẫn chạy tiếp
                fail_count += 1
                shot = uploader._shot(f"error_{idx}")
                self._log(f"  ❌ [{alias}] Lỗi hệ thống video #{idx}: {e}")
                if shot:
                    self._log(f"     📸 Ảnh chụp lỗi: {shot}")
                self._log(traceback.format_exc(limit=2))
                continue

            if success:
                ok_count += 1
                self._log(f"  ✅ [{alias}] Video #{idx} đã lên lịch {date_str} {post_time} THÀNH CÔNG!")
            else:
                fail_count += 1
                self._log(f"  ⚠️ [{alias}] Video #{idx}: chưa nhận được xác nhận từ TikTok — hãy kiểm tra ảnh chụp.")
            self._log("  ------------------------------------------------")
        return ok_count, fail_count

    # ── đăng song song N tab (THÍ ĐIỂM) ──────────────────────────────
    def _run_parallel(self, uploader, alias: str, folder: str,
                      valid_rows: list, date_str: str) -> tuple:
        items = []
        fail_count = 0
        for row in valid_rows:
            if not self.is_running:
                break
            idx = row.get("idx", "01")
            post_time = row.get("time", "08:00")
            video_path = resolve_video_path(folder, row.get("video", f"{idx}.*"),
                                             slot_index=int(idx) - 1 if idx.isdigit() else 0)
            if not video_path:
                self._log(f"  ❌ [{alias}] Không tìm thấy file video cho dòng #{idx} "
                          f"(mẫu '{row.get('video', '')}' trong '{folder}') — BỎ QUA.")
                fail_count += 1
                continue
            cart_name = row.get("cart_name", "")
            self._log(f"  🎬 [{alias}] File: {os.path.basename(video_path)}")
            if cart_name:
                self._log(f"  🛒 [{alias}] Gắn sản phẩm: '{cart_name}'")
            items.append({
                "label": f"{alias} #{idx} ({post_time})",
                "video_path": video_path,
                "caption": row.get("caption", ""),
                "hashtags": row.get("hashtag", ""),
                "schedule_date": date_str,
                "schedule_time": post_time,
                "product_link": row.get("link", ""),
                "product_title": row.get("title", "") or cart_name,
                "product_name": cart_name,
                "add_trending_sound": self.add_trending_sound,
            })
        if not items:
            return 0, fail_count
        try:
            results = uploader.upload_batch_parallel(items, max_tabs=self.parallel_tabs)
        except UploadError as e:
            if str(e) == "Người dùng đã dừng tiến trình":
                self._log(f"  ⛔ [{alias}] Đã dừng theo yêu cầu.")
            else:
                self._log(f"❌ [{alias}] {e}")
            return 0, fail_count + len(items)
        ok_count = sum(1 for r in results if r)
        fail_count += sum(1 for r in results if not r)
        return ok_count, fail_count
