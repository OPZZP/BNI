"""
自动钓鱼系统 - 图像识别模块
负责截屏、模板匹配、多尺度搜索、ROI 裁剪、螺旋扫描、并行匹配等所有图像相关操作。

截图方案: Win32 BitBlt (高性能，~20-50ms)
备份方案: PIL.ImageGrab (detector_imagegrab_backup.py)

v1 改造要点：
- 模板多尺度预缩放缓存（一次性缓存所有 scale，消除每次 resize 开销）
- find() 新增 roi/state_group 可选参数，走 ROI 裁剪 + 坐标回转
- 新增 spiral_scan() 螺旋扫描（粗定位 + ROI 兜底）
- 新增 find_any_parallel() 线程池并行多模板匹配
- 保持 find/find_any/find_all 原签名向后兼容
"""

import ctypes
import ctypes.wintypes
import time
import cv2
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from config import FishingConfig, PROJECT_ROOT
from roi import resolve_roi, crop, offset_result, clamp_roi, get_roi_center, Roi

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


def _bitblt_capture_desktop() -> np.ndarray:
    """使用 Win32 BitBlt 截取整个桌面，返回 BGR numpy 数组"""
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

    frame = _dib_to_ndarray(gdi32, hdc_mem, hbitmap, w, h)

    # 释放资源
    gdi32.DeleteObject(hbitmap)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(0, hdc_src)

    return frame


def _bitblt_capture_window(hwnd: int) -> np.ndarray | None:
    """
    使用 Win32 BitBlt 截取指定窗口的客户区，返回 BGR numpy 数组。
    
    工作流程：
      1. GetClientRect 得到客户区尺寸 (宽高)
      2. ClientToScreen(0,0) 得到客户区左上角在桌面上的绝对坐标
      3. 从桌面 DC BitBlt 对应区域（避免 PrintWindow 对 DX/GL 窗口抓黑屏）
    
    Args:
        hwnd: 目标窗口句柄
    
    Returns:
        BGR ndarray；若窗口无效或截图失败返回 None（调用方应回退到桌面截图）
    """
    if not hwnd:
        return None
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    
    # 校验窗口仍然有效
    if not user32.IsWindow(hwnd):
        return None

    # 1. 客户区尺寸
    rect = ctypes.wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    cw = rect.right - rect.left
    ch = rect.bottom - rect.top
    if cw <= 0 or ch <= 0:
        return None

    # 2. 客户区左上角在桌面绝对坐标
    pt = ctypes.wintypes.POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
        return None
    sx, sy = pt.x, pt.y

    # 3. 从桌面 DC 截取该区域（最稳妥，兼容 DX/OpenGL 窗口）
    hdc_desktop = user32.GetDC(0)
    try:
        hdc_mem = gdi32.CreateCompatibleDC(hdc_desktop)
        hbitmap = gdi32.CreateCompatibleBitmap(hdc_desktop, cw, ch)
        gdi32.SelectObject(hdc_mem, hbitmap)

        ok = gdi32.BitBlt(hdc_mem, 0, 0, cw, ch, hdc_desktop, sx, sy, SRCCOPY)
        if not ok:
            gdi32.DeleteObject(hbitmap)
            gdi32.DeleteDC(hdc_mem)
            return None

        frame = _dib_to_ndarray(gdi32, hdc_mem, hbitmap, cw, ch)

        gdi32.DeleteObject(hbitmap)
        gdi32.DeleteDC(hdc_mem)
    finally:
        user32.ReleaseDC(0, hdc_desktop)

    return frame


def _dib_to_ndarray(gdi32, hdc_mem, hbitmap, w: int, h: int) -> np.ndarray:
    """从 DIB 读取像素数据为 BGR ndarray（自顶向下）"""
    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h  # 负值 = 自顶向下，符合 OpenCV 格式
    bmi.biPlanes = 1
    bmi.biBitCount = 24  # BGR 24位
    bmi.biCompression = BI_RGB

    buf_size = w * h * 3
    buf = ctypes.create_string_buffer(buf_size)
    gdi32.GetDIBits(hdc_mem, hbitmap, 0, h, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
    return np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 3)).copy()


