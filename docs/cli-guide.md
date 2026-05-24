# FoxGrow CLI 使用指南

## 概述

`foxgrow` 是 FoxGrow 九尾狐智联系统的命令行管理工具，提供设备初始化、服务管理、技能管理、设备管理和学习分析等功能。

基于 Click 框架构建，支持子命令组和命令行自动补全。

---

## 全局选项

| 选项 | 说明 |
|------|------|
| `--version` | 显示版本信息 (v0.1.0) |
| `--help` | 显示帮助信息 |

```bash
# 查看版本
foxgrow --version

# 查看全局帮助
foxgrow --help
```

---

## 启动与管理命令

### `foxgrow init` - 初始化设备

初始化 FoxGrow，创建设备身份和配置文件。

```bash
foxgrow init [OPTIONS]
```

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--name` | (交互提示) | 设备名称 |
| `--type` | `desktop` | 设备类型：`desktop` / `laptop` / `phone` / `server` |
| `--data-dir` | `~/.foxgrow` | 数据存储目录 |
| `--berty-host` | `127.0.0.1` | Berty daemon 地址 |
| `--berty-port` | `9091` | Berty gRPC 端口 |

**示例**:

```bash
# 交互式初始化
foxgrow init

# 带参数初始化
foxgrow init --name "My MacBook" --type laptop --data-dir ~/foxgrow-data

# 初始化服务器节点
foxgrow init --name "Home Server" --type server
```

**输出示例**:
```
==================================================
  FoxGrow 初始化
==================================================

✓ 初始化完成!
  设备 ID: device_a1b2c3d4e5f6
  设备名称: My MacBook
  配置文件: /Users/alex/.foxgrow/config.yaml
  数据目录: /Users/alex/.foxgrow

下一步: foxgrow start --bert
```

---

### `foxgrow start` - 启动服务

启动 FoxGrow 并连接 Berty daemon。

```bash
foxgrow start [OPTIONS]
```

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--bert` | `False` | 同时启动 Berty daemon（由外部管理） |
| `--config` | `~/.foxgrow/config.yaml` | 配置文件路径 |

**示例**:

```bash
# 基础启动
foxgrow start

# 指定配置文件
foxgrow start --config ~/my-config.yaml

# 带 Berty 启动
foxgrow start --bert
```

**输出示例**:
```
启动 FoxGrow...
✓ 已连接到 Berty daemon (127.0.0.1:9091)

FoxGrow 运行中 (设备: My MacBook)
按 Ctrl+C 停止
```

---

### `foxgrow status` - 查看状态

查看 FoxGrow 运行状态和设备信息。

```bash
foxgrow status [OPTIONS]
```

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--config` | `~/.foxgrow/config.yaml` | 配置文件路径 |

**示例**:

```bash
foxgrow status
```

**输出示例**:
```
========================================
  FoxGrow 状态
========================================

设备信息:
  ID:       device_a1b2c3d4e5f6
  名称:     My MacBook
  类型:     desktop
  Berty:    account_abc123de...

Berty daemon:
  地址:     127.0.0.1:9091
  状态:     ✓ 在线
```

---

## 文件传输命令

### `foxgrow send-file` - IPFS 文件发送

通过 IPFS 将文件发送到目标设备。

```bash
foxgrow send-file [OPTIONS] FILE_PATH
```

**参数**:

| 参数 | 说明 |
|------|------|
| `FILE_PATH` | 要发送的本地文件路径 |

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--to` | (必填) | 目标设备 ID |
| `--config` | `~/.foxgrow/config.yaml` | 配置文件路径 |

**示例**:

```bash
# 发送文件
foxgrow send-file --to device_xyz789 ~/Documents/report.pdf

# 发送大型文件
foxgrow send-file --to device_xyz789 ~/Videos/presentation.mp4
```

**输出示例**:
```
上传文件: report.pdf (245678 bytes)
✓ 文件已发送
  CID: QmWv2KzBkRqD4Xx72HYPTmPcQWqcVFvBDy8AmN8PZBmc9c
  消息 ID: msg_abc123def456
```

---

## 授权管理命令

### `foxgrow auth` - 授权管理

管理设备间授权令牌。

