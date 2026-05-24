# FoxGrow 部署运维文档

> FoxGrow（九尾狐智联系统）v0.2.0 — 基于 Berty + IPFS 的 P2P 通讯系统

---

## 1. 系统要求

| 组件 | 最低版本 | 推荐版本 | 说明 |
|------|----------|----------|------|
| 操作系统 | macOS 12 / Ubuntu 20.04 | macOS 14+ / Ubuntu 24.04 | 需 Python 3.10+ |
| Python | 3.10 | 3.12 | 异步特性依赖 asyncio |
| Berty Daemon | v2.465.1 | v2.465.1 | P2P 通信核心；独立运行的 Go 二进制 |
| IPFS（可选） | 0.28+ | 0.30+ | 用于去中心化文件存储 |
| Go（可选） | 1.21+ | 1.23+ | 仅在源码编译 Berty 时需要 |
| RustDesk（可选） | 1.2+ | - | 远程桌面集成 |

### 端口占用

| 端口 | 用途 | 协议 | 说明 |
|------|------|------|------|
| 9091 | Berty gRPC | TCP | FoxGrow 与 Berty daemon 通信，必须可用 |
| 5001 | IPFS API | TCP | 去中心化文件存储，可选 |
| 9090 | Prometheus Metrics | TCP | 监控指标导出，通过 `--metrics-port` 启用 |

### 目录结构

```
~/.foxgrow/
├── config.yaml          # 主配置文件
├── foxgrow.db           # SQLite 数据库
├── logs/
│   ├── foxgrow.json.log  # JSON 结构化日志（10MB 轮转，保留 5 个备份）
│   ├── core.log          # 核心模块日志
│   ├── agent.log         # Agent 日志
│   ├── network.log       # 网络层日志
│   ├── daemon.log        # 守护进程日志
│   ├── monitor.log       # 监控日志
│   └── api.log           # API 日志
└── berty                 # Berty 二进制（由 install_berty.sh 安装）
```

---

## 2. 快速部署

### 方案一：一键脚本（推荐）

```bash
# 克隆项目并运行
git clone <repo-url> foxgrow
cd foxgrow

# 创建虚拟环境
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 初始化配置
python -m cli init --name "$(hostname)" --type desktop --data-dir ~/.foxgrow

# 安装 Berty daemon
bash scripts/install_berty.sh install

# 一键启动（自动启动 Berty + FoxGrow）
bash scripts/start_foxgrow.sh
```

### 方案二：手动分步安装

```bash
# 1. 环境准备
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 2. 启动 Berty daemon
bash scripts/install_berty.sh install
bash scripts/install_berty.sh start

# 3. 初始化 FoxGrow 配置
python -m cli init --name "my-device" --type desktop

# 4. 启动 FoxGrow
python -m foxgrow start --config ~/.foxgrow/config.yaml

# 守护进程模式（支持自动重启和健康检查）
python -m foxgrow start --daemon --log-dir ~/.foxgrow/logs --metrics-port 9090
```

### 方案三：Docker Compose（单机开发/测试）

```yaml
# docker-compose.yml
version: "3.9"
services:
  foxgrow:
    build: .
    container_name: foxgrow
    ports:
      - "9090:9090"
    volumes:
      - ~/.foxgrow:/root/.foxgrow
      - foxgrow_data:/root/.berty
    command: >
      python -m foxgrow start --daemon
      --log-dir /root/.foxgrow/logs
      --metrics-port 9090
    restart: unless-stopped

volumes:
  foxgrow_data:
```

```bash
docker compose up -d
```

---

## 3. 配置文件

### 配置文件结构（`~/.foxgrow/config.yaml`）

