"""Main entry point for Linux Client."""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import threading
import asyncio
import queue
from tkinter import messagebox
from client import HTTPClient, WSClient
from chat_window import ChatWindow
from tray_bot import TrayBot


class HackathonAgentApp:
    """Main application."""

    def __init__(self):
        self.http_client = None
        self.ws_client = None
        self.chat_window = None
        self.tray_bot = None
        self.login_root = None
        self.login_btn = None
        self.ui_queue = queue.Queue()
        self.loop = asyncio.new_event_loop()
        self.loop_thread = threading.Thread(target=self._run_async_loop, daemon=True)
        self.loop_thread.start()

    def _enable_login_btn(self):
        if self.login_btn:
            try:
                self.login_btn.config(state='normal')
            except Exception:
                pass

    def _run_async_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def _log(self, msg: str):
        """Write debug log to file with flush."""
        with open('/tmp/login_debug.log', 'a') as f:
            f.write(f'{msg}\n')
            f.flush()

    def on_login(self, server_url: str, username: str, password: str):
        """Handle login - blocking HTTP is done in a background thread so the UI stays responsive."""
        self._log(f'on_login called: {server_url} {username}')

        def _login_thread():
            self._log('thread started')
            try:
                http = HTTPClient(server_url, username, password)
                self._log('HTTPClient created')
                http.login()
                self._log('login() succeeded')
                # Schedule UI setup back on the tkinter main thread.
                if self.login_root:
                    self._log('scheduling _setup_ui_after_login via after(0)')
                    self.login_root.after(0, lambda: self._setup_ui_after_login(server_url, username, http))
                else:
                    self._log('ERROR: login_root is None')
            except Exception as e:
                import traceback
                self._log(f'EXCEPTION in thread: {e}')
                self._log(traceback.format_exc())
                if self.login_root:
                    self.login_root.after(0, lambda msg=str(e): self._show_login_error(msg))

        self._log('starting thread')
        threading.Thread(target=_login_thread, daemon=True).start()
        self._log('thread started, on_login returning')

    def _setup_ui_after_login(self, server_url: str, username: str, http_client: HTTPClient):
        """Create chat UI on the main thread after successful HTTP login."""
        self._log('_setup_ui_after_login called')
        self.http_client = http_client
        # Re-enable login button immediately so user sees feedback if we crash later.
        self._enable_login_btn()

        try:
            # Hide login window BEFORE creating chat window to avoid window-manager
            # issues with multiple visible Toplevels simultaneously.
            if self.login_root:
                self.login_root.withdraw()
                self._log('login_root withdrawn')

            self._log('creating ChatWindow')
            self.chat_window = ChatWindow(on_send=self.handle_send)
            self._log('calling create_window')
            self.chat_window.create_window()
            self._log('create_window done')
            self.chat_window.add_message(f'已连接到 {server_url}\n', is_user=False)
            self.chat_window.add_message('输入自然语言命令来操作Linux系统\n', is_user=False)

            self._log('creating TrayBot')
            self.tray_bot = TrayBot(
                on_show=self.chat_window.show,
                on_quit=self.quit
            )
            self.tray_bot.run()
            self._log('tray_bot.run() done')

            self._log('showing chat window')
            self.chat_window.show()
            if self.chat_window.root:
                self.chat_window.root.update_idletasks()
                self.chat_window.root.deiconify()
                self.chat_window.root.lift()
                try:
                    self.chat_window.root.focus_force()
                except Exception:
                    pass
            self._log('chat window shown')

            if self.chat_window and self.chat_window.root:
                self.chat_window.root.after(50, self._drain_ui_queue)

            self._log('creating WSClient')
            self.ws_client = WSClient(
                url=server_url,
                token=self.http_client.access_token,
                on_message=self.handle_ws_message,
                session_id=f'{username}-linux'
            )
            asyncio.run_coroutine_threadsafe(self.ws_client.connect(), self.loop)
            self._log('ws connect dispatched')
        except Exception as e:
            import traceback
            self._log(f'EXCEPTION in _setup_ui_after_login: {e}')
            self._log(traceback.format_exc())
            messagebox.showerror('启动失败', f'界面初始化失败: {e}')

    def _show_login_error(self, err_msg: str):
        """Show login error and re-enable the login button."""
        self._log(f'_show_login_error: {err_msg}')
        messagebox.showerror('登录失败', err_msg)
        self._enable_login_btn()
        if self.login_root:
            try:
                self.login_root.deiconify()
                self.login_root.lift()
            except Exception:
                pass

    def handle_send(self, message: str, images: list = None):
        """Handle message send with optional images."""
        if self.ws_client and self.ws_client.connected:
            asyncio.run_coroutine_threadsafe(self.ws_client.send(message, images), self.loop)
            return

        self._handle_send_http(message, images=images)

    def _handle_send_http(self, message: str, confirmed: bool = False, images: list = None):
        """Fallback HTTP execution when websocket is unavailable."""
        try:
            result = self.http_client.api_post('/api/execute', {'command': message, 'confirmed': confirmed})

            if result.get('requires_confirmation') and not confirmed:
                approved = messagebox.askyesno('高风险命令确认', result.get('message', '该命令需要确认，是否继续执行？'))
                if approved:
                    self._handle_send_http(message, confirmed=True)
                else:
                    self.chat_window.add_message('Agent: 命令已取消\n\n', is_user=False)
                return

            if result.get('success'):
                response = result.get('message', result.get('data', '执行成功'))
            else:
                response = result.get('message', '执行失败')
            self.chat_window.add_message(f'Agent: {response}\n\n', is_user=False)
        except Exception as e:
            self.chat_window.add_message(f'Agent: 错误: {e}\n\n', is_user=False)

    def handle_ws_message(self, message: dict):
        """Receive websocket message from worker thread and enqueue for UI thread."""
        self.ui_queue.put(message)

    def _drain_ui_queue(self):
        """Process queued websocket messages on tkinter main thread."""
        if not self.chat_window or not self.chat_window.root:
            return

        while True:
            try:
                message = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            self._handle_ws_message_ui(message)

        self.chat_window.root.after(50, self._drain_ui_queue)

    def _handle_ws_message_ui(self, message: dict):
        """Handle websocket message on tkinter main thread."""
        msg_type = message.get('type', '')

        if msg_type == 'history':
            for item in message.get('content', []):
                role = item.get('role', 'assistant')
                prefix = '你' if role == 'user' else 'Agent'
                self.chat_window.add_message(f"{prefix}: {item.get('content', '')}\n", is_user=(role == 'user'))
            return

        if msg_type == 'typing':
            return

        if msg_type == 'command_confirmation':
            command = message.get('command', '')
            prompt = message.get('content', '高风险命令需要确认，是否继续？')
            approved = messagebox.askyesno('高风险命令确认', prompt)
            if self.ws_client:
                asyncio.run_coroutine_threadsafe(
                    self.ws_client.send_confirm(command=command, confirmed=approved),
                    self.loop
                )
            return

        if msg_type == 'command_result':
            explanation = message.get('explanation', '命令执行完成')
            output = message.get('output', '')
            text = explanation if not output else f'{explanation}\n\n输出:\n{output}'
            self.chat_window.add_message(f'Agent: {text}\n\n', is_user=False)
            return

        if msg_type in ('command_blocked', 'command_cancelled', 'error', 'system', 'ai_response'):
            content = message.get('content', '')
            self.chat_window.add_message(f'Agent: {content}\n\n', is_user=False)
            return

        fallback = message.get('content') or message.get('explanation') or str(message)
        self.chat_window.add_message(f'Agent: {fallback}\n\n', is_user=False)

    def quit(self):
        """Quit application."""
        if self.ws_client:
            try:
                asyncio.run_coroutine_threadsafe(self.ws_client.disconnect(), self.loop).result(timeout=3)
            except Exception:
                pass
        if self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        if self.http_client:
            self.http_client.close()
        if self.chat_window and self.chat_window.root:
            self.chat_window.root.quit()
        sys.exit(0)


