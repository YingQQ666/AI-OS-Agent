"""Login window for Linux."""

import tkinter as tk
from tkinter import messagebox


class LoginWindow:
    """Login window."""

    def __init__(self, on_login=None):
        self.on_login = on_login
        self.root = None
        self.username_entry = None
        self.password_entry = None
        self.server_entry = None

    def create_window(self):
        """Create login window."""
        self.root = tk.Tk()
        self.root.title('Hackathon Agent - 登录')
        self.root.geometry('400x350')
        self.root.resizable(False, False)

        # Title
        title = tk.Label(self.root, text='🤖 Hackathon Agent', font=('Arial', 18, 'bold'), pady=20)
        title.pack()

        # Server URL
        tk.Label(self.root, text='服务器地址:').pack()
        self.server_entry = tk.Entry(self.root, width=40)
        self.server_entry.insert(0, 'http://localhost:8000')
        self.server_entry.pack(pady=5)

        # Username
        tk.Label(self.root, text='用户名:').pack()
        self.username_entry = tk.Entry(self.root, width=40)
        self.username_entry.pack(pady=5)

        # Password
        tk.Label(self.root, text='密码:').pack()
        self.password_entry = tk.Entry(self.root, show='*', width=40)
        self.password_entry.pack(pady=5)

        # Login button
        login_btn = tk.Button(self.root, text='登录', command=self.login, bg='#4A90E2', fg='white', width=20, pady=5)
        login_btn.pack(pady=15)

        self.root.mainloop()

    def login(self):
        """Handle login."""
        server_url = self.server_entry.get().strip()
        username = self.username_entry.get().strip()
        password = self.password_entry.get().strip()

        if not server_url or not username or not password:
            messagebox.showerror('错误', '请填写所有字段')
            return

        if self.on_login:
            self.on_login(server_url, username, password)
