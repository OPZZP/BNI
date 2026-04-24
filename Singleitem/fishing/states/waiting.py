"""状态: 等待上鱼 - 持续监测直到鱼上钩"""

# pyright: reportImplicitRelativeImport=false, reportMissingModuleSource=false

from __future__ import annotations
import time
from states.base import BaseState
from states import FishingState


class WaitingState(BaseState):
    state_group = "WAITING"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retries = 1  # 此状态不使用重试机制

    def execute(self) -> FishingState | None:
        cfg = self.config
        start_time = time.time()
        # 调试统计：用于定期输出匹配概况
        loop_count = 0
        max_conf_seen = 0.0
        max_conf_rect = (0, 0, 0, 0)
        last_log_time = start_time
        # 接近阈值的次数（用于判断是否因阈值问题丢失）
        near_miss_count = 0
        # 保存快照节流
        last_near_snapshot_time = 0.0

        threshold = self.config.template_threshold_overrides.get(
            "Hooked.png", self.config.confidence_threshold,
        )
        self.logger.info(
            f"[WAITING] 开始等待上鱼... (Hooked 阈值={threshold:.3f}, 轮询间隔={cfg.monitor_intense_interval}s)"
        )

        while True:
            now = time.time()
            elapsed = now - start_time
            if elapsed > cfg.hooked_timeout:
                self.logger.warning(
                    f"[WAITING] 等待超时 ({cfg.hooked_timeout}s)，总轮询 {loop_count} 次，"
                    f"期间最高置信度 {max_conf_seen:.3f}（阈值 {threshold:.3f}）"
                )
                return FishingState.POST_FISH

            # 高频极速识别：纵切中间 1/3 ROI + 单尺度
            t0 = time.perf_counter()
            # 单独截屏以便命中时用于保存快照
            screen = self.detector.capture_screen()
            result = self.find_fast("Hooked.png", screen)
            match_ms = (time.perf_counter() - t0) * 1000
            loop_count += 1

            # 记录最大置信度
            if result.confidence > max_conf_seen:
                max_conf_seen = result.confidence
                max_conf_rect = result.rect

            # ---- 命中：立即响应 + 保存快照 ----
            if result.found:
                self.bb.last_hooked_time = time.time()
                self.logger.info(
                    f"[WAITING] 鱼上钩! conf={result.confidence:.3f} "
                    f"rect={result.rect} match_ms={match_ms:.1f} 立即点击收竿"
                )
                self.controller.mouse_click()
                # 保存命中快照（点击后再保存，不阻塞响应）
                snap_path = self.detector.save_hit_snapshot(
                    screen, result, tag="Hooked_HIT",
                )
                if snap_path:
                    self.logger.info(f"[WAITING] 已保存命中快照: {snap_path}")
                return FishingState.FISHING_JUDGE  # 进入判定，由judge分流到A/B/C

            # ---- 未命中：按需打印调试日志 ----
            # 接近阈值（conf >= threshold - 0.08）视为"疑似漏检"
            near_thresh = threshold - 0.08
            if result.confidence >= near_thresh:
                near_miss_count += 1
                # 节流：至少 1s 保存一次疑似漏检快照，避免刷屏
                if now - last_near_snapshot_time > 1.0:
                    last_near_snapshot_time = now
                    self.logger.warning(
                        f"[WAITING] 疑似漏检 Hooked conf={result.confidence:.3f} "
                        f"(阈值 {threshold:.3f}) rect={result.rect} match_ms={match_ms:.1f}"
                    )
                    snap_path = self.detector.save_hit_snapshot(
                        screen, result, tag="Hooked_MISS",
                    )
                    if snap_path:
                        self.logger.warning(f"[WAITING] 已保存疑似漏检快照: {snap_path}")

            # 每 1s 输出一次概况（DEBUG 级别避免刷屏）
            if now - last_log_time >= 1.0:
                fps = loop_count / max(1e-6, now - start_time)
                self.logger.debug(
                    f"[WAITING] 轮询 {loop_count} 次，~{fps:.1f}Hz, "
                    f"当前 max_conf={max_conf_seen:.3f} rect={max_conf_rect} "
                    f"本次 match_ms={match_ms:.1f} 近似阈值次数={near_miss_count}"
                )
                last_log_time = now

            self.sleep(cfg.monitor_intense_interval)  # 密切监控，第一时间响应上钩
