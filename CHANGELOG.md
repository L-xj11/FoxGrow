# Changelog

FoxGrow 所有重要变更均记录于此文件。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

---

## [v0.3.0] - 2026-05-24

### 新增 (Added)

- **Daemon 层**: 新增 `FoxGrowDaemon` 守护进程管理器，支持 start/stop/restart 生命周期控制、崩溃自动恢复（3 次/分钟限流）、定期健康检查、SIGTERM 优雅关闭
- **Monitor 层**: 新增 `FoxGrowMonitor` 监控指标采集器，支持 CPU/内存/磁盘/网络等系统指标、Berty/Gossip/IPFS 等模块指标、Agent 任务队列深度等应用指标、Prometheus 文本格式导出
- **Log Manager 层**: 新增统一日志系统 `log_manager`，支持结构化 JSON 日志输出、控制台彩色输出、按模块（core/agent/network/enterprise/evolution/api/daemon/monitor/cli）分文件存储、10MB 自动轮转（5 个备份）、上下文日志工厂函数

### 变更 (Changed)

- 项目模块数从 11 增至 **15**（新增 daemon、monitor、log_manager、output、temp）
- `FoxGrowAPI` 集成 Daemon/Monitor/Log Manager 初始化流程
- CLI 版本号更新为 v0.3.0
- 测试套件扩展至 **126** 项，全部通过

### 文档 (Documentation)

- 重写 README.md：完整 15 模块目录树、快速开始命令、模块清单表格、测试状态明细
- 更新架构文档 ASCII 图，新增基础设施层 daemon/monitor/log_manager、监控数据流图、守护进程状态机

---

## [v0.2.0] - 2026-05-18

### 新增 (Added)

- **Enterprise 层**: 新增企业接入层
  - `TaskRouter`: 智能任务路由器，基于设备能力标签匹配、负载均衡、亲和性路由、故障转移
  - `DeviceGroupManager`: 设备编组管理器，支持层级编组、组内广播、组策略
  - `StateSynchronizer`: CRDT 驱动的分布式状态同步，支持 set/delete/counter/merge 操作，HLC 时间戳
  - `AuditLogger`: 不可篡改审计链，链式哈希（SHA-256），支持完整性验证与条件查询
- **Evolution 层**: 新增自主进化引擎
  - `PatternLearner`: 行为模式学习器，频繁序列挖掘、时间关联分析、上下文关联分析、下一步操作预测
  - `AdaptiveScheduler`: 自适应调度器，设备使用画像、空闲时段识别、重度任务智能调度
  - `PerformanceTuner`: 性能调优器，自动调整 Berty 心跳间隔、IPFS 分块大小、并发连接数
- **Network 层**: 新增网络传输层
  - `IPFSClient`: IPFS 节点管理，添加/获取/固定/解固定 CID、批量上传、垃圾回收
  - `QRCProtocol`: QRC 扫码设备配对协议，会话生命周期管理、二维码生成、密钥交换
  - `ChunkedTransfer`: 大文件分块传输协议，256KB 分块、SHA-256 校验、断点续传、并行传输
  - `GossipProtocol`: 基于 Berty 群聊广播的设备发现与状态同步协议

### 变更 (Changed)

- `FoxGrowAPI` 新增 Enterprise/Evolution/Network 三层初始化与停止流程
- Agent 层新增 `SkillRegistry` 技能注册中心（注册/查询/执行/市场发现）
- 项目模块数从 4 增至 **11**

---

## [v0.1.0] - 2026-05-01

### 新增 (Added)

- **Core 层**: 核心通讯层初始版本
  - `FoxGrowConfig` / `DeviceIdentity` / `NetworkConfig` / `StorageConfig`: 配置管理
  - `DeviceIdentityManager`: 设备身份管理器，生成/加载设备密钥对
  - `BertyGRPCClient`: Berty gRPC 客户端封装，消息收发、会话管理、群组管理
  - `AuthorizationProtocol`: 授权协议，OAuth 扫码授权流程
  - `RustDeskBridge`: RustDesk 桥接模块，远程桌面控制
- **Agent 层**: 智能体能力框架
  - `FileAgent` (BASIC): 本地文件读写、搜索、整理
  - `CommsAgent` (STANDARD): Berty 消息收发、群组管理、节点发现
  - `OAuthAgent` (ADVANCED): 跨设备授权、远程桌面控制
  - `AgentOrchestrator`: Agent 编排器，能力匹配与任务路由
- **API 层**: `FoxGrowAPI` 统一异步 API 接口，整合 Core + Agent 模块
- **CLI 层**: 命令行工具，支持 `init` / `start` / `status` / `send_file` / `auth` / `skill` / `device` / `learn` 命令
- **文档**: README.md、架构总览、API 参考、CLI 指南、部署指南、打包发布、协议规范（共 7 份）
- 初始测试套件：45 项

---

## 版本号说明

- **主版本号 (MAJOR)**: 不兼容的 API 修改
- **次版本号 (MINOR)**: 向下兼容的功能新增
- **修订号 (PATCH)**: 向下兼容的问题修正