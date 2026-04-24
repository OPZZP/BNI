"""状态: A状态-斗鱼 - 处理QTE按键和快速连按事件"""

from __future__ import annotations
import threading
import time
from states.base import BaseState
from states import FishingState


class FishingAState(BaseState):
    """斗鱼状态 - 需要处理连按和QTE"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 300  # 长时间状态，允许大量循环
        self._qte_lock = threading.Lock()
        self._active_qte: str | None = None

    def execute(self) -> FishingState | None:
        cfg = self.config

        screen = self.detector.capture_screen()

        # 快速连按需要同时识别到 Mash.png 才生效，避免误识别
        mash = self.detector.find("Mash.png", screen)
        rapid_a = self.detector.find("RapidTapA.png", screen)
        rapid_b = self.detector.find("RapidTapB.png", screen)

        if mash.found and (rapid_a.found or rapid_b.found):
            key = "a" if rapid_a.found else "b"
            img = "RapidTapA.png" if rapid_a.found else "RapidTapB.png"
            self.logger.info(f"[FISHING_A] 快速连按 {key} ({img})")
            for i in range(cfg.rapid_tap_count):
                self.controller.key_press(key)
                time.sleep(cfg.rapid_tap_interval)
                # 每按一次后立即重新识别，不同键可打断
                new_screen = self.detector.capture_screen()
                new_a = self.detector.find("RapidTapA.png", new_screen)
                new_b = self.detector.find("RapidTapB.png", new_screen)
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
        for qte_img, qte_key in qte_map.items():
            qte_result = self.detector.find(qte_img, screen)
            if qte_result.found:
                with self._qte_lock:
                    if self._active_qte != qte_img:
                        self.logger.info(f"[FISHING_A] QTE 检测: {qte_img} → 按键 '{qte_key}'")
                        self._active_qte = qte_img
                        threading.Thread(
                            target=self._delayed_key,
                            args=(qte_key, cfg.qte_delay, qte_img),
                            daemon=True,
                        ).start()
                return None

        # 检测钓鱼结束
        store_bag = self.detector.find("StoreBag.png", screen)
        if store_bag.found:
            self.logger.info("[FISHING_A] 斗鱼捕获完成 (StoreBag)")
            self.controller.key_press("f")
            self.sleep(cfg.action_delay)
            self._active_qte = None
            self.reset_retry()
            return FishingState.POST_FISH

        self.sleep(cfg.a_state_check_interval)
        return None

    def _delayed_key(self, key: str, delay: float, qte_name: str) -> None:
        """异步延迟短按按键"""
        time.sleep(delay)
        with self._qte_lock:
            if self._active_qte == qte_name:
                self.logger.info(f"[FISHING_A] QTE 执行: 短按 '{key}'")
                self.controller.key_down(key)
                time.sleep(0.1)
                self.controller.key_up(key)
                self._active_qte = None
