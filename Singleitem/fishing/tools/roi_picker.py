"""
ROI 标定小工具
在屏幕截图上交互式框选 ROI，打印可直接粘贴到 roi.py 的字典片段。

使用方式:
    # 1. 使用当前实时截图
    python -m tools.roi_picker Hooked.png

    # 2. 使用已有截图文件
    python -m tools.roi_picker Hooked.png --image path/to/screen.png

    # 3. 批量标定多个模板
    python -m tools.roi_picker Cast.png Hooked.png Landingvalid.png

快捷键：
    - 按住鼠标左键拖动选择 ROI
    - 回车/空格 确认
    - c 取消当前选择
    - ESC 跳过当前模板
    - q 退出整个流程
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

# 把项目根目录加入 sys.path，便于直接复用 detector
_THIS_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _THIS_DIR.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from config import FishingConfig  # noqa: E402
from detector import ImageDetector, _bitblt_capture  # noqa: E402


def _get_screen(image_path: Path | None) -> np.ndarray:
    """从文件或实时截图获取底图（彩色 BGR）。"""
    if image_path is not None:
        if not image_path.exists():
            raise FileNotFoundError(f"图像不存在: {image_path}")
        img = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if img is None:
            raise RuntimeError(f"无法读取图像: {image_path}")
        return img
    # 实时截图（不走 grayscale_match 配置，保留彩色）
    return _bitblt_capture()


def _draw_existing_roi(canvas: np.ndarray, roi: tuple[int, int, int, int] | None, label: str) -> None:
    if roi is None:
        return
    x, y, w, h = roi
    cv2.rectangle(canvas, (x, y), (x + w, y + h), (0, 165, 255), 2)  # 橙色=当前默认
    cv2.putText(
        canvas, f"current: {label}", (x, max(0, y - 8)),
        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 165, 255), 2,
    )


def _scale_to_fit(img: np.ndarray, max_w: int = 1600, max_h: int = 900) -> tuple[np.ndarray, float]:
    """将大图等比缩放到屏幕可显示范围，返回 (缩放后图, 缩放系数)。"""
    h, w = img.shape[:2]
    scale = min(max_w / w, max_h / h, 1.0)
    if scale < 1.0:
        return cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA), scale
    return img, 1.0


def pick_roi(
    template_name: str,
    screen: np.ndarray,
    existing: dict[str, tuple[int, int, int, int]] | None = None,
) -> tuple[int, int, int, int] | None:
    """
    交互式在 screen 上为 template_name 框选 ROI。
    返回 (x, y, w, h)（原图坐标），取消返回 None。
    """
    canvas = screen.copy()

    # 展示已有 ROI 作参考
    if existing is not None and template_name in existing:
        _draw_existing_roi(canvas, existing[template_name], template_name)

    # 图太大则缩放显示，但 ROI 坐标要还原到原图
    display, scale = _scale_to_fit(canvas)

    win_name = f"ROI Picker - {template_name} (enter/space=OK, c=cancel, ESC=skip)"
    try:
        roi_disp = cv2.selectROI(win_name, display, showCrosshair=True, fromCenter=False)
    finally:
        cv2.destroyWindow(win_name)

    x, y, w, h = roi_disp
    if w == 0 or h == 0:
        return None

    # 还原到原图坐标
    if scale != 1.0:
        x = int(round(x / scale))
        y = int(round(y / scale))
        w = int(round(w / scale))
        h = int(round(h / scale))
    return x, y, w, h


def main() -> None:
    parser = argparse.ArgumentParser(description="ROI 交互式标定工具")
    parser.add_argument("templates", nargs="+", help="模板文件名（如 Hooked.png），可传多个")
    parser.add_argument("--image", type=Path, default=None, help="使用已有截图而非实时截屏")
    parser.add_argument("--save-screen", type=Path, default=None, help="保存当前截图到文件")
    args = parser.parse_args()

    # 读取现有 roi.py 中的 TEMPLATE_ROI_MAP 作为参考
    existing: dict[str, tuple[int, int, int, int]] = {}
    try:
        from roi import TEMPLATE_ROI_MAP  # noqa: WPS433
        existing = dict(TEMPLATE_ROI_MAP)
    except ImportError:
        pass

    screen = _get_screen(args.image)
    if args.save_screen is not None:
        cv2.imwrite(str(args.save_screen), screen)
        print(f"[INFO] 截图已保存到 {args.save_screen}")

    # 辅助：用 detector 预览匹配位置（帮助验证 ROI 是否合理）
    try:
        cfg = FishingConfig()
        detector = ImageDetector(cfg)
        detector_available = True
    except Exception as e:  # noqa: BLE001
        print(f"[WARN] ImageDetector 初始化失败，跳过预览: {e}")
        detector_available = False
        detector = None

    results: dict[str, tuple[int, int, int, int]] = {}
    for tpl_name in args.templates:
        print(f"\n===== 标定 [{tpl_name}] =====")
        if detector_available and detector is not None:
            try:
                # 尝试在全屏找一次当前模板位置作为参考
                match = detector.find(tpl_name, screen if len(screen.shape) == 3 else None)
                if match.found:
                    print(f"  当前全屏匹配: conf={match.confidence:.2f} rect={match.rect}")
                else:
                    print(f"  当前全屏未匹配到 {tpl_name}")
            except Exception as e:  # noqa: BLE001
                print(f"  预览失败: {e}")

        roi = pick_roi(tpl_name, screen, existing)
        if roi is None:
            print(f"  跳过 {tpl_name}")
            continue
        results[tpl_name] = roi
        print(f"  选定 ROI: {roi}")

    # 打印可粘贴片段
    print("\n===== 粘贴到 roi.py 的 TEMPLATE_ROI_MAP =====")
    print("TEMPLATE_ROI_MAP_DELTA = {")
    for name, roi in results.items():
        print(f'    "{name}": {roi},')
    print("}")


if __name__ == "__main__":
    main()
