# FoxGrow v0.3.0 安装说明书

> 5 分钟完成安装，开始构建你的个人 AI 隐形资产系统。

---

## 1. 环境要求

| 项目 | 最低要求 | 推荐 |
|------|----------|------|
| 操作系统 | macOS 12 / Windows 10 / Ubuntu 20.04 | macOS 14+ / Ubuntu 24.04 |
| Python | 3.11+ | 3.12+ |
| 内存 | 4 GB | 8 GB |
| 磁盘空间 | 500 MB | 1 GB |
| 网络 | 可访问互联网（首次安装需下载依赖） | — |

---

## 2. 三种安装方式对比

| | 一键脚本 | Docker | pip |
|---|---|---|---|
| **难度** | 简单 | 中等 | 简单 |
| **适用场景** | 个人桌面快速体验 | 服务器/隔离环境 | Python 用户、开发集成 |
| **依赖** | Git + Python 3.11+ | Docker Engine | Python 3.11+ + pip |
| **自动安装 Berty** | 是 | 是 | 需手动安装 |
| **守护进程支持** | 是 | 是 | 是 |
| **升级便捷度** | `git pull` | `docker compose pull` | `pip install --upgrade` |

> 普通用户推荐**一键脚本**，开发者推荐 **pip**。

---

## 3. 安装步骤

### 方式一：一键脚本

```bash
# 1. 克隆项目
git clone https://github.com/foxgrow/foxgrow.git
cd foxgrow

# 2. 创建虚拟环境并安装依赖
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 3. 初始化配置
python -m cli init --name "$(hostname)" --type desktop

# 4. 安装并启动 Berty daemon
bash scripts/install_berty.sh install
bash scripts/install_berty.sh start

# 5. 一键启动 FoxGrow
bash scripts/start_foxgrow.sh
```

> `start_foxgrow.sh` 会自动检查环境、启动 Berty、初始化配置（如未初始化）、启动 FoxGrow。

---

### 方式二：Docker

```bash
# 1. 克隆项目
git clone https://github.com/foxgrow/foxgrow.git
cd foxgrow

# 2. 构建镜像
docker compose build

# 3. 启动服务
docker compose up -d

# 4. 检查运行状态
docker compose ps
docker compose logs foxgrow
```

`docker-compose.yml` 已预置在项目根目录，包含数据持久化卷和自动重启策略。

---

### 方式三：pip

```bash
# 1. 安装 FoxGrow
pip install foxgrow

# 2. 初始化配置
foxgrow init --name "my-device" --type desktop

# 3. 安装 Berty daemon（参考项目 scripts/install_berty.sh）
# 或从 https://github.com/berty/berty/releases 下载对应平台的二进制到 ~/.foxgrow/berty

# 4. 启动 Berty daemon
~/.foxgrow/berty daemon \
  -store.dir ~/.berty \
  -node.listeners "/ip4/0.0.0.0/tcp/0/grpcws" \
  -p2p.mdns=true &

# 5. 启动 FoxGrow（守护进程模式）
foxgrow start --daemon
```

---

## 4. 安装后验证

执行以下命令确认安装成功：

```bash
foxgrow status
```

正常输出示例：

```
FoxGrow v0.3.0 — 状态报告
  设备名称: my-device
  设备类型: desktop
  运行状态: 运行中
  Berty:    在线 (活跃连接: 3)
  Agent:    运行中 (技能: 8)
  IPFS:     可用
  内存占用: 156 MB
  运行时长: 2 分钟
```

也可通过 HTTP 接口验证：

```bash
curl http://localhost:9090/health
# {"status": "healthy", "version": "0.3.0", "uptime_seconds": 120}
```

---

## 5. 卸载指南

### pip 安装

```bash
foxgrow stop                  # 停止服务
pip uninstall foxgrow -y      # 卸载包
rm -rf ~/.foxgrow ~/.berty    # 清理数据目录（可选）
```

### Docker

```bash
docker compose down -v        # 停止并清理容器和卷
```

### 源码安装

```bash
python -m cli stop            # 停止 FoxGrow
bash scripts/install_berty.sh stop  # 停止 Berty
rm -rf ~/.foxgrow ~/.berty    # 清理数据目录
# 删除项目目录即可
```

---

## 6. 安装故障排查

| 错误现象 | 可能原因 | 解决方案 |
|----------|----------|----------|
| `ModuleNotFoundError: No module named 'xxx'` | 虚拟环境未激活或依赖未安装 | `source venv/bin/activate` 后重新 `pip install -r requirements.txt` |
| FoxGrow 启动后立即退出 | Berty daemon 未运行 | `bash scripts/install_berty.sh status` 检查状态；`bash scripts/install_berty.sh start` 启动 |
| `berty_connected` 始终为 0 | gRPC 端口 9091 被占用 | `lsof -i :9091` 查看占用进程，释放端口后重启 Berty |
| `Permission denied` 运行脚本时 | 脚本无执行权限 | `chmod +x scripts/install_berty.sh scripts/start_foxgrow.sh` |
| Python 版本不满足 (`>=3.11`) | 系统 Python 过旧 | 安装 Python 3.11+：macOS `brew install python@3.12`；Ubuntu `apt install python3.12` |

---

## 7. 下一步

- 阅读 [CLI 指南](cli-guide.md) 了解全部命令
- 阅读 [用户指南](user-guide.md) 了解核心功能
- 阅读 [部署文档](deployment.md) 了解服务化部署和监控配置