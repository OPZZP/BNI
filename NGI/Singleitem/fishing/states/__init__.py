"""
自动钓鱼系统 - 状态枚举定义
"""

from enum import Enum, auto


class FishingState(Enum):
    """钓鱼状态机 - 状态枚举"""
    INIT           = auto()  # 初始化
    CHECK_PROC     = auto()  # 进程检测
    MAIN_MENU      = auto()  # 主界面检测（ESC循环）
    EQUIP_ROD      = auto()  # 装备鱼竿
    CASTING        = auto()  # 抛竿流程
    WAITING        = auto()  # 等待上鱼
    FISHING_JUDGE  = auto()  # 钓鱼判定（分流A/B/C）
    FISHING_A      = auto()  # A状态-斗鱼（QTE/连按）
    FISHING_B      = auto()  # B状态-普通大鱼
    FISHING_C      = auto()  # C状态-小鱼
    POST_FISH      = auto()  # 单次钓鱼结束检查
    CHANGE_BAIT    = auto()  # 更换鱼饵
    EXIT           = auto()  # 退出钓鱼
