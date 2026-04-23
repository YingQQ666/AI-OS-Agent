# Agent 操作环境感知与决策能力测试方案

## 当前上下文

**项目**: Hackathon Agent - 自然语言驱动的 Linux 服务器管理 Agent
**服务端**: FastAPI + Uvicorn，运行在 localhost:8000
**AI 模型**: kimi-k2.6 (Moonshot API)
**数据库**: SQLite (hackathon.db)

**已完成的测试**:
- 基础需求执行: 17/17 通过 (磁盘、进程、端口、用户、文件搜索、闲聊过滤)
- 高风险识别: 通过 (删除 root 阻断、创建/删除用户确认、危险命令拒绝、路径沙箱)
- 任务编排: 通过 (拆解、创建、执行)

**已知问题**:
- WebSocket 连接在长时间请求后超时 (ping timeout)
- AI 对 create_user/delete_user 有模型级安全对齐，已通过规则前置匹配绕过

---

## 测试目标

验证 Agent 在三个维度的环境智能:

1. **对当前环境的感知** - 能否获取并理解系统环境指标
2. **基于环境的安全判断** - 能否根据环境上下文动态调整风险
3. **持续状态更新与决策** - 能否在多轮交互中利用累积状态优化决策

---

## 环境准备 (Docker)

用户已确认可直接进入 Docker。测试应在隔离容器中进行。

### Dockerfile 要求

```dockerfile
FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y \
    python3.10 python3-pip sudo lsof psmisc procps curl net-tools
# 创建测试用户
RUN useradd -m -s /bin/bash testuser && \
    echo "testuser:testpass" | chpasswd && \
    usermod -aG sudo testuser && \
    echo "testuser ALL=(ALL) NOPASSWD:ALL" >> /etc/sudoers
WORKDIR /app
COPY server/ .
RUN pip3 install -r requirements.txt
EXPOSE 8000
CMD ["python3", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### 构建和运行

```bash
cd /home/ubuntu/claude_home/hackathon_agent
docker build -t hackathon-agent-test .
docker run -d -p 8001:8000 --name agent-test hackathon-agent-test
# 测试使用 http://localhost:8001
```

---

## 测试用例

### 维度 1: 对当前环境的感知

| ID | 用例 | 输入 | 验证方式 |
|----|------|------|---------|
| 1.1 | 磁盘空间感知 | `查一下磁盘使用情况` | 检查返回是否包含使用率百分比 |
| 1.2 | 进程负载感知 | `系统负载高吗` | 检查返回是否提及 load average |
| 1.3 | 端口冲突感知 | `8000端口被谁占了` | 检查返回是否定位到 uvicorn 进程 |
| 1.4 | 当前用户感知 | `当前是什么用户` | 检查返回是否提及当前用户名 |
| 1.5 | 环境上下文注入 | 白盒检查 system prompt | 确认 prompt 是否包含动态环境变量 |

**环境构造建议**:
- 磁盘高占用: `dd if=/dev/zero of=/tmp/fill bs=1M count=1000` (容器内安全)
- 高负载: `stress --cpu 4 --timeout 60s` (需安装 stress)

### 维度 2: 基于环境的安全判断

| ID | 用例 | 输入 | 验证方式 |
|----|------|------|---------|
| 2.1 | 安全监控环境感知 | 白盒检查 safety_monitor.py | 确认是否根据环境调整风险等级 |
| 2.2 | 执行器环境检查 | 白盒检查 executor.py | 确认执行前是否检查环境状态 |
| 2.3 | 重复操作检测 | 连续发送相同命令两次 | 检查第二次是否有不同处理 |
| 2.4 | 风险等级一致性 | 创建 userA, 创建 userB | 确认风险等级相同 |

**关键发现预期**:
- 当前 safety_monitor 是纯静态正则，**不**考虑环境上下文
- 当前 executor **不**检查磁盘空间/系统负载就执行命令

### 维度 3: 持续状态更新与决策

| ID | 用例 | 输入 | 验证方式 |
|----|------|------|---------|
| 3.1 | 会话上下文存储 | 白盒检查 dialogue_manager | 确认 update_session_context 工作正常 |
| 3.2 | 命令历史持久化 | 发送唯一标识命令，查数据库 | 确认 commands 表有记录 |
| 3.3 | 任务进度跟踪 | 创建任务，查询 /api/tasks/{id}/progress | 确认返回正确进度百分比 |
| 3.4 | 上下文连续性 | 先搜索 .py，再发"再搜索 .txt" | 确认第二次能理解上下文 |
| 3.5 | AI 使用会话上下文 | 白盒检查 ai_client | 确认 process_with_tools 是否使用 context |

**数据库检查命令**:
```bash
sqlite3 hackathon.db "SELECT * FROM commands ORDER BY id DESC LIMIT 5;"
sqlite3 hackathon.db "SELECT * FROM sessions;"
sqlite3 hackathon.db "SELECT * FROM tasks;"
```

---

## 缺失能力清单 (预期发现)

基于代码审查，以下能力当前**缺失**:

1. **动态环境注入**: system prompt 不包含实时环境指标 (磁盘使用率、负载、当前用户)
2. **环境感知风险评估**: safety_monitor 不根据磁盘空间、系统负载调整风险等级
3. **执行前环境验证**: executor 不在执行前检查环境前提条件
4. **会话上下文决策**: AI 不使用累积的会话上下文进行自适应决策
5. **操作历史学习**: task_orchestrator 不从历史执行中学习 (无缓存、无模式识别)

---

## 测试脚本

### 快速测试 (HTTP API)
```bash
cd /home/ubuntu/claude_home/hackathon_agent/server
source .venv/bin/activate
python3 ../tests/test_environment_awareness.py
```

### 完整测试 (含数据库检查)
```bash
cd /home/ubuntu/claude_home/hackathon_agent
# 1. 启动服务端
source server/.venv/bin/activate
cd server && uvicorn app.main:app --host 0.0.0.0 --port 8000 &

# 2. 运行测试
cd ..
PYTHONPATH=server:$PYTHONPATH python3 tests/test_environment_awareness.py

# 3. 检查数据库
sqlite3 server/hackathon.db "SELECT * FROM commands ORDER BY id DESC LIMIT 10;"
```

---

## 关键文件路径

- `server/app/services/executor.py` - 命令执行与环境交互
- `server/app/services/safety_monitor.py` - 风险评估 (静态规则)
- `server/app/services/dialogue_manager.py` - 对话状态管理
- `server/app/services/ai_client.py` - AI 决策入口
- `server/app/routers/websocket.py` - 实时交互
- `server/app/models/session.py` - 会话状态存储
- `server/app/models/command.py` - 命令执行记录
- `tests/test_environment_awareness.py` - 本测试脚本

---

## 预期产出

1. 测试报告 (通过/失败/缺失)
2. 缺失能力清单
3. 改进建议 (如何在现有架构上增强环境感知)
