# Application Stylesheet (QSS) for TikTok Auto Scheduler

QSS_STYLE = """
QMainWindow {
    background-color: #f8fafc;
    font-family: 'Segoe UI', Arial, sans-serif;
}

/* Sidebar Styles */
QWidget#sidebar {
    background-color: #ffffff;
    border-right: 1px solid #e2e8f0;
}

QLabel#sidebar_title {
    font-size: 18px;
    font-weight: bold;
    color: #0f172a;
}

QLabel#sidebar_subtitle {
    font-size: 12px;
    color: #64748b;
}

QLabel#version_tag {
    font-size: 11px;
    font-weight: bold;
    color: #7c3aed;
}

QPushButton.nav_btn {
    text-align: left;
    padding: 10px 16px;
    font-size: 13px;
    font-weight: 500;
    color: #475569;
    background-color: transparent;
    border: none;
    border-radius: 8px;
    margin: 2px 8px;
}

QPushButton.nav_btn:hover {
    background-color: #f1f5f9;
    color: #1e293b;
}

QPushButton.nav_btn:checked, QPushButton.nav_btn[active="true"] {
    background-color: #2563eb;
    color: #ffffff;
    font-weight: bold;
}

/* Top Cards */
QFrame.stat_card {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 8px 12px;
}

QLabel.stat_title {
    font-size: 11px;
    color: #64748b;
    font-weight: 600;
}

/* Action Buttons */
QPushButton.primary_btn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8b5cf6, stop:1 #6d28d9);
    color: white;
    font-weight: bold;
    font-size: 14px;
    border-radius: 8px;
    padding: 10px 20px;
    border: none;
}

QPushButton.primary_btn:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7c3aed, stop:1 #5b21b6);
}

QPushButton.blue_btn {
    background-color: #2563eb;
    color: white;
    font-weight: bold;
    font-size: 12px;
    border-radius: 6px;
    padding: 6px 14px;
    border: none;
}

QPushButton.blue_btn:hover {
    background-color: #1d4ed8;
}

QPushButton.ai_gradient_btn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7c3aed, stop:1 #4f46e5);
    color: white;
    font-weight: bold;
    font-size: 13px;
    border-radius: 6px;
    padding: 8px 16px;
    border: none;
}

QPushButton.ai_gradient_btn:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6d28d9, stop:1 #4338ca);
}

QPushButton.secondary_btn {
    background-color: #f1f5f9;
    color: #334155;
    font-weight: 600;
    font-size: 12px;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px 12px;
}

QPushButton.secondary_btn:hover {
    background-color: #e2e8f0;
    color: #0f172a;
}

QPushButton.danger_btn {
    background-color: #fef2f2;
    color: #ef4444;
    font-weight: 600;
    font-size: 12px;
    border: 1px solid #fca5a5;
    border-radius: 6px;
    padding: 6px 12px;
}

QPushButton.danger_btn:hover {
    background-color: #fee2e2;
    color: #dc2626;
}

/* Quick schedule buttons */
QPushButton.quick_slot_btn {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    color: #334155;
    padding: 4px 8px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton.quick_slot_btn:hover {
    border-color: #2563eb;
    color: #2563eb;
    background-color: #eff6ff;
}

/* Tab widget styling */
QTabWidget::pane {
    border: 1px solid #e2e8f0;
    background: #ffffff;
    border-radius: 8px;
}

QTabBar::tab {
    background: #f1f5f9;
    border: 1px solid #cbd5e1;
    padding: 6px 16px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
    color: #475569;
}

QTabBar::tab:selected {
    background: #2563eb;
    color: #ffffff;
    border-color: #2563eb;
}

/* Table Styling */
QTableWidget {
    background-color: #ffffff;
    gridline-color: #e2e8f0;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    selection-background-color: #dbeafe;
    selection-color: #1e3a8a;
    font-size: 12px;
}

QHeaderView::section {
    background-color: #eff6ff;
    color: #1e40af;
    font-weight: bold;
    font-size: 12px;
    border: 1px solid #e2e8f0;
    padding: 6px;
}

/* Text Inputs & Comboboxes */
QLineEdit, QComboBox, QSpinBox, QDateEdit {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 12px;
    color: #0f172a;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #2563eb;
}

/* Console Log Box */
QTextEdit#log_console {
    background-color: #0f172a;
    color: #38bdf8;
    font-family: 'Consolas', 'Courier New', monospace;
    font-size: 12px;
    border-radius: 8px;
    padding: 8px;
    border: 1px solid #1e293b;
}

/* Banner Box */
QFrame.ai_banner {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 10px;
}
"""
