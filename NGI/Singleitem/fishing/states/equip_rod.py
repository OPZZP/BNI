"""状态: 装备鱼竿 - 检查鱼竿是否已装备，未装备则尝试装备"""

from __future__ import annotations
from states.base import BaseState
from states import FishingState
from controller import Point


class EquipRodState(BaseState):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 5

    def execute(self) -> FishingState | None:
        screen = self.detector.capture_screen()

        # 步骤0: 检查是否已在垂钓姿态（Cast.png），若有则跳过装备和按4
        cast_result = self.detector.find("Cast.png", screen)
        if cast_result.found:
            self.logger.info("[EQUIP_ROD] 已在垂钓姿态 (识别到 Cast.png)，跳过装备和拿杆")
            self.reset_retry()
            return FishingState.CASTING

        # 步骤1: 检查是否已装备鱼竿（检查3次，每次间隔1s，共3s）
        rod_found = False
        for i in range(1, 4):
            screen = self.detector.capture_screen()
            result = self.detector.find_any(list(self.config.rod_detect_templates), screen)
            if result is not None:
                self.logger.info(f"[EQUIP_ROD] 已装备鱼竿 (识别到 '{result.template_name}'，第{i}次检查)")
                rod_found = True
                break
            self.logger.info(f"[EQUIP_ROD] 未检测到鱼竿 ({i}/3)，1s后重试...")
            if i < 3:
                self.sleep(1.0)

        if rod_found:
            self.reset_retry()
            return FishingState.CASTING

        # 步骤2: 连续3次未检测到鱼竿，长按按键打开选择
        self.logger.info("[EQUIP_ROD] 未检测到鱼竿，尝试装备")
        self.controller.key_long_press(
            self.config.rod_long_press_key,
            self.config.rod_long_press_duration,
        )
        self.sleep(self.config.action_delay)

        # 步骤3: 再次查找鱼竿选项
        screen = self.detector.capture_screen()
        result = self.detector.find_any(list(self.config.rod_detect_templates), screen)

        if result is None:
            self.logger.warning("[EQUIP_ROD] 长按后仍未检测到鱼竿选项")
            if self.can_retry():
                return None
            return FishingState.CASTING  # 可能已装备但未识别到，继续尝试

        # 步骤4: 点击鱼竿选项
        self.logger.info(f"[EQUIP_ROD] 检测到 '{result.template_name}'，点击选择")
        self.controller.mouse_click_at(Point(result.center[0], result.center[1]))
        self.sleep(self.config.action_delay)

        # 步骤5: 确认装备成功（SwitchedToRod 或 RodReady 均表示已更换）
        screen = self.detector.capture_screen()
        switched = self.detector.find("SwitchedToRod.png", screen)
        rod_ready = self.detector.find("RodReady.png", screen)

        if switched.found or rod_ready.found:
            name = "SwitchedToRod" if switched.found else "RodReady"
            self.logger.info(f"[EQUIP_ROD] 鱼竿更换成功 (识别到 {name})，按ESC退出换竿界面")
            self.controller.key_press("esc")
            self.sleep(self.config.action_delay)
            self.reset_retry()
            return FishingState.CASTING

        self.logger.warning("[EQUIP_ROD] 未检测到 RodReady 确认")
        if self.can_retry():
            return None

        self.reset_retry()
        return FishingState.CASTING
