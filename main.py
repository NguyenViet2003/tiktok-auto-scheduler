from __future__ import annotations
import sys
import os
import io
import traceback

# Ensure current script/exe directory is at the front of sys.path
SCRIPT_DIR = (
    os.path.dirname(os.path.abspath(sys.executable))
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

# Force UTF-8 encoding on Windows standard streams
if sys.platform == "win32":
    if hasattr(sys.stdout, 'buffer'):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'buffer'):
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt
from ui.main_window import MainWindow

def exception_hook(exctype, value, tb):
    """Global exception handler to capture unhandled errors."""
    err_text = "".join(traceback.format_exception(exctype, value, tb))
    print(f"Unhandled exception:\n{err_text}", file=sys.stderr)
    try:
        QMessageBox.critical(None, "Lỗi ứng dụng", f"Đã xảy ra lỗi không mong muốn:\n{value}")
    except Exception:
        pass

def main():
    sys.excepthook = exception_hook

    # High DPI Scaling for crisp UI on Windows displays
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    
    window = MainWindow()
    window.show()
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
