"""
自动钓鱼系统 - 全局配置
所有可调参数集中管理，修改配置无需改动逻辑代码。
"""

from dataclasses import dataclass, field
from pathlib import Path

# 项目根目录（fishing/）
PROJECT_ROOT = Path(__file__).parent


@dataclass
class FishingConfig:
    """钓鱼系统全局配置"""

    # ============ 图像识别 ============
    confidence_threshold: float = 0.8          # 模板匹配置信度阈值
    template_dir: str = "png"                  # 模板图片目录（相对于 fishing/）
    match_scales: tuple[float, ...] = (0.8, 0.9, 1.0, 1.1, 1.2)  # 多尺度匹配范围
    grayscale_match: bool = True               # 是否使用灰度匹配（更快）

    # ============ 进程检测 ============
    process_name: str = "王者荣耀世界"           # 目标进程名
    process_check_interval: float = 3.0        # 进程检测间隔（秒）
    process_max_retries: int = 10              # 进程不存在最大重试次数

    # ============ 主界面检测 ============
    esc_max_attempts: int = 20                 # ESC 最大按键次数
    esc_delay: float = 0.5                     # ESC 操作后等待时间（秒）

    # ============ 装备鱼竿 ============
    rod_long_press_key: str = "4"              # 拿杆按键
    rod_long_press_duration: float = 3.0       # 长按时长（秒）
    rod_detect_templates: tuple[str, ...] = (
        "FishingRod-1.png",
        "FishingRod-2.png",
        "FishingRod-3.png",
    )

    # ============ 抛竿流程 ============
    cast_key: str = "4"                        # 抛竿按键
    cast_key_press_duration: float = 0.5       # 抛竿按键按住时长（秒），游戏需要一定按压时长才能响应
    condition_retry_delay: float = 1.0         # 条件不满足重试延迟
    cast_max_retries: int = 10                 # 抛竿最大重试次数
    cursor_adjust_close_height_ratio: float = 1/8   # LandingClose 光标上移量（游戏窗口高度的比例）
    cursor_adjust_beyond_height_ratio: float = 1/8  # BeyondCastRange 光标下移量
    cursor_adjust_depth_height_ratio: float = 1/8   # DepthTooLow 光标上移量
    cursor_adjust_nowater_width_ratio: float = 1/4  # LandNotWater 光标右移量（游戏窗口宽度的比例）
    blocked_move_back_key: str = "s"           # 被阻挡后后退按键
    blocked_move_back_duration: float = 1.0    # 后退持续时长（秒）
    prompt_check_delay: float = 0.2            # 提示处理后等待时间（光标移动+点击后到重新检测的间隔）

    # ============ 钓鱼A状态（斗鱼） ============
    rapid_tap_interval: float = 0.2            # 连按间隔（秒）
    rapid_tap_count: int = 5                   # 连按次数
    qte_delay: float = 1.5                     # QTE 反应延迟（秒）
    a_state_check_interval: float = 0.1        # A状态检测循环间隔

    # ============ 等待上鱼 ============
    hooked_check_interval: float = 0.5         # 上鱼检测间隔（秒）
    hooked_timeout: float = 120.0              # 等待上鱼超时（秒）

    # ============ 鱼饵更换 ============
    bait_key: str = "1"                        # 鱼饵切换按键
    bait_switch_delay: float = 0.5             # 鱼饵切换后等待时间

    # ============ 通用 ============
    action_delay: float = 0.3                  # 操作间通用延迟（秒）
    judge_stable_delay: float = 0.5            # 状态判定前稳定等待
    debug_mode: bool = False                   # 调试模式（显示识别框等）
    log_level: str = "INFO"                    # 日志级别
