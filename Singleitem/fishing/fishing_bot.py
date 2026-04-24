"""
自动钓鱼系统 - 状态机调度器 & 入口文件
负责初始化所有模块、注册状态、驱动状态机循环。
"""

from __future__ import annotations
import logging
from typing import TYPE_CHECKING

from config import FishingConfig
from detector import ImageDetector
from controller import GameController
from utils.logger import setup_logger
from states import FishingState
from states.base import BaseState
from blackboard import Blackboard

if TYPE_CHECKING:
    pass


class FishingBot:
    """钓鱼机器人 - 状态机调度核心"""

    def __init__(self, config: FishingConfig | None = None):
        self.config = config or FishingConfig()

        # 初始化日志
        self.logger = setup_logger(
            name="FishingBot",
            level=self.config.log_level,
            log_file="fishing_bot.log",
        )

        # 初始化核心模块
        self.detector = ImageDetector(self.config)
        self.controller = GameController()

        # 共享状态容器（v1 改造：集中管理跨状态共享数据）
        self.blackboard: Blackboard = Blackboard()

        # 状态管理
        self._current_state: FishingState = FishingState.INIT
        self._state_map: dict[FishingState, BaseState] = {}
        self._running: bool = False

        self._setup_states()
        self.logger.info("FishingBot 初始化完成")

    # ------------------------------------------------------------------
    # 向后兼容代理：老代码通过 self.bot.last_fish_type 读写 → 转发到 blackboard
    # 新代码推荐直接使用 self.bot.blackboard.last_fish_type
    # ------------------------------------------------------------------
    @property
    def last_fish_type(self) -> str | None:
        return self.blackboard.last_fish_type

    @last_fish_type.setter
    def last_fish_type(self, value: str | None) -> None:
        self.blackboard.last_fish_type = value

    def _setup_states(self) -> None:
        """注册所有状态实例"""
        from states.check_proc import CheckProcState
        from states.main_menu import MainMenuState
        from states.equip_rod import EquipRodState
        from states.casting import CastingState
        from states.waiting import WaitingState
        from states.fishing_judge import FishingJudgeState
        from states.fishing_a import FishingAState
        from states.fishing_b import FishingBState
        from states.fishing_c import FishingCState
        from states.post_fish import PostFishState
        from states.change_bait import ChangeBaitState
        from states.exit_state import ExitState

        self._state_map = {
            FishingState.CHECK_PROC:   CheckProcState(self.config, self.detector, self.controller, self),
            FishingState.MAIN_MENU:    MainMenuState(self.config, self.detector, self.controller, self),
            FishingState.EQUIP_ROD:    EquipRodState(self.config, self.detector, self.controller, self),
            FishingState.CASTING:      CastingState(self.config, self.detector, self.controller, self),
            FishingState.WAITING:      WaitingState(self.config, self.detector, self.controller, self),
            FishingState.FISHING_JUDGE: FishingJudgeState(self.config, self.detector, self.controller, self),
            FishingState.FISHING_A:    FishingAState(self.config, self.detector, self.controller, self),
            FishingState.FISHING_B:    FishingBState(self.config, self.detector, self.controller, self),
            FishingState.FISHING_C:    FishingCState(self.config, self.detector, self.controller, self),
            FishingState.POST_FISH:    PostFishState(self.config, self.detector, self.controller, self),
            FishingState.CHANGE_BAIT:  ChangeBaitState(self.config, self.detector, self.controller, self),
            FishingState.EXIT:         ExitState(self.config, self.detector, self.controller, self),
        }

    def start(self) -> None:
        """启动状态机"""
        self._running = True
        self._current_state = FishingState.CHECK_PROC

        self.logger.info("=" * 50)
        self.logger.info("自动钓鱼系统启动")
        self.logger.info("=" * 50)

        while self._running:
            state_handler = self._state_map.get(self._current_state)
            if state_handler is None:
                self.logger.error(f"未注册的状态: {self._current_state.name}")
                break

            self.logger.info(f"[状态] {self._current_state.name}")
            # 状态进入：标记时间戳、失效上一状态的帧缓存（避免跨状态读到陈旧画面）
            self.blackboard.mark_state_entered()
            self.blackboard.invalidate_screen()

            next_state = state_handler.execute()

            # EXIT 状态：返回 None 且不再调度
            if self._current_state == FishingState.EXIT:
                break

            # 状态转移
            if next_state is not None:
                old = self._current_state
                self._current_state = next_state
                self.logger.info(f"[转移] {old.name} → {next_state.name}")

        self._running = False
        self.logger.info("自动钓鱼系统已停止")

    def stop(self) -> None:
        """停止状态机"""
        self._running = False

    @property
    def current_state(self) -> FishingState:
        return self._current_state

    @property
    def running(self) -> bool:
        """机器人是否正在运行"""
        return self._running


def main():
    """入口函数"""
    config = FishingConfig(
        debug_mode=False,
        log_level="INFO",
    )

    bot = FishingBot(config)
    bot.start()


if __name__ == "__main__":
    main()
