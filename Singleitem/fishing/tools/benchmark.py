"""
识别性能基准对比工具（Benchmark）

用法：
    python -m tools.benchmark              # 使用实时截图
    python -m tools.benchmark --image s.png # 使用已有截图

输出：对三种典型热路径 (CASTING / WAITING / FISHING_A) 的多模板识别做重复 N 轮测量，
对比以下三种策略的平均耗时：
    1) Legacy: 全屏 + 串行 find_any（基线）
    2) ROI-only: ROI 裁剪 + 串行
    3) ROI + Parallel: ROI 裁剪 + 线程池并行 find_any_parallel
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from config import FishingConfig  # noqa: E402
from detector import ImageDetector, _bitblt_capture  # noqa: E402


SCENARIOS: dict[str, list[str]] = {
    "CASTING (_check_prompts x9)": [
        "ConditionNotMet.png", "Landingvalid.png", "LandingClose.png",
        "BeyondCastRange.png", "DepthTooLow.png", "FishingBlocked.png",
        "LandNotWater.png", "CastLanded.png", "Cast.png",
    ],
    "WAITING (Hooked x1)": ["Hooked.png"],
    "FISHING_A (QTE+Mash x8)": [
        "Mash.png", "RapidTapA.png", "RapidTapB.png",
        "QTE-A.png", "QTE-D.png", "QTE-S.png", "QTE-W.png",
        "StoreBag.png",
    ],
}


def _avg_ms(fn, rounds: int, *args, **kwargs) -> float:
    # 预热
    fn(*args, **kwargs)
    t0 = time.perf_counter()
    for _ in range(rounds):
        fn(*args, **kwargs)
    dt = (time.perf_counter() - t0) * 1000.0 / rounds
    return dt


def run_benchmark(screen: np.ndarray, rounds: int = 5) -> None:
    # 三组配置
    cfg_legacy = FishingConfig(
        enable_roi=False, enable_parallel_match=False,
        enable_spiral_fallback=False, fallback_to_fullscreen=True,
    )
    cfg_roi = FishingConfig(
        enable_roi=True, enable_parallel_match=False,
        enable_spiral_fallback=True, fallback_to_fullscreen=True,
    )
    cfg_roi_par = FishingConfig(
        enable_roi=True, enable_parallel_match=True,
        enable_spiral_fallback=True, fallback_to_fullscreen=True,
    )

    detectors = {
        "Legacy (fullscreen+serial)": ImageDetector(cfg_legacy),
        "ROI-only (serial)": ImageDetector(cfg_roi),
        "ROI + Parallel": ImageDetector(cfg_roi_par),
    }

    # 预热模板加载
    for det in detectors.values():
        for scn_templates in SCENARIOS.values():
            for tpl in scn_templates:
                det._load_template_scaled(tpl)  # noqa: SLF001

    print(f"\n测量轮数: {rounds}  |  屏幕尺寸: {screen.shape[1]}x{screen.shape[0]}")
    print("=" * 72)
    for scn_name, tpls in SCENARIOS.items():
        print(f"\n场景: {scn_name}  (模板数={len(tpls)})")
        for label, det in detectors.items():
            if label == "ROI + Parallel":
                fn = det.find_any_parallel
            else:
                fn = det.find_any
            ms = _avg_ms(fn, rounds, tpls, screen)
            print(f"  {label:32s} 平均 {ms:8.2f} ms/轮")

    # 清理线程池
    for det in detectors.values():
        det.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, default=None, help="使用已有截图")
    parser.add_argument("--rounds", type=int, default=5, help="每组测量轮数")
    args = parser.parse_args()

    if args.image is not None:
        if not args.image.exists():
            print(f"图像不存在: {args.image}", file=sys.stderr)
            sys.exit(1)
        screen = cv2.imread(str(args.image), cv2.IMREAD_COLOR)
    else:
        screen = _bitblt_capture()

    # 若配置为灰度匹配，benchmark 内部 find 会处理；这里送原图即可
    run_benchmark(screen, rounds=args.rounds)


if __name__ == "__main__":
    main()
