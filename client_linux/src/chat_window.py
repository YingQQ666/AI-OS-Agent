"""Simple chat window for Linux using tkinter."""

import tkinter as tk
import os
from tkinter import scrolledtext, END


DEBUG_UI = os.environ.get('HACKATHON_DEBUG_UI', '0') == '1'


class ChatWindow:
    """Simple chat window."""

    def __init__(self, on_send=None, on_close=None, host_window=None):
        self.on_send = on_send
        self.on_close = on_close
        self.host_window = host_window
        self.root = None
        self.input_entry = None
        self.chat_area = None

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

        # Input area
        input_frame = tk.Frame(self.root)
        input_frame.pack(fill=tk.X, padx=10, pady=10)

        self.input_entry = tk.Entry(input_frame, font=('Arial', 12))
        self.input_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.input_entry.bind('<Return>', lambda e: self.send_message())

        send_btn = tk.Button(input_frame, text='发送', command=self.send_message, bg='#4A90E2', fg='white', padx=15)
        send_btn.pack(side=tk.RIGHT, padx=(10, 0))
        if DEBUG_UI:
            print('[UI] create_window: input area ready', flush=True)

        self.add_message('Agent: 你好！我是 Hackathon Agent。有什么可以帮助你的吗？\n', is_user=False)
        if DEBUG_UI:
            print('[UI] create_window: done', flush=True)

    def send_message(self):
        """Send message."""
        msg = self.input_entry.get().strip()
        if not msg:
            return

        self.add_message(f'你: {msg}\n', is_user=True)
        self.input_entry.delete(0, END)

        if self.on_send:
            self.on_send(msg)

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
