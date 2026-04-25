"""Modern chat window for Linux/Windows using tkinter with bubble messages and themes."""

import tkinter as tk
import os
import io
import base64
import platform
from tkinter import scrolledtext, END, messagebox


try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


DEBUG_UI = os.environ.get('HACKATHON_DEBUG_UI', '0') == '1'
SYSTEM = platform.system()  # 'Linux', 'Windows', 'Darwin'


# Theme definitions
THEMES = {
    "light": {
        "bg": "#F0F2F5",
        "chat_bg": "#FFFFFF",
        "user_bubble": "#DCF8C6",
        "ai_bubble": "#E8E8E8",
        "user_text": "#000000",
        "ai_text": "#000000",
        "input_bg": "#FFFFFF",
        "input_border": "#CCCCCC",
        "title_bg": "#4A90E2",
        "title_text": "#FFFFFF",
        "button_bg": "#4A90E2",
        "button_text": "#FFFFFF",
        "timestamp": "#999999",
        "scrollbar": "#CCCCCC",
    },
    "dark": {
        "bg": "#1E1E1E",
        "chat_bg": "#252526",
        "user_bubble": "#0E639C",
        "ai_bubble": "#3C3C3C",
        "user_text": "#FFFFFF",
        "ai_text": "#D4D4D4",
        "input_bg": "#3C3C3C",
        "input_border": "#555555",
        "title_bg": "#007ACC",
        "title_text": "#FFFFFF",
        "button_bg": "#0E639C",
        "button_text": "#FFFFFF",
        "timestamp": "#808080",
        "scrollbar": "#424242",
    }
}


