"""
History Page - Shows list of previously processed videos.
Stores history in a JSON file for persistence across sessions.
"""

import os
import json
from datetime import datetime
from typing import List, Dict
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QMessageBox
)
from PyQt6.QtCore import Qt

from gui.styles.theme import Colors, Fonts, Sizes


# History file location
HISTORY_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY_FILE = os.path.join(HISTORY_DIR, "history.json")


def load_history() -> List[Dict]:
    """Load processing history from JSON file."""
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []


def save_history(history: List[Dict]):
    """Save processing history to JSON file."""
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error saving history: {e}")


def add_history_entry(input_path: str, output_path: str, status: str = "success"):
    """Add a new entry to the processing history."""
    history = load_history()
    history.insert(0, {
        "input": input_path,
        "output": output_path,
        "status": status,
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "input_name": os.path.basename(input_path),
        "output_name": os.path.basename(output_path),
    })
    # Keep last 100 entries
    history = history[:100]
    save_history(history)


class HistoryPage(QWidget):
    """
    History page displaying previously processed videos in a table.
    Supports opening output files and clearing history.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        """Build the history page layout."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        # Header
        header = QHBoxLayout()

        title = QLabel("Lịch Sử")
        title.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: {Fonts.SIZE_XXL}px; "
            f"font-weight: 700; background: transparent; letter-spacing: -0.5px;"
        )
        header.addWidget(title)
        header.addStretch()

        # Refresh button
        self.refresh_btn = QPushButton("🔄 Làm mới")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.refresh)
        header.addWidget(self.refresh_btn)

        # Clear button
        self.clear_btn = QPushButton("🗑️ Xóa lịch sử")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self._clear_history)
        self.clear_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {Colors.TEXT_SECONDARY};
                border: 1px solid {Colors.BORDER};
                border-radius: {Sizes.BORDER_RADIUS_XS}px;
                padding: 8px 16px;
                font-size: {Fonts.SIZE_SM}px;
            }}
            QPushButton:hover {{
                color: {Colors.ERROR};
                border-color: {Colors.ERROR};
            }}
        """)
        header.addWidget(self.clear_btn)

        layout.addLayout(header)

        subtitle = QLabel("Danh sách các video đã xử lý")
        subtitle.setStyleSheet(
            f"color: {Colors.TEXT_SECONDARY}; font-size: {Fonts.SIZE_SM}px; "
            f"background: transparent;"
        )
        layout.addWidget(subtitle)

        # Table
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Trạng thái", "File gốc", "File output", "Ngày", ""])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)

        # Column widths
        header_view = self.table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 80)
        self.table.setColumnWidth(3, 140)
        self.table.setColumnWidth(4, 80)

        layout.addWidget(self.table, stretch=1)

        # Empty state
        self.empty_label = QLabel("📭 Chưa có video nào được xử lý\nHãy bắt đầu lồng tiếng tại trang chính!")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(
            f"color: {Colors.TEXT_MUTED}; font-size: {Fonts.SIZE_LG}px; "
            f"background: transparent; padding: 60px;"
        )
        layout.addWidget(self.empty_label)
        self.empty_label.hide()

    def refresh(self):
        """Reload history from file and update the table."""
        history = load_history()
        self.table.setRowCount(0)

        if not history:
            self.table.hide()
            self.empty_label.show()
            return

        self.table.show()
        self.empty_label.hide()

        for entry in history:
            row = self.table.rowCount()
            self.table.insertRow(row)

            # Status
            status = entry.get("status", "success")
            status_icon = "✅" if status == "success" else "❌"
            status_item = QTableWidgetItem(status_icon)
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 0, status_item)

            # Input filename
            self.table.setItem(row, 1, QTableWidgetItem(entry.get("input_name", "")))

            # Output filename
            self.table.setItem(row, 2, QTableWidgetItem(entry.get("output_name", "")))

            # Date
            self.table.setItem(row, 3, QTableWidgetItem(entry.get("date", "")))

            # Open button
            open_btn = QPushButton("📂 Mở")
            open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_btn.setFixedHeight(30)
            output_path = entry.get("output", "")
            open_btn.clicked.connect(lambda checked, p=output_path: self._open_file(p))
            self.table.setCellWidget(row, 4, open_btn)

        self.table.resizeRowsToContents()

    def _open_file(self, path: str):
        """Open a file in the default system application."""
        if path and os.path.exists(path):
            os.startfile(path)
        else:
            QMessageBox.warning(self, "File không tồn tại", f"Không tìm thấy file:\n{path}")

    def _clear_history(self):
        """Clear all history entries."""
        reply = QMessageBox.question(
            self, "Xóa lịch sử",
            "Bạn có chắc muốn xóa toàn bộ lịch sử?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            save_history([])
            self.refresh()
