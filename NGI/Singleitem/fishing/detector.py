"""
自动钓鱼系统 - 图像识别模块
负责截屏、模板匹配、多尺度搜索等所有图像相关操作。
截图方案: Win32 BitBlt (高性能，~20-50ms)
备份方案: PIL.ImageGrab (detector_imagegrab_backup.py)
"""

import ctypes
import ctypes.wintypes
import time
import cv2
import numpy as np
from dataclasses import dataclass
from pathlib import Path

from config import FishingConfig, PROJECT_ROOT

# ---- Win32 GDI 常量 ----
SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
BI_RGB = 0

# ---- Win32 结构体 ----
class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


def _bitblt_capture() -> np.ndarray:
    """使用 Win32 BitBlt 截取全屏，返回 BGR numpy 数组"""
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    # 获取屏幕尺寸
    w = user32.GetSystemMetrics(0)  # SM_CXSCREEN
    h = user32.GetSystemMetrics(1)  # SM_CYSCREEN

    # 获取设备上下文
    hdc_src = user32.GetDC(0)  # 桌面 DC
    hdc_mem = gdi32.CreateCompatibleDC(hdc_src)
    hbitmap = gdi32.CreateCompatibleBitmap(hdc_src, w, h)
    gdi32.SelectObject(hdc_mem, hbitmap)

    # BitBlt 拷贝屏幕像素
    gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_src, 0, 0, SRCCOPY)

    # 准备 BITMAPINFOHEADER 获取像素数据
    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h  # 负值 = 自顶向下（top-down），符合 OpenCV 格式
    bmi.biPlanes = 1
    bmi.biBitCount = 24  # BGR 24位
    bmi.biCompression = BI_RGB

    buf_size = w * h * 3
    buf = ctypes.create_string_buffer(buf_size)

    gdi32.GetDIBits(hdc_mem, hbitmap, 0, h, buf, ctypes.byref(bmi), DIB_RGB_COLORS)

    # 转换为 numpy 数组 (BGR 格式，与 OpenCV 一致)
    frame = np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 3)).copy()

    # 释放资源
    gdi32.DeleteObject(hbitmap)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(0, hdc_src)

    return frame


@dataclass
class MatchResult:
    """图像匹配结果"""
    found: bool
    confidence: float
    center: tuple[int, int]
    rect: tuple[int, int, int, int]  # (x, y, w, h)
    template_name: str = ""

    @staticmethod
    def not_found() -> "MatchResult":
        return MatchResult(found=False, confidence=0.0, center=(0, 0), rect=(0, 0, 0, 0))


class ImageDetector:
    """图像识别模块"""

    def __init__(self, config: FishingConfig):
        self.config = config
        self.threshold = config.confidence_threshold
        self.template_dir = PROJECT_ROOT / config.template_dir
        self._cache: dict[str, np.ndarray] = {}

    def _load_template(self, name: str) -> np.ndarray | None:
        """加载模板图片（带缓存）"""
        if name in self._cache:
            return self._cache[name]

        path = self.template_dir / name
        if not path.exists():
            return None

        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None:
            return None

        if self.config.grayscale_match:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        self._cache[name] = img
        return img

    def capture_screen(self) -> np.ndarray:
        """截取当前屏幕，返回 BGR numpy 数组（Win32 BitBlt 方案）"""
        frame = _bitblt_capture()

        if self.config.grayscale_match:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        return frame

    def find(
        self,
        template_name: str,
        screen: np.ndarray | None = None,
    ) -> MatchResult:
        """
        在屏幕上查找模板图片。

        Args:
            template_name: 模板图片文件名（如 "Cast.png"）
            screen: 可选的屏幕截图，为 None 则自动截屏

        Returns:
            MatchResult 匹配结果
        """
        template = self._load_template(template_name)
        if template is None:
            return MatchResult.not_found()

        if screen is None:
            screen = self.capture_screen()

        best_result = MatchResult.not_found()

        for scale in self.config.match_scales:
            scaled_template = cv2.resize(
                template, None,
                fx=scale, fy=scale,
                interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR,
            )

            th, tw = scaled_template.shape[:2]
            sh, sw = screen.shape[:2]

            if tw > sw or th > sh:
                continue

            result = cv2.matchTemplate(screen, scaled_template, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(result)

            if max_val >= self.threshold and max_val > best_result.confidence:
                cx = max_loc[0] + tw // 2
                cy = max_loc[1] + th // 2
                best_result = MatchResult(
                    found=True,
                    confidence=max_val,
                    center=(cx, cy),
                    rect=(max_loc[0], max_loc[1], tw, th),
                    template_name=template_name,
                )

        if self.config.debug_mode and best_result.found:
            self._draw_debug(screen, best_result)

        return best_result

    def find_any(
        self,
        template_names: list[str],
        screen: np.ndarray | None = None,
    ) -> MatchResult | None:
        """
        在屏幕上查找多个模板，返回第一个匹配到的结果（按传入顺序优先）。

        Args:
            template_names: 模板文件名列表
            screen: 可选的屏幕截图

        Returns:
            第一个匹配到的 MatchResult，全部未匹配返回 None
        """
        if screen is None:
            screen = self.capture_screen()

        best = MatchResult.not_found()
        for name in template_names:
            result = self.find(name, screen)
            if result.found and result.confidence > best.confidence:
                best = result

        return best if best.found else None

    def find_all(
        self,
        template_names: list[str],
        screen: np.ndarray | None = None,
    ) -> dict[str, MatchResult]:
        """
        批量查找多个模板。

        Args:
            template_names: 模板文件名列表
            screen: 可选的屏幕截图

        Returns:
            {template_name: MatchResult} 字典
        """
        if screen is None:
            screen = self.capture_screen()

        return {name: self.find(name, screen) for name in template_names}

    def _draw_debug(self, screen: np.ndarray, result: MatchResult) -> None:
        """调试模式：绘制识别框"""
        display = screen.copy()
        if len(display.shape) == 2:
            display = cv2.cvtColor(display, cv2.COLOR_GRAY2BGR)

        x, y, w, h = result.rect
        cv2.rectangle(display, (x, y), (x + w, y + h), (0, 255, 0), 2)
        label = f"{result.template_name} ({result.confidence:.2f})"
        cv2.putText(display, label, (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)

        debug_path = PROJECT_ROOT / "debug"
        debug_path.mkdir(exist_ok=True)
        timestamp = int(time.time() * 1000)
        cv2.imwrite(str(debug_path / f"debug_{timestamp}.png"), display)
