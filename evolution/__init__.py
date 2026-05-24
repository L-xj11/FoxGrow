"""
FoxGrow Evolution 层 - 自主进化与学习

核心能力:
1. 行为模式学习 (Pattern Learner): 从用户操作历史中学习习惯
2. 自适应调度 (Adaptive Scheduler): 根据设备使用模式动态调整任务调度
3. 技能推荐 (Skill Recommender): 基于使用模式推荐技能组合
4. 性能优化 (Performance Tuner): 自动调优网络/存储参数
"""

import asyncio
import heapq
import json
import logging
import os
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


# ========================
# 行为模式学习器
# ========================


@dataclass
class ActionRecord:
    """操作记录"""

    action: str  # 动作名称（如 file_open, app_launch）
    target: str  # 目标（文件路径/应用名）
    timestamp: float  # unix 时间戳
    duration: float = 0  # 操作耗时（秒）
    context: dict[str, Any] = field(default_factory=dict)  # 上下文（时间/设备状态等）
    result: str = "unknown"  # success/failure/cancelled


@dataclass
class LearnedPattern:
    """习得的模式"""

    pattern_id: str
    trigger: str  # 触发条件
    action_sequence: list[str]  # 动作序列
    confidence: float  # 置信度 (0-1)
    occurrence_count: int
    time_window: str  # "morning"/"afternoon"/"evening"/"anytime"
    last_observed: float


class PatternLearner:
    """
    行为模式学习器

    使用序列模式挖掘从操作历史中提取用户习惯:
    - 频繁序列（Frequent Sequence Mining）
    - 时间关联（上午偏好 vs 下午偏好）
    - 上下文关联（在 X 之后经常做 Y）
    """

    def __init__(self, store_dir: str):
        self.store_dir = Path(store_dir) / "evolution"
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self._history: list[ActionRecord] = []
        self._patterns: dict[str, LearnedPattern] = {}
        self._sequence_count: dict[str, int] = Counter()
        self._context_associations: dict[str, Counter] = defaultdict(Counter)

    def record_action(
        self,
        action: str,
        target: str,
        duration: float = 0,
        context: dict | None = None,
        result: str = "unknown",
    ):
        """记录一个操作"""
        record = ActionRecord(
            action=action,
            target=target,
            timestamp=time.time(),
            duration=duration,
            context=context or {},
            result=result,
        )
        self._history.append(record)

        # 更新序列计数（最近 N 个操作的两两组合）
        self._update_sequences(window=5)

        # 更新上下文关联
        if context:
            hour = context.get("hour", 0)
            time_window = (
                "morning" if 6 <= hour < 12 else "afternoon" if 12 <= hour < 18 else "evening"
            )
            self._context_associations[time_window][action] += 1

        # 限制历史记录数量
        if len(self._history) > 10000:
            self._history = self._history[-5000:]
            # 同步清理过期计数器：保留最近 N 个高频序列
            self._sequence_count = Counter(dict(self._sequence_count.most_common(1000)))
            # 上下文关联按比例衰减
            for tw in self._context_associations:
                for action in list(self._context_associations[tw]):
                    self._context_associations[tw][action] //= 2

    def _update_sequences(self, window: int = 5):
        """更新序列模式计数 — 只追踪最新相邻转换，避免窗口内重复计数"""
        if len(self._history) < 2:
            return
        seq = f"{self._history[-2].action}→{self._history[-1].action}"
        self._sequence_count[seq] += 1

    def discover_patterns(
        self, min_support: int = 3, min_confidence: float = 0.3
    ) -> list[LearnedPattern]:
        """
        发现新模式

        Args:
            min_support: 最小支持度（至少出现 N 次）
            min_confidence: 最小置信度
        """
        new_patterns = []
        len(self._history)

        for seq, count in self._sequence_count.items():
            if count < min_support:
                continue

            trigger, follow = seq.split("→", 1)
            trigger_occurrences = sum(1 for r in self._history if r.action == trigger)

            if trigger_occurrences == 0:
                continue

            confidence = count / trigger_occurrences
            if confidence < min_confidence:
                continue

            # 确定时间窗口
            time_windows = []
            for tw, counter in self._context_associations.items():
                if counter[trigger] > 0:
                    time_windows.append(tw)

            pattern = LearnedPattern(
                pattern_id=f"pat_{hash(seq) & 0xFFFF:04x}",
                trigger=trigger,
                action_sequence=[trigger, follow],
                confidence=confidence,
                occurrence_count=count,
                time_window=",".join(time_windows) if time_windows else "anytime",
                last_observed=time.time(),
            )
            self._patterns[pattern.pattern_id] = pattern
            new_patterns.append(pattern)

        logger.info(f"Discovered {len(new_patterns)} new patterns")
        return new_patterns

    def predict_next_action(self, current_action: str) -> list[tuple[str, float]]:
        """
        预测下一步最可能的操作

        Returns:
            [(action, probability), ...] 按概率降序排列
        """
        predictions = []
        total = sum(1 for r in self._history if r.action == current_action)
        if total == 0:
            return []

        for seq, count in self._sequence_count.items():
            trigger, follow = seq.split("→", 1)
            if trigger == current_action:
                prob = count / total
                predictions.append((follow, prob))

        predictions.sort(key=lambda x: x[1], reverse=True)
        return predictions[:5]

    def get_top_actions(self, limit: int = 10) -> list[tuple[str, int]]:
        """获取最频繁的操作"""
        counter = Counter(r.action for r in self._history)
        return counter.most_common(limit)

    def save(self):
        """保存学习状态"""
        data = {
            "patterns": [
                {
                    "pattern_id": p.pattern_id,
                    "trigger": p.trigger,
                    "action_sequence": p.action_sequence,
                    "confidence": p.confidence,
                    "occurrence_count": p.occurrence_count,
                    "time_window": p.time_window,
                    "last_observed": p.last_observed,
                }
                for p in self._patterns.values()
            ],
            "sequence_count": dict(self._sequence_count.most_common(1000)),
            "context_associations": {
                tw: dict(counter.most_common(100))
                for tw, counter in self._context_associations.items()
            },
            "history_count": len(self._history),
        }
        out_file = self.store_dir / "learned_state.json"
        out_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def load(self):
        """加载学习状态"""
        state_file = self.store_dir / "learned_state.json"
        if not state_file.exists():
            return

        data = json.loads(state_file.read_text(encoding="utf-8"))
        self._sequence_count = Counter(data.get("sequence_count", {}))
        self._context_associations = {
            tw: Counter(v) for tw, v in data.get("context_associations", {}).items()
        }
        # LearnedPattern 已知字段
        _pattern_fields = {
            "pattern_id", "trigger", "action_sequence", "confidence",
            "occurrence_count", "time_window", "last_observed",
        }
        for pdata in data.get("patterns", []):
            pdata = {k: v for k, v in pdata.items() if k in _pattern_fields}
            try:
                pattern = LearnedPattern(**pdata)
            except TypeError as e:
                logger.warning(f"Skipping invalid pattern data: {pdata.get('pattern_id', '?')} - {e}")
                continue
            self._patterns[pattern.pattern_id] = pattern

        logger.info(
            f"Loaded evolution state: {len(self._patterns)} patterns, "
            f"{len(self._sequence_count)} sequences"
        )


