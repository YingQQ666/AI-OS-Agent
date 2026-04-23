"""Modern login window for Linux/Windows using tkinter."""

import tkinter as tk
from tkinter import messagebox


class LoginWindow:
    """Modern login window with card-style layout."""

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
        self.root.geometry('450x520')
        self.root.resizable(False, False)
        self.root.configure(bg='#F0F2F5')

        # Center window
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = (screen_w - 450) // 2
        y = (screen_h - 520) // 2
        self.root.geometry(f'450x520+{x}+{y}')

        # Main card frame
        card = tk.Frame(self.root, bg='white', padx=40, pady=40)
        card.place(relx=0.5, rely=0.5, anchor='center', width=400, height=480)

        # Robot icon
        icon_label = tk.Label(card, text='🤖', font=('Arial', 48), bg='white')
        icon_label.pack(pady=(0, 10))

        # Title
        title = tk.Label(
            card,
            text='Hackathon Agent',
            font=('Microsoft YaHei', 20, 'bold'),
            bg='white',
            fg='#1A1A1A'
        )
        title.pack()

        subtitle = tk.Label(
            card,
            text='智能 Linux 系统管理助手',
            font=('Microsoft YaHei', 11),
            bg='white',
            fg='#666666'
        )
        subtitle.pack(pady=(5, 25))

        # Server URL
        tk.Label(
            card,
            text='服务器地址',
            font=('Microsoft YaHei', 10),
            bg='white',
            fg='#333333'
        ).pack(anchor='w')
        self.server_entry = tk.Entry(
            card,
            width=35,
            font=('Microsoft YaHei', 11),
            relief=tk.FLAT,
            highlightthickness=1,
            highlightcolor='#4A90E2',
            highlightbackground='#E0E0E0'
        )
        self.server_entry.insert(0, 'http://localhost:8000')
        self.server_entry.pack(pady=(5, 15), ipady=5)

        # Username
        tk.Label(
            card,
            text='用户名',
            font=('Microsoft YaHei', 10),
            bg='white',
            fg='#333333'
        ).pack(anchor='w')
        self.username_entry = tk.Entry(
            card,
            width=35,
            font=('Microsoft YaHei', 11),
            relief=tk.FLAT,
            highlightthickness=1,
            highlightcolor='#4A90E2',
            highlightbackground='#E0E0E0'
        )
        self.username_entry.pack(pady=(5, 15), ipady=5)

        # Password
        tk.Label(
            card,
            text='密码',
            font=('Microsoft YaHei', 10),
            bg='white',
            fg='#333333'
        ).pack(anchor='w')
        self.password_entry = tk.Entry(
            card,
            width=35,
            font=('Microsoft YaHei', 11),
            show='*',
            relief=tk.FLAT,
            highlightthickness=1,
            highlightcolor='#4A90E2',
            highlightbackground='#E0E0E0'
        )
        self.password_entry.pack(pady=(5, 25), ipady=5)

        # Login button
        login_btn = tk.Button(
            card,
            text='登 录',
            command=self.login,
            bg='#4A90E2',
            fg='white',
            font=('Microsoft YaHei', 12, 'bold'),
            relief=tk.FLAT,
            width=25,
            cursor='hand2'
        )
        login_btn.pack(pady=10, ipady=5)

        # Auto-fill from env
        import os
        auto_username = os.environ.get('HACKATHON_USERNAME', '')
        auto_password = os.environ.get('HACKATHON_PASSWORD', '')
        auto_server = os.environ.get('HACKATHON_SERVER', '')
        if auto_server:
            self.server_entry.delete(0, tk.END)
            self.server_entry.insert(0, auto_server)
        if auto_username:
            self.username_entry.insert(0, auto_username)
        if auto_password:
            self.password_entry.insert(0, auto_password)

        # Auto-login
        if os.environ.get('HACKATHON_AUTO_LOGIN', '0') == '1':
            self.root.after(500, self.login)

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
