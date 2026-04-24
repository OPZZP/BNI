"""状态: 主界面检测 - 通过ESC键关闭所有弹出界面"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
from states.base import BaseState
from states import FishingState
from controller import Point


class MainMenuState(BaseState):
    state_group = "MAIN_MENU"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = self.config.esc_max_attempts

    def execute(self) -> FishingState | None:
        screen = self.detector.capture_screen()
        result = self.detector.find_any(
            ["back.png", "SysExtension-setting.png"],
            screen,
            state_group=self.state_group,
        )

        if result is not None:
            self.logger.info(f"[MAIN_MENU] 检测到界面元素 '{result.template_name}'，按ESC关闭")
            self.controller.key_press("esc")
            self.sleep(self.config.esc_delay)
            if self.can_retry():
                return None
            else:
                self.logger.warning("[MAIN_MENU] ESC次数已达上限，尝试继续")
                self.reset_retry()
                return FishingState.EQUIP_ROD

        self.logger.info("[MAIN_MENU] 界面已清理完毕")
        self.reset_retry()
        return FishingState.EQUIP_ROD
