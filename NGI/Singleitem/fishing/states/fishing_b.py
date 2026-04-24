"""状态: B状态-普通大鱼 - 等待收杆入袋"""

from __future__ import annotations
from states.base import BaseState
from states import FishingState


class FishingBState(BaseState):
    """普通大鱼 - 等待 StoreBag 出现即可"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 60

    def execute(self) -> FishingState | None:
        cfg = self.config

        result = self.detector.find("StoreBag.png")
        if result.found:
            self.logger.info("[FISHING_B] 大鱼捕获完成 (StoreBag)")
            self.controller.key_press("f")
            self.sleep(cfg.action_delay)
            self.reset_retry()
            return FishingState.POST_FISH

        self.sleep(0.3)
        if self.can_retry():
            return None

        self.logger.warning("[FISHING_B] 等待超时，默认完成")
        self.reset_retry()
        return FishingState.POST_FISH