```yaml
version: "0.2.0"

device:
  device_id: "a1b2c3d4-..."   # UUID，首次初始化自动生成
  device_name: "my-device"
  device_type: "desktop"       # desktop / laptop / phone / server
  berty_account_id: null       # 首次连接 Berty 后自动填充
  berty_peer_id: null

network:
  berty_daemon_host: "127.0.0.1"
  berty_grpc_port: 9091
  ipfs_api_port: 5001
  discovery_interval: 30       # 节点发现间隔（秒）

storage:
  data_dir: "/root/.foxgrow"
  db_path: "/root/.foxgrow/foxgrow.db"
  log_dir: "/root/.foxgrow/logs"
```

### 环境变量

所有配置项均可通过环境变量覆盖（优先级: 环境变量 > 配置文件 > 默认值）：

| 环境变量 | 配置项 | 默认值 |
|----------|--------|--------|
| `FOXGROW_HOME` | 数据根目录 | `~/.foxgrow` |
| `BERTY_DAEMON_HOST` | `network.berty_daemon_host` | `127.0.0.1` |
| `BERTY_GRPC_PORT` | `network.berty_grpc_port` | `9091` |
| `IPFS_API_PORT` | `network.ipfs_api_port` | `5001` |
| `FOXGROW_LOG_LEVEL` | 全局日志级别 | `INFO` |

---

## 4. 服务化部署

### macOS (launchd)

创建 `~/Library/LaunchAgents/com.foxgrow.daemon.plist`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.foxgrow.daemon</string>

    <key>ProgramArguments</key>
    <array>
        <string>/path/to/venv/bin/python</string>
        <string>-m</string>
        <string>foxgrow</string>
        <string>start</string>
        <string>--daemon</string>
        <string>--log-dir</string>
        <string>/Users/yourname/.foxgrow/logs</string>
        <string>--metrics-port</string>
        <string>9090</string>
    </array>

    <key>WorkingDirectory</key>
    <string>/path/to/foxgrow</string>

    <key>EnvironmentVariables</key>
    <dict>
        <key>FOXGROW_HOME</key>
        <string>/Users/yourname/.foxgrow</string>
    </dict>

    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>/Users/yourname/.foxgrow/logs/launchd-stdout.log</string>
    <key>StandardErrorPath</key>
    <string>/Users/yourname/.foxgrow/logs/launchd-stderr.log</string>
</dict>
</plist>
```

```bash
# 加载服务
launchctl load ~/Library/LaunchAgents/com.foxgrow.daemon.plist

# 卸载
launchctl unload ~/Library/LaunchAgents/com.foxgrow.daemon.plist

# 查看状态
launchctl list com.foxgrow.daemon
```

### Linux (systemd)

创建 `/etc/systemd/system/foxgrow.service`：

```ini
[Unit]
Description=FoxGrow P2P Communication Daemon
After=network.target
Wants=network.target

[Service]
Type=simple
User=foxgrow
Group=foxgrow
WorkingDirectory=/opt/foxgrow
ExecStartPre=/opt/foxgrow/scripts/install_berty.sh start
ExecStart=/opt/foxgrow/venv/bin/python -m foxgrow start --daemon --log-dir /opt/foxgrow/logs --metrics-port 9090
ExecStop=/opt/foxgrow/venv/bin/python -m foxgrow stop
Restart=on-failure
RestartSec=10
Environment=FOXGROW_HOME=/opt/foxgrow
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable foxgrow
sudo systemctl start foxgrow
```

---

## 5. 监控

### Prometheus 指标清单

通过 `--metrics-port 9090` 启用后，访问 `http://localhost:9090/metrics` 获取。

#### 系统指标

