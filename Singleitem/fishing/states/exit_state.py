"""状态: 退出 - 停止状态机"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
from states.base import BaseState
from states import FishingState


class ExitState(BaseState):
    """退出钓鱼状态"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 1

    def execute(self) -> FishingState | None:
        self.logger.info("[EXIT] 钓鱼任务结束")
        return None  # 返回 None 且无后续调度，由 FishingBot 识别退出
