"""状态: 结束检查 - 单次钓鱼结束后判断是否继续"""

from __future__ import annotations
from states.base import BaseState
from states import FishingState


class PostFishState(BaseState):
    """单次钓鱼结束后的检查与决策"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 1

    def execute(self) -> FishingState | None:
        cfg = self.config
        self.sleep(cfg.action_delay)
        screen = self.detector.capture_screen()

        # 检查等级可升级
        level_up = self.detector.find("LevelUpgradable.png", screen)
        if level_up.found:
            self.logger.info("[POST_FISH] 检测到等级可升级，退出钓鱼")
            self.controller.key_press("esc")
            return FishingState.EXIT

        # 检查鱼饵缺失
        missing_bait = self.detector.find("MissingBait.png", screen)
        if missing_bait.found:
            self.logger.info("[POST_FISH] 检测到鱼饵缺失，进入更换鱼饵")
            return FishingState.CHANGE_BAIT

        # 正常 → 继续钓鱼，先按4重新拿杆，等待3秒再抛竿
        self.logger.info("[POST_FISH] 等待 3 秒后继续钓鱼")
        self.sleep(3.0)
        self.controller.key_long_press(cfg.cast_key, cfg.cast_key_press_duration)
        self.sleep(0.5)

        # 严格检查 CastLanded.png 确认已抛竿
        cast_landed = self.detector.find("CastLanded.png")
        if cast_landed.found:
            self.logger.info("[POST_FISH] 确认抛竿落地 (CastLanded)，进入等待上鱼")
            return FishingState.WAITING

        # 未检测到 CastLanded，进入 CASTING 让提示检测循环处理
        self.logger.info("[POST_FISH] 未检测到 CastLanded，进入抛竿流程")
        return FishingState.CASTING
