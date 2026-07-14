"""
Wheel guard — dừng việc cuộn/kéo chuột vô tình đổi giá trị của combo box,
spin box và slider.

Mặc định trong Qt, khi con trỏ chuột nằm trên một QComboBox / QSlider /
QSpinBox và người dùng cuộn chuột (kể cả chỉ để cuộn trang, hoặc control đang
được focus), widget đó sẽ "nuốt" sự kiện và tự đổi giá trị — nên lựa chọn cứ
"chạy tùm lum".

Bộ lọc dưới đây được cài ở cấp QApplication: nó chặn HOÀN TOÀN sự kiện Wheel
trên các control đó (dù đang focus hay không). Kết quả:

  - Lăn chuột → KHÔNG bao giờ đổi giá trị combo/slider/spin.
  - Muốn đổi giá trị → NHẤP chọn trong dropdown, kéo tay cầm slider, hoặc dùng
    phím mũi tên khi control đang được focus.

Lưu ý: khi dropdown của combo đang MỞ, cuộn để xem danh sách vẫn hoạt động bình
thường (sự kiện lúc đó thuộc về list view, không phải combo).

Cách dùng (trong app.py, sau khi tạo QApplication):

    from gui.wheel_guard import install_wheel_guard
    install_wheel_guard(app)
"""

from PyQt6.QtCore import QObject, QEvent
from PyQt6.QtWidgets import QComboBox, QAbstractSpinBox, QSlider, QLineEdit

# Các loại control bị khóa hoàn toàn thao tác cuộn chuột.
_GUARDED = (QComboBox, QAbstractSpinBox, QSlider)


class WheelGuard(QObject):
    """Chặn mọi Wheel event trên combo/spin/slider (kể cả khi đang focus)."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel:
            # Chính widget là combo/slider/spin → chặn.
            if isinstance(obj, _GUARDED):
                event.ignore()
                return True
            # Ô nhập bên trong combo editable / spin box (QLineEdit con) → chặn.
            if isinstance(obj, QLineEdit) and isinstance(obj.parent(), _GUARDED):
                event.ignore()
                return True
        return super().eventFilter(obj, event)


def install_wheel_guard(app):
    """Cài wheel guard cho toàn bộ ứng dụng (bao gồm cả các dialog con)."""
    guard = WheelGuard(app)
    app.installEventFilter(guard)
    # Giữ tham chiếu để không bị GC thu hồi.
    app._wheel_guard = guard
    return guard
