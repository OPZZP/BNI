"""
自动钓鱼系统 - 状态基类
所有状态均继承此基类，实现 execute() 方法定义状态逻辑。
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from enum import Enum
import time
import logging

from config import FishingConfig
from detector import ImageDetector
from controller import GameController


class BaseState(ABC):
    """所有状态的基类"""

    def __init__(
        self,
        config: FishingConfig,
        detector: ImageDetector,
        controller: GameController,
    ):
        self.config = config
        self.detector = detector
        self.controller = controller
        self.logger = logging.getLogger(f"FishingBot.{self.__class__.__name__}")
        self.max_retries: int = 3
        self._retry_count: int = 0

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
