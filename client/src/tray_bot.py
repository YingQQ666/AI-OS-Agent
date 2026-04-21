"""System tray bot with cute robot icon."""

from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QApplication
from PySide6.QtGui import QIcon, QAction, QPainter, QPixmap, QColor
from PySide6.QtCore import Qt, QTimer
import asyncio


class TrayBot(QSystemTrayIcon):
    """System tray icon with robot appearance and context menu."""

    def __init__(self, main_window=None):
        super().__init__()
        self.main_window = main_window
        self.setup_icon()
        self.setup_menu()
        self.activated.connect(self.on_tray_activated)

    def setup_icon(self):
        """Create a cute robot icon programmatically."""
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)

        # Robot head (rounded rectangle)
        painter.setBrush(QColor("#4A90D9"))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(8, 12, 48, 40, 8, 8)

        # Robot eyes
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(18, 22, 12, 12)
        painter.drawEllipse(34, 22, 12, 12)

        # Robot pupils
        painter.setBrush(QColor("#2C3E50"))
        painter.drawEllipse(22, 26, 6, 6)
        painter.drawEllipse(38, 26, 6, 6)

        # Robot mouth (smile)
        painter.setPen(QColor("#2C3E50"))
        painter.setBrush(Qt.NoBrush)
        painter.drawArc(20, 32, 24, 16, 0, 180 * 16)

        # Robot antenna
        painter.setBrush(QColor("#4A90D9"))
        painter.drawRect(28, 4, 8, 12)
        painter.setBrush(QColor("#E74C3C"))
        painter.drawEllipse(26, 0, 12, 12)

        painter.end()
        icon = QIcon(pixmap)
        self.setIcon(icon)
        self.setToolTip("Minimax ChatBot - Online")

    def setup_menu(self):
        """Create right-click context menu."""
        menu = QMenu()

        open_action = QAction("Open Chat", menu)
        open_action.triggered.connect(self.show_main_window)
        menu.addAction(open_action)

        settings_action = QAction("Settings", menu)
        settings_action.triggered.connect(self.show_settings)
        menu.addAction(settings_action)

        menu.addSeparator()

        status_action = QAction("Status: Online", menu)
        status_action.setEnabled(False)
        menu.addAction(status_action)

        menu.addSeparator()

        quit_action = QAction("Exit", menu)
        quit_action.triggered.connect(self.quit_app)
        menu.addAction(quit_action)

        self.setContextMenu(menu)

    def on_tray_activated(self, reason):
        """Handle tray icon click."""
        if reason == QSystemTrayIcon.Trigger:
            self.show_main_window()
        elif reason == QSystemTrayIcon.DoubleClick:
            self.show_main_window()

    def show_main_window(self):
        """Show and raise the main chat window."""
        if self.main_window:
            self.main_window.show()
            self.main_window.raise_()
            self.main_window.activateWindow()

    def show_settings(self):
        """Open settings window."""
        if self.main_window:
            settings = self.main_window.settings_window
            settings.show()
            settings.raise_()
            settings.activateWindow()

    def quit_app(self):
        """Exit the application."""
        QApplication.quit()

    def show_notification(self, title, message, duration=3000):
        """Show a balloon notification."""
        self.showMessage(title, message, QSystemTrayIcon.Information, duration)

    def set_status(self, connected: bool):
        """Update status indicator."""
        if connected:
            self.setToolTip("Minimax ChatBot - Online")
            self.show_notification("Connected", "Successfully connected to server")
        else:
            self.setToolTip("Minimax ChatBot - Offline")
            self.show_notification("Disconnected", "Lost connection to server", 5000)
