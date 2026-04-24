"""状态: B状态-普通大鱼 - 等待收杆入袋"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
from states.base import BaseState
from states import FishingState


class FishingBState(BaseState):
    """普通大鱼 - 等待 StoreBag 出现即可"""

    state_group = "FISHING_B"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 60

    def execute(self) -> FishingState | None:
        cfg = self.config

        result = self.find("StoreBag.png")
        if result.found:
            self.logger.info("[FISHING_B] 大鱼捕获完成 (StoreBag)")
            self.controller.key_press("f")
            self.sleep(cfg.action_delay)
            self.bb.total_fish_caught += 1
            self.reset_retry()
            return FishingState.POST_FISH

        self.sleep(cfg.monitor_normal_interval)  # 常态监控，等待StoreBag即可
        if self.can_retry():
            return None

        self.logger.warning("[FISHING_B] 等待超时，默认完成")
        self.reset_retry()
        return FishingState.POST_FISH
