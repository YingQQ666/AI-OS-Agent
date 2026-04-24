# Hackathon Agent Windows 客户端

## 快速开始

### 1. 安装 uv（如果还没有）

在 PowerShell 中运行：

```powershell
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### 2. 启动客户端

双击 `start.bat`，或在命令行中运行：

```cmd
cd client_windows
start.bat
```

脚本会自动：
- 创建虚拟环境（.venv）
- 安装依赖
- 启动客户端

### 3. 手动启动（可选）

```cmd
cd client_windows
uv venv
uv pip install -e .
uv run python src/main.py
```

## 连接服务端

登录窗口中填写：
- **服务器地址**：`http://<服务端IP>:8000`（如 `http://192.168.1.100:8000`）
- **用户名**：任意用户名
- **密码**：任意密码

服务端会自动注册用户（如果不存在）。

## 功能

- 自然语言系统管理（查看磁盘、进程、端口、用户等）
- 截图粘贴（Ctrl+V）发送给 AI 分析
- 深色/浅色主题切换
- 气泡式消息界面
- 高风险命令确认提示

## 依赖

- Python >= 3.10
- uv (Python 包管理器)
- Windows 10/11
