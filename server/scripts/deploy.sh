#!/bin/bash
# Ubuntu 22.04 一键部署脚本

set -e

echo "=== Hackathon Agent Server 部署脚本 ==="
echo "目标: Ubuntu 22.04"
echo ""

# 检查Python版本
echo "[1/7] 检查Python版本..."
python3 --version || { echo "错误: Python3 未安装"; exit 1; }

# 创建应用目录
echo "[2/7] 创建应用目录..."
APP_DIR="/opt/hackathon_agent"
sudo mkdir -p $APP_DIR
sudo chown $USER:$USER $APP_DIR

# 安装系统依赖
echo "[3/7] 安装系统依赖..."
sudo apt-get update
sudo apt-get install -y python3.10-venv python3-pip sqlite3 sudo lsof

# 复制应用文件
echo "[4/7] 复制应用文件..."
cp -r . $APP_DIR/
cd $APP_DIR

# 创建虚拟环境
echo "[5/7] 配置虚拟环境..."
python3 -m venv venv
source venv/bin/activate

# 使用uv安装依赖
echo "[5.5/7] 安装Python依赖 (uv)..."
if command -v uv &> /dev/null; then
    uv pip install --python venv -r requirements.txt
else
    pip install -r requirements.txt
fi

# 配置环境变量
echo "[6/7] 配置环境变量..."
JWT_SECRET=$(python3 - << 'PY'
import secrets
print(secrets.token_urlsafe(48))
PY
)

cat > $APP_DIR/.env << EOF
JWT_SECRET_KEY=$JWT_SECRET
DATABASE_URL=sqlite+aiosqlite:///./hackathon.db
MINIMAX_API_KEY=your_minimax_api_key_here
HOST=0.0.0.0
PORT=8000
EOF

# 初始化数据库
echo "[7/7] 初始化数据库..."
source venv/bin/activate
python3 -c "from app.models.database import init_db; import asyncio; asyncio.run(init_db())"

# 创建systemd服务
echo "[额外] 创建systemd服务..."
sudo tee /etc/systemd/system/hackathon-agent.service > /dev/null << EOF
[Unit]
Description=Hackathon Agent Server
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$APP_DIR
Environment=PATH=$APP_DIR/venv/bin
ExecStart=$APP_DIR/venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

# 启动服务
echo "启动服务..."
sudo systemctl daemon-reload
sudo systemctl enable hackathon-agent
sudo systemctl start hackathon-agent

echo ""
echo "=== 部署完成 ==="
echo "服务状态: systemctl status hackathon-agent"
echo "日志查看: journalctl -u hackathon-agent -f"
echo "API文档: http://localhost:8000/docs"
echo ""
echo "请编辑 $APP_DIR/.env 配置 MINIMAX_API_KEY"
