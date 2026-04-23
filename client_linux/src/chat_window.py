"""Simple chat window for Linux using tkinter."""

import tkinter as tk
import os
import io
import base64
from tkinter import scrolledtext, END


try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


DEBUG_UI = os.environ.get('HACKATHON_DEBUG_UI', '0') == '1'


class ChatWindow:
    """Simple chat window with image paste support."""

    def __init__(self, on_send=None, on_close=None, host_window=None):
        self.on_send = on_send
        self.on_close = on_close
        self.host_window = host_window
        self.root = None
        self.input_entry = None
        self.chat_area = None
        self.pending_images = []  # List of base64 encoded images

    def create_window(self):
        """Create the chat window."""
        if DEBUG_UI:
            print('[UI] create_window: start', flush=True)
        if self.host_window is not None:
            if DEBUG_UI:
                print('[UI] create_window: reuse host window', flush=True)
            self.root = self.host_window
            for child in self.root.winfo_children():
                child.destroy()
        else:
            if DEBUG_UI:
                print('[UI] create_window: create new toplevel', flush=True)
            self.root = tk.Toplevel()
            self.root.deiconify()

        if DEBUG_UI:
            print('[UI] create_window: configure window meta', flush=True)
        self.root.title('Hackathon Agent - Linux 客户端')
        self.root.geometry('500x600')
        self.root.protocol('WM_DELETE_WINDOW', self.hide)

        # Title bar
        title = tk.Label(self.root, text='Hackathon Agent', font=('Arial', 14, 'bold'), bg='#4A90E2', fg='white', pady=10)
        title.pack(fill=tk.X)
        if DEBUG_UI:
            print('[UI] create_window: title ready', flush=True)

        # Chat area
        self.chat_area = scrolledtext.ScrolledText(
            self.root,
            wrap=tk.WORD,
            font=('Arial', 11),
            bg='#F5F5F5',
            state='disabled'
        )
        self.chat_area.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        if DEBUG_UI:
            print('[UI] create_window: chat area ready', flush=True)

        # Pending images label
        self.images_label = tk.Label(self.root, text='', font=('Arial', 9), fg='#666666', bg='#F5F5F5')
        self.images_label.pack(fill=tk.X, padx=10, pady=(0, 0))

        # Input area
        input_frame = tk.Frame(self.root)
        input_frame.pack(fill=tk.X, padx=10, pady=10)

        self.input_entry = tk.Entry(input_frame, font=('Arial', 12))
        self.input_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.input_entry.bind('<Return>', lambda e: self.send_message())
        # Bind Ctrl+V for image paste
        self.input_entry.bind('<Control-v>', self._on_paste)

        send_btn = tk.Button(input_frame, text='发送', command=self.send_message, bg='#4A90E2', fg='white', padx=15)
        send_btn.pack(side=tk.RIGHT, padx=(10, 0))

        # Clear images button
        clear_img_btn = tk.Button(input_frame, text='清除图片', command=self._clear_images, bg='#999999', fg='white', padx=10)
        clear_img_btn.pack(side=tk.RIGHT, padx=(5, 0))

        if DEBUG_UI:
            print('[UI] create_window: input area ready', flush=True)

        self.add_message('Agent: 你好！我是 Hackathon Agent。有什么可以帮助你的吗？\n', is_user=False)
        if DEBUG_UI:
            print('[UI] create_window: done', flush=True)

    def _on_paste(self, event):
        """Handle Ctrl+V paste event. Detect images in clipboard."""
        if not PIL_AVAILABLE:
            return  # Let default paste handle text

        try:
            # Try to get image from clipboard
            image = self._get_clipboard_image()
            if image:
                self._add_pending_image(image)
                return 'break'  # Prevent default text paste
        except Exception as e:
            if DEBUG_UI:
                print(f'[UI] paste error: {e}', flush=True)

        # If no image, let default paste handle it
        return None

    def _get_clipboard_image(self):
        """Try to get image from system clipboard."""
        try:
            # Try tkinter clipboard image first
            self.root.clipboard_clear()
            self.root.update()
            # Check if clipboard has image data
            import subprocess
            # Try xclip for image data
            result = subprocess.run(
                ['xclip', '-selection', 'clipboard', '-t', 'image/png', '-o'],
                capture_output=True, timeout=2
            )
            if result.returncode == 0 and result.stdout:
                return Image.open(io.BytesIO(result.stdout))
        except Exception:
            pass

        try:
            # Try image/jpeg
            result = subprocess.run(
                ['xclip', '-selection', 'clipboard', '-t', 'image/jpeg', '-o'],
                capture_output=True, timeout=2
            )
            if result.returncode == 0 and result.stdout:
                return Image.open(io.BytesIO(result.stdout))
        except Exception:
            pass

        return None

    def _add_pending_image(self, image):
        """Add an image to pending list and show thumbnail."""
        # Resize for display thumbnail
        thumb = image.copy()
        thumb.thumbnail((80, 80))
        photo = ImageTk.PhotoImage(thumb)

        # Store base64 of original image
        buf = io.BytesIO()
        # Convert to PNG for consistency
        if image.mode in ('RGBA', 'P'):
            image = image.convert('RGBA')
        image.save(buf, format='PNG')
        b64 = base64.b64encode(buf.getvalue()).decode('utf-8')
        self.pending_images.append(b64)

        # Show thumbnail in chat area
        self.chat_area.config(state='normal')
        self.chat_area.insert(END, '[图片已粘贴]\n')
        self.chat_area.config(state='disabled')
        self.chat_area.see(END)

        self._update_images_label()

    def _update_images_label(self):
        """Update the pending images label."""
        if self.pending_images:
            self.images_label.config(text=f'待发送图片: {len(self.pending_images)} 张')
        else:
            self.images_label.config(text='')

    def _clear_images(self):
        """Clear pending images."""
        self.pending_images.clear()
        self._update_images_label()

    def send_message(self):
        """Send message with any pending images."""
        msg = self.input_entry.get().strip()
        if not msg and not self.pending_images:
            return

        display_msg = f'你: {msg}\n' if msg else '你: [图片]\n'
        self.add_message(display_msg, is_user=True)
        self.input_entry.delete(0, END)

        # Include images in send callback
        images = self.pending_images.copy()
        self.pending_images.clear()
        self._update_images_label()

        if self.on_send:
            self.on_send(msg, images)

    def add_message(self, message, is_user=True):
        """Add message to chat area."""
        self.chat_area.config(state='normal')
        self.chat_area.insert(END, message)
        self.chat_area.config(state='disabled')
        self.chat_area.see(END)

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
