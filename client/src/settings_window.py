"""Settings window for configuration."""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QFormLayout, QLineEdit,
    QPushButton, QGroupBox, QLabel, QComboBox,
    QMessageBox, QTabWidget, QCheckBox
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
import json


class SettingsWindow(QWidget):
    """Settings and configuration window."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = self.load_settings()
        self.setup_ui()

    def setup_ui(self):
        """Setup the settings UI."""
        self.setWindowTitle("Settings")
        self.setMinimumSize(450, 400)
        self.setStyleSheet("""
            QWidget {
                background-color: #1E1E1E;
                color: #FFFFFF;
            }
            QLabel {
                color: #FFFFFF;
            }
            QLineEdit {
                background-color: #3D3D3D;
                color: #FFFFFF;
                border: 1px solid #4A90D9;
                border-radius: 6px;
                padding: 8px;
            }
            QComboBox {
                background-color: #3D3D3D;
                color: #FFFFFF;
                border: 1px solid #4A90D9;
                border-radius: 6px;
                padding: 8px;
            }
            QComboBox::drop-down {
                border: none;
            }
            QComboBox::down-arrow {
                image: none;
                border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 5px solid #4A90D9;
            }
            QPushButton {
                background-color: #4A90D9;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 10px 20px;
            }
            QPushButton:hover {
                background-color: #357ABD;
            }
            QGroupBox {
                border: 1px solid #4A90D9;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 10px;
            }
            QGroupBox::title {
                color: #4A90D9;
            }
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)

        # Title
        title = QLabel("Settings")
        title.setFont(QFont("Arial", 18, QFont.Bold))
        main_layout.addWidget(title)

        tabs = QTabWidget()

        # Server settings tab
        server_tab = QWidget()
        server_layout = QVBoxLayout(server_tab)

        server_group = QGroupBox("Server Configuration")
        server_form = QFormLayout()

        self.server_url_input = QLineEdit()
        self.server_url_input.setText(self.settings.get("server_url", "http://localhost:8080"))
        server_form.addRow("Server URL:", self.server_url_input)

        self.ws_url_input = QLineEdit()
        self.ws_url_input.setText(self.settings.get("ws_url", "ws://localhost:8080/ws"))
        server_form.addRow("WebSocket URL:", self.ws_url_input)

        server_group.setLayout(server_form)
        server_layout.addWidget(server_group)

        api_group = QGroupBox("API Configuration")
        api_form = QFormLayout()

        self.api_key_input = QLineEdit()
        self.api_key_input.setText(self.settings.get("api_key", ""))
        self.api_key_input.setEchoMode(QLineEdit.Password)
        self.api_key_input.setPlaceholderText("Enter your Minimax API Key")
        api_form.addRow("API Key:", self.api_key_input)

        api_group.setLayout(api_form)
        server_layout.addWidget(api_group)

        server_layout.addStretch()
        tabs.addTab(server_tab, "Server")

        # Appearance tab
        appearance_tab = QWidget()
        appearance_layout = QVBoxLayout(appearance_tab)

        theme_group = QGroupBox("Theme")
        theme_form = QFormLayout()

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Dark", "Light", "System"])
        current_theme = self.settings.get("theme", "Dark")
        self.theme_combo.setCurrentText(current_theme)
        theme_form.addRow("Color Theme:", self.theme_combo)

        theme_group.setLayout(theme_form)
        appearance_layout.addWidget(theme_group)

        chat_group = QGroupBox("Chat")
        chat_form = QFormLayout()

        self.font_size_input = QLineEdit()
        self.font_size_input.setText(str(self.settings.get("font_size", 14)))
        chat_form.addRow("Font Size:", self.font_size_input)

        self.show_timestamps = QCheckBox()
        self.show_timestamps.setChecked(self.settings.get("show_timestamps", True))
        chat_form.addRow("Show Timestamps:", self.show_timestamps)

        chat_group.setLayout(chat_form)
        appearance_layout.addWidget(chat_group)

        appearance_layout.addStretch()
        tabs.addTab(appearance_tab, "Appearance")

        # Voice tab
        voice_tab = QWidget()
        voice_layout = QVBoxLayout(voice_tab)

        voice_group = QGroupBox("Voice Input")
        voice_form = QFormLayout()

        self.voice_enabled = QCheckBox()
        self.voice_enabled.setChecked(self.settings.get("voice_enabled", False))
        voice_form.addRow("Enable Voice Input:", self.voice_enabled)

        self.voice_language = QComboBox()
        self.voice_language.addItems(["English", "Chinese", "Japanese", "Korean"])
        self.voice_language.setCurrentText(self.settings.get("voice_language", "English"))
        voice_form.addRow("Language:", self.voice_language)

        voice_group.setLayout(voice_form)
        voice_layout.addWidget(voice_group)

        voice_layout.addStretch()
        tabs.addTab(voice_tab, "Voice")

        main_layout.addWidget(tabs)

        # Buttons
        button_layout = QVBoxLayout()

        save_btn = QPushButton("Save Settings")
        save_btn.clicked.connect(self.save_settings)
        button_layout.addWidget(save_btn)

        reset_btn = QPushButton("Reset to Defaults")
        reset_btn.setStyleSheet("""
            QPushButton {
                background-color: #666666;
            }
            QPushButton:hover {
                background-color: #555555;
            }
        """)
        reset_btn.clicked.connect(self.reset_settings)
        button_layout.addWidget(reset_btn)

        main_layout.addLayout(button_layout)

    def save_settings(self):
        """Save current settings."""
        self.settings["server_url"] = self.server_url_input.text().strip()
        self.settings["ws_url"] = self.ws_url_input.text().strip()
        self.settings["api_key"] = self.api_key_input.text().strip()
        self.settings["theme"] = self.theme_combo.currentText()
        self.settings["font_size"] = int(self.font_size_input.text().strip() or 14)
        self.settings["show_timestamps"] = self.show_timestamps.isChecked()
        self.settings["voice_enabled"] = self.voice_enabled.isChecked()
        self.settings["voice_language"] = self.voice_language.currentText()

        try:
            with open("settings.json", "w") as f:
                json.dump(self.settings, f)
            QMessageBox.information(self, "Success", "Settings saved successfully!")
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to save settings: {e}")

    def reset_settings(self):
        """Reset settings to defaults."""
        reply = QMessageBox.question(
            self, "Reset Settings",
            "Are you sure you want to reset all settings to defaults?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.settings = {
                "server_url": "http://localhost:8080",
                "ws_url": "ws://localhost:8080/ws",
                "api_key": "",
                "theme": "Dark",
                "font_size": 14,
                "show_timestamps": True,
                "voice_enabled": False,
                "voice_language": "English"
            }
            self.save_settings()
            self.load_settings()
            self.setup_ui()

    def load_settings(self):
        """Load settings from file."""
        try:
            with open("settings.json", "r") as f:
                return json.load(f)
        except:
            return {
                "server_url": "http://localhost:8080",
                "ws_url": "ws://localhost:8080/ws",
                "api_key": "",
                "theme": "Dark",
                "font_size": 14,
                "show_timestamps": True,
                "voice_enabled": False,
                "voice_language": "English"
            }

    def get_settings(self):
        """Get current settings."""
        return self.settings