```bash
foxgrow auth COMMAND [OPTIONS]
```

### `foxgrow auth list` - 列出授权

```bash
foxgrow auth list [OPTIONS]
```

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--config` | `~/.foxgrow/config.yaml` | 配置文件路径 |

**示例**:

```bash
foxgrow auth list
```

### `foxgrow auth revoke` - 撤销授权

```bash
foxgrow auth revoke TOKEN_ID
```

**参数**:

| 参数 | 说明 |
|------|------|
| `TOKEN_ID` | 要撤销的授权令牌 ID |

**示例**:

```bash
foxgrow auth revoke token_abc123def456
```

---

## 技能管理命令

### `foxgrow skill` - 技能管理

管理 Agent 技能注册中心。

```bash
foxgrow skill COMMAND [OPTIONS]
```

### `foxgrow skill list` - 列出技能

```bash
foxgrow skill list [OPTIONS]
```

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--config` | `~/.foxgrow/config.yaml` | 配置文件路径 |
| `--category` | `None` | 按分类过滤 |
| `--tag` | (可多次) | 按标签过滤 |

**示例**:

```bash
# 列出所有技能
foxgrow skill list

# 按分类过滤
foxgrow skill list --category file_ops

# 按标签过滤
foxgrow skill list --tag nlp --tag text
```

**输出示例**:
```
============================================================
  已注册技能 (5 个)
============================================================

  text_summarizer  v1.0.0
    描述: 文本摘要生成器
    分类: custom | 访问: private
    标签: nlp, text
    ID: skill_001

  file_indexer  v1.0.0
    描述: 本地文件索引构建器
    分类: file_ops | 访问: private
    标签: files, search
    ID: skill_002
```

### `foxgrow skill register` - 注册技能

```bash
foxgrow skill register [OPTIONS] NAME
```

**参数**:

| 参数 | 说明 |
|------|------|
| `NAME` | 技能名称 |

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--description` | `""` | 技能描述 |
| `--version` | `1.0.0` | 语义化版本号 |
| `--access` | `private` | 访问级别：`private` / `trusted` / `discoverable` / `public` |
| `--tag` | (可多次) | 标签 |
| `--config` | `~/.foxgrow/config.yaml` | 配置文件路径 |

**示例**:

```bash
# 注册基础技能
foxgrow skill register my_translator \
    --description "多语言翻译器" \
    --access trusted \
    --tag translation --tag nlp

# 注册公开技能
foxgrow skill register image_optimizer \
    --description "图像优化压缩" \
    --version 2.1.0 \
    --access public \
    --tag image --tag compression
```

---

## 设备管理命令

### `foxgrow device` - 设备管理

管理已知设备和设备编组。

```bash
foxgrow device COMMAND [OPTIONS]
```

### `foxgrow device list` - 列出设备

列出当前网络中发现的设备。

```bash
foxgrow device list
```

**示例**:

```bash
foxgrow device list
```

### `foxgrow device groups` - 列出设备组

```bash
foxgrow device groups
```

**输出示例**:
```
设备编组
(需要运行中的 FoxGrow 实例)

使用以下命令管理设备组:
  foxgrow device group-create <name>
  foxgrow device group-add <group> <device>
```

### `foxgrow device group-create` - 创建设备组

```bash
foxgrow device group-create [OPTIONS] NAME
```

**参数**:

| 参数 | 说明 |
|------|------|
| `NAME` | 编组名称 |

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--description` | `""` | 编组描述 |

**示例**:

```bash
# 创建简单编组
foxgrow device group-create "办公设备"

# 带描述的编组
foxgrow device group-create "渲染集群" --description "GPU渲染专用设备组"
```

---

## 进化学习命令

### `foxgrow learn` - 学习分析

查看系统学习到的行为模式和操作统计。

```bash
foxgrow learn COMMAND [OPTIONS]
```

### `foxgrow learn patterns` - 查看行为模式

列出已习得的用户行为模式。

