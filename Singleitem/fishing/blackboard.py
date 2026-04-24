"""
自动钓鱼系统 - Blackboard 共享状态容器
集中管理跨状态共享数据（业务状态、识别缓存、流程标志），替代散落在 FishingBot 实例上的字段。
设计目标：最小侵入、线程安全、可选帧缓存复用。
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from detector import ImageDetector, MatchResult


@dataclass
class Blackboard:
    """
    共享状态黑板。字段按三类组织：
    - 业务状态：跨状态的业务数据（鱼类型、计数等）
    - 识别缓存：当前 tick 的截图缓存、最近匹配 LRU
    - 流程标志：异步协作、停机信号、QTE 活跃状态
    """

    # ============ 业务状态 ============
    last_fish_type: str | None = None                 # "A" / "B" / "C" / None
    total_fish_caught: int = 0
    consecutive_cast_failures: int = 0
    last_cast_landed_time: float = 0.0
    last_hooked_time: float = 0.0

    # ============ 流程标志 ============
    active_qte: str | None = None                     # 当前活跃的 QTE 图标名
    should_stop: bool = False
    current_state_entered_at: float = 0.0

    # ============ 识别缓存 ============
    last_screen: np.ndarray | None = None             # 最近一帧截图（BGR 或灰度）
    last_screen_timestamp: float = 0.0                # 截图时刻（time.time()）
    # 最近匹配结果 LRU（模板名 → MatchResult），用于同 tick 内的复用或调试观察
    recent_matches: "OrderedDict[str, Any]" = field(default_factory=OrderedDict)
    _recent_matches_capacity: int = 32

    # ============ 内部 ============
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    # ---------------- 帧缓存 API ----------------

    def capture_once(
        self,
        detector: "ImageDetector",
        ttl_ms: int = 30,
        force: bool = False,
    ) -> np.ndarray:
        """
        获取当前帧截图，TTL 内复用缓存；超过 TTL 或 force=True 则重新截屏。

        Args:
            detector: 图像识别器实例（用于 capture_screen）
            ttl_ms: 缓存有效期（毫秒）
            force: 强制刷新缓存

        Returns:
            BGR 或灰度 ndarray（取决于 detector.config.grayscale_match）
        """
        now = time.time()
        with self._lock:
            if (
                not force
                and self.last_screen is not None
                and (now - self.last_screen_timestamp) * 1000 <= ttl_ms
            ):
                return self.last_screen
        # 锁外截屏（避免长时间持锁）
        frame = detector.capture_screen()
        with self._lock:
            self.last_screen = frame
            self.last_screen_timestamp = time.time()
        return frame

    def invalidate_screen(self) -> None:
        """主动失效截图缓存（状态切换或重大操作后建议调用）"""
        with self._lock:
            self.last_screen = None
            self.last_screen_timestamp = 0.0

    # ---------------- 匹配缓存 API ----------------

    def remember_match(self, template_name: str, result: Any) -> None:
        """记录最近一次匹配结果到 LRU"""
        with self._lock:
            if template_name in self.recent_matches:
                self.recent_matches.move_to_end(template_name)
            self.recent_matches[template_name] = result
            while len(self.recent_matches) > self._recent_matches_capacity:
                self.recent_matches.popitem(last=False)

    def last_match(self, template_name: str) -> Any | None:
        """读取 LRU 中的最近匹配结果（不存在返回 None）"""
        with self._lock:
            return self.recent_matches.get(template_name)

    # ---------------- QTE 协作 API ----------------

    def try_set_active_qte(self, qte_name: str) -> bool:
        """
        尝试将 active_qte 设为指定值；仅当当前为 None 或不同值时设置。
        返回 True 表示本线程成功抢到该 QTE，False 表示已有同名 QTE 在处理。
        """
        with self._lock:
            if self.active_qte == qte_name:
                return False
            self.active_qte = qte_name
            return True

    def clear_active_qte(self, expected: str | None = None) -> None:
        """
        清除当前活跃 QTE。若提供 expected，则仅当当前值等于 expected 时才清除
        （避免覆盖已被其他线程变更的状态）。
        """
        with self._lock:
            if expected is None or self.active_qte == expected:
                self.active_qte = None

    @property
    def current_active_qte(self) -> str | None:
        with self._lock:
            return self.active_qte

    # ---------------- 状态进入标记 ----------------

    def mark_state_entered(self) -> None:
        """记录当前状态进入时间（用于计算状态耗时）"""
        with self._lock:
            self.current_state_entered_at = time.time()

    def state_elapsed(self) -> float:
        with self._lock:
            if self.current_state_entered_at <= 0:
                return 0.0
            return time.time() - self.current_state_entered_at