# ========================
# 自适应调度器
# ========================


class TimeSlot(Enum):
    """时间段"""

    EARLY_MORNING = (0, 6)  # 凌晨
    MORNING = (6, 10)  # 早间
    WORKING = (10, 18)  # 工作时间
    EVENING = (18, 22)  # 晚间
    NIGHT = (22, 24)  # 深夜


@dataclass
class DeviceUsageProfile:
    """设备使用画像"""

    device_id: str
    hourly_usage: dict[int, float] = field(default_factory=dict)  # 小时 → 平均负载
    idle_periods: list[tuple[int, int]] = field(default_factory=list)  # 空闲时段
    heavy_tasks_preferred_slot: str | None = None  # 重任务偏好时段


class AdaptiveScheduler:
    """
    自适应调度器

    根据设备使用模式动态调整任务调度:
    - 在设备空闲时执行重任务
    - 避免在高峰时段抢占资源
    - 学习用户的使用节奏
    """

    def __init__(self, pattern_learner: PatternLearner):
        self.learner = pattern_learner
        self._usage_profiles: dict[str, DeviceUsageProfile] = {}
        self._task_queue: list[tuple[float, str, Any]] = []  # (priority, task_id, task)
        self._lock = asyncio.Lock()

    async def update_usage(self, device_id: str, load: float):
        """更新设备使用数据"""
        async with self._lock:
            if device_id not in self._usage_profiles:
                self._usage_profiles[device_id] = DeviceUsageProfile(device_id=device_id)

            profile = self._usage_profiles[device_id]
            hour = datetime.now().hour
            if hour not in profile.hourly_usage:
                profile.hourly_usage[hour] = load
            else:
                # 指数移动平均
                alpha = 0.3
                profile.hourly_usage[hour] = alpha * load + (1 - alpha) * profile.hourly_usage[hour]

    async def get_best_time_slot(self, device_id: str) -> int | None:
        """
        为重度任务推荐最佳执行时间

        返回小时 (0-23)，或 None 表示找不到空闲时段
        """
        async with self._lock:
            profile = self._usage_profiles.get(device_id)
            if not profile or not profile.hourly_usage:
                return None

            # 找到负载最低的小时
            best_hour = min(
                profile.hourly_usage.items(),
                key=lambda x: x[1],
            )
            return best_hour[0] if best_hour[1] < 30 else None

    async def is_idle_now(self, device_id: str, threshold: float = 20.0) -> bool:
        """判断设备当前是否空闲"""
        async with self._lock:
            profile = self._usage_profiles.get(device_id)
            if not profile:
                return True

            hour = datetime.now().hour
            usage = profile.hourly_usage.get(hour, 0)
            return usage < threshold

    async def schedule(
        self,
        task_id: str,
        task: Any,
        priority: float = 50.0,
        preferred_device: str | None = None,
        defer_if_busy: bool = True,
    ) -> str:
        """
        调度任务

        Args:
            task_id: 任务 ID
            task: 任务对象
            priority: 优先级 (0-100)
            preferred_device: 首选设备
            defer_if_busy: 设备忙时是否推迟

        Returns:
            "now" / "deferred" / "rejected"
        """
        if preferred_device and not await self.is_idle_now(preferred_device):
            if defer_if_busy:
                async with self._lock:
                    heapq.heappush(
                        self._task_queue,
                        (-priority, task_id, task),
                    )
                return "deferred"
            else:
                return "rejected"

        # 可以立即执行
        return "now"

    async def drain_queue(self, device_id: str) -> list[tuple[str, Any]]:
        """当设备空闲时释放待执行任务"""
        if not await self.is_idle_now(device_id):
            return []

        async with self._lock:
            ready = []
            while self._task_queue:
                _, task_id, task = heapq.heappop(self._task_queue)
                ready.append((task_id, task))
            return ready


