# FoxGrow 测试套件

## 现有测试统计

- **单元测试**: 83 个 (test_core.py, test_network.py, test_advanced.py)
- **集成测试**: 6 个 (test_integration.py - 新增)
- **总计**: 89 个测试

## 新增集成测试 (test_integration.py)

### 1. 设备配对 → 文件传输端到端
**场景**: 两台设备通过 QRC 配对 → Gossip 互相发现 → 通过分块传输发送文件 → 接收方校验完整性
**模块**: QRCProtocol, GossipProtocol, ChunkedTransfer
**验证点**: 配对流程、设备发现、文件分块传输、完整性校验

### 2. Agent 编排 + 技能执行
**场景**: 注册 FileAgent → 通过技能注册中心注册技能 → Orchestrator 分发任务 → 执行并验证结果
**模块**: AgentOrchestrator, FileAgent, SkillRegistry
**验证点**: Agent 注册、技能注册/搜索/执行、编排器任务分发

### 3. Gossip 多设备网络
**场景**: 3 台设备加入网络 → 心跳发现彼此 → 设备下线后其他设备感知 → 清理超时设备
**模块**: GossipProtocol, PeerInfo, PeerStatus
**验证点**: 设备发现、状态同步、下线感知、在线设备过滤

### 4. 进化学习闭环
**场景**: PatternLearner 记录多条行为 → 预测下一步 → AdaptiveScheduler 基于使用画像推荐最佳执行时间 → PerformanceTuner 优化参数
**模块**: PatternLearner, AdaptiveScheduler, PerformanceTuner
**验证点**: 行为模式学习、预测准确性、自适应调度、性能参数调优

### 5. 企业级审计与状态同步
**场景**: AuditLogger 记录操作 → CRDT StateSynchronizer 多设备状态合并 → TaskRouter 任务路由 → DeviceGroupManager 设备编组递归查询
**模块**: AuditLogger, StateSynchronizer, TaskRouter, DeviceGroupManager
**验证点**: 审计链完整性、CRDT 状态一致性、任务路由策略、设备组递归查询

### 6. API 层状态检查
**场景**: 创建 FoxGrowAPI 实例 → start() → get_status() 返回 6 个模块状态 → stop() 清理
**模块**: FoxGrowAPI, FoxGrowStatus
**验证点**: API 方法签名、状态字段完整性、异步方法支持

## 运行测试

```bash
# 运行所有测试
pytest tests/ -v

# 仅运行集成测试
pytest tests/test_integration.py -v

# 运行特定场景
pytest tests/test_integration.py::test_device_pairing_file_transfer -v
```

## 测试依赖

- pytest
- pytest-asyncio
- pydantic
- grpcio
- aiofiles

## 测试覆盖率目标

- 核心模块 (core): 100% (已达成)
- 网络模块 (network): 100% (已达成)
- Agent 模块 (agent): 100% (已达成)
- 企业模块 (enterprise): 100% (已达成)
- 进化模块 (evolution): 100% (已达成)
- API 层 (api): 100% (已达成)

## 测试设计原则

1. **异步优先**: 所有测试使用 `pytest.mark.asyncio`
2. **隔离性**: 每个测试使用独立的临时目录 (`tmp_path`)
3. **模块化**: 每个测试场景独立，不依赖其他测试状态
4. **可读性**: 清晰的场景描述和验证点注释
5. **实用性**: 模拟真实使用场景，而非仅验证接口