# 保持向后兼容的旧函数名
def _bitblt_capture() -> np.ndarray:
    """[已废弃] 请用 _bitblt_capture_desktop()"""
    return _bitblt_capture_desktop()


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
        # 原始模板缓存：{name: (bgr, mask)}
        self._cache: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        # 预缩放缓存：{name: {scale: (bgr, mask)}} — v1 新增，首次 load 时一次性生成
        self._scaled_cache: dict[str, dict[float, tuple[np.ndarray, np.ndarray]]] = {}
        # 并行线程池（按需创建）
        self._executor: ThreadPoolExecutor | None = None
        # 目标游戏窗口 HWND（None=回退到桌面全屏截图）
        self._target_hwnd: int | None = None

        # OpenCV 调优
        try:
            cv2.setUseOptimized(True)
            if config.opencv_num_threads > 0:
                cv2.setNumThreads(config.opencv_num_threads)
        except Exception:
            pass

    # ----------------------------------------------------------
    # 目标窗口管理
    # ----------------------------------------------------------
    def set_target_hwnd(self, hwnd: int | None) -> None:
        """
        设置截图目标窗口 HWND。
        - 非 None：后续 capture_screen 只截取该窗口客户区
        - None：回退到桌面全屏截图
        """
        self._target_hwnd = hwnd

    def get_target_hwnd(self) -> int | None:
        return self._target_hwnd

    # ----------------------------------------------------------
    # 模板加载与预缩放缓存
    # ----------------------------------------------------------
    def _load_template(self, name: str) -> tuple[np.ndarray, np.ndarray] | None:
        """
        加载模板图片（带缓存），返回 (image, mask) 元组。
        对于带 Alpha 通道的 PNG，自动提取透明区域作为掩码，
        使 matchTemplate 只比较文字区域、忽略透明背景。

        关键：当 use_alpha_mask=False 时，使用 IMREAD_COLOR 以便 OpenCV
        丢弃 Alpha 并用背景色混合，避免拿到 BGR 原值的脏数据（对齐 NGI 实现）。
        """
        if name in self._cache:
            return self._cache[name]

        path = self.template_dir / name
        if not path.exists():
            return None

        if self.config.use_alpha_mask:
            # 需要 Alpha 通道生成 mask，按 UNCHANGED 读取
            img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
            if img is None:
                return None
            if img.ndim == 3 and img.shape[2] == 4:
                # RGBA：从 alpha 通道生成掩码（透明=0, 不透明=255）
                _, mask = cv2.threshold(img[:, :, 3], 0, 255, cv2.THRESH_BINARY)
                bgr = img[:, :, :3]
            else:
                bgr = img if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
                mask = np.ones(bgr.shape[:2], dtype=np.uint8) * 255
        else:
            # 不使用 mask：走 IMREAD_COLOR，让 OpenCV 正确处理透明通道
            img = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if img is None:
                return None
            bgr = img
            mask = np.ones(bgr.shape[:2], dtype=np.uint8) * 255

        if self.config.grayscale_match:
            bgr = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

        self._cache[name] = (bgr, mask)
        return bgr, mask

    def _load_template_scaled(self, name: str) -> dict[float, tuple[np.ndarray, np.ndarray]] | None:
        """
        加载并预缩放模板，返回 {scale: (bgr, mask)} 字典（带缓存）。
        消除 find() 热路径中反复 cv2.resize 的开销。
        """
        if name in self._scaled_cache:
            return self._scaled_cache[name]

        loaded = self._load_template(name)
        if loaded is None:
            return None

        template, mask = loaded
        result: dict[float, tuple[np.ndarray, np.ndarray]] = {}
        for scale in self.config.match_scales:
            if scale == 1.0:
                result[scale] = (template, mask)
                continue
            interp_img = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
            scaled_t = cv2.resize(template, None, fx=scale, fy=scale, interpolation=interp_img)
            scaled_m = cv2.resize(mask, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
            result[scale] = (scaled_t, scaled_m)

        self._scaled_cache[name] = result
        return result

    # ----------------------------------------------------------
    # 截屏
    # ----------------------------------------------------------
    def capture_screen(self) -> np.ndarray:
        """
        截取当前画面，返回 BGR/灰度 numpy 数组。
        
        - 若已通过 set_target_hwnd 绑定游戏窗口 HWND，则仅截取该窗口客户区；
          窗口失效/截图失败时自动回退到桌面全屏截图。
        - 未绑定 HWND 时走桌面全屏（向后兼容）。
        """
        frame: np.ndarray | None = None
        if self._target_hwnd is not None:
            frame = _bitblt_capture_window(self._target_hwnd)

        if frame is None:
            frame = _bitblt_capture_desktop()

        if self.config.grayscale_match:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        return frame

    # ----------------------------------------------------------
    # 核心匹配（内部方法）
    # ----------------------------------------------------------
    def _match_on_region(
        self,
        name: str,
        region: np.ndarray,
        threshold: float,
    ) -> MatchResult:
        """
        在给定 region（全屏或 ROI 子图）上多尺度匹配模板。
        返回的 MatchResult 坐标是相对于 region 的；调用方负责偏移回全屏。
        """
        scaled_templates = self._load_template_scaled(name)
        if scaled_templates is None:
            return MatchResult.not_found()

        best = MatchResult.not_found()
        sh, sw = region.shape[:2]

        for scale, (tpl, msk) in scaled_templates.items():
            th, tw = tpl.shape[:2]
            if tw > sw or th > sh:
                continue

            try:
                result = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED, mask=msk)
            except cv2.error:
                # 某些 OpenCV 版本在特殊 mask 下会报错，降级为无 mask 匹配
                result = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)

            _, max_val, _, max_loc = cv2.minMaxLoc(result)

            if max_val >= threshold and max_val > best.confidence:
                cx = max_loc[0] + tw // 2
                cy = max_loc[1] + th // 2
                best = MatchResult(
                    found=True,
                    confidence=float(max_val),
                    center=(cx, cy),
                    rect=(max_loc[0], max_loc[1], tw, th),
                    template_name=name,
                )

        return best

    # ----------------------------------------------------------
    # 对外 API：find / find_any / find_all（保持向后兼容）
    # ----------------------------------------------------------
    def find(
        self,
        template_name: str,
        screen: np.ndarray | None = None,
        *,
        roi: Roi | None = None,
        state_group: str | None = None,
    ) -> MatchResult:
        """
        在屏幕上查找模板图片。

        Args:
            template_name: 模板图片文件名（如 "Cast.png"）
            screen: 可选的屏幕截图，为 None 则自动截屏
            roi: 可选的 ROI (x,y,w,h)，覆盖模板/状态默认 ROI
            state_group: 可选的状态分组名（如 "CASTING"），用于解析状态级 ROI

        Returns:
            MatchResult 匹配结果（坐标已回转到全屏坐标系）
        """
        if screen is None:
            screen = self.capture_screen()

        threshold = self.config.template_threshold_overrides.get(
            template_name, self.threshold,
        )

        # 解析 ROI（显式 roi 优先，其次按 template/state_group 查表）
        effective_roi: Roi | None = None
        if self.config.enable_roi:
            if roi is not None:
                effective_roi = roi
            else:
                effective_roi = resolve_roi(template_name, state_group)

        best = MatchResult.not_found()

        if effective_roi is not None:
            sh, sw = screen.shape[:2]
            clamped = clamp_roi(effective_roi, sw, sh)
            sub = crop(screen, clamped)
            local = self._match_on_region(template_name, sub, threshold)
            if local.found:
                best = offset_result(local, clamped)
            else:
                # ROI 未命中 → 螺旋扫描兜底
                if self.config.enable_spiral_fallback:
                    spiral_hit = self.spiral_scan(
                        template_name,
                        screen=screen,
                        start_center=get_roi_center(clamped),
                        step=self.config.spiral_step_px,
                        max_radius=self.config.spiral_max_radius_px,
                        threshold=threshold,
                    )
                    if spiral_hit.found:
                        best = spiral_hit

                # 螺旋仍未命中 + 开启全屏回退 → 全屏匹配
                if not best.found and self.config.fallback_to_fullscreen:
                    best = self._match_on_region(template_name, screen, threshold)
        else:
            # 未配置 ROI：走全屏匹配
            best = self._match_on_region(template_name, screen, threshold)

        if self.config.debug_mode and best.found:
            self._draw_debug(screen, best)

        return best

    def find_fast(
        self,
        template_name: str,
        screen: np.ndarray | None = None,
        *,
        state_group: str | None = None,
    ) -> MatchResult:
        """
        高频热路径查找：仅做 ROI 多尺度匹配，跳过螺旋扫描与全屏回退。
        适用于 WAITING/CASTING 等需要 >=10Hz 轮询的场景（如 Hooked 上钩检测）。

        设计取舍：
        - 保留多尺度（match_scales）以适配游戏窗口缩放/DPI 差异（对齐 NGI 能识别的实现）;
        - 未命中时不做螺旋+全屏兜底，避免"没看到"时反而耗 100~300ms;
        - 必须配置了 ROI 才能走快速路径；否则退化到全屏多尺度匹配。

        Returns:
            MatchResult：found=True 表示命中；found=False 时 confidence 仍回传本轮
            的最高 max_val（用于调试阈值），rect/center 表示最佳候选位置。
        """
        if screen is None:
            screen = self.capture_screen()

        threshold = self.config.template_threshold_overrides.get(
            template_name, self.threshold,
        )

        # 预缩放缓存
        scaled_templates = self._load_template_scaled(template_name)
        if scaled_templates is None:
            return MatchResult.not_found()

        # 解析 ROI
        effective_roi: Roi | None = None
        if self.config.enable_roi:
            effective_roi = resolve_roi(template_name, state_group)

        sh, sw = screen.shape[:2]
        if effective_roi is not None:
            clamped = clamp_roi(effective_roi, sw, sh)
            region = crop(screen, clamped)
            rx, ry, _, _ = clamped
        else:
            clamped = (0, 0, sw, sh)
            region = screen
            rx, ry = 0, 0

        rh, rw = region.shape[:2]

        best_val = -1.0
        best_loc = (0, 0)
        best_tw = 0
        best_th = 0

        for _scale, (tpl, msk) in scaled_templates.items():
            th, tw = tpl.shape[:2]
            if tw > rw or th > rh:
                continue
            # 与 NGI 对齐：默认不使用 mask（TM_CCOEFF_NORMED + mask 会拉低置信度）。
            # 仅当显式启用 use_alpha_mask 且 mask 存在时才带 mask 匹配。
            if self.config.use_alpha_mask:
                try:
                    res = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED, mask=msk)
                except cv2.error:
                    res = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
            else:
                res = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(res)
            if max_val > best_val:
                best_val = float(max_val)
                best_loc = (max_loc[0], max_loc[1])
                best_tw, best_th = tw, th

        if best_tw == 0 or best_th == 0:
            return MatchResult.not_found()

        best_rect = (best_loc[0] + rx, best_loc[1] + ry, best_tw, best_th)
        best_center = (best_loc[0] + best_tw // 2 + rx, best_loc[1] + best_th // 2 + ry)
        return MatchResult(
            found=bool(best_val >= threshold),
            confidence=max(0.0, best_val),
            center=best_center,
            rect=best_rect,
            template_name=template_name,
        )

    # ----------------------------------------------------------
    # 调试快照（热点命中时保存，便于核查识别结果）
    # ----------------------------------------------------------
    def save_hit_snapshot(
        self,
        screen: np.ndarray,
        result: MatchResult,
        *,
        tag: str = "hit",
        roi_hint: Roi | None = None,
    ) -> str | None:
        """
        保存命中快照到 fishing/debug/ 目录。
        
        保存三张图（同一时间戳前缀）：
          1. <ts>_<tag>_full.png     —— 完整截图 + 绿色识别框 + 置信度文本
          2. <ts>_<tag>_roi.png      —— 识别所用 ROI 子图
          3. <ts>_<tag>_crop.png     —— 命中位置局部裁剪（便于核对像素细节）

        Args:
            screen: 当时使用的截图（BGR 或灰度）
            result: 识别结果（需 found=True；未命中时也可用于 debug 保存）
            tag: 文件名前缀标签，如 "Hooked" / "Hooked_miss"
            roi_hint: 明确指定要裁出的 ROI；为 None 时按 template_name 从 ROI 表解析

        Returns:
            保存的主图文件路径；失败返回 None。
        """
        try:
            debug_dir = PROJECT_ROOT / "debug"
            debug_dir.mkdir(exist_ok=True)
            ts = int(time.time() * 1000)

            # 统一转到 BGR 方便写 PNG
            if len(screen.shape) == 2:
                full_bgr = cv2.cvtColor(screen, cv2.COLOR_GRAY2BGR)
            else:
                full_bgr = screen.copy()

            # 1. 完整截图 + 识别框
            x, y, w, h = result.rect
            color = (0, 255, 0) if result.found else (0, 165, 255)  # 绿=命中 橙=未命中
            cv2.rectangle(full_bgr, (x, y), (x + w, y + h), color, 3)
            label = f"{result.template_name} conf={result.confidence:.3f} {'HIT' if result.found else 'miss'}"
            cv2.putText(
                full_bgr, label, (max(0, x), max(20, y - 10)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2,
            )
            # 叠加 ROI 框（蓝色）便于核对
            roi = roi_hint if roi_hint is not None else resolve_roi(result.template_name)
            if roi is not None:
                rx, ry, rw, rh = clamp_roi(roi, full_bgr.shape[1], full_bgr.shape[0])
                cv2.rectangle(full_bgr, (rx, ry), (rx + rw, ry + rh), (255, 128, 0), 2)

            full_path = debug_dir / f"{ts}_{tag}_full.png"
            cv2.imwrite(str(full_path), full_bgr)

            # 2. ROI 子图
            if roi is not None:
                rx, ry, rw, rh = clamp_roi(roi, full_bgr.shape[1], full_bgr.shape[0])
                roi_img = full_bgr[ry : ry + rh, rx : rx + rw].copy()
                cv2.imwrite(str(debug_dir / f"{ts}_{tag}_roi.png"), roi_img)

            # 3. 命中位置局部裁剪（向四周扩 20 像素）
            pad = 20
            cx0 = max(0, x - pad)
            cy0 = max(0, y - pad)
            cx1 = min(full_bgr.shape[1], x + w + pad)
            cy1 = min(full_bgr.shape[0], y + h + pad)
            if cx1 > cx0 and cy1 > cy0:
                crop_img = full_bgr[cy0:cy1, cx0:cx1].copy()
                cv2.imwrite(str(debug_dir / f"{ts}_{tag}_crop.png"), crop_img)

            return str(full_path)
        except Exception:
            return None

    def find_any(
        self,
        template_names: list[str],
        screen: np.ndarray | None = None,
        *,
        state_group: str | None = None,
    ) -> MatchResult | None:
        """
        在屏幕上查找多个模板，返回置信度最高的匹配结果（未匹配返回 None）。
        原有行为：顺序遍历取最高置信度；v1 保持相同语义。
        """
        if screen is None:
            screen = self.capture_screen()

        best = MatchResult.not_found()
        for name in template_names:
            result = self.find(name, screen, state_group=state_group)
            if result.found and result.confidence > best.confidence:
                best = result

        return best if best.found else None

    def find_any_parallel(
        self,
        template_names: list[str],
        screen: np.ndarray | None = None,
        *,
        state_group: str | None = None,
    ) -> MatchResult | None:
        """
        并行版 find_any：多模板用线程池并行匹配（OpenCV 释放 GIL，有效）。
        返回置信度最高的结果。当 enable_parallel_match=False 时降级到串行 find_any。
        """
        if not self.config.enable_parallel_match or len(template_names) <= 1:
            return self.find_any(template_names, screen, state_group=state_group)

        if screen is None:
            screen = self.capture_screen()

        if self._executor is None:
            self._executor = ThreadPoolExecutor(
                max_workers=max(1, self.config.parallel_workers),
                thread_name_prefix="DetectorPool",
            )

        # 预热模板（串行加载，避免多线程首次加载时重复磁盘 IO）
        for name in template_names:
            self._load_template_scaled(name)

        futures = {
            self._executor.submit(self.find, name, screen, state_group=state_group): name
            for name in template_names
        }

        best = MatchResult.not_found()
        for fut in futures:
            try:
                result = fut.result()
            except Exception:
                continue
            if result.found and result.confidence > best.confidence:
                best = result

        return best if best.found else None

    def find_all(
        self,
        template_names: list[str],
        screen: np.ndarray | None = None,
        *,
        state_group: str | None = None,
    ) -> dict[str, MatchResult]:
        """批量查找多个模板，返回 {name: MatchResult} 字典。"""
        if screen is None:
            screen = self.capture_screen()

        return {
            name: self.find(name, screen, state_group=state_group)
            for name in template_names
        }

    # ----------------------------------------------------------
    # 螺旋扫描（粗定位 + ROI 兜底）
    # ----------------------------------------------------------
    def spiral_scan(
        self,
        template_name: str,
        screen: np.ndarray | None = None,
        *,
        start_center: tuple[int, int] | None = None,
        step: int | None = None,
        max_radius: int | None = None,
        threshold: float | None = None,
    ) -> MatchResult:
        """
        螺旋扫描：从 start_center 开始按螺旋顺序选取窗口做匹配，命中即返回。

        适用场景：
          - 全屏大模板粗定位（命中区域后再做精匹配）
          - ROI 兜底（ROI 未命中时扩大搜索范围）

        Args:
            template_name: 模板名
            screen: 可选截图
            start_center: 起始中心点（默认屏幕中心）
            step: 步长（像素，默认取 config.spiral_step_px）
            max_radius: 最大搜索半径（默认取 config.spiral_max_radius_px）
            threshold: 匹配阈值（默认取 config.confidence_threshold 或 override）
        """
        if screen is None:
            screen = self.capture_screen()

        step = step or self.config.spiral_step_px
        max_radius = max_radius or self.config.spiral_max_radius_px
        if threshold is None:
            threshold = self.config.template_threshold_overrides.get(
                template_name, self.threshold,
            )

        sh, sw = screen.shape[:2]
        cx, cy = start_center if start_center is not None else (sw // 2, sh // 2)

        # 模板尺寸（用 scale=1.0 的尺寸做窗口）
        scaled = self._load_template_scaled(template_name)
        if scaled is None:
            return MatchResult.not_found()
        base_tpl, _ = scaled.get(1.0, next(iter(scaled.values())))
        th, tw = base_tpl.shape[:2]

        # 每格检测窗口尺寸：max(step*2, template_size*1.5)
        win_w = max(step * 2, int(tw * 1.5))
        win_h = max(step * 2, int(th * 1.5))

        # 螺旋步进序列（每圈方向 右→下→左→上 步长递增）
        # 简化实现：以 (cx,cy) 为中心生成候选中心点列表，按到中心距离排序
        candidates: list[tuple[int, int]] = [(cx, cy)]
        r = step
        while r <= max_radius:
            # 在当前半径圆环上按 step 间隔采样
            perimeter = 2 * 3.14159 * r
            n = max(4, int(perimeter / step))
            for i in range(n):
                angle = (2 * 3.14159 * i) / n
                px = int(cx + r * np.cos(angle))
                py = int(cy + r * np.sin(angle))
                candidates.append((px, py))
            r += step

        # 遍历候选窗口
        for px, py in candidates:
            x = max(0, px - win_w // 2)
            y = max(0, py - win_h // 2)
            x = min(x, sw - 1)
            y = min(y, sh - 1)
            w = min(win_w, sw - x)
            h = min(win_h, sh - y)
            if w < tw or h < th:
                continue

            region_roi: Roi = (x, y, w, h)
            sub = crop(screen, region_roi)
            local = self._match_on_region(template_name, sub, threshold)
            if local.found:
                return offset_result(local, region_roi)

        return MatchResult.not_found()

    def spiral_scan_downsampled(
        self,
        template_name: str,
        screen: np.ndarray | None = None,
        *,
        downsample: float | None = None,
    ) -> MatchResult:
        """
        下采样螺旋粗定位：先在低分辨率上找大致位置，再在原图精匹配。
        适合大尺寸模板（FishingRod-*、Cast 等）全屏搜索。
        """
        if screen is None:
            screen = self.capture_screen()

        ds = downsample or self.config.spiral_downsample
        ds = max(0.25, min(1.0, ds))

        # 低分辨率粗搜
        low = cv2.resize(screen, None, fx=ds, fy=ds, interpolation=cv2.INTER_AREA)

        # 在低分辨率图上做一次全屏粗匹配（不用螺旋，因图小直接全匹配更快）
        threshold = self.config.template_threshold_overrides.get(
            template_name, self.threshold,
        ) * 0.9  # 粗定位阈值略放宽

        scaled = self._load_template_scaled(template_name)
        if scaled is None:
            return MatchResult.not_found()

        # 临时按 ds 缩放模板用于粗匹配
        base_tpl, base_mask = scaled.get(1.0, next(iter(scaled.values())))
        tpl_low = cv2.resize(base_tpl, None, fx=ds, fy=ds, interpolation=cv2.INTER_AREA)
        mask_low = cv2.resize(base_mask, None, fx=ds, fy=ds, interpolation=cv2.INTER_NEAREST)

        if tpl_low.shape[0] > low.shape[0] or tpl_low.shape[1] > low.shape[1]:
            return MatchResult.not_found()

        try:
            res = cv2.matchTemplate(low, tpl_low, cv2.TM_CCOEFF_NORMED, mask=mask_low)
        except cv2.error:
            res = cv2.matchTemplate(low, tpl_low, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)

        if max_val < threshold:
            return MatchResult.not_found()

        # 回到原图坐标，以粗定位中心为起点做螺旋精匹配（小范围）
        approx_cx = int((max_loc[0] + tpl_low.shape[1] / 2) / ds)
        approx_cy = int((max_loc[1] + tpl_low.shape[0] / 2) / ds)

        return self.spiral_scan(
            template_name,
            screen=screen,
            start_center=(approx_cx, approx_cy),
            step=self.config.spiral_step_px // 2,
            max_radius=self.config.spiral_step_px * 3,  # 粗定位后小范围螺旋即可
        )

    # ----------------------------------------------------------
    # 调试
    # ----------------------------------------------------------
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

    def close(self) -> None:
        """释放资源（线程池）"""
        if self._executor is not None:
            self._executor.shutdown(wait=False)
            self._executor = None
