"""Chat window with message bubbles UI."""

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTextEdit, QLineEdit, QPushButton, QScrollArea,
    QLabel, QFrame
)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QPalette, QFont, QTextCursor
from widgets.message_bubble import MessageBubble


class ChatWindow(QMainWindow):
    """Main chat interface window."""

    def __init__(self, ws_client=None):
        super().__init__()
        self.ws_client = ws_client
        self.message_bubbles = []
        self.setup_ui()
        self.setMinimumSize(500, 600)

    def setup_ui(self):
        """Setup the chat UI components."""
        self.setWindowTitle("Minimax ChatBot")
        self.setStyleSheet("""
            QMainWindow {
                background-color: #1E1E1E;
            }
            QTextEdit {
                background-color: #2D2D2D;
                color: #FFFFFF;
                border: none;
                padding: 10px;
            }
            QLineEdit {
                background-color: #3D3D3D;
                color: #FFFFFF;
                border: 1px solid #4A90D9;
                border-radius: 15px;
                padding: 8px 15px;
                font-size: 14px;
            }
            QPushButton {
                background-color: #4A90D9;
                color: white;
                border: none;
                border-radius: 15px;
                padding: 8px 20px;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #357ABD;
            }
            QPushButton:pressed {
                background-color: #2C5A8C;
            }
        """)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # Connection status bar
        status_layout = QHBoxLayout()
        self.status_label = QLabel("● Connected")
        self.status_label.setStyleSheet("color: #4ADE80; font-size: 12px; padding: 5px;")
        status_layout.addWidget(self.status_label)
        status_layout.addStretch()
        main_layout.addLayout(status_layout)

        # Scroll area for messages
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setStyleSheet("border: none; background-color: #1E1E1E;")

        self.messages_container = QWidget()
        self.messages_layout = QVBoxLayout(self.messages_container)
        self.messages_layout.setSpacing(10)
        self.messages_layout.addStretch()

        self.scroll_area.setWidget(self.messages_container)
        main_layout.addWidget(self.scroll_area)

        # Input area
        input_layout = QHBoxLayout()
        input_layout.setSpacing(10)

        self.message_input = QLineEdit()
        self.message_input.setPlaceholderText("Type your message...")
        self.message_input.setMinimumHeight(40)
        self.message_input.returnPressed.connect(self.send_message)
        input_layout.addWidget(self.message_input)

        self.send_button = QPushButton("Send")
        self.send_button.setMinimumSize(80, 40)
        self.send_button.clicked.connect(self.send_message)
        input_layout.addWidget(self.send_button)

        main_layout.addLayout(input_layout)

    def send_message(self):
        """Send a message through WebSocket."""
        text = self.message_input.text().strip()
        if not text:
            return

        self.message_input.clear()
        self.add_message(text, is_user=True)

        if self.ws_client:
            asyncio.create_task(self.ws_client.send_message(text))
        else:
            # Demo mode - simulate AI response
            asyncio.create_task(self.simulate_ai_response(text))

    async def simulate_ai_response(self, user_message):
        """Simulate AI response for demo purposes."""
        await asyncio.sleep(1)
        response = f"Demo: Received your message '{user_message}'. Server not connected."
        self.add_message(response, is_user=False)

    def add_message(self, text: str, is_user: bool = True):
        """Add a message bubble to the chat."""
        bubble = MessageBubble(text, is_user=is_user)
        self.messages_layout.insertWidget(
            self.messages_layout.count() - 1,
            bubble
        )
        self.message_bubbles.append(bubble)
        self.scroll_to_bottom()

    def scroll_to_bottom(self):
        """Scroll to the latest message."""
        QTimer.singleShot(50, lambda: self.scroll_area.verticalScrollBar().setValue(
            self.scroll_area.verticalScrollBar().maximum()
        ))

    def set_connection_status(self, connected: bool):
        """Update the connection status indicator."""
        if connected:
            self.status_label.setText("● Connected")
            self.status_label.setStyleSheet("color: #4ADE80; font-size: 12px; padding: 5px;")
        else:
            self.status_label.setText("● Disconnected")
            self.status_label.setStyleSheet("color: #EF4444; font-size: 12px; padding: 5px;")

    def clear_chat(self):
        """Clear all messages from the chat."""
        while self.message_bubbles:
            bubble = self.message_bubbles.pop()
            bubble.deleteLater()


# Need asyncio for the send method
import asyncio
