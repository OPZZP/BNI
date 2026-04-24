"""
自动钓鱼系统 - 启动器入口
提供快捷键控制：· 键 开关（开始/停止）
首次运行自动检查依赖并安装。
"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations

import logging
import sys
import threading


def main():
    # ---- 首次运行：环境检查与依赖安装 ----
    from setup_env import check_and_setup
    if not check_and_setup():
        _ = input("环境检查未通过，按回车键退出...")
        sys.exit(1)

    # ---- 加载业务模块 ----
    from config import FishingConfig
    from fishing_bot import FishingBot
    from utils.logger import setup_logger
    from controller import _win32_find_window, _win32_bring_to_front

    try:
        import keyboard
    except ImportError:
        print("keyboard 库安装失败，请手动执行: pip install keyboard")
        _ = input("按回车键退出...")
        sys.exit(1)

    # ---- 启动时前置游戏窗口 ----
    process_name = FishingConfig().process_name
    hwnd = _win32_find_window(process_name)
    if hwnd:
        _win32_bring_to_front(hwnd)
        print(f"已前置游戏窗口: {process_name}")
    else:
        print(f"未找到游戏窗口: {process_name}，将在启动后继续检测")

    # ---- 启动器逻辑 ----
    class FishingLauncher:
        """带快捷键控制的启动器"""

        KEY_TOGGLE: str = "space"
        _toggle_label: str = "空格键"

        def __init__(self, config: FishingConfig) -> None:
            self.config: FishingConfig = config
            self.logger: logging.Logger = setup_logger(
                "FishingBot", level=self.config.log_level,
            )
            self.bot: FishingBot | None = None
            self._bot_thread: threading.Thread | None = None
            self._started: bool = False

        def _print_banner(self) -> None:
            print()
            print("=" * 52)
            print("       自动钓鱼系统  v1.0")
            print("=" * 52)
            print(f"  [{self._toggle_label}] 开始 / 停止钓鱼")
            print("=" * 52)
            print()

        def _run_bot(self) -> None:
            try:
                self.bot = FishingBot(self.config)
                self.bot.start()
            except Exception as e:
                self.logger.error(f"钓鱼运行异常: {e}")
            finally:
                self._on_stopped()

        def _on_stopped(self) -> None:
            self._started = False
            print()
            print("-" * 52)
            print("  钓鱼已停止")
            print(f"  按 [{self._toggle_label}] 重新开始")
            print("-" * 52)

        def _on_toggle_hotkey(self) -> None:
            if self._started:
                # 当前运行中 → 停止
                if self.bot is not None and self.bot.running:
                    self.logger.info(f"按 {self._toggle_label} 停止钓鱼...")
                    self.bot.stop()
            else:
                # 当前未运行 → 等待旧线程退出后从头开始
                if self._bot_thread is not None and self._bot_thread.is_alive():
                    self.logger.info("等待上次钓鱼进程退出...")
                    return
                self.logger.info(f"按 {self._toggle_label} 启动钓鱼（从头开始）...")
                self._started = True
                self.bot = None  # 清除旧实例，确保全新状态
                self._bot_thread = threading.Thread(target=self._run_bot, daemon=True)
                self._bot_thread.start()

        def run(self) -> None:
            self._print_banner()

            _ = keyboard.add_hotkey(self.KEY_TOGGLE, self._on_toggle_hotkey)

            self.logger.info(f"快捷键已注册: {self._toggle_label} = 开始/停止")

            print("等待操作...")
            keyboard.wait()

    launcher = FishingLauncher(FishingConfig())
    launcher.run()


if __name__ == "__main__":
    main()