| 指标名 | 类型 | 说明 |
|--------|------|------|
| `foxgrow_cpu_percent` | Gauge | 进程 CPU 使用率 (%) |
| `foxgrow_system_cpu_percent` | Gauge | 系统 CPU 使用率 (%) |
| `foxgrow_memory_rss_bytes` | Gauge | 进程常驻内存（字节） |
| `foxgrow_memory_vms_bytes` | Gauge | 进程虚拟内存（字节） |
| `foxgrow_system_memory_percent` | Gauge | 系统内存使用率 (%) |
| `foxgrow_system_memory_available_bytes` | Gauge | 系统可用内存（字节） |
| `foxgrow_disk_usage_percent` | Gauge | 磁盘使用率 (%) |
| `foxgrow_disk_free_bytes` | Gauge | 磁盘可用空间（字节） |
| `foxgrow_network_bytes_sent_rate` | Gauge | 网络发送速率 (B/s) |
| `foxgrow_network_bytes_recv_rate` | Gauge | 网络接收速率 (B/s) |
| `foxgrow_process_uptime_seconds` | Gauge | 进程运行时长（秒） |
| `foxgrow_system_uptime_seconds` | Gauge | 系统启动时长（秒） |

#### 模块指标

| 指标名 | 类型 | 说明 |
|--------|------|------|
| `foxgrow_berty_connected` | Gauge | Berty 是否在线（1/0） |
| `foxgrow_berty_active_connections` | Gauge | Berty 活跃连接数 |
| `foxgrow_identity_loaded` | Gauge | 设备身份是否已加载（1/0） |
| `foxgrow_agents_running` | Gauge | 运行中 Agent 数量 |
| `foxgrow_skills_registered` | Gauge | 已注册技能数量 |
| `foxgrow_devices_online` | Gauge | 在线设备数量 |
| `foxgrow_ipfs_available` | Gauge | IPFS 是否可用（1/0） |
| `foxgrow_rustdesk_available` | Gauge | RustDesk 是否可用（1/0） |
| `foxgrow_enterprise_enabled` | Gauge | 企业编组是否启用（1/0） |
| `foxgrow_evolution_learning` | Gauge | 进化学习是否运行中（1/0） |
| `foxgrow_error_count` | Gauge | 当前错误数量 |

#### Agent 指标

| 指标名 | 类型 | 说明 |
|--------|------|------|
| `foxgrow_agent_task_queue_depth` | Gauge | Agent 任务队列深度 |
| `foxgrow_agent_tasks_completed` | Counter | 已完成任务总数 |
| `foxgrow_agent_tasks_failed` | Counter | 失败任务总数 |
| `foxgrow_agent_tasks_running` | Gauge | 当前运行中任务数 |
| `foxgrow_skill_executions_total` | Counter | 技能执行总次数 |
| `foxgrow_skill_execution_errors` | Counter | 技能执行错误次数 |
| `foxgrow_skill_avg_execution_time_ms` | Gauge | 技能平均执行时间（ms） |

#### 自定义标签指标

| 指标名 | 标签 | 说明 |
|--------|------|------|
| `foxgrow_process_info` | hostname, platform, python_version, process_id | 进程运行信息（常驻 1.0） |
| `foxgrow_system_boot_timestamp_seconds` | 同上 | 系统启动时间戳 |
| `foxgrow_process_start_timestamp_seconds` | 同上 | 进程启动时间戳 |

### Grafana 仪表板建议

**关键面板布局**：

1. **服务健康总览（顶行）**
   - Stat Panel: `foxgrow_berty_connected` — 在线/离线状态灯
   - Stat Panel: `foxgrow_agents_running` / `foxgrow_devices_online` — 当前 Agent 和在线设备数
   - Stat Panel: `foxgrow_error_count` — 错误计数

2. **系统资源（中行）**
   - 时间序列: `foxgrow_cpu_percent` + `foxgrow_system_cpu_percent`
   - 时间序列: `foxgrow_memory_rss_bytes`（单位: MB，除以 1048576）
   - 时间序列: `foxgrow_network_bytes_sent_rate` + `foxgrow_network_bytes_recv_rate`（单位: KB/s）

3. **模块状态（中行）**
   - 时间序列: `foxgrow_berty_active_connections`
   - 时间序列: `foxgrow_ipfs_available` / `foxgrow_rustdesk_available`（阶梯图）

