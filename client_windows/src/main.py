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
from login_window import LoginWindow
from tray_bot import TrayBot


class HackathonAgentApp:
    """Main application."""

    def __init__(self):
        self.http_client = None
        self.ws_client = None
        self.chat_window = None
        self.tray_bot = None
        self.login_window = None
        self.ui_queue = queue.Queue()
        self.loop = asyncio.new_event_loop()
        self.loop_thread = threading.Thread(target=self._run_async_loop, daemon=True)
        self.loop_thread.start()

    def _run_async_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def _log(self, msg: str):
        """Write debug log to file with flush."""
        import tempfile
        log_dir = tempfile.gettempdir()
        log_path = os.path.join(log_dir, 'login_debug.log')
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(f'{msg}\n')
            f.flush()

    def on_login(self, server_url: str, username: str, password: str):
        """Handle login - blocking HTTP is done in a background thread so the UI stays responsive."""
        self._log(f'on_login called: {server_url} {username}')

        def _login_thread():
            self._log('thread started')
            err_msg = None
            try:
                http = HTTPClient(server_url, username, password)
                self._log('HTTPClient created')
                http.login()
                self._log('login() succeeded')
                # Schedule UI setup back on the tkinter main thread.
                if self.login_window and self.login_window.root:
                    self.login_window.root.after(0, lambda: self._setup_ui_after_login(server_url, username, http))
                return
            except Exception as e:
                import traceback
                self._log(f'EXCEPTION in thread: {e}')
                self._log(traceback.format_exc())
                err_msg = str(e)
                # Provide user-friendly error messages
                if 'ConnectError' in err_msg or 'connect' in err_msg.lower():
                    err_msg = f'无法连接到服务器 {server_url}\n请检查服务器地址是否正确，以及服务器是否已启动。'
                elif '401' in err_msg or '403' in err_msg:
                    err_msg = '用户名或密码错误'
                elif 'timeout' in err_msg.lower():
                    err_msg = '连接服务器超时，请检查网络或服务器状态'
            # Always re-enable the login button on error
            if err_msg and self.login_window and self.login_window.root:
                self.login_window.root.after(0, lambda msg=err_msg: self._show_login_error(msg))

        self._log('starting thread')
        threading.Thread(target=_login_thread, daemon=True).start()
        self._log('thread started, on_login returning')

    def _setup_ui_after_login(self, server_url: str, username: str, http_client: HTTPClient):
        """Create chat UI on the main thread after successful HTTP login."""
        self._log('_setup_ui_after_login called')
        self.http_client = http_client

        try:
            # Hide login window
            if self.login_window and self.login_window.root:
                self.login_window.root.destroy()
                self._log('login window destroyed')

            self._log('creating ChatWindow')
            self.chat_window = ChatWindow(on_send=self.handle_send)
            self._log('calling create_window')
            self.chat_window.create_window()
            self._log('create_window done')

            # Destroy any stray implicit tk root window to prevent empty window
            try:
                import tkinter as tk
                root = tk._default_root
                if root and root.winfo_exists() and root != self.chat_window.root:
                    if not root.winfo_children() or root.winfo_width() < 50:
                        root.destroy()
                        self._log('stray root window destroyed')
            except Exception as e:
                self._log(f'root cleanup error: {e}')
            self.chat_window.add_message('Agent', f'已连接到 {server_url}', is_user=False)
            self.chat_window.add_message('Agent', '输入自然语言命令来操作Linux系统', is_user=False)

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
        """Show login error."""
        self._log(f'_show_login_error: {err_msg}')
        if self.login_window:
            self.login_window.show_error(err_msg)
        else:
            messagebox.showerror('登录失败', err_msg)

    def handle_send(self, message: str, images: list = None):
        """Handle message send with optional images.
        User message is already displayed by chat_window.send_message()."""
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
                    self.chat_window.add_message('Agent', '命令已取消', is_user=False)
                return

            if result.get('success'):
                explanation = result.get('message', '执行成功')
                output = result.get('data', '')
                response = f'{explanation}\n\n--- 原始输出 ---\n{output}' if output else explanation
            else:
                response = result.get('message', '执行失败')
            self.chat_window.add_message('Agent', response, is_user=False)
        except Exception as e:
            self.chat_window.add_message('Agent', f'错误: {e}', is_user=False)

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
                self.chat_window.add_message(prefix, item.get('content', ''), is_user=(role == 'user'))
            return

        if msg_type == 'typing':
            self.chat_window.show_typing()
            return

        if msg_type == 'thinking':
            # Intent understanding visualization for demo/recording
            step = message.get('step', '')
            if step == 'intent_analysis':
                self.chat_window.add_thinking_log('🔍 意图分析', message.get('content', ''))
            elif step == 'intent_result':
                intent = message.get('intent', '')
                tool = message.get('selected_tool', '')
                params = message.get('parameters', {})
                params_str = ', '.join(f'{k}={v}' for k, v in params.items())
                self.chat_window.add_thinking_log('🎯 意图识别', f'意图: {intent}\n工具: {tool}({params_str})')
            elif step == 'tool_selection':
                tool = message.get('selected_tool', '')
                reasoning = message.get('reasoning', '')
                params = message.get('parameters', {})
                params_str = ', '.join(f'{k}={v}' for k, v in params.items())
                self.chat_window.add_thinking_log('⚙️ 工具选择', f'{reasoning}\n参数: {params_str}')
            return

        if msg_type == 'command_confirmation':
            self.chat_window.hide_typing()
            command = message.get('command', '')
            prompt = message.get('content', '高风险命令需要确认，是否继续？')
            approved = messagebox.askyesno('高风险命令确认', prompt)
            if self.ws_client:
                asyncio.run_coroutine_threadsafe(
                    self.ws_client.send_confirm(command=command, confirmed=approved),
                    self.loop
                )
            return

        if msg_type == 'stream':
            token = message.get('token', '')
            if not hasattr(self, '_stream_buffer'):
                self._stream_buffer = ''
                self.chat_window.add_message('Agent', '', is_user=False)
            self._stream_buffer += token
            self.chat_window.update_last_message(self._stream_buffer)
            return

        if msg_type == 'stream_end':
            self.chat_window.hide_typing()
            if hasattr(self, '_stream_buffer'):
                del self._stream_buffer
            return

        if msg_type == 'command_result':
            self.chat_window.hide_typing()
            explanation = message.get('explanation', '命令执行完成')
            output = message.get('output', '')
            # De-command-line: show explanation only by default, with optional raw output toggle
            self.chat_window.add_message('Agent', explanation, is_user=False, raw_output=output if output else None)
            # Log to operation panel for demo visibility
            self.chat_window.add_operation_log(
                command=message.get('command', ''),
                output=output,
                risk_level=message.get('risk_level', 'low'),
                duration_ms=message.get('duration_ms', 0)
            )
            return

        if msg_type == 'command_blocked':
            self.chat_window.hide_typing()
            content = message.get('content', '')
            self.chat_window.add_message('Agent', content, is_user=False)
            self.chat_window.add_operation_log(
                command=message.get('command', ''),
                risk_level=message.get('risk_level', 'critical'),
                error='BLOCKED'
            )
            return

        if msg_type in ('command_cancelled', 'error', 'system', 'ai_response'):
            self.chat_window.hide_typing()
            content = message.get('content', '')
            self.chat_window.add_message('Agent', content, is_user=False)
            return

        self.chat_window.hide_typing()
        fallback = message.get('content') or message.get('explanation') or str(message)
        self.chat_window.add_message('Agent', fallback, is_user=False)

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
    print('Starting Hackathon Agent Client...')

    app = HackathonAgentApp()

    def on_login(server_url, username, password):
        app.on_login(server_url, username, password)

    app.login_window = LoginWindow(on_login=on_login)
    app.login_window.create_window()


if __name__ == '__main__':
    main()