def main():
    """Main entry point."""
    import tkinter as tk

    print('Starting Hackathon Agent Client...')

    # Create root window (hidden)
    root = tk.Tk()
    root.withdraw()

    # Create login window
    login = tk.Toplevel(root)
    login.title('Hackathon Agent - 登录')
    login.geometry('350x280')
    login.resizable(False, False)

    tk.Label(login, text='Hackathon Agent', font=('Arial', 16, 'bold')).pack(pady=10)
    tk.Label(login, text='服务器地址:').pack()
    server_entry = tk.Entry(login, width=35)
    server_entry.insert(0, 'http://localhost:8000')
    server_entry.pack(pady=5)
    tk.Label(login, text='用户名:').pack()
    username_entry = tk.Entry(login, width=35)
    username_entry.pack(pady=5)
    tk.Label(login, text='密码:').pack()
    password_entry = tk.Entry(login, show='*', width=35)
    password_entry.pack(pady=5)

    # Optional debug auto-fill for reproducible local tests.
    auto_username = os.environ.get('HACKATHON_USERNAME', '')
    auto_password = os.environ.get('HACKATHON_PASSWORD', '')
    auto_server = os.environ.get('HACKATHON_SERVER', '')
    if auto_server:
        server_entry.delete(0, tk.END)
        server_entry.insert(0, auto_server)
    if auto_username:
        username_entry.insert(0, auto_username)
    if auto_password:
        password_entry.insert(0, auto_password)

    app = HackathonAgentApp()
    app.login_root = login

    login_btn = None

    def do_login():
        nonlocal login_btn
        server_url = server_entry.get().strip()
        username = username_entry.get().strip()
        password = password_entry.get().strip()
        print('Login clicked')
        if not server_url or not username or not password:
            messagebox.showerror('错误', '请填写服务器地址、用户名和密码')
            return

        if login_btn:
            login_btn.config(state=tk.DISABLED)
            app.login_btn = login_btn

        # Defer transition so tkinter button callback can fully return before
        # we destroy/rebuild widgets in the same window.
        login.after(10, lambda: app.on_login(server_url, username, password))

    login_btn = tk.Button(login, text='登录', command=do_login, bg='#4A90E2', fg='white', width=20)
    login_btn.pack(pady=15)

    if os.environ.get('HACKATHON_AUTO_LOGIN', '0') == '1':
        print('Auto-login mode enabled', flush=True)
        root.after(300, do_login)

    print('Login window ready')
    root.mainloop()


if __name__ == '__main__':
    main()
