"""
自动钓鱼系统 - 状态基类
所有状态均继承此基类，实现 execute() 方法定义状态逻辑。
"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
from abc import ABC, abstractmethod
from enum import Enum
from typing import TYPE_CHECKING
import time
import logging

import numpy as np

from config import FishingConfig
from detector import ImageDetector
from controller import GameController

if TYPE_CHECKING:
    from blackboard import Blackboard


class BaseState(ABC):
    """所有状态的基类"""

    # 子类可覆写：用于解析 STATE_ROI_MAP 中的状态级 ROI 覆盖。
    # 约定使用 FishingState 枚举的大写名称，如 "CASTING" / "WAITING" / "FISHING_A"。
    state_group: str | None = None

    def __init__(
        self,
        config: FishingConfig,
        detector: ImageDetector,
        controller: GameController,
        bot=None,   # 可选，用于访问共享状态（如 blackboard）
    ):
        self.config = config
        self.detector = detector
        self.controller = controller
        self.bot = bot
        self.logger = logging.getLogger(f"FishingBot.{self.__class__.__name__}")
        self.max_retries: int = 3
        self._retry_count: int = 0

    # ----------------- 便捷访问：Blackboard -----------------
    @property
    def bb(self) -> "Blackboard":
        """Blackboard 快捷访问（子类用 self.bb.xxx 读写共享状态）"""
        return self.bot.blackboard  # type: ignore[union-attr]

    # ----------------- 便捷访问：截图缓存 -----------------
    def capture_once(self, force: bool = False) -> np.ndarray:
        """
        通过 Blackboard 获取当前帧截图（TTL 内复用），避免同一 tick 内重复 BitBlt。
        force=True 强制重新截屏。
        """
        return self.bb.capture_once(
            self.detector,
            ttl_ms=self.config.screen_cache_ttl_ms,
            force=force,
        )

    # ----------------- 便捷访问：识别（自动带 state_group） -----------------
    def find(self, template_name: str, screen: np.ndarray | None = None):
        """自动注入当前状态的 state_group，走模板/状态 ROI。"""
        return self.detector.find(template_name, screen, state_group=self.state_group)

    def find_any(self, template_names: list[str], screen: np.ndarray | None = None):
        """顺序查多模板（带 state_group）。"""
        return self.detector.find_any(template_names, screen, state_group=self.state_group)

    def find_any_parallel(self, template_names: list[str], screen: np.ndarray | None = None):
        """并行查多模板（带 state_group），性能热点推荐使用。"""
        return self.detector.find_any_parallel(template_names, screen, state_group=self.state_group)

    def find_fast(self, template_name: str, screen: np.ndarray | None = None):
        """
        高频热路径查找：仅 ROI 单尺度匹配，跳过螺旋/全屏兜底。
        用于 Hooked 等需要 >=20Hz 响应的场景。
        """
        return self.detector.find_fast(template_name, screen, state_group=self.state_group)

    @abstractmethod
    def execute(self) -> Enum | None:
        """
        执行当前状态的逻辑。

        Returns:
            FishingState: 下一个要转入的状态
            None: 表示保持在当前状态（需要被重新调度）
        """
        ...

    @property
    def retry_count(self) -> int:
        return self._retry_count

    def can_retry(self) -> bool:
        """是否还能重试"""
        self._retry_count += 1
        return self._retry_count <= self.max_retries

    def reset_retry(self) -> None:
        """重置重试计数"""
        self._retry_count = 0

    def sleep(self, seconds: float) -> None:
        """带日志的等待"""
        if seconds > 0.1:
            self.logger.debug(f"等待 {seconds}s")
        time.sleep(seconds)
