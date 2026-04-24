"""状态: 抛竿流程 - 按4后立即检测所有提示"""

from __future__ import annotations
from states.base import BaseState
from states import FishingState


class CastingState(BaseState):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = self.config.cast_max_retries

    def execute(self) -> FishingState | None:
        cfg = self.config

        # 检查是否已在垂钓姿态（Cast.png），若有则跳过按4拿杆
        cast_check = self.detector.find("Cast.png")
        if cast_check.found:
            self.logger.info("[CASTING] 已在垂钓姿态 (Cast.png)，跳过按4拿杆")
        else:
            # 按4进入拿杆
            self.logger.info(f"[CASTING] 按键 {cfg.cast_key} 进入拿杆")
            self.controller.key_long_press(cfg.cast_key, cfg.cast_key_press_duration)
            self.sleep(0.3)

        # 进入提示检测循环
        return self._check_prompts()

    def _check_prompts(self) -> FishingState:
        """按4后持续检测所有可能的提示，统一处理"""
        cfg = self.config
        max_rounds = 30  # 最大检测轮数
        no_change_count = 0  # 连续无变化计数，用于超时退出
        last_result = None

        for round_idx in range(1, max_rounds + 1):
            self.sleep(cfg.prompt_check_delay)
            screen = self.detector.capture_screen()

            result = self.detector.find_any([
                "ConditionNotMet.png",
                "Landingvalid.png",
                "LandingClose.png",
                "BeyondCastRange.png",
                "DepthTooLow.png",
                "FishingBlocked.png",
                "LandNotWater.png",
                "CastLanded.png",
                "Cast.png",
            ], screen)

            # 检测是否无变化（超时退出）
            current_name = result.template_name if result else None
            if current_name == last_result:
                no_change_count += 1
            else:
                no_change_count = 0
                last_result = current_name

            if no_change_count > 8:
                self.logger.warning("[CASTING] 检测停滞，退出拿杆重试")
                self.controller.key_press("esc")
                self.sleep(cfg.action_delay)
                if self.can_retry():
                    return None  # 回到 execute() 重新按4
                return FishingState.CASTING

            if result is None:
                self.logger.debug(f"[CASTING] 第{round_idx}轮: 未识别到任何提示，继续等待")
                continue

            name = result.template_name
            self.logger.debug(f"[CASTING] 第{round_idx}轮: 识别到 {name}")

            if name == "ConditionNotMet.png":
                self.logger.warning("[CASTING] 条件不满足，1s后重试按4")
                self.sleep(cfg.condition_retry_delay)
                self.reset_retry()
                return None  # 回到 execute() 重新按4

            if name == "Cast.png":
                # Cast.png = 垂钓状态但未抛竿，需要左键单击抛竿
                self.logger.info("[CASTING] 进入垂钓姿态 (Cast)，左键单击抛竿")
                self.controller.mouse_click()
                self.sleep(cfg.prompt_check_delay)
                continue

            if name == "CastLanded.png":
                # CastLanded.png = 已抛竿落地，进入等待上鱼
                self.logger.info("[CASTING] 抛竿已落地 (CastLanded)")
                self.reset_retry()
                return FishingState.WAITING

            if name == "LandingClose.png":
                self.logger.info("[CASTING] 落点过近，光标上移 1/8 高度")
                self.controller.mouse_move_ratio(0, -cfg.cursor_adjust_close_height_ratio)
                self.controller.mouse_click()
                self.sleep(cfg.prompt_check_delay)

            elif name == "BeyondCastRange.png":
                self.logger.info("[CASTING] 超出范围，光标下移 1/8 高度")
                self.controller.mouse_move_ratio(0, cfg.cursor_adjust_beyond_height_ratio)
                self.controller.mouse_click()
                self.sleep(cfg.prompt_check_delay)

            elif name == "DepthTooLow.png":
                self.logger.info("[CASTING] 水深不足，光标上移 1/8 高度")
                self.controller.mouse_move_ratio(0, -cfg.cursor_adjust_depth_height_ratio)
                self.controller.mouse_click()
                self.sleep(cfg.prompt_check_delay)

            elif name == "FishingBlocked.png":
                self.logger.warning("[CASTING] 钓鱼被阻挡，退出拿杆")
                self.controller.key_press("esc")
                self.sleep(cfg.action_delay)
                cast = self.detector.find("Cast.png")
                if not cast.found:
                    self.logger.info("[CASTING] 已退出拿杆，后退重试")
                    self.controller.key_long_press(
                        cfg.blocked_move_back_key,
                        cfg.blocked_move_back_duration,
                    )
                    self.sleep(cfg.action_delay)
                self.reset_retry()
                return FishingState.CASTING

            elif name == "LandNotWater.png":
                self.logger.info("[CASTING] 落点非水域")
                landing_check = self.detector.find("Landingvalid.png", screen)
                if landing_check.found:
                    self.logger.info("[CASTING] 但 Landingvalid 存在，无视提示")
                    self.reset_retry()
                    return FishingState.WAITING
                self.logger.info("[CASTING] 光标右移 1/4 宽度")
                self.controller.mouse_move_ratio(cfg.cursor_adjust_nowater_width_ratio, 0)
                self.controller.mouse_click()
                self.sleep(cfg.prompt_check_delay)

            # 操作后立即重新截屏检测是否有新提示（不等到下一轮循环）
            new_screen = self.detector.capture_screen()
            new_result = self.detector.find_any([
                "CastLanded.png",
                "Landingvalid.png",
                "LandingClose.png",
                "BeyondCastRange.png",
                "DepthTooLow.png",
                "FishingBlocked.png",
                "LandNotWater.png",
            ], new_screen)

            if new_result is None:
                self.logger.info("[CASTING] 操作后无新提示，抛竿完成")
                self.reset_retry()
                return FishingState.WAITING

            if new_result.template_name == "CastLanded.png":
                self.logger.info("[CASTING] 操作后检测到 CastLanded，抛竿完成")
                self.reset_retry()
                return FishingState.WAITING

            if new_result.template_name == "Landingvalid.png":
                self.logger.info("[CASTING] 操作后检测到 Landingvalid，点击抛竿")
                self.controller.mouse_click()
                self.reset_retry()
                return FishingState.WAITING

            # 仍有异常提示，继续循环按新提示处理
            self.logger.info(f"[CASTING] 操作后仍有提示: {new_result.template_name}，继续处理")

        self.logger.error("[CASTING] 检测超过最大轮数")
        self.reset_retry()
        return FishingState.CASTING