4. **Agent 队列监控（底行）**
   - 时间序列: `foxgrow_agent_task_queue_depth`
   - 柱状图: `foxgrow_agent_tasks_completed` vs `foxgrow_agent_tasks_failed`
   - 时间序列: `foxgrow_skill_avg_execution_time_ms`

5. **告警规则（建议）**
   - `foxgrow_berty_connected == 0` 持续 2 分钟 → Critical
   - `foxgrow_error_count > 0` 持续 5 分钟 → Warning
   - `foxgrow_memory_rss_bytes > 1GB` → Warning
   - `foxgrow_agent_task_queue_depth > 100` → Warning

---

## 6. 故障排查

| 错误现象 | 可能原因 | 解决方案 |
|----------|----------|----------|
| FoxGrow 启动后立即退出 | Berty daemon 未运行 | `bash scripts/install_berty.sh status` 检查 Berty 状态；`bash scripts/install_berty.sh start` 启动 Berty |
| `berty_connected` 始终为 0 | gRPC 端口冲突 / Berty 版本不兼容 | `lsof -i :9091` 检查端口占用；重启 Berty daemon；确认版本为 v2.465.1 |
| 守护进程反复进入 FAILED 状态 | 1 分钟内崩溃超过 3 次触发限流 | 查看 `~/.foxgrow/logs/daemon.log` 定位崩溃原因；手动执行 `python -m foxgrow status` 获取详细状态；修复后 `python -m foxgrow restart` |
| 日志文件不断增长 | JSON 日志默认 10MB×5 备份，模块日志无自动清理 | 确认 `log_manager` 的 RotatingFileHandler 已生效（maxBytes=10MB, backupCount=5）；手动调用 `log_manager.rotate_logs()` 强制轮转 |
| `python -m foxgrow status --json` 返回 `not_running` | FoxGrow 进程未启动或已崩溃 | `ps aux | grep foxgrow` 确认进程状态；以 `--daemon` 模式重启 |

---

## 7. 升级与回滚

### 升级流程

```bash
# 1. 备份当前状态
cp ~/.foxgrow/config.yaml ~/.foxgrow/config.yaml.bak.$(date +%Y%m%d)
cp ~/.foxgrow/foxgrow.db ~/.foxgrow/foxgrow.db.bak.$(date +%Y%m%d)

# 2. 停止服务
python -m foxgrow stop
bash scripts/install_berty.sh stop

# 3. 拉取新版本
cd /path/to/foxgrow
git pull origin main
source venv/bin/activate
pip install -r requirements.txt --upgrade

# 4. 更新 Berty（如需要）
bash scripts/install_berty.sh install

# 5. 启动服务
bash scripts/install_berty.sh start
python -m foxgrow start --daemon --metrics-port 9090

# 6. 验证
python -m foxgrow status
curl http://localhost:9090/health
```

### 回滚流程

```bash
# 1. 停止服务
python -m foxgrow stop

# 2. 回滚代码
cd /path/to/foxgrow
git checkout <previous-stable-tag>

# 3. 恢复配置
cp ~/.foxgrow/config.yaml.bak.<date> ~/.foxgrow/config.yaml

# 4. 恢复数据库
cp ~/.foxgrow/foxgrow.db.bak.<date> ~/.foxgrow/foxgrow.db

# 5. 重新安装依赖
pip install -r requirements.txt

# 6. 启动
python -m foxgrow start --daemon
```

### 版本兼容性矩阵

| FoxGrow 版本 | Berty 最低版本 | Python 最低版本 | 配置格式 |
|-------------|---------------|----------------|---------|
| 0.1.0 | v2.460.0 | 3.10 | v1 schema |
| 0.2.0 | v2.465.1 | 3.10 | v2 schema（当前） |

> 跨大版本升级时建议在测试环境先行验证，尤其是 Berty 协议层可能存在的破坏性变更。