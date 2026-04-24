"""状态: C状态-小鱼 - 无需额外操作"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
from states.base import BaseState
from states import FishingState


class FishingCState(BaseState):
    """小鱼 - 直接结束，无需操作"""

    state_group = "FISHING_C"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 1

    def execute(self) -> FishingState | None:
        self.logger.info("[FISHING_C] 小鱼，自动完成")
        self.bb.total_fish_caught += 1
        self.sleep(0.5)
        return FishingState.POST_FISH
