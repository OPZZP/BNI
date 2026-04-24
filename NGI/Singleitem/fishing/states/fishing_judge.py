"""状态: 钓鱼判定入口 - 识别上鱼后的具体状态类型"""

from __future__ import annotations
from states.base import BaseState
from states import FishingState


class FishingJudgeState(BaseState):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 10  # 等待判定稳定

    def execute(self) -> FishingState | None:
        # 等待 UI 稳定
        self.sleep(self.config.judge_stable_delay)

        screen = self.detector.capture_screen()

        # 优先级 A(Mash/QTE) > B(StoreBag) > C(Cast)
        # Mash 和 QTE-A/W/S/D 互斥，同级判定，任一识别到即进入 A状态
        a_indicators = ["Mash.png", "QTE-A.png", "QTE-W.png", "QTE-S.png", "QTE-D.png"]
        for img_name in a_indicators:
            result = self.detector.find(img_name, screen)
            if result.found:
                self.logger.info(f"[FISHING_JUDGE] 判定结果: A状态 (斗鱼)，检测到 {img_name}")
                self.reset_retry()
                return FishingState.FISHING_A

        store_bag = self.detector.find("StoreBag.png", screen)
        if store_bag.found:
            self.logger.info("[FISHING_JUDGE] 判定结果: B状态 (普通大鱼)")
            self.reset_retry()
            return FishingState.FISHING_B

        cast = self.detector.find("Cast.png", screen)
        if cast.found:
            self.logger.info("[FISHING_JUDGE] 判定结果: C状态 (小鱼)")
            self.reset_retry()
            return FishingState.FISHING_C

        # 继续等待判定
        self.logger.debug("[FISHING_JUDGE] 状态尚未明确，继续等待")
        if self.can_retry():
            self.sleep(0.2)
            return None

        self.logger.warning("[FISHING_JUDGE] 判定超时，默认为C状态 (小鱼)")
        self.reset_retry()
        return FishingState.FISHING_C