# ========================
# 性能调优器
# ========================


@dataclass
class NetworkStats:
    """网络统计"""

    latency_ms: float = 0
    bandwidth_mbps: float = 0
    packet_loss: float = 0
    jitter_ms: float = 0
    timestamp: float = field(default_factory=time.time)


class PerformanceTuner:
    """
    性能调优器

    自动调整:
    - Berty 心跳间隔
    - IPFS 分块大小
    - 并发连接数
    - 缓存策略
    """

    def __init__(self):
        self._network_history: list[NetworkStats] = []
        self._params: dict[str, Any] = {
            "berty_heartbeat_interval": 30,  # 秒
            "berty_reconnect_backoff": 1.0,  # 秒
            "ipfs_chunk_size": 262144,  # 256KB
            "ipfs_concurrent_peers": 8,
            "cache_ttl": 3600,  # 秒
            "max_concurrent_tasks": 4,
        }

    def record_network_stats(self, stats: NetworkStats):
        """记录网络状态"""
        self._network_history.append(stats)
        if len(self._network_history) > 100:
            self._network_history = self._network_history[-50:]

    def optimize(self) -> dict[str, Any]:
        """
        根据历史统计优化参数

        Returns:
            {param_name: (old_value, new_value, reason)}
        """
        if len(self._network_history) < 5:
            return {}

        changes = {}
        recent = self._network_history[-10:]

        avg_latency = sum(s.latency_ms for s in recent) / len(recent)
        avg_loss = sum(s.packet_loss for s in recent) / len(recent)

        # 高延迟 → 增加心跳间隔，减少重连频率
        if avg_latency > 500:
            old = self._params["berty_heartbeat_interval"]
            self._params["berty_heartbeat_interval"] = min(old * 2, 120)
            changes["berty_heartbeat_interval"] = (
                old,
                self._params["berty_heartbeat_interval"],
                f"高延迟 ({avg_latency:.0f}ms)",
            )

        # 高丢包 → 减小 IPFS 分块
        if avg_loss > 0.05:
            old = self._params["ipfs_chunk_size"]
            self._params["ipfs_chunk_size"] = max(old // 2, 32768)
            changes["ipfs_chunk_size"] = (
                old,
                self._params["ipfs_chunk_size"],
                f"高丢包率 ({avg_loss:.2%})",
            )

        # 低延迟 → 恢复默认
        if avg_latency < 50 and self._params["berty_heartbeat_interval"] > 30:
            old = self._params["berty_heartbeat_interval"]
            self._params["berty_heartbeat_interval"] = max(old // 2, 30)
            changes["berty_heartbeat_interval"] = (
                old,
                self._params["berty_heartbeat_interval"],
                "网络恢复，降低心跳间隔",
            )

        if changes:
            logger.info(f"Performance tuned: {list(changes.keys())}")

        return changes

    def get_params(self) -> dict[str, Any]:
        return dict(self._params)
