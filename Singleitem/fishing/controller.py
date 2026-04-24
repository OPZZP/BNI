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
    """通过标题关键词枚举所有窗口，返回首个匹配的 HWND（向后兼容）"""
    found = _win32_find_windows(title_keyword)
    return found[0] if found else None


def _win32_find_windows(title_keyword: str) -> list[int]:
    """
    通过标题关键词枚举所有可见窗口，返回所有匹配的 HWND 列表。
    用于识别同一游戏开了多份窗口（启动器 + 游戏主窗口，或多开客户端）的场景。
    """
    EnumWindows = ctypes.windll.user32.EnumWindows
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int))
    GetWindowTextW = ctypes.windll.user32.GetWindowTextW
    GetWindowTextLengthW = ctypes.windll.user32.GetWindowTextLengthW
    IsWindowVisible = ctypes.windll.user32.IsWindowVisible

    found: list[int] = []

    def _callback(hwnd, _lparam):
        if not IsWindowVisible(hwnd):
            return True
        length = GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        GetWindowTextW(hwnd, buf, length + 1)
        if title_keyword in buf.value:
            # hwnd 是整数值；EnumWindowsProc 的第一个参数是 LP_c_long
            # 这里直接把 ctypes 传入的指针地址视为 HWND 原值
            try:
                h = int(ctypes.cast(hwnd, ctypes.c_void_p).value or 0)
            except Exception:
                h = int(hwnd) if isinstance(hwnd, int) else 0
            if h:
                found.append(h)
        return True

    EnumWindows(EnumWindowsProc(_callback), 0)
    return found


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

    # 默认短按时长（秒），可在初始化后通过配置修改
    DEFAULT_KEY_PRESS_DURATION: float = 0.15

    def __init__(self) -> None:
        self._game_hwnd: int | None = None
        self._game_width: int = 0
        self._game_height: int = 0
        # 同名窗口候选列表（多开 / 启动器+游戏并存时使用）
        self._candidate_hwnds: list[int] = []
        # 当前已尝试过的 hwnd 集合（避免循环切换回同一窗口）
        self._tried_hwnds: set[int] = set()

    def key_press(self, key: str, duration: float | None = None) -> None:
        """短按按键（keyDown + 短延迟 + keyUp，兼容游戏）"""
        d = duration if duration is not None else self.DEFAULT_KEY_PRESS_DURATION
        logger.debug(f"[CTRL] key_press(short): {key}, duration={d}s")
        pyautogui.keyDown(key)
        time.sleep(d)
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

    def find_all_windows(self, process_name: str) -> list[int]:
        """枚举所有标题包含关键词的可见窗口 HWND 列表"""
        return _win32_find_windows(process_name)

    def bring_window_to_front(self, process_name: str) -> bool:
        """
        将指定进程窗口前置（使用 Win32 API，兼容游戏窗口）。
        同时缓存窗口客户区尺寸用于后续比例移动计算。
        
        当存在多个同名窗口时，默认选取第一个，并把其余窗口记录为候选，
        后续可通过 switch_to_next_window() 切换到另一个。

        Args:
            process_name: 窗口标题关键词

        Returns:
            是否成功
        """
        hwnds = _win32_find_windows(process_name)
        if not hwnds:
            logger.warning(f"[CTRL] 未找到窗口标题包含 '{process_name}' 的窗口")
            return False

        self._candidate_hwnds = hwnds
        if len(hwnds) > 1:
            logger.info(f"[CTRL] 发现 {len(hwnds)} 个同名窗口: {hwnds}")
        # 选择首个未尝试过的；若全部尝试过则从头再来一轮
        target_hwnd: int | None = None
        for h in hwnds:
            if h not in self._tried_hwnds:
                target_hwnd = h
                break
        if target_hwnd is None:
            # 全部尝试过，重置并重新来
            self._tried_hwnds.clear()
            target_hwnd = hwnds[0]

        return self._activate_hwnd(target_hwnd)

    def switch_to_next_window(self, process_name: str) -> bool:
        """
        切换到下一个同名窗口并前置。
        用于：前置后识别到启动器（非真正游戏窗口），需要跳过该 hwnd 尝试另一个。
        
        Returns:
            是否成功切换（False 表示没有更多候选）
        """
        # 标记当前 hwnd 为已尝试
        if self._game_hwnd is not None:
            self._tried_hwnds.add(self._game_hwnd)
            logger.info(f"[CTRL] 标记 HWND={self._game_hwnd} 为启动器/无效，尝试切换其他同名窗口")

        # 重新枚举（窗口可能动态变化）
        hwnds = _win32_find_windows(process_name)
        self._candidate_hwnds = hwnds

        # 选取首个未尝试过的候选
        next_hwnd: int | None = None
        for h in hwnds:
            if h not in self._tried_hwnds:
                next_hwnd = h
                break

        if next_hwnd is None:
            logger.warning(
                f"[CTRL] 已无其他同名窗口可尝试（共 {len(hwnds)} 个，全部已标记）"
            )
            return False

        return self._activate_hwnd(next_hwnd)

    def reset_window_tried(self) -> None:
        """清空已尝试标记（上层确认当前窗口为正确游戏窗口后调用）"""
        self._tried_hwnds.clear()

    def _activate_hwnd(self, hwnd: int) -> bool:
        """内部：前置指定 hwnd 并缓存客户区尺寸"""
        logger.info(f"[CTRL] 前置窗口 HWND={hwnd}")
        success = _win32_bring_to_front(hwnd)

        cl, ct, cr, cb = _win32_get_client_rect(hwnd)
        self._game_hwnd = hwnd
        self._game_width = cr - cl
        self._game_height = cb - ct
        logger.info(f"[CTRL] 游戏窗口客户区: {self._game_width}x{self._game_height}")

        return success

    @property
    def game_hwnd(self) -> int | None:
        """当前已前置并锁定的游戏窗口 HWND（供 detector 截图使用）"""
        return self._game_hwnd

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
