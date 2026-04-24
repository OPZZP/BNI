"""状态: 等待上鱼 - 持续监测直到鱼上钩"""

from __future__ import annotations
import time
from states.base import BaseState
from states import FishingState
from controller import Point


class WaitingState(BaseState):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 1  # 此状态不使用重试机制

    def execute(self) -> FishingState | None:
        cfg = self.config
        start_time = time.time()

        self.logger.info("[WAITING] 开始等待上鱼...")

        while True:
            elapsed = time.time() - start_time
            if elapsed > cfg.hooked_timeout:
                self.logger.warning(f"[WAITING] 等待超时 ({cfg.hooked_timeout}s)")
                return FishingState.POST_FISH

            result = self.detector.find("Hooked.png")
            if result.found:
                self.logger.info("[WAITING] 鱼上钩! 点击收竿")
                self.controller.mouse_click()
                return FishingState.FISHING_JUDGE  # 进入判定，由judge分流到A/B/C

            self.sleep(cfg.hooked_check_interval)
