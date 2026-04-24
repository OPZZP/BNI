"""
自动钓鱼系统 - ROI 配置与工具函数
基于固定 1920×1080 绝对像素坐标定义每个模板/状态的识别 ROI，
减少 matchTemplate 的像素搜索面积，提升识别速度与准确率。

优先级（由高到低）：
  1. STATE_ROI_MAP[state_group][template_name]   # 状态级覆盖
  2. TEMPLATE_ROI_MAP[template_name]             # 模板级默认
  3. None → 全屏匹配（向后兼容）
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from detector import MatchResult

# ============================================================
# 基准分辨率（固定，改造不做跨分辨率适配）
# ============================================================
REFERENCE_WIDTH = 1920
REFERENCE_HEIGHT = 1080

Roi = tuple[int, int, int, int]  # (x, y, w, h) 左上角 + 宽高

# ============================================================
# 模板级默认 ROI：每个模板一个默认识别区域
# 坐标为 1920×1080 下的绝对像素。未列出的模板走全屏匹配。
#
# 数据来源：tools/roi_config.csv（用户手动标定，网格 3×4 = 12 区域）
# 多区域取包围盒（bounding box）
# ============================================================
TEMPLATE_ROI_MAP: dict[str, Roi] = {
    # --- 抛竿 / 垂钓姿态 ---
    "Cast.png":            (   0, 810,  640, 270),   # 区域10（左下）

    # --- 上鱼提示 ---
    # 全屏识别：Hooked 图标实际位置可能受相机视角/画面布局影响而偏出中心，
    # 为确保上钩第一时间响应，这里放宽到整个游戏窗口全屏匹配。
    # 配合 detector.find_fast 的单尺度（1.0）实现，单次耗时仍可控（~15-30ms）。
    "Hooked.png":          (   0,   0, 1920, 1080),   # 游戏窗口全屏

    # --- 落地确认 ---
    "CastLanded.png":      (1280, 810,  640, 270),   # 区域12（右下）

    # --- 抛竿提示条（中上+中中） ---
    "ConditionNotMet.png": ( 640,   0,  640, 540),   # 区域2+5
    "BeyondCastRange.png": ( 640,   0,  640, 540),
    "DepthTooLow.png":     ( 640,   0,  640, 540),
    "FishingBlocked.png":  ( 640,   0,  640, 540),
    "LandNotWater.png":    ( 640,   0,  640, 540),

    # --- 落点判定 / 使用状态（中列全高） ---
    "Landingvalid.png":    ( 640,   0,  640, 1080),   # 区域2+5+8+11
    "LandingClose.png":    ( 640,   0,  640, 1080),
    "using.png":           ( 640,   0,  640, 1080),
    "use.png":             ( 640,   0,  640, 1080),
    "SwitchedToRod.png":   ( 640,   0,  640, 1080),
    "RodReady.png":        ( 640,   0,  640, 1080),

    # --- 斗鱼操作（中列全高） ---
    "Mash.png":            ( 640,   0,  640, 1080),   # 区域2+5+8+11

    # --- QTE / 连按指示器（中间两行全宽） ---
    "QTE-A.png":           (   0, 270, 1920, 540),    # 区域4~9
    "QTE-D.png":           (   0, 270, 1920, 540),
    "QTE-S.png":           (   0, 270, 1920, 540),
    "QTE-W.png":           (   0, 270, 1920, 540),
    "RapidTapA.png":       (   0, 270, 1920, 540),
    "RapidTapB.png":       (   0, 270, 1920, 540),

    # --- 收获提示 ---
    "StoreBag.png":        (1280, 810,  640, 270),    # 区域12

    # --- 系统界面 ---
    "LevelUpgradable.png": (   0, 810,  640, 270),    # 区域10
    "MissingBait.png":     (1280, 540,  640, 270),    # 区域9
    "back.png":            (   0,   0,  640, 270),     # 区域1
    "SysExtension-setting.png": (1280, 810, 640, 270), # 区域12

    # --- 鱼竿选择（左+中列，下两行） ---
    "FishingRod-1.png":    (   0, 540, 1280, 540),    # 区域7+8+10+11
    "FishingRod-2.png":    (   0, 540, 1280, 540),
    "FishingRod-3.png":    (   0, 540, 1280, 540),

    # --- 鱼饵面板 ---
    "Bait1.png":           (1280,   0,  640, 270),    # 区域3
    "Bait2.png":           (1280, 270,  640, 270),    # 区域6

    # --- 启动器识别（前置后若看到则说明前置的是启动器，需切换窗口） ---
    # 启动器 LOGO/标题通常位于整个窗口的中上或居中区域，这里给一个宽松的
    # "中上两行全宽" 区域，兼容不同版本启动器的排版差异。
    "Launcher.png":        (   0,   0, 1920, 540),    # 区域1~6（上半全宽）
}

# ============================================================
# 状态级 ROI 覆盖：某状态下模板出现位置与默认不同时，在此覆盖
# 形如 STATE_ROI_MAP["CASTING"]["Cast.png"] = (x, y, w, h)
# 目前无覆盖需求；保留空字典作为扩展点。
# ============================================================
STATE_ROI_MAP: dict[str, dict[str, Roi]] = {
    # "CASTING": {
    #     "Cast.png": (600, 780, 720, 240),
    # },
}


# ============================================================
# 工具函数
# ============================================================

def resolve_roi(
    template_name: str,
    state_group: str | None = None,
) -> Roi | None:
    """
    按优先级解析 ROI：状态级 > 模板级 > None（全屏）。

    Args:
        template_name: 模板文件名
        state_group: 状态分组名（如 "CASTING"），None 则仅查模板级

    Returns:
        (x, y, w, h) 或 None（表示走全屏）
    """
    if state_group:
        state_overrides = STATE_ROI_MAP.get(state_group)
        if state_overrides is not None and template_name in state_overrides:
            return state_overrides[template_name]
    return TEMPLATE_ROI_MAP.get(template_name)


def clamp_roi(roi: Roi, screen_w: int, screen_h: int) -> Roi:
    """将 ROI 裁剪到屏幕范围内，避免越界。"""
    x, y, w, h = roi
    x = max(0, min(x, screen_w - 1))
    y = max(0, min(y, screen_h - 1))
    w = max(1, min(w, screen_w - x))
    h = max(1, min(h, screen_h - y))
    return x, y, w, h


def crop(frame: np.ndarray, roi: Roi) -> np.ndarray:
    """按 ROI 裁剪子图（安全裁剪，自动 clamp）。"""
    h, w = frame.shape[:2]
    x, y, rw, rh = clamp_roi(roi, w, h)
    return frame[y : y + rh, x : x + rw]


def offset_result(result: "MatchResult", roi: Roi) -> "MatchResult":
    """
    将在 ROI 子图上匹配得到的 MatchResult 坐标回转到全屏坐标系。
    若 result.found 为 False 直接原样返回。
    """
    if not result.found:
        return result
    rx, ry, _, _ = roi
    cx, cy = result.center
    x, y, w, h = result.rect
    # 重建新实例（MatchResult 是 dataclass，直接改字段也可，但保持纯函数风格）
    from detector import MatchResult as _MR  # 局部导入避免循环
    return _MR(
        found=True,
        confidence=result.confidence,
        center=(cx + rx, cy + ry),
        rect=(x + rx, y + ry, w, h),
        template_name=result.template_name,
    )


def get_roi_center(roi: Roi) -> tuple[int, int]:
    """返回 ROI 中心点（用于螺旋扫描起点）"""
    x, y, w, h = roi
    return x + w // 2, y + h // 2