```bash
foxgrow learn patterns [OPTIONS]
```

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--config` | `~/.foxgrow/config.yaml` | 配置文件路径 |

**示例**:

```bash
foxgrow learn patterns
```

**输出示例**:
```
习得的行为模式 (3 个):

  模式: open_file → edit_document → save_file
  置信度: 87.5% | 出现次数: 24
  时间段: morning

  模式: check_email → open_attachment → download_file
  置信度: 72.3% | 出现次数: 15
  时间段: morning

  模式: open_terminal → run_script → check_logs
  置信度: 65.0% | 出现次数: 10
  时间段: afternoon
```

### `foxgrow learn predict` - 预测下一步操作

根据当前操作预测用户下一步行为。

```bash
foxgrow learn predict [OPTIONS] ACTION
```

**参数**:

| 参数 | 说明 |
|------|------|
| `ACTION` | 当前操作名称 |

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--config` | `~/.foxgrow/config.yaml` | 配置文件路径 |

**示例**:

```bash
# 预测打开文件后的行为
foxgrow learn predict open_file

# 预测发送消息后的行为
foxgrow learn predict send_message
```

**输出示例**:
```
在 'open_file' 之后最可能执行:
  edit_document         72.5%  ██████████████
  read_only             15.0%  ███
  share_file             8.2%  █
  print                  4.3%  
```

### `foxgrow learn top` - 查看高频操作

查看使用频率最高的操作。

```bash
foxgrow learn top [OPTIONS]
```

**选项**:

| 选项 | 默认值 | 说明 |
|------|--------|------|
| `--config` | `~/.foxgrow/config.yaml` | 配置文件路径 |
| `--limit` | `10` | 显示数量上限 |

**示例**:

```bash
# 查看 Top 10
foxgrow learn top

# 查看 Top 20
foxgrow learn top --limit 20
```

**输出示例**:
```
最频繁的 10 个操作:
  open_file                      156 次
  save_file                      142 次
  send_message                    98 次
  check_notification              87 次
  browse_files                    74 次
  edit_document                   63 次
  search_content                  51 次
  download_file                   45 次
  share_file                      32 次
  close_app                       28 次
```

---

## 命令速查表

| 命令 | 说明 |
|------|------|
| `foxgrow init` | 初始化设备身份和配置 |
| `foxgrow start` | 启动 FoxGrow 服务 |
| `foxgrow start --bert` | 启动 FoxGrow 并附带 Berty daemon |
| `foxgrow status` | 查看系统运行状态 |
| `foxgrow send-file --to DEV FILE` | IPFS 发送文件到设备 |
| `foxgrow auth list` | 列出活跃授权 |
| `foxgrow auth revoke TOKEN` | 撤销授权 |
| `foxgrow skill list` | 列出已注册技能 |
| `foxgrow skill list --category CAT` | 按分类过滤技能 |
| `foxgrow skill list --tag TAG` | 按标签过滤技能 |
| `foxgrow skill register NAME --access LEVEL` | 注册新技能 |
| `foxgrow device list` | 列出已知设备 |
| `foxgrow device groups` | 列出设备编组 |
| `foxgrow device group-create NAME` | 创建设备编组 |
| `foxgrow learn patterns` | 查看习得行为模式 |
| `foxgrow learn predict ACTION` | 预测下一步操作 |
| `foxgrow learn top --limit N` | 查看高频操作 Top N |

---

## 典型工作流

### 首次使用

```bash
# 1. 初始化设备
foxgrow init --name "My MacBook" --type laptop

# 2. 启动 Berty daemon（另开终端）
berty daemon -store.dir ~/.berty

# 3. 启动 FoxGrow
foxgrow start

# 4. 检查状态
foxgrow status
```

### 日常使用

```bash
# 查看在线设备
foxgrow device list

# 发送文件
foxgrow send-file --to device_xyz ~/Documents/report.pdf

# 查看技能
foxgrow skill list

# 分析使用习惯
foxgrow learn patterns
foxgrow learn top --limit 10

# 预测行为
foxgrow learn predict open_file
```

### 开发者流程

```bash
# 注册自定义技能
foxgrow skill register my_custom_skill \
    --description "自定义文件处理" \
    --access private \
    --tag custom --tag files

# 创建设备组进行任务分发
foxgrow device group-create "开发集群" --description "CI/CD 构建节点"

# 查看状态
foxgrow status
```