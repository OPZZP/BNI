"""状态: 抛竿流程 - 按4后立即检测所有提示"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
import time
from states.base import BaseState
from states import FishingState


class CastingState(BaseState):
    state_group = "CASTING"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = self.config.cast_max_retries

    def execute(self) -> FishingState | None:
        cfg = self.config

        # 检查是否已在垂钓姿态（Cast.png），若有则跳过按4拿杆，直接抛竿
        cast_check = self.find("Cast.png")
        if cast_check.found:
            self.logger.info("[CASTING] 已在垂钓姿态 (Cast.png)，跳过按4拿杆，直接抛竿")
            return self._cast_and_monitor()

        # 按4拿竿，最多重试 max_retries 次
        # 注意：游戏对 "4" 拿竿识别的是 keypress 事件（短按），
        # 长按 "4" 会触发装备鱼竿菜单（见 equip_rod），因此此处必须使用短按。
        for attempt in range(1, self.max_retries + 1):
            self.logger.info(f"[CASTING] 第{attempt}次按键 {cfg.cast_key} 进入拿杆")
            self.controller.key_press(cfg.cast_key, cfg.cast_key_press_duration)

            # 等待拿竿动画完成并检查 Cast.png 确认成功
            # 策略：先短间隔快检测（首轮 0.1s），若未命中再按 0.3s 轮询，
            # 目的是游戏响应快时尽早捕获 Cast.png，避免 1.5s 固定等待。
            check_delays = (0.1, 0.3, 0.3, 0.3, 0.3)  # 总计 1.3s，与原 1.5s 接近
            for check, delay in enumerate(check_delays, start=1):
                self.sleep(delay)
                # 一次截图同时检测 Cast 与 Hooked（并行），避免两次截屏
                pre_screen = self.detector.capture_screen()
                multi = self.detector.find_all(
                    ["Cast.png", "Hooked.png"], pre_screen,
                    state_group=self.state_group,
                )
                cast_check = multi["Cast.png"]
                if cast_check.found:
                    self.logger.info(
                        f"[CASTING] 拿竿成功 (Cast.png)，第{attempt}次第{check}次检查确认，立即抛竿"
                    )
                    # 直接抛竿，不再走 _check_prompts 的 9 模板扫描
                    return self._cast_and_monitor()

                # 同时检查 Hooked（可能已在上鱼状态）
                hooked = multi["Hooked.png"]
                if hooked.found:
                    self.logger.info(
                        f"[CASTING] 拿竿期间已上钩 (Hooked) conf={hooked.confidence:.3f} "
                        f"rect={hooked.rect}，立即点击"
                    )
                    self.controller.mouse_click()
                    snap = self.detector.save_hit_snapshot(
                        pre_screen, hooked, tag="Hooked_HIT_casting_pre",
                    )
                    if snap:
                        self.logger.info(f"[CASTING] 已保存命中快照: {snap}")
                    return FishingState.FISHING_JUDGE

            self.logger.warning(f"[CASTING] 第{attempt}次拿竿未成功 (Cast.png未出现)")

        # 多次尝试均未拿到竿，仍进入提示流程让系统处理
        self.logger.error("[CASTING] 多次拿竿均未成功，进入提示检测流程")
        return self._check_prompts()

    def _cast_and_monitor(self) -> FishingState | None:
        """
        拿竿成功后的快速路径：直接左键抛竿，然后进入监控。
        跳过 _check_prompts 开头的 "寻找 Cast.png" 环节。
        """
        self.logger.info("[CASTING] 左键单击抛竿")
        self.controller.mouse_click()
        return self._monitor_after_click(only_landed=False)

    def _monitor_after_click(self, only_landed: bool) -> FishingState | None:
        """
        点击抛竿后监控提示。
        
        Args:
            only_landed: True 时仅监控 Hooked/CastLanded（本次点击前已确认 Landingvalid，
                        无需再关心 LandingClose/BeyondCastRange/DepthTooLow/LandNotWater
                        /FishingBlocked/ConditionNotMet/Cast 等"抛竿失败"类提示）。
                        False 时监控全部提示（通用场景）。
        
        Returns:
            FishingState 或 None（None 表示回到 execute() 重新按4）。
            若监控时间内无异常，返回 WAITING 视为抛竿完成。
        """
        cfg = self.config
        self.sleep(0.05)  # 极短等待确保点击生效
        monitor_duration = 2.0   # 监控时长（秒）
        monitor_interval = cfg.monitor_normal_interval
        monitor_end = time.time() + monitor_duration
        first_loop = True

        # 根据模式选择监控模板（only_landed 模式在循环内直接按单模板查，无需 list）
        if only_landed:
            watch_list: list[str] = []  # 仅占位，only_landed 路径不使用
        else:
            watch_list = [
                "ConditionNotMet.png",
                "CastLanded.png",
                "Landingvalid.png",
                "LandingClose.png",
                "BeyondCastRange.png",
                "DepthTooLow.png",
                "FishingBlocked.png",
                "LandNotWater.png",
                "Cast.png",
            ]

        while time.time() < monitor_end:
            if not first_loop:
                self.sleep(monitor_interval)
            else:
                first_loop = False
            new_screen = self.detector.capture_screen()

            # only_landed 路径：Hooked 走快速路径（单尺度 ROI），CastLanded 单独查
            if only_landed:
                hooked = self.detector.find_fast(
                    "Hooked.png", new_screen, state_group=self.state_group,
                )
                if hooked.found:
                    self.logger.info(
                        f"[CASTING] 监控(快速): 鱼已上钩 (Hooked) conf={hooked.confidence:.3f} "
                        f"rect={hooked.rect}，立即点击"
                    )
                    self.controller.mouse_click()
                    snap = self.detector.save_hit_snapshot(
                        new_screen, hooked, tag="Hooked_HIT_casting_fast",
                    )
                    if snap:
                        self.logger.info(f"[CASTING] 已保存命中快照: {snap}")
                    return FishingState.FISHING_JUDGE
                landed = self.detector.find(
                    "CastLanded.png", new_screen, state_group=self.state_group,
                )
                if landed.found:
                    self.logger.info("[CASTING] 监控(快速): 抛竿已落地 (CastLanded)，进入等待上鱼")
                    self.reset_retry()
                    return FishingState.WAITING
                continue

            # 通用路径：Hooked 先走快速路径（高优先级 + 极低开销）
            hooked = self.detector.find_fast(
                "Hooked.png", new_screen, state_group=self.state_group,
            )
            if hooked.found:
                self.logger.info(
                    f"[CASTING] 监控: 鱼已上钩 (Hooked) conf={hooked.confidence:.3f} "
                    f"rect={hooked.rect}，立即点击"
                )
                self.controller.mouse_click()
                snap = self.detector.save_hit_snapshot(
                    new_screen, hooked, tag="Hooked_HIT_casting",
                )
                if snap:
                    self.logger.info(f"[CASTING] 已保存命中快照: {snap}")
                return FishingState.FISHING_JUDGE

            # 然后查其他提示模板
            new_result = self.detector.find_any(watch_list, new_screen)

            if new_result is None:
                continue

            new_name = new_result.template_name
            self.logger.info(f"[CASTING] 抛竿后监控检测到: {new_name}")

            # 落点有效：左键单击抛竿，切到快速监控
            if new_name == "Landingvalid.png":
                self.logger.info("[CASTING] 监控: 落点有效 (Landingvalid)，左键单击抛竿（切到快速监控）")
                self.controller.mouse_click()
                return self._monitor_after_click(only_landed=True)

            if new_name == "CastLanded.png":
                self.logger.info("[CASTING] 监控确认 CastLanded，抛竿完成")
                self.reset_retry()
                return FishingState.WAITING

            # 需要重试的状态
            if new_name == "ConditionNotMet.png":
                self.logger.warning("[CASTING] 抛竿后条件不满足，1s后重试按4")
                self.sleep(cfg.condition_retry_delay)
                self.reset_retry()
                return None  # 回到 execute() 重新按4

            # 异常提示：执行修正操作后继续监控
            if new_name == "LandingClose.png":
                self.logger.info("[CASTING] 监控: 落点过近，光标上移 1/8 高度并重新点击")
                self.controller.mouse_move_ratio(0, -cfg.cursor_adjust_close_height_ratio)
                self.controller.mouse_click()
            elif new_name == "BeyondCastRange.png":
                self.logger.info("[CASTING] 监控: 超出范围，光标下移 1/8 高度并重新点击")
                self.controller.mouse_move_ratio(0, cfg.cursor_adjust_beyond_height_ratio)
                self.controller.mouse_click()
            elif new_name == "DepthTooLow.png":
                self.logger.info("[CASTING] 监控: 水深不足，光标上移 1/8 高度并重新点击")
                self.controller.mouse_move_ratio(0, -cfg.cursor_adjust_depth_height_ratio)
                self.controller.mouse_click()
            elif new_name == "LandNotWater.png":
                landing_check = self.detector.find(
                    "Landingvalid.png", new_screen, state_group=self.state_group,
                )
                if landing_check.found:
                    self.logger.info("[CASTING] 监控: LandNotWater 但 Landingvalid 存在，左键单击抛竿（切到快速监控）")
                    self.controller.mouse_click()
                    return self._monitor_after_click(only_landed=True)
                self.logger.info("[CASTING] 监控: 落点非水域，光标右移 1/4 宽度并重新点击")
                self.controller.mouse_move_ratio(cfg.cursor_adjust_nowater_width_ratio, 0)
                self.controller.mouse_click()
            elif new_name == "FishingBlocked.png":
                self.logger.warning("[CASTING] 监控: 钓鱼被阻挡，退出拿杆")
                self.controller.key_press("esc")
                self.sleep(cfg.action_delay)
                cast = self.detector.find("Cast.png", state_group=self.state_group)
                if not cast.found:
                    self.logger.info("[CASTING] 已退出拿杆，后退重试")
                    self.controller.key_long_press(
                        cfg.blocked_move_back_key,
                        cfg.blocked_move_back_duration,
                    )
                    self.sleep(cfg.action_delay)
                self.reset_retry()
                return FishingState.CASTING
            elif new_name == "Cast.png":
                self.logger.info("[CASTING] 监控: 检测到 Cast.png（未抛出），重新左键单击抛竿")
                self.controller.mouse_click()

            # 重置监控计时器，给新一轮操作后的提示留足时间
            monitor_end = time.time() + monitor_duration

        # 监控时长结束无异常 → 确认抛竿完成
        mode = "快速" if only_landed else "通用"
        self.logger.info(f"[CASTING] {monitor_duration}s监控({mode})无异常提示，抛竿完成")
        self.reset_retry()
        return FishingState.WAITING

    def _check_prompts(self) -> FishingState | None:
        """
        拿竿失败兜底路径：持续检测所有可能的提示，统一处理。
        （拿竿成功的快速路径走 _cast_and_monitor，不进这里。）
        """
        cfg = self.config
        max_rounds = 30  # 最大检测轮数
        no_change_count = 0  # 连续无变化计数，用于超时退出
        last_result = None

        prompt_list = [
            "ConditionNotMet.png",
            "Landingvalid.png",
            "LandingClose.png",
            "BeyondCastRange.png",
            "DepthTooLow.png",
            "FishingBlocked.png",
            "LandNotWater.png",
            "CastLanded.png",
            "Cast.png",
        ]

        for round_idx in range(1, max_rounds + 1):
            self.sleep(cfg.prompt_check_delay)
            screen = self.detector.capture_screen()

            # 并行多模板匹配（v1 性能优化热点）
            result = self.detector.find_any_parallel(
                prompt_list, screen, state_group=self.state_group,
            )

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

            # ====== 最高优先级：抛竿已落地 ======
            if name == "CastLanded.png":
                self.logger.info("[CASTING] 抛竿已落地 (CastLanded)，进入等待上鱼")
                self.reset_retry()
                return FishingState.WAITING
            # ====== 最高优先级结束 ======

            # ====== 超高优先级：鱼已上钩（可能抛竿后极速上鱼）- 走 find_fast ======
            hooked = self.detector.find_fast("Hooked.png", screen, state_group=self.state_group)
            if hooked.found:
                self.logger.info(
                    f"[CASTING] 鱼已上钩 (Hooked) conf={hooked.confidence:.3f} "
                    f"rect={hooked.rect}，立即点击"
                )
                self.controller.mouse_click()
                snap = self.detector.save_hit_snapshot(
                    screen, hooked, tag="Hooked_HIT_casting_check",
                )
                if snap:
                    self.logger.info(f"[CASTING] 已保存命中快照: {snap}")
                return FishingState.FISHING_JUDGE
            # ====== 上钩检测结束 ======

            if name == "ConditionNotMet.png":
                self.logger.warning("[CASTING] 条件不满足，1s后重试按4")
                self.sleep(cfg.condition_retry_delay)
                self.reset_retry()
                return None  # 回到 execute() 重新按4

            # ---- Landingvalid：落点有效，点击抛竿后走"只监控落地/上钩"快速路径 ----
            if name == "Landingvalid.png":
                self.logger.info("[CASTING] 落点有效 (Landingvalid)，左键单击抛竿（切到快速监控）")
                self.controller.mouse_click()
                return self._monitor_after_click(only_landed=True)

            if name == "Cast.png":
                # Cast.png = 垂钓状态但未抛竿，需要左键单击抛竿
                self.logger.info("[CASTING] 进入垂钓姿态 (Cast)，左键单击抛竿")
                self.controller.mouse_click()

            # ---- 以下均为需要修正姿态的异常提示 ----
            elif name == "LandingClose.png":
                self.logger.info("[CASTING] 落点过近，光标上移 1/8 高度")
                self.controller.mouse_move_ratio(0, -cfg.cursor_adjust_close_height_ratio)
                self.controller.mouse_click()

            elif name == "BeyondCastRange.png":
                self.logger.info("[CASTING] 超出范围，光标下移 1/8 高度")
                self.controller.mouse_move_ratio(0, cfg.cursor_adjust_beyond_height_ratio)
                self.controller.mouse_click()

            elif name == "DepthTooLow.png":
                self.logger.info("[CASTING] 水深不足，光标上移 1/8 高度")
                self.controller.mouse_move_ratio(0, -cfg.cursor_adjust_depth_height_ratio)
                self.controller.mouse_click()

            elif name == "FishingBlocked.png":
                self.logger.warning("[CASTING] 钓鱼被阻挡，退出拿杆")
                self.controller.key_press("esc")
                self.sleep(cfg.action_delay)
                cast = self.detector.find("Cast.png", state_group=self.state_group)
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
                landing_check = self.detector.find(
                    "Landingvalid.png", screen, state_group=self.state_group,
                )
                if landing_check.found:
                    self.logger.info("[CASTING] 但 Landingvalid 存在，无视提示，左键单击抛竿（切到快速监控）")
                    self.controller.mouse_click()
                    return self._monitor_after_click(only_landed=True)
                self.logger.info("[CASTING] 光标右移 1/4 宽度")
                self.controller.mouse_move_ratio(cfg.cursor_adjust_nowater_width_ratio, 0)
                self.controller.mouse_click()

            # ---- 点击动作后，进入通用监控（等待真正的 Landingvalid/CastLanded 出现） ----
            result_state = self._monitor_after_click(only_landed=False)
            if result_state is not None:
                return result_state
            # result_state is None 表示需回到 execute() 重新按4
            return None

        self.logger.error("[CASTING] 检测超过最大轮数")
        self.reset_retry()
        return FishingState.CASTING
