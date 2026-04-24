"""状态: A状态-斗鱼 - 处理QTE按键和快速连按事件"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
import threading
import time
from states.base import BaseState
from states import FishingState


class FishingAState(BaseState):
    """斗鱼状态 - 需要处理连按和QTE"""

    state_group = "FISHING_A"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 300  # 长时间状态，允许大量循环

    def execute(self) -> FishingState | None:
        cfg = self.config

        screen = self.detector.capture_screen()

        # 快速连按需要同时识别到 Mash.png 才生效，避免误识别
        # 并行匹配 3 个相关模板
        mash_related = self.detector.find_all(
            ["Mash.png", "RapidTapA.png", "RapidTapB.png"],
            screen,
            state_group=self.state_group,
        )
        mash = mash_related["Mash.png"]
        rapid_a = mash_related["RapidTapA.png"]
        rapid_b = mash_related["RapidTapB.png"]

        if mash.found and (rapid_a.found or rapid_b.found):
            key = "a" if rapid_a.found else "b"
            img = "RapidTapA.png" if rapid_a.found else "RapidTapB.png"
            self.logger.info(f"[FISHING_A] 快速连按 {key} ({img})")
            for i in range(cfg.rapid_tap_count):
                self.controller.key_press(key)
                time.sleep(cfg.rapid_tap_interval)
                # 每按一次后立即重新识别，不同键可打断
                new_screen = self.detector.capture_screen()
                new_a = self.detector.find("RapidTapA.png", new_screen, state_group=self.state_group)
                new_b = self.detector.find("RapidTapB.png", new_screen, state_group=self.state_group)
                if new_b.found and key != "b":
                    self.logger.info("[FISHING_A] 检测到 RapidTapB，切换为连按 B")
                    key = "b"
                    img = "RapidTapB.png"
                elif new_a.found and key != "a":
                    self.logger.info("[FISHING_A] 检测到 RapidTapA，切换为连按 A")
                    key = "a"
                    img = "RapidTapA.png"
                elif not new_a.found and not new_b.found:
                    self.logger.info(f"[FISHING_A] 连按 {img} {i+1}/{cfg.rapid_tap_count} 次后提示消失")
                    break
            return None

        # 检测QTE提示（异步延迟1.5s后短按执行，避免阻塞）
        qte_map = {
            "QTE-A.png": "a",
            "QTE-D.png": "d",
            "QTE-S.png": "s",
            "QTE-W.png": "w",
        }
        # 并行查 4 个 QTE 模板（性能优化）
        qte_results = self.detector.find_all(
            list(qte_map.keys()), screen, state_group=self.state_group,
        )
        for qte_img, qte_key in qte_map.items():
            qte_result = qte_results[qte_img]
            if qte_result.found:
                # 尝试抢占 QTE（已被同名 QTE 占用则跳过）
                if self.bb.try_set_active_qte(qte_img):
                    self.logger.info(f"[FISHING_A] QTE 检测: {qte_img} → 按键 '{qte_key}'")
                    threading.Thread(
                        target=self._delayed_key,
                        args=(qte_key, cfg.qte_delay, qte_img),
                        daemon=True,
                    ).start()
                return None

        # 检测钓鱼结束
        store_bag = self.detector.find("StoreBag.png", screen, state_group=self.state_group)
        if store_bag.found:
            self.logger.info("[FISHING_A] 斗鱼捕获完成 (StoreBag)")
            self.controller.key_press("f")
            self.sleep(cfg.action_delay)
            self.bb.clear_active_qte()
            self.bb.total_fish_caught += 1
            self.reset_retry()
            return FishingState.POST_FISH

        self.sleep(cfg.monitor_intense_interval)  # 密切监控，QTE/Mash需极速响应
        return None

    def _delayed_key(self, key: str, delay: float, qte_name: str) -> None:
        """异步延迟短按按键"""
        time.sleep(delay)
        # 仅当仍持有该 QTE 时才执行按键（避免状态已切换）
        if self.bb.current_active_qte == qte_name:
            duration = self.config.key_press_duration
            self.logger.info(f"[FISHING_A] QTE 执行: 短按 '{key}' (时长 {duration}s)")
            self.controller.key_down(key)
            time.sleep(duration)
            self.controller.key_up(key)
            self.bb.clear_active_qte(expected=qte_name)
