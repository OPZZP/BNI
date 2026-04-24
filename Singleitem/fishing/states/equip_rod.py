"""状态: 装备鱼竿 - 检查鱼竿是否已装备，未装备则尝试装备"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
from states.base import BaseState
from states import FishingState
from controller import Point


class EquipRodState(BaseState):
    state_group = "EQUIP_ROD"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 5

    def _locate_rod(self, screen):
        """
        定位鱼竿模板：先并行 ROI 精匹配，未命中则对每个模板尝试螺旋下采样粗定位。
        返回第一个命中的 MatchResult 或 None。
        """
        templates = list(self.config.rod_detect_templates)

        # Layer 1: ROI 精匹配（最快路径）
        result = self.detector.find_any_parallel(
            templates, screen, state_group=self.state_group,
        )
        if result is not None and result.found:
            return result

        # Layer 2: 螺旋下采样粗定位兜底（大模板粗定位场景）
        self.logger.info("[EQUIP_ROD] ROI 未命中，启用螺旋下采样粗定位")
        for tpl in templates:
            spiral_hit = self.detector.spiral_scan_downsampled(tpl, screen=screen)
            if spiral_hit.found:
                self.logger.info(f"[EQUIP_ROD] 螺旋粗定位命中 {tpl} @ {spiral_hit.center}")
                return spiral_hit
        return None

    def execute(self) -> FishingState | None:
        screen = self.detector.capture_screen()

        # 步骤0: 检查是否已在垂钓姿态（Cast.png），若有则跳过装备和按4
        cast_result = self.find("Cast.png", screen)
        if cast_result.found:
            self.logger.info("[EQUIP_ROD] 已在垂钓姿态 (识别到 Cast.png)，跳过装备和拿杆")
            self.reset_retry()
            return FishingState.CASTING

        # 步骤1: 检查是否已装备鱼竿（检查3次，每次间隔1s，共3s）
        rod_found = False
        for i in range(1, 4):
            screen = self.detector.capture_screen()
            result = self._locate_rod(screen)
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
        result = self._locate_rod(screen)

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
        confirm = self.detector.find_all(
            ["SwitchedToRod.png", "RodReady.png"],
            screen,
            state_group=self.state_group,
        )
        switched = confirm["SwitchedToRod.png"]
        rod_ready = confirm["RodReady.png"]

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
