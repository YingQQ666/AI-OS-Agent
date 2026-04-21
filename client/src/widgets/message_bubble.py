"""Message bubble widget for chat messages."""

from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout, QHBoxLayout
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont, QPalette, QColor, QPainter, QPaintEvent
from datetime import datetime


class MessageBubble(QWidget):
    """Chat message bubble widget with user/AI differentiation."""

    def __init__(self, text: str, is_user: bool = True, timestamp: datetime = None):
        super().__init__()
        self.text = text
        self.is_user = is_user
        self.timestamp = timestamp or datetime.now()
        self.setup_ui()

    def setup_ui(self):
        """Setup the bubble UI."""
        self.setMinimumWidth(200)
        self.setMaximumWidth(500)

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(5, 5, 5, 5)

        if self.is_user:
            main_layout.addStretch()
            main_layout.setDirection(QHBoxLayout.RightToLeft)

        # Bubble container
        bubble = QWidget()
        bubble.setObjectName("bubble")

        if self.is_user:
            bubble.setStyleSheet("""
                #bubble {
                    background-color: #4A90D9;
                    border-radius: 15px;
                    border-bottom-right-radius: 5px;
                    padding: 10px 15px;
                }
            """)
        else:
            bubble.setStyleSheet("""
                #bubble {
                    background-color: #3D3D3D;
                    border-radius: 15px;
                    border-bottom-left-radius: 5px;
                    padding: 10px 15px;
                }
            """)

        bubble_layout = QVBoxLayout(bubble)
        bubble_layout.setContentsMargins(10, 8, 10, 8)
        bubble_layout.setSpacing(2)

        # Message text
        message_label = QLabel(self.text)
        message_label.setWordWrap(True)
        message_label.setTextInteractionFlags(Qt.TextSelectableByMouse)

        if self.is_user:
            message_label.setStyleSheet("""
                QLabel {
                    color: white;
                    font-size: 14px;
                }
            """)
        else:
            message_label.setStyleSheet("""
                QLabel {
                    color: #FFFFFF;
                    font-size: 14px;
                }
            """)

        bubble_layout.addWidget(message_label)

        # Timestamp
        time_label = QLabel(self.timestamp.strftime("%H:%M"))
        time_label.setObjectName("timestamp")

        if self.is_user:
            time_label.setStyleSheet("""
                #timestamp {
                    color: rgba(255, 255, 255, 0.7);
                    font-size: 10px;
                }
            """)
        else:
            time_label.setStyleSheet("""
                #timestamp {
                    color: rgba(255, 255, 255, 0.5);
                    font-size: 10px;
                }
            """)

        bubble_layout.addWidget(time_label)

        main_layout.addWidget(bubble)

        if not self.is_user:
            main_layout.addStretch()

    def sizeHint(self) -> QSize:
        """Return appropriate size hint."""
        return QSize(300, 80)