class ChatWindow:
    """Modern chat window with bubble messages, themes, and image paste support."""

    def __init__(self, on_send=None, on_close=None, host_window=None, theme="light"):
        self.on_send = on_send
        self.on_close = on_close
        self.host_window = host_window
        self.root = None
        self.input_entry = None
        self.chat_canvas = None
        self.chat_frame = None
        self.pending_images = []
        self.theme = theme
        self.colors = THEMES[theme]
        self.image_refs = []  # Keep references to prevent GC
        self.typing_label = None
        self.last_message_widget = None  # Reference for streaming updates

    def create_window(self):
        """Create the chat window."""
        if DEBUG_UI:
            print('[UI] create_window: start', flush=True)
        if self.host_window is not None:
            self.root = self.host_window
            for child in self.root.winfo_children():
                child.destroy()
        else:
            # Use tk.Tk as the main window to avoid stray empty root window
            # when the login window (another Tk) has been destroyed.
            self.root = tk.Tk()
            self.root.deiconify()
            # Withdraw any stray default root that may have been created
            try:
                import tkinter as _tk
                if _tk._default_root and _tk._default_root != self.root and _tk._default_root.winfo_exists():
                    _tk._default_root.withdraw()
            except Exception:
                pass

        self.root.title('Hackathon Agent')
        self.root.geometry('600x700')
        self.root.configure(bg=self.colors["bg"])
        self.root.protocol('WM_DELETE_WINDOW', self.hide)

        # Title bar
        title_frame = tk.Frame(self.root, bg=self.colors["title_bg"], height=50)
        title_frame.pack(fill=tk.X)
        title_frame.pack_propagate(False)
        title = tk.Label(
            title_frame,
            text='[AI] Hackathon Agent',
            font=('Microsoft YaHei', 14, 'bold'),
            bg=self.colors["title_bg"],
            fg=self.colors["title_text"]
        )
        title.pack(side=tk.LEFT, padx=15, pady=10)

        # Theme toggle
        theme_btn = tk.Label(
            title_frame,
            text='Dark' if self.theme == 'light' else 'Light',
            font=('Arial', 12),
            bg=self.colors["title_bg"],
            fg=self.colors["title_text"],
            cursor='hand2'
        )
        theme_btn.pack(side=tk.RIGHT, padx=15, pady=10)
        theme_btn.bind('<Button-1>', lambda e: self._toggle_theme())

        # Chat canvas with scrollbar
        canvas_frame = tk.Frame(self.root, bg=self.colors["bg"])
        canvas_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(10, 0))

        self.chat_canvas = tk.Canvas(
            canvas_frame,
            bg=self.colors["chat_bg"],
            highlightthickness=0
        )
        scrollbar = tk.Scrollbar(canvas_frame, command=self.chat_canvas.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.chat_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.chat_canvas.configure(yscrollcommand=scrollbar.set)

        self.chat_frame = tk.Frame(self.chat_canvas, bg=self.colors["chat_bg"])
        self.chat_canvas.create_window((0, 0), window=self.chat_frame, anchor='nw', width=580)
        self.chat_frame.bind('<Configure>', lambda e: self.chat_canvas.configure(
            scrollregion=self.chat_canvas.bbox('all')
        ))

        # Pending images area
        self.images_frame = tk.Frame(self.root, bg=self.colors["bg"])
        self.images_frame.pack(fill=tk.X, padx=10, pady=(5, 0))

        # Input area
        input_outer = tk.Frame(self.root, bg=self.colors["bg"])
        input_outer.pack(fill=tk.X, padx=10, pady=10)

        input_container = tk.Frame(
            input_outer,
            bg=self.colors["input_bg"],
            highlightbackground=self.colors["input_border"],
            highlightthickness=1
        )
        input_container.pack(fill=tk.X, expand=True)

        self.input_entry = tk.Entry(
            input_container,
            font=('Microsoft YaHei', 12),
            bg=self.colors["input_bg"],
            fg=self.colors["user_text"] if self.theme == 'light' else self.colors["ai_text"],
            relief=tk.FLAT,
            bd=0
        )
        self.input_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10, pady=8)
        self.input_entry.bind('<Return>', lambda e: self.send_message())
        self.input_entry.bind('<Control-v>', self._on_paste)

        send_btn = tk.Button(
            input_container,
            text='发送',
            font=('Arial', 14),
            command=self.send_message,
            bg=self.colors["button_bg"],
            fg=self.colors["button_text"],
            relief=tk.FLAT,
            padx=15,
            cursor='hand2'
        )
        send_btn.pack(side=tk.RIGHT, padx=(5, 5), pady=5)

        # Status label
        self.status_label = tk.Label(
            self.root,
            text='',
            font=('Arial', 9),
            fg=self.colors["timestamp"],
            bg=self.colors["bg"]
        )
        self.status_label.pack(fill=tk.X, padx=10, pady=(0, 5))

        # Operation log panel (for demo visibility)
        self._create_operation_log_panel()

        self.add_message('Agent', '你好！我是 Hackathon Agent。有什么可以帮助你的吗？', is_user=False)

    def _create_operation_log_panel(self):
        """Create a collapsible operation log panel at the bottom for demo visibility."""
        self.log_panel_visible = False

        # Toggle button
        self.log_toggle_btn = tk.Label(
            self.root,
            text='▶ 显示操作日志',
            font=('Microsoft YaHei', 9),
            fg=self.colors["button_bg"],
            bg=self.colors["bg"],
            cursor='hand2'
        )
        self.log_toggle_btn.pack(fill=tk.X, padx=10, pady=(0, 2))
        self.log_toggle_btn.bind('<Button-1>', lambda e: self._toggle_log_panel())

        # Log container
        self.log_container = tk.Frame(self.root, bg=self.colors["bg"])
        # Initially hidden

        # Log text area with scrollbar
        log_bg = '#1E1E1E' if self.theme == 'dark' else '#F5F5F5'
        log_fg = '#D4D4D4' if self.theme == 'dark' else '#333333'

        self.log_text = tk.Text(
            self.log_container,
            height=8,
            font=('Consolas', 10),
            bg=log_bg,
            fg=log_fg,
            wrap=tk.WORD,
            state=tk.DISABLED
        )
        log_scrollbar = tk.Scrollbar(self.log_container, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scrollbar.set)

        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(5, 0), pady=5)
        log_scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 5), pady=5)

        # Tag configurations for colored log levels
        self.log_text.tag_config('timestamp', foreground='#808080')
        self.log_text.tag_config('command', foreground='#4EC9B0')
        self.log_text.tag_config('output', foreground='#CE9178')
        self.log_text.tag_config('risk_low', foreground='#4CAF50')
        self.log_text.tag_config('risk_medium', foreground='#FF9800')
        self.log_text.tag_config('risk_high', foreground='#F44336')
        self.log_text.tag_config('risk_critical', foreground='#9C27B0')
        self.log_text.tag_config('error', foreground='#F44336')
        self.log_text.tag_config('separator', foreground='#808080')

    def _toggle_log_panel(self):
        """Toggle the operation log panel visibility."""
        if not hasattr(self, '_log_panel_user_hidden'):
            self._log_panel_user_hidden = False
        if self.log_panel_visible:
            self.log_container.pack_forget()
            self.log_toggle_btn.config(text='▶ 显示操作日志')
            self.log_panel_visible = False
            self._log_panel_user_hidden = True
        else:
            self.log_container.pack(fill=tk.X, padx=10, pady=(0, 5), before=self.log_toggle_btn)
            self.log_toggle_btn.config(text='▼ 隐藏操作日志')
            self.log_panel_visible = True
            self._log_panel_user_hidden = False

    def add_operation_log(self, command='', output='', risk_level='low', duration_ms=0, error=''):
        """Add an entry to the operation log panel.
        This makes the agent's actions visible for demo/recording purposes.
        """
        if not hasattr(self, 'log_text') or not self.log_text:
            return

        import time
        timestamp = time.strftime('%H:%M:%S')

        self.log_text.configure(state=tk.NORMAL)

        # Timestamp
        self.log_text.insert(tk.END, f'[{timestamp}] ', 'timestamp')

        # Risk level badge
        risk_tag = f'risk_{risk_level}'
        self.log_text.insert(tk.END, f'[{risk_level.upper()}] ', risk_tag)

        # Command
        if command:
            self.log_text.insert(tk.END, f'{command}\n', 'command')

        # Duration
        if duration_ms > 0:
            self.log_text.insert(tk.END, f'  耗时: {duration_ms:.0f}ms  ', 'timestamp')

        # Output
        if output:
            # Truncate very long output
            display_output = output[:500] + '...' if len(output) > 500 else output
            self.log_text.insert(tk.END, f'\n  输出: {display_output}\n', 'output')

        # Error
        if error:
            self.log_text.insert(tk.END, f'  错误: {error}\n', 'error')

        self.log_text.insert(tk.END, '─' * 60 + '\n', 'separator')
        self.log_text.configure(state=tk.DISABLED)
        self.log_text.see(tk.END)

        # Auto-show log panel on first operation only if user hasn't manually hidden it
        if not hasattr(self, '_log_panel_user_hidden'):
            self._log_panel_user_hidden = False
        if not self.log_panel_visible and command and not self._log_panel_user_hidden:
            self._toggle_log_panel()

    def add_thinking_log(self, step_title, content):
        """Add an intent understanding step to the operation log panel.
        This visualizes how the agent parses natural language into tool calls.
        """
        if not hasattr(self, 'log_text') or not self.log_text:
            return

        import time
        timestamp = time.strftime('%H:%M:%S')

        self.log_text.configure(state=tk.NORMAL)

        # Step header with emoji
        self.log_text.insert(tk.END, f'[{timestamp}] ', 'timestamp')
        self.log_text.insert(tk.END, f'{step_title}\n', 'command')

        # Content
        if content:
            for line in content.split('\n'):
                self.log_text.insert(tk.END, f'  {line}\n', 'output')

        self.log_text.insert(tk.END, '─' * 60 + '\n', 'separator')
        self.log_text.configure(state=tk.DISABLED)
        self.log_text.see(tk.END)

        # Auto-show log panel on first thinking step only if user hasn't manually hidden it
        if not hasattr(self, '_log_panel_user_hidden'):
            self._log_panel_user_hidden = False
        if not self.log_panel_visible and not self._log_panel_user_hidden:
            self._toggle_log_panel()

    def _toggle_theme(self):
        """Toggle between light and dark themes."""
        self.theme = 'dark' if self.theme == 'light' else 'light'
        self.colors = THEMES[self.theme]
        # Recreate window with new theme
        self.create_window()

    def _on_paste(self, event):
        """Handle Ctrl+V paste event. Detect images in clipboard."""
        if not PIL_AVAILABLE:
            self._show_status('PIL not available, cannot paste images')
            return None

        try:
            image = self._get_clipboard_image()
            if image:
                self._add_pending_image(image)
                return 'break'
        except Exception as e:
            if DEBUG_UI:
                print(f'[UI] paste error: {e}', flush=True)
            self._show_status(f'粘贴失败: {e}')

        return None

    def _get_clipboard_image(self):
        """Try to get image from system clipboard. Cross-platform."""
        # Method 1: PIL ImageGrab (Windows primary, Linux with gnome-screenshot)
        if PIL_AVAILABLE:
            try:
                from PIL import ImageGrab
                img = ImageGrab.grabclipboard()
                if img is not None:
                    return img
            except Exception:
                pass

        # Method 2: xclip on Linux
        if SYSTEM == 'Linux':
            for fmt in ['image/png', 'image/jpeg', 'image/bmp', 'image/webp']:
                try:
                    result = subprocess.run(
                        ['xclip', '-selection', 'clipboard', '-t', fmt, '-o'],
                        capture_output=True, timeout=2
                    )
                    if result.returncode == 0 and result.stdout:
                        return Image.open(io.BytesIO(result.stdout))
                except Exception:
                    continue

        # Method 3: tkinter clipboard (text only, but try anyway)
        try:
            data = self.root.clipboard_get()
            # If it's a file path to an image, try to open it
            if isinstance(data, str) and os.path.isfile(data):
                ext = os.path.splitext(data)[1].lower()
                if ext in ('.png', '.jpg', '.jpeg', '.bmp', '.webp', '.gif'):
                    return Image.open(data)
        except Exception:
            pass

        return None

    def _add_pending_image(self, image):
        """Add an image to pending list and show thumbnail."""
        # Resize for storage (max 1920 width to keep size reasonable)
        max_size = (1920, 1920)
        if image.width > max_size[0] or image.height > max_size[1]:
            image.thumbnail(max_size)

        # Store base64 of original image
        buf = io.BytesIO()
        if image.mode in ('RGBA', 'P'):
            image = image.convert('RGBA')
        image.save(buf, format='PNG')
        b64 = base64.b64encode(buf.getvalue()).decode('utf-8')
        self.pending_images.append(b64)

        # Show thumbnail
        thumb = image.copy()
        thumb.thumbnail((60, 60))
        photo = ImageTk.PhotoImage(thumb)
        self.image_refs.append(photo)

        thumb_label = tk.Label(
            self.images_frame,
            image=photo,
            bg=self.colors["bg"],
            cursor='hand2'
        )
        thumb_label.pack(side=tk.LEFT, padx=(0, 5))
        thumb_label.bind('<Button-1>', lambda e, img=image: self._show_image_preview(img))

        self._show_status(f'已粘贴 {len(self.pending_images)} 张图片，按发送上传')

    def _show_image_preview(self, image):
        """Show full-size image preview in a popup."""
        preview = tk.Toplevel(self.root)
        preview.title('图片预览')

        # Scale to fit screen but keep aspect ratio
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        max_w, max_h = int(screen_w * 0.8), int(screen_h * 0.8)

        img_copy = image.copy()
        if img_copy.width > max_w or img_copy.height > max_h:
            img_copy.thumbnail((max_w, max_h))

        photo = ImageTk.PhotoImage(img_copy)
        self.image_refs.append(photo)

        label = tk.Label(preview, image=photo)
        label.pack()
        preview.transient(self.root)
        preview.grab_set()

    def _clear_images(self):
        """Clear pending images."""
        self.pending_images.clear()
        for child in self.images_frame.winfo_children():
            child.destroy()
        self._show_status('')

    def _show_status(self, text):
        """Show status text."""
        self.status_label.config(text=text)

    def send_message(self):
        """Send message with any pending images."""
        msg = self.input_entry.get().strip()
        if not msg and not self.pending_images:
            return

        display_text = msg if msg else '[图片]'
        self.add_message('你', display_text, is_user=True, images=self.pending_images.copy())
        self.input_entry.delete(0, END)

        images = self.pending_images.copy()
        self.pending_images.clear()
        self.images_frame.destroy()
        self.images_frame = tk.Frame(self.root, bg=self.colors["bg"])
        self.images_frame.pack(fill=tk.X, padx=10, pady=(5, 0))
        self._show_status('')

        if self.on_send:
            self.on_send(msg, images)

    def add_message(self, sender, text, is_user=True, images=None, raw_output=None):
        """Add a bubble message to chat area.
        If raw_output is provided, show a toggle to reveal it (de-command-line experience).
        """
        msg_frame = tk.Frame(self.chat_frame, bg=self.colors["chat_bg"])
        msg_frame.pack(fill=tk.X, padx=10, pady=5)

        # Avatar
        avatar_text = 'User' if is_user else 'AI'
        avatar = tk.Label(
            msg_frame,
            text=avatar_text,
            font=('Arial', 16),
            bg=self.colors["chat_bg"]
        )

        # Bubble
        bubble_color = self.colors["user_bubble"] if is_user else self.colors["ai_bubble"]
        text_color = self.colors["user_text"] if is_user else self.colors["ai_text"]

        bubble_frame = tk.Frame(msg_frame, bg=bubble_color, padx=12, pady=8)

        # Sender name
        name_label = tk.Label(
            bubble_frame,
            text=sender,
            font=('Microsoft YaHei', 9, 'bold'),
            bg=bubble_color,
            fg=text_color
        )
        name_label.pack(anchor='w')

        # Message text - use Text widget for native selection/copy support
        text_widget = tk.Text(
            bubble_frame,
            font=('Microsoft YaHei', 11),
            bg=bubble_color,
            fg=text_color,
            wrap=tk.WORD,
            height=1,
            width=50,
            padx=0,
            pady=0,
            relief=tk.FLAT,
            highlightthickness=0,
            selectbackground='#4A90E2',
            selectforeground='white'
        )
        text_widget.insert(tk.END, text)
        text_widget.config(state=tk.DISABLED)
        lines = text.split('\n')
        estimated_height = min(max(len(lines), 1), 30)
        for line in lines:
            if len(line) > 50:
                estimated_height += len(line) // 50
        text_widget.config(height=estimated_height)
        text_widget.pack(anchor='w', pady=(2, 0), fill=tk.X)

        # Raw output toggle (de-command-line feature)
        if raw_output and not is_user:
            raw_container = tk.Frame(bubble_frame, bg=bubble_color)
            raw_container.pack(anchor='w', fill=tk.X, pady=(5, 0))

            raw_text = tk.Text(
                raw_container,
                font=('Consolas', 9),
                bg=self.colors["chat_bg"] if self.theme == 'light' else '#1E1E1E',
                fg=text_color,
                wrap=tk.WORD,
                height=1,
                width=50,
                padx=5,
                pady=5,
                relief=tk.FLAT,
                highlightthickness=0
            )
            raw_text.insert(tk.END, raw_output)
            raw_text.config(state=tk.DISABLED)
            raw_lines = raw_output.split('\n')
            raw_height = min(max(len(raw_lines), 1), 15)
            for line in raw_lines:
                if len(line) > 50:
                    raw_height += len(line) // 50
            raw_text.config(height=raw_height)

            def _toggle_raw():
                if raw_text.winfo_viewable():
                    raw_text.pack_forget()
                    toggle_btn.config(text='显示原始输出')
                else:
                    raw_text.pack(fill=tk.X, expand=True)
                    toggle_btn.config(text='隐藏原始输出')
                    self.chat_canvas.update_idletasks()
                    self.chat_canvas.yview_moveto(1.0)

            toggle_btn = tk.Label(
                raw_container,
                text='显示原始输出',
                font=('Microsoft YaHei', 9),
                bg=bubble_color,
                fg='#4A90E2',
                cursor='hand2'
            )
            toggle_btn.pack(anchor='w')
            toggle_btn.bind('<Button-1>', lambda e: _toggle_raw())
            # Initially hidden
            raw_text.pack(fill=tk.X, expand=True)
            raw_text.pack_forget()

        # Save reference to last AI message widget for streaming
        if not is_user:
            self.last_message_widget = text_widget
            self.last_message_frame = msg_frame

        # Images
        if images and PIL_AVAILABLE:
            for img_b64 in images:
                try:
                    img_data = base64.b64decode(img_b64)
                    img = Image.open(io.BytesIO(img_data))
                    thumb = img.copy()
                    thumb.thumbnail((200, 200))
                    photo = ImageTk.PhotoImage(thumb)
                    self.image_refs.append(photo)

                    img_label = tk.Label(bubble_frame, image=photo, bg=bubble_color, cursor='hand2')
                    img_label.pack(anchor='w', pady=(5, 0))
                    img_label.bind('<Button-1>', lambda e, image=img: self._show_image_preview(image))
                except Exception:
                    pass

        # Layout
        if is_user:
            avatar.pack(side=tk.RIGHT, padx=(5, 0))
            bubble_frame.pack(side=tk.RIGHT)
            msg_frame.pack_configure(anchor='e')
        else:
            avatar.pack(side=tk.LEFT, padx=(0, 5))
            bubble_frame.pack(side=tk.LEFT)
            msg_frame.pack_configure(anchor='w')

        # Scroll to bottom
        self.chat_canvas.update_idletasks()
        self.chat_canvas.yview_moveto(1.0)

    def update_last_message(self, text):
        """Update the last AI message text (for streaming)."""
        if self.last_message_widget and self.last_message_widget.winfo_exists():
            self.last_message_widget.config(state=tk.NORMAL)
            self.last_message_widget.delete('1.0', tk.END)
            self.last_message_widget.insert(tk.END, text)
            self.last_message_widget.config(state=tk.DISABLED)
            # Recalculate height
            lines = text.split('\n')
            estimated_height = min(max(len(lines), 1), 30)
            for line in lines:
                if len(line) > 50:
                    estimated_height += len(line) // 50
            self.last_message_widget.config(height=estimated_height)
            self.chat_canvas.update_idletasks()
            self.chat_canvas.yview_moveto(1.0)
        else:
            # Fallback: add as new message if no last widget
            self.add_message('Agent', text, is_user=False)

    def show_typing(self):
        """Show typing indicator."""
        if self.typing_label:
            self.hide_typing()

        self.typing_label = tk.Label(
            self.chat_frame,
            text='AI Agent 正在输入...',
            font=('Microsoft YaHei', 10, 'italic'),
            fg=self.colors["timestamp"],
            bg=self.colors["chat_bg"]
        )
        self.typing_label.pack(anchor='w', padx=10, pady=5)
        self.chat_canvas.update_idletasks()
        self.chat_canvas.yview_moveto(1.0)

    def hide_typing(self):
        """Hide typing indicator."""
        if self.typing_label:
            self.typing_label.destroy()
            self.typing_label = None

    def _make_links_clickable(self, text_widget, text, bg_color):
        """Make any URLs in text clickable."""
        import re
        url_pattern = r'https?://[^\s<>"\')\]]+'
        for match in re.finditer(url_pattern, text):
            start_idx = f"1.{match.start()}"
            end_idx = f"1.{match.end()}"
            text_widget.tag_config("link", foreground="#4A90E2", underline=True)
            text_widget.tag_add("link", start_idx, end_idx)

    def _add_copy_menu(self, widget, text):
        """Add right-click context menu to copy text."""
        menu = tk.Menu(widget, tearoff=0)
        menu.add_command(label='复制', command=lambda: self._copy_text(text))
        menu.add_command(label='复制全部', command=lambda: self._copy_text(text))

        def show_menu(event):
            menu.post(event.x_root, event.y_root)

        widget.bind('<Button-3>', show_menu)  # Right-click on Windows/Linux
        widget.bind('<Control-Button-1>', show_menu)  # macOS right-click

    def _copy_text(self, text):
        """Copy text to clipboard."""
        if self.root:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)

    def _on_voice_button(self):
        """Placeholder for voice input functionality."""
        self._show_status('语音输入功能即将推出')
        # Future: integrate speech_recognition library
        # import speech_recognition as sr
        # r = sr.Recognizer()
        # with sr.Microphone() as source:
        #     audio = r.listen(source)
        #     text = r.recognize_google(audio, language='zh-CN')
        #     self.input_entry.insert(tk.END, text)

    def show(self):
        """Show the window."""
        if not self.root:
            self.create_window()
        self.root.deiconify()
        self.root.update_idletasks()
        self.root.lift()
        try:
            self.root.focus_force()
        except Exception:
            pass

    def hide(self):
        """Hide the window."""
        if self.root:
            self.root.withdraw()

    def run(self):
        """Run the main loop."""
        if not self.root:
            self.create_window()
        self.root.mainloop()
