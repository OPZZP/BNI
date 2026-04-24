"""状态: 进程检测 - 检查游戏进程是否存在并前置窗口

关键改造：
1) 前置窗口后，将 HWND 绑定给 detector，实现窗口级截图
2) 若存在多个同名窗口（启动器 + 游戏主窗口并存），前置后检测 Launcher.png：
   - 命中 Launcher.png → 说明前置的是启动器，切换到下一个同名窗口重试
   - 未命中 → 确认为游戏窗口，进入 MAIN_MENU
"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
import time

from states.base import BaseState
from states import FishingState


class CheckProcState(BaseState):
    # 启动器识别模板
    LAUNCHER_TEMPLATE = "Launcher.png"
    # 前置后留给窗口渲染稳定的时间（秒）
    WINDOW_SETTLE_DELAY = 0.6
    # 每次进入本状态时，最多尝试多少个同名窗口（防死循环）
    MAX_WINDOW_SWITCH_ATTEMPTS = 5

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = self.config.process_max_retries

    def execute(self) -> FishingState | None:
        process_name = self.config.process_name

        if not self.controller.is_process_running(process_name):
            self.logger.warning(
                f"[CHECK_PROC] 未找到进程 '{process_name}' "
                f"(重试 {self.retry_count}/{self.max_retries})"
            )
            if self.can_retry():
                self.sleep(self.config.process_check_interval)
                return None
            self.logger.error("[CHECK_PROC] 进程不存在，达到最大重试次数，退出")
            return FishingState.EXIT

        # 枚举同名窗口：可能存在启动器 + 游戏主窗口并存
        all_hwnds = self.controller.find_all_windows(process_name)
        self.logger.info(
            f"[CHECK_PROC] 发现 {len(all_hwnds)} 个同名窗口: {all_hwnds}"
        )

        # 首次前置
        if not self.controller.bring_window_to_front(process_name):
            self.logger.warning("[CHECK_PROC] 前置窗口失败")
            if self.can_retry():
                self.sleep(self.config.process_check_interval)
                return None
            return FishingState.EXIT

        # 将当前 hwnd 绑定给 detector，让后续截图只截窗口客户区
        self._bind_detector_to_current_hwnd()

        # 循环：若识别到 Launcher.png，说明前置的是启动器，切换同名窗口
        for attempt in range(1, self.MAX_WINDOW_SWITCH_ATTEMPTS + 1):
            # 等待窗口前置/渲染稳定
            time.sleep(self.WINDOW_SETTLE_DELAY)
            # 强制刷新截图缓存（窗口刚切换，TTL 内的缓存已过期）
            self.bb.invalidate_screen()
            screen = self.capture_once(force=True)

            # 用 detector 原生接口识别（不依赖 state_group，方便在任何状态前置）
            launcher_hit = self.detector.find(self.LAUNCHER_TEMPLATE, screen)

            if not launcher_hit.found:
                self.logger.info(
                    f"[CHECK_PROC] 进程 '{process_name}' 已前置且未识别到启动器 "
                    f"(HWND={self.controller.game_hwnd})"
                )
                # 确认当前窗口为游戏窗口，清掉 tried 标记，避免下次冤枉
                self.controller.reset_window_tried()
                self.reset_retry()
                return FishingState.MAIN_MENU

            # 命中启动器 → 切换下一个同名窗口
            self.logger.warning(
                f"[CHECK_PROC] 识别到 Launcher.png "
                f"(conf={launcher_hit.confidence:.2f})，当前前置的是启动器窗口，"
                f"尝试切换下一个同名窗口 (第 {attempt}/{self.MAX_WINDOW_SWITCH_ATTEMPTS} 次)"
            )
            switched = self.controller.switch_to_next_window(process_name)
            if not switched:
                self.logger.error(
                    "[CHECK_PROC] 无其他同名窗口可切换，可能游戏未启动或全部是启动器"
                )
                break
            # 切换成功 → 更新 detector 的目标 hwnd，下一轮循环继续识别
            self._bind_detector_to_current_hwnd()

        # 所有尝试都失败：走重试分支
        if self.can_retry():
            self.logger.warning(
                f"[CHECK_PROC] 未能锁定真正的游戏窗口，稍后重试 "
                f"({self.retry_count}/{self.max_retries})"
            )
            self.sleep(self.config.process_check_interval)
            return None

        self.logger.error("[CHECK_PROC] 多次尝试后仍无法锁定游戏窗口，退出")
        return FishingState.EXIT

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------
    def _bind_detector_to_current_hwnd(self) -> None:
        """把 controller 当前锁定的 hwnd 告知 detector，开启窗口级截图"""
        hwnd = self.controller.game_hwnd
        if hwnd is not None:
            self.detector.set_target_hwnd(hwnd)
            self.logger.debug(f"[CHECK_PROC] detector 绑定截图目标 HWND={hwnd}")
