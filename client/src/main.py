"""Main entry point for the Minimax ChatBot client application."""

import sys
import asyncio
import uuid
import qasync
from PySide6.QtWidgets import QApplication, QMessageBox
from login_window import LoginWindow
from chat_window import ChatWindow
from tray_bot import TrayBot
from settings_window import SettingsWindow
from clients.http_client import HTTPClient
from clients.ws_client import WSClient


class MinimaxChatBotApp:
    """Main application controller."""

    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setApplicationName("Minimax ChatBot")
        self.app.setQuitOnLastWindowClosed(False)
        self.loop = None

        # Initialize components
        self.http_client: HTTPClient = None
        self.ws_client: WSClient = None
        self.chat_window: ChatWindow = None
        self.tray_bot: TrayBot = None
        self.settings_window: SettingsWindow = None
        self.login_window: LoginWindow = None

        self.setup_login()

    def setup_login(self):
        """Setup and show login window."""
        self.login_window = LoginWindow()
        self.login_window.login_successful.connect(self.on_login_success)
        self.login_window.show()

    def on_login_success(self, user_data: dict):
        """Handle successful login."""
        action = user_data.get("action", "login")
        username = user_data.get("username", "")
        password = user_data.get("password", "")
        email = user_data.get("email", "")
        server_url = user_data.get("server_url", "http://localhost:8000")
        api_key = user_data.get("api_key", "")

        self.http_client = HTTPClient(server_url, api_key)

        try:
            if action == "register":
                self.http_client.register(username=username, password=password, email=email)
            self.http_client.login(username=username, password=password)
        except Exception as e:
            QMessageBox.warning(self.login_window, "认证失败", f"无法连接或认证失败: {e}")
            if self.http_client:
                self.http_client.close()
                self.http_client = None
            return

        # Initialize WebSocket client
        ws_url = server_url.replace("http://", "ws://").replace("https://", "wss://") + "/ws/chat"
        session_id = f"{username}-{uuid.uuid4().hex[:8]}"

        self.ws_client = WSClient(
            url=ws_url,
            auth_token=self.http_client.access_token or "",
            session_id=session_id,
            on_message=self.handle_ws_message,
            on_connect=self.handle_ws_connect,
            on_disconnect=self.handle_ws_disconnect
        )

        # Create chat window
        self.chat_window = ChatWindow(ws_client=self.ws_client)

        # Create settings window
        self.settings_window = SettingsWindow()
        self.settings_window.settings = {
            "server_url": server_url,
            "api_key": api_key
        }

        # Create tray bot
        self.tray_bot = TrayBot(main_window=self.chat_window)

        # Connect tray signals
        self.tray_bot.show_notification("Minimax ChatBot", "Application started!")

        # Hide login and show chat
        self.login_window.hide()
        self.chat_window.show()

        # Start WebSocket connection
        try:
            asyncio.create_task(self.ws_client.connect())
        except RuntimeError:
            QMessageBox.warning(self.chat_window, "连接失败", "当前事件循环不可用，无法建立 WebSocket 连接")

    def handle_ws_message(self, message: dict):
        """Handle incoming WebSocket message."""
        if not self.chat_window:
            return

        msg_type = message.get("type", "ai_response")

        if msg_type == "history":
            history = message.get("content", [])
            for item in history:
                role = item.get("role", "assistant")
                content = item.get("content", "")
                self.chat_window.add_message(content, is_user=(role == "user"))
            return

        if msg_type == "typing":
            return

        if msg_type == "command_confirmation":
            question = message.get("content", "高风险操作，是否继续？")
            command = message.get("command", "")
            result = QMessageBox.question(
                self.chat_window,
                "高风险命令确认",
                question,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            asyncio.create_task(self.ws_client.send_json({
                "type": "confirm",
                "command": command,
                "confirmed": result == QMessageBox.Yes
            }))
            return

        if msg_type == "command_result":
            explanation = message.get("explanation", "命令执行完成")
            output = message.get("output", "")
            text = explanation if not output else f"{explanation}\n\n输出:\n{output}"
            self.chat_window.add_message(text, is_user=False)
            return

        if msg_type in ("command_blocked", "command_cancelled", "error", "system", "ai_response"):
            content = message.get("content", "")
            self.chat_window.add_message(content, is_user=False)
            return

        content = message.get("content") or message.get("explanation") or str(message)
        self.chat_window.add_message(content, is_user=False)

    def handle_ws_connect(self):
        """Handle WebSocket connection."""
        if self.chat_window:
            self.chat_window.set_connection_status(True)
        if self.tray_bot:
            self.tray_bot.set_status(True)

    def handle_ws_disconnect(self):
        """Handle WebSocket disconnection."""
        if self.chat_window:
            self.chat_window.set_connection_status(False)
        if self.tray_bot:
            self.tray_bot.set_status(False)

    def run(self):
        """Run the application."""
        # Setup cleanup on quit
        self.app.aboutToQuit.connect(self.cleanup)

        self.loop = qasync.QEventLoop(self.app)
        asyncio.set_event_loop(self.loop)
        with self.loop:
            self.loop.run_forever()
        return 0

    def cleanup(self):
        """Cleanup before quitting."""
        if self.ws_client and self.loop and self.loop.is_running():
            asyncio.create_task(self.ws_client.disconnect())
        if self.http_client:
            self.http_client.close()


def main():
    """Main entry point."""
    app = MinimaxChatBotApp()
    sys.exit(app.run())


if __name__ == "__main__":
    main()
