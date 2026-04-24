"""状态: 结束检查 - 单次钓鱼结束后判断是否继续"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
import time
from states.base import BaseState
from states import FishingState


class PostFishState(BaseState):
    """单次钓鱼结束后的检查与决策"""

    state_group = "POST_FISH"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 1

    def execute(self) -> FishingState | None:
        cfg = self.config
        self.sleep(cfg.action_delay)
        screen = self.detector.capture_screen()

        # 并行检查 LevelUpgradable + MissingBait
        checks = self.detector.find_all(
            ["LevelUpgradable.png", "MissingBait.png"],
            screen,
            state_group=self.state_group,
        )
        level_up = checks["LevelUpgradable.png"]
        if level_up.found:
            self.logger.info("[POST_FISH] 检测到等级可升级，退出钓鱼")
            self.controller.key_press("esc")
            return FishingState.EXIT

        missing_bait = checks["MissingBait.png"]
        if missing_bait.found:
            self.logger.info("[POST_FISH] 检测到鱼饵缺失，进入更换鱼饵")
            return FishingState.CHANGE_BAIT

        # 正常 → 继续钓鱼，先按4重新拿杆，等待3秒再抛竿（小鱼跳过等待）
        is_small_fish = (self.bb.last_fish_type == "C")
        if is_small_fish:
            self.logger.info("[POST_FISH] 小鱼(C状态)，跳过3秒等待，立即继续钓鱼")
        else:
            self.logger.info("[POST_FISH] 等待 3 秒后继续钓鱼")
            self.sleep(3.0)
        # 短按 "4" 拿竿（游戏识别 keypress 事件；长按会打开换竿菜单）
        self.controller.key_press(cfg.cast_key, cfg.cast_key_press_duration)
        self.sleep(0.3)

        # 循环检测 CastLanded.png 确认已抛竿（最多等待 4 秒）
        for _ in range(8):  # 8 * 0.5s = 4秒
            cast_landed = self.find("CastLanded.png")
            if cast_landed.found:
                self.bb.last_cast_landed_time = time.time()
                self.logger.info("[POST_FISH] 确认抛竿落地 (CastLanded)，进入等待上鱼")
                return FishingState.WAITING
            self.sleep(0.5)

        # 未检测到 CastLanded，进入 CASTING 让提示检测循环处理
        self.logger.info("[POST_FISH] 未检测到 CastLanded，进入抛竿流程")
        return FishingState.CASTING
