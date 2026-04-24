"""状态: 更换鱼饵 - 检测当前饵料状态并切换"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
from states.base import BaseState
from states import FishingState
from controller import Point


class ChangeBaitState(BaseState):
    """更换鱼饵流程"""

    state_group = "CHANGE_BAIT"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 3

    def execute(self) -> FishingState | None:
        cfg = self.config

        # 步骤1: 按键打开鱼饵面板
        self.logger.info("[CHANGE_BAIT] 打开鱼饵面板")
        self.controller.key_press(cfg.bait_key)
        self.sleep(cfg.action_delay)

        # 步骤2: 选择 Bait1
        screen = self.detector.capture_screen()
        bait1 = self.find("Bait1.png", screen)
        if not bait1.found:
            self.logger.warning("[CHANGE_BAIT] 未找到 Bait1")
            if self.can_retry():
                self.controller.key_press("esc")
                self.sleep(cfg.action_delay)
                return None
            return FishingState.EXIT

        self.controller.mouse_click_at(Point(bait1.center[0], bait1.center[1]))
        self.sleep(cfg.bait_switch_delay)

        # 步骤3: 检查使用状态
        screen = self.detector.capture_screen()
        using_result = self.find("using.png", screen)

        if using_result.found:
            # 当前饵料正在使用中，需要切换到 Bait2
            self.logger.info("[CHANGE_BAIT] Bait1 正在使用中，切换到 Bait2")
            self.controller.key_press("esc")
            self.sleep(cfg.action_delay)

            self.controller.key_press(cfg.bait_key)
            self.sleep(cfg.action_delay)

            screen = self.detector.capture_screen()
            bait2 = self.find("Bait2.png", screen)
            if bait2.found:
                self.controller.mouse_click_at(Point(bait2.center[0], bait2.center[1]))
                self.sleep(cfg.bait_switch_delay)

                screen = self.detector.capture_screen()
                use = self.find("use.png", screen)
                if use.found:
                    self.controller.mouse_click_at(Point(use.center[0], use.center[1]))
                    self.logger.info("[CHANGE_BAIT] 已切换到 Bait2")
            else:
                self.logger.warning("[CHANGE_BAIT] 未找到 Bait2")

            self.controller.key_press("esc")
            self.sleep(cfg.action_delay)

        else:
            # Bait1 未在使用中，直接使用
            screen = self.detector.capture_screen()
            use = self.find("use.png", screen)
            if use.found:
                self.logger.info("[CHANGE_BAIT] 点击 use 使用 Bait1")
                self.controller.mouse_click_at(Point(use.center[0], use.center[1]))
            else:
                self.logger.info("[CHANGE_BAIT] Bait1 已自动装备")

            self.controller.key_press("esc")
            self.sleep(cfg.action_delay)

        # 重新抛竿
        self.controller.mouse_click()
        self.sleep(cfg.action_delay)

        # 检查是否仍缺少鱼饵
        missing = self.find("MissingBait.png")
        if missing.found:
            self.logger.error("[CHANGE_BAIT] 更换后仍缺少鱼饵，退出钓鱼")
            self.controller.key_press("esc")
            return FishingState.EXIT

        self.logger.info("[CHANGE_BAIT] 鱼饵更换完成，继续钓鱼")
        return FishingState.WAITING
