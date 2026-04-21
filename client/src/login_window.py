"""Login window with registration and login forms."""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QTabWidget, QFormLayout,
    QGroupBox, QMessageBox
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont


class LoginWindow(QWidget):
    """Login and registration window."""

    login_successful = Signal(dict)  # Emit user data on successful login

    def __init__(self):
        super().__init__()
        self.settings = self.load_settings()
        self.setup_ui()

    def setup_ui(self):
        """Setup the login UI."""
        self.setWindowTitle("Minimax ChatBot - Login")
        self.setMinimumSize(400, 450)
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
                border-radius: 8px;
                padding: 10px;
                font-size: 14px;
            }
            QLineEdit:focus {
                border: 2px solid #6BA3E0;
            }
            QPushButton {
                background-color: #4A90D9;
                color: white;
                border: none;
                border-radius: 8px;
                padding: 12px 24px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #357ABD;
            }
            QPushButton:pressed {
                background-color: #2C5A8C;
            }
            QTabWidget::pane {
                border: 1px solid #4A90D9;
                border-radius: 8px;
                background-color: #2D2D2D;
            }
            QTabBar::tab {
                background-color: #2D2D2D;
                color: #AAAAAA;
                padding: 10px 20px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QTabBar::tab:selected {
                background-color: #4A90D9;
                color: white;
            }
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(40, 40, 40, 40)

        # Title
        title = QLabel("Minimax ChatBot")
        title.setFont(QFont("Arial", 24, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(title)

        subtitle = QLabel("AI-Powered System Management")
        subtitle.setFont(QFont("Arial", 12))
        subtitle.setStyleSheet("color: #AAAAAA;")
        subtitle.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(subtitle)

        main_layout.addSpacing(20)

        # Tab widget for Login/Register
        tabs = QTabWidget()

        # Login tab
        login_tab = QWidget()
        login_layout = QVBoxLayout(login_tab)
        login_layout.setSpacing(15)

        self.login_username = QLineEdit()
        self.login_username.setPlaceholderText("Username")
        login_layout.addWidget(self.login_username)

        self.login_password = QLineEdit()
        self.login_password.setPlaceholderText("Password")
        self.login_password.setEchoMode(QLineEdit.Password)
        login_layout.addWidget(self.login_password)

        self.login_server = QLineEdit()
        self.login_server.setPlaceholderText("Server Address (e.g., http://localhost:8000)")
        if self.settings.get("server_url"):
            self.login_server.setText(self.settings.get("server_url"))
        login_layout.addWidget(self.login_server)

        login_btn = QPushButton("Login")
        login_btn.clicked.connect(self.handle_login)
        login_layout.addWidget(login_btn)

        login_layout.addStretch()
        tabs.addTab(login_tab, "Login")

        # Register tab
        register_tab = QWidget()
        register_layout = QVBoxLayout(register_tab)
        register_layout.setSpacing(15)

        self.reg_username = QLineEdit()
        self.reg_username.setPlaceholderText("Username")
        register_layout.addWidget(self.reg_username)

        self.reg_password = QLineEdit()
        self.reg_password.setPlaceholderText("Password")
        self.reg_password.setEchoMode(QLineEdit.Password)
        register_layout.addWidget(self.reg_password)

        self.reg_email = QLineEdit()
        self.reg_email.setPlaceholderText("Email (optional)")
        register_layout.addWidget(self.reg_email)

        self.reg_server = QLineEdit()
        self.reg_server.setPlaceholderText("Server Address")
        if self.settings.get("server_url"):
            self.reg_server.setText(self.settings.get("server_url"))
        register_layout.addWidget(self.reg_server)

        register_btn = QPushButton("Register")
        register_btn.clicked.connect(self.handle_register)
        register_layout.addWidget(register_btn)

        register_layout.addStretch()
        tabs.addTab(register_tab, "Register")

        main_layout.addWidget(tabs)

        # API Key configuration
        api_group = QGroupBox("API Configuration")
        api_layout = QFormLayout(api_group)

        self.api_key_input = QLineEdit()
        self.api_key_input.setPlaceholderText("Minimax API Key (optional)")
        self.api_key_input.setEchoMode(QLineEdit.Password)
        if self.settings.get("api_key"):
            self.api_key_input.setText(self.settings.get("api_key"))
        api_layout.addRow("API Key:", self.api_key_input)

        main_layout.addWidget(api_group)

    def handle_login(self):
        """Process login request."""
        username = self.login_username.text().strip()
        password = self.login_password.text()
        server_url = self.login_server.text().strip()

        if not username or not password or not server_url:
            QMessageBox.warning(self, "Error", "Please fill in all fields")
            return

        # Save settings
        self.settings["server_url"] = server_url
        self.settings["api_key"] = self.api_key_input.text().strip()
        self.save_settings()

        user_data = {
            "action": "login",
            "username": username,
            "password": password,
            "server_url": server_url,
            "api_key": self.api_key_input.text().strip()
        }
        self.login_successful.emit(user_data)

    def handle_register(self):
        """Process registration request."""
        username = self.reg_username.text().strip()
        password = self.reg_password.text()
        email = self.reg_email.text().strip()
        server_url = self.reg_server.text().strip()

        if not username or not password or not server_url:
            QMessageBox.warning(self, "Error", "Please fill in username and password")
            return

        # Save settings
        self.settings["server_url"] = server_url
        self.settings["api_key"] = self.api_key_input.text().strip()
        self.save_settings()

        user_data = {
            "action": "register",
            "username": username,
            "password": password,
            "email": email,
            "server_url": server_url,
            "api_key": self.api_key_input.text().strip()
        }
        self.login_successful.emit(user_data)

    def load_settings(self):
        """Load settings from file."""
        try:
            import json
            with open("settings.json", "r") as f:
                return json.load(f)
        except:
            return {}

    def save_settings(self):
        """Save settings to file."""
        import json
        try:
            with open("settings.json", "w") as f:
                json.dump(self.settings, f)
        except:
            pass
