"""状态: 钓鱼判定入口 - 识别上鱼后的具体状态类型"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
from states.base import BaseState
from states import FishingState


class FishingJudgeState(BaseState):
    state_group = "FISHING_JUDGE"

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
        # 并行匹配 5 个 A 指示器
        a_results = self.detector.find_all(a_indicators, screen, state_group=self.state_group)
        for img_name in a_indicators:
            result = a_results[img_name]
            if result.found:
                self.logger.info(f"[FISHING_JUDGE] 判定结果: A状态 (斗鱼)，检测到 {img_name}")
                if self.bot:
                    self.bb.last_fish_type = "A"
                self.reset_retry()
                return FishingState.FISHING_A

        store_bag = self.detector.find("StoreBag.png", screen, state_group=self.state_group)
        if store_bag.found:
            self.logger.info("[FISHING_JUDGE] 判定结果: B状态 (普通大鱼)")
            if self.bot:
                self.bb.last_fish_type = "B"
            self.reset_retry()
            return FishingState.FISHING_B

        cast = self.detector.find("Cast.png", screen, state_group=self.state_group)
        if cast.found:
            self.logger.info("[FISHING_JUDGE] 判定结果: C状态 (小鱼)")
            if self.bot:
                self.bb.last_fish_type = "C"
            self.reset_retry()
            return FishingState.FISHING_C

        # 继续等待判定
        self.logger.debug("[FISHING_JUDGE] 状态尚未明确，继续等待")
        if self.can_retry():
            self.sleep(0.2)
            return None

        self.logger.warning("[FISHING_JUDGE] 判定超时，默认为C状态 (小鱼)")
        if self.bot:
            self.bb.last_fish_type = "C"
        self.reset_retry()
        return FishingState.FISHING_C
