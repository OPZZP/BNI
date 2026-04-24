"""
自动钓鱼系统 - 键鼠控制模块
负责所有游戏输入操作：键盘按键、鼠标点击、窗口管理等。
"""

import ctypes
import ctypes.wintypes
import time
import logging
import pyautogui
from dataclasses import dataclass

logger = logging.getLogger("FishingBot.Controller")

# 安全设置：防止 pyautogui 的失败保护暂停
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05  # 每个操作后的最小间隔

# ---- Win32 API 常量 ----
SW_RESTORE = 9
SW_SHOW = 5
MOUSEEVENTF_MOVE = 0x0001


def _win32_find_window(title_keyword: str) -> int | None:
    """通过标题关键词枚举所有窗口，返回匹配的 HWND"""
    EnumWindows = ctypes.windll.user32.EnumWindows
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int))
    GetWindowTextW = ctypes.windll.user32.GetWindowTextW
    GetWindowTextLengthW = ctypes.windll.user32.GetWindowTextLengthW
    IsWindowVisible = ctypes.windll.user32.IsWindowVisible

    found_hwnd: int | None = None

    def _callback(hwnd, _lparam):
        nonlocal found_hwnd
        if not IsWindowVisible(hwnd):
            return True
        length = GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        GetWindowTextW(hwnd, buf, length + 1)
        if title_keyword in buf.value:
            found_hwnd = hwnd
            return False  # 停止枚举
        return True

    EnumWindows(EnumWindowsProc(_callback), 0)
    return found_hwnd


def _win32_get_client_rect(hwnd: int) -> tuple[int, int, int, int]:
    """获取窗口客户区矩形区域 (left, top, right, bottom)，排除标题栏等"""
    RECT = ctypes.wintypes.RECT
    rect = RECT()
    ctypes.windll.user32.GetClientRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def _win32_bring_to_front(hwnd: int) -> bool:
    """使用 Win32 API 将窗口前置（兼容游戏窗口）"""
    try:
        ShowWindow = ctypes.windll.user32.ShowWindow
        SetForegroundWindow = ctypes.windll.user32.SetForegroundWindow

        ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.1)
        SetForegroundWindow(hwnd)
        time.sleep(0.3)
        return True
    except Exception as e:
        logger.warning(f"[CTRL] Win32 前置失败: {e}")
        return False


@dataclass
class Point:
    """坐标点"""
    x: int
    y: int

    def to_tuple(self) -> tuple[int, int]:
        return (self.x, self.y)


class GameController:
    """键鼠控制模块"""

    def __init__(self) -> None:
        self._game_hwnd: int | None = None
        self._game_width: int = 0
        self._game_height: int = 0

    def key_press(self, key: str) -> None:
        """短按按键（keyDown + 短延迟 + keyUp，兼容游戏）"""
        logger.debug(f"[CTRL] key_press(short): {key}")
        pyautogui.keyDown(key)
        time.sleep(0.1)
        pyautogui.keyUp(key)

    def key_down(self, key: str) -> None:
        """按下按键"""
        logger.debug(f"[CTRL] key_down: {key}")
        pyautogui.keyDown(key)

    def key_up(self, key: str) -> None:
        """释放按键"""
        logger.debug(f"[CTRL] key_up: {key}")
        pyautogui.keyUp(key)

    def key_long_press(self, key: str, duration: float) -> None:
        """长按按键"""
        logger.debug(f"[CTRL] key_long_press: {key}, duration={duration}s")
        pyautogui.keyDown(key)
        time.sleep(duration)
        pyautogui.keyUp(key)

    def key_combo(
        self,
        keys: list[str],
        interval: float = 0.2,
        count: int = 1,
    ) -> None:
        """连续按键序列"""
        logger.debug(f"[CTRL] key_combo: keys={keys}, interval={interval}, count={count}")
        for _ in range(count):
            for key in keys:
                pyautogui.press(key)
                time.sleep(interval)

    def mouse_click(self, button: str = "left") -> None:
        """短按鼠标（mouseDown + 短延迟 + mouseUp，兼容游戏）"""
        logger.debug(f"[CTRL] mouse_click(short press): {button}")
        pyautogui.mouseDown(button=button)
        time.sleep(0.1)
        pyautogui.mouseUp(button=button)

    def mouse_click_at(self, point: Point, button: str = "left") -> None:
        """在指定坐标点击鼠标"""
        logger.debug(f"[CTRL] mouse_click_at: ({point.x}, {point.y})")
        pyautogui.click(x=point.x, y=point.y, button=button)

    def mouse_move(self, dx: int, dy: int) -> Point:
        """移动鼠标光标（使用 Win32 mouse_event 发送相对移动，兼容隐藏光标的游戏）"""
        logger.debug(f"[CTRL] mouse_move: dx={dx}, dy={dy}")
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_MOVE, dx, dy, 0, 0)
        time.sleep(0.05)
        current = pyautogui.position()
        return Point(x=current.x, y=current.y)

    def is_process_running(self, process_name: str) -> bool:
        """检查目标进程窗口是否存在"""
        hwnd = _win32_find_window(process_name)
        return hwnd is not None

    def bring_window_to_front(self, process_name: str) -> bool:
        """
        将指定进程窗口前置（使用 Win32 API，兼容游戏窗口）。
        同时缓存窗口客户区尺寸用于后续比例移动计算。

        Args:
            process_name: 窗口标题关键词

        Returns:
            是否成功
        """
        hwnd = _win32_find_window(process_name)
        if hwnd is None:
            logger.warning(f"[CTRL] 未找到窗口标题包含 '{process_name}' 的窗口")
            return False

        logger.info(f"[CTRL] 找到窗口 HWND={hwnd}，正在前置...")
        success = _win32_bring_to_front(hwnd)

        # 缓存窗口客户区实际像素尺寸
        cl, ct, cr, cb = _win32_get_client_rect(hwnd)
        self._game_hwnd = hwnd
        self._game_width = cr - cl
        self._game_height = cb - ct
        logger.info(f"[CTRL] 游戏窗口客户区: {self._game_width}x{self._game_height}")

        return success

    def mouse_move_ratio(self, width_ratio: float, height_ratio: float) -> Point:
        """
        按游戏窗口尺寸的比例移动光标。

        Args:
            width_ratio: 水平移动比例（相对于窗口宽度，正=右，负=左）
            height_ratio: 垂直移动比例（相对于窗口高度，正=下，负=上）
                         例如 1/8=0.125 表示移动窗口高度的1/8

        Returns:
            移动后的坐标
        """
        if self._game_width == 0 or self._game_height == 0:
            logger.warning("[CTRL] 游戏窗口尺寸未知，使用屏幕分辨率估算")
            size = pyautogui.size()
            self._game_width = size.width
            self._game_height = size.height

        dx = int(self._game_width * width_ratio)
        dy = int(self._game_height * height_ratio)
        logger.debug(f"[CTRL] mouse_move_ratio: dx={dx}({width_ratio:.2%}W), dy={dy}({height_ratio:.2%}H)")
        return self.mouse_move(dx, dy)
