"""状态: 进程检测 - 检查游戏进程是否存在并前置窗口"""

from __future__ import annotations
from states.base import BaseState
from states import FishingState


class CheckProcState(BaseState):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = self.config.process_max_retries

    def execute(self) -> FishingState | None:
        process_name = self.config.process_name

        if self.controller.is_process_running(process_name):
            if self.controller.bring_window_to_front(process_name):
                self.logger.info(f"[CHECK_PROC] 进程 '{process_name}' 已前置")
                self.reset_retry()
                return FishingState.MAIN_MENU

        self.logger.warning(
            f"[CHECK_PROC] 未找到进程 '{process_name}' "
            f"(重试 {self.retry_count}/{self.max_retries})"
        )
        if self.can_retry():
            self.sleep(self.config.process_check_interval)
            return None

        self.logger.error("[CHECK_PROC] 进程不存在，达到最大重试次数，退出")
        return FishingState.EXIT
