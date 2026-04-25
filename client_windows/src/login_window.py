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
        self.root.geometry('420x550')
        self.root.resizable(False, False)
        self.root.configure(bg='#F0F2F5')

        # Center window
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = (screen_w - 420) // 2
        y = (screen_h - 550) // 2
        self.root.geometry(f'420x550+{x}+{y}')

        # Main card frame with padding
        card = tk.Frame(self.root, bg='white')
        card.pack(expand=True, fill=tk.BOTH, padx=20, pady=20)

        # Robot icon (use text to avoid emoji rendering issues)
        icon_label = tk.Label(card, text='[AI]', font=('Arial', 32), bg='white', fg='#4A90E2')
        icon_label.pack(pady=(20, 5))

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

        # Form container
        form = tk.Frame(card, bg='white', padx=20)
        form.pack(fill=tk.X)

        # Server URL
        tk.Label(
            form,
            text='服务器地址',
            font=('Microsoft YaHei', 10),
            bg='white',
            fg='#333333'
        ).pack(anchor='w')
        self.server_entry = tk.Entry(
            form,
            width=35,
            font=('Microsoft YaHei', 11),
            relief=tk.FLAT,
            highlightthickness=1,
            highlightcolor='#4A90E2',
            highlightbackground='#E0E0E0'
        )
        self.server_entry.insert(0, 'http://192.168.5.3:8000')
        self.server_entry.pack(fill=tk.X, pady=(5, 15), ipady=5)

        # Username
        tk.Label(
            form,
            text='用户名',
            font=('Microsoft YaHei', 10),
            bg='white',
            fg='#333333'
        ).pack(anchor='w')
        self.username_entry = tk.Entry(
            form,
            width=35,
            font=('Microsoft YaHei', 11),
            relief=tk.FLAT,
            highlightthickness=1,
            highlightcolor='#4A90E2',
            highlightbackground='#E0E0E0'
        )
        self.username_entry.pack(fill=tk.X, pady=(5, 15), ipady=5)

        # Password
        tk.Label(
            form,
            text='密码',
            font=('Microsoft YaHei', 10),
            bg='white',
            fg='#333333'
        ).pack(anchor='w')
        self.password_entry = tk.Entry(
            form,
            width=35,
            font=('Microsoft YaHei', 11),
            show='*',
            relief=tk.FLAT,
            highlightthickness=1,
            highlightcolor='#4A90E2',
            highlightbackground='#E0E0E0'
        )
        self.password_entry.pack(fill=tk.X, pady=(5, 25), ipady=5)

        # Login button
        self._login_btn = tk.Button(
            form,
            text='登 录',
            command=self.login,
            bg='#4A90E2',
            fg='white',
            font=('Microsoft YaHei', 12, 'bold'),
            relief=tk.FLAT,
            cursor='hand2'
        )
        self._login_btn.pack(fill=tk.X, pady=10, ipady=5)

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

        # Show loading indicator and disable button
        self._set_loading(True)

        if self.on_login:
            self.on_login(server_url, username, password)

    def _set_loading(self, loading: bool):
        """Toggle loading state of the login button."""
        if not self.root:
            return
        # Store reference to login button for reliable access
        if not hasattr(self, '_login_btn') or not self._login_btn.winfo_exists():
            # Fallback: search recursively
            self._login_btn = self._find_login_button(self.root)
        if self._login_btn and self._login_btn.winfo_exists():
            if loading:
                self._login_btn.config(text='登录中...', state='disabled')
            else:
                self._login_btn.config(text='登 录', state='normal')

    def _find_login_button(self, widget):
        """Recursively find the login button."""
        for child in widget.winfo_children():
            if isinstance(child, tk.Button) and '登录' in child.cget('text'):
                return child
            result = self._find_login_button(child)
            if result:
                return result
        return None

    def show_error(self, msg: str):
        """Show error and re-enable login button."""
        self._set_loading(False)
        messagebox.showerror('登录失败', msg)

    def destroy(self):
        """Destroy login window."""
        if self.root:
            self.root.destroy()
            self.root = None
