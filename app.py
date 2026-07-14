"""
VideoLongTieng Desktop App - GUI Entry Point.

Launch the desktop application:
    python app.py

Features:
    - Dark premium theme with purple/navy color scheme
    - Full dubbing pipeline with drag & drop video
    - 4-step progress tracking in real-time
    - Settings management (API key, defaults)
    - Processing history
"""

import sys
import os
import io

# Fix Unicode encoding on Windows console (cp1252 -> utf-8)
if sys.stdout and sys.stdout.encoding != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
if sys.stderr and sys.stderr.encoding != "utf-8":
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# Ensure the project root is on the Python path
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from gui.styles.theme import get_stylesheet
from gui.main_window import MainWindow
from gui.pages.settings_page import load_config
from gui.wheel_guard import install_wheel_guard


def load_env_file():
    """Load environment variables from .env file if it exists."""
    env_file = os.path.join(project_root, ".env")
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, value = line.split("=", 1)
                        key = key.strip()
                        value = value.strip()
                        if key and value:
                            os.environ.setdefault(key, value)
        except Exception as e:
            print(f"Warning: Could not load .env file: {e}")


def apply_config():
    """Load saved config and apply API key to environment."""
    config = load_config()
    api_key = config.get("gemini_api_key", "")
    if api_key:
        os.environ["GEMINI_API_KEY"] = api_key


def main():
    """Launch the VideoLongTieng Desktop Application."""
    # Load environment
    load_env_file()
    apply_config()

    # Create Qt Application
    app = QApplication(sys.argv)
    app.setApplicationName("VideoLongTieng")
    app.setApplicationVersion("2.0.0")
    app.setOrganizationName("VideoLongTieng")

    # Nền Fusion để QSS render nhất quán mọi nền tảng và để combobox chỉ hiện
    # MỘT mũi tên (style Windows gốc hay vẽ thêm mũi tên native → bị 2 mũi tên).
    app.setStyle("Fusion")

    # Set default font
    font = QFont("Segoe UI", 10)
    app.setFont(font)

    # Apply dark theme
    app.setStyleSheet(get_stylesheet())

    # Khóa cuộn chuột vô tình đổi giá trị combo/slider/spin — lựa chọn chỉ
    # thay đổi khi người dùng chủ động nhấp/kéo.
    install_wheel_guard(app)

    # Create and show main window — luôn mở to hết màn hình (maximized)
    window = MainWindow()
    window.showMaximized()

    # Run event loop
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
