# 自动钓鱼系统 - 状态机设计与接口规划

> 版本: v1.0  
> 配套文档: [需求规格文档](./fishing_requirements.md)

---

## 1. 状态机总览

```
                                    ┌─────────────┐
                                    │   INIT      │
                                    │  初始化/启动  │
                                    └──────┬──────┘
                                           │
                                           ▼
                                    ┌─────────────┐
                              ┌────▶│  CHECK_PROC │◀────┐
                              │     │  进程检测    │     │
                              │     └──────┬──────┘     │
                              │            │ proc存在    │ proc不存在
                              │            ▼            │ (重试)
                              │     ┌─────────────┐     │
                              │     │ MAIN_MENU   │     │
                              │     │ 主界面检测    │     │
                              │     └──────┬──────┘     │
                              │            │ 界面就绪     │
                              │            ▼            │
                              │     ┌─────────────┐     │
                              │     │ EQUIP_ROD   │     │
                              │     │ 装备鱼竿     │     │
                              │     └──────┬──────┘     │
                              │            │ 鱼竿就绪     │
                              │            ▼            │
                              │     ┌─────────────┐     │
                              │     │  CASTING    │     │
                              │     │ 抛竿流程     │─────┘
                              │     └──────┬──────┘  FishingBlocked
                              │            │ 抛竿成功   (重试阶段4)
                              │            ▼
                              │     ┌─────────────┐
                              │     │  WAITING    │
                              │     │ 等待上鱼     │
                              │     └──────┬──────┘
                              │            │ Hooked
                              │            ▼
                              │     ┌─────────────┐
                              │     │FISHING_JUDGE│
                              │     │ 钓鱼判定     │
                              │     └──┬───┬───┬──┘
                              │        │   │   │
                              │     A斗鱼 B大鱼 C小鱼
                              │        │   │   │
                              │        ▼   ▼   ▼
                              │     ┌─────────────┐
                              │     │ POST_FISH   │◀─────────────┐
                              │     │ 结束检查     │              │
                              │     └──┬───┬───┬──┘              │
                              │        │   │   │                  │
                              │     LevelUp MissingBait 正常      │
                              │        │   │       │              │
                              │        ▼   ▼       │              │
                              │     ┌──────┐ ┌──────────┐        │
                              │     │ EXIT │ │CHANGE_BAIT│        │
                              │     │ 退出 │ │ 更换鱼饵  │───────┘
                              │     └──────┘ └──────────┘  重新抛竿
                              │        │                   无饵退出→EXIT
                              └────────┘
```

## 2. 状态枚举定义

```python
from enum import Enum, auto

class FishingState(Enum):
    """钓鱼状态机 - 状态枚举"""
    INIT           = auto()  # 初始化
    CHECK_PROC     = auto()  # 进程检测
    MAIN_MENU      = auto()  # 主界面检测（ESC循环）
    EQUIP_ROD      = auto()  # 装备鱼竿
    CASTING        = auto()  # 抛竿流程
    WAITING        = auto()  # 等待上鱼
    FISHING_A      = auto()  # A状态-斗鱼（QTE/连按）
    FISHING_B      = auto()  # B状态-普通大鱼
    FISHING_C      = auto()  # C状态-小鱼
    POST_FISH      = auto()  # 单次钓鱼结束检查
    CHANGE_BAIT    = auto()  # 更换鱼饵
    EXIT           = auto()  # 退出钓鱼
```

## 3. 核心接口设计

### 3.1 项目目录结构

```
Singleitem/fishing/
├── png/                        # 识别模板图片
├── fishing_requirements.md     # 需求文档
├── fishing_state_machine.md    # 状态机设计（本文档）
├── fishing_bot.py              # 入口文件 & 状态机调度
├── config.py                   # 配置参数
├── detector.py                 # 图像识别模块
├── controller.py               # 键鼠控制模块
├── states/
│   ├── __init__.py
│   ├── base.py                 # 状态基类
│   ├── check_proc.py           # 进程检测
│   ├── main_menu.py            # 主界面检测
│   ├── equip_rod.py            # 装备鱼竿
│   ├── casting.py              # 抛竿流程
│   ├── waiting.py              # 等待上鱼
│   ├── fishing_judge.py        # 钓鱼判定入口
│   ├── fishing_a.py            # A状态-斗鱼
│   ├── fishing_b.py            # B状态-普通大鱼
│   ├── fishing_c.py            # C状态-小鱼
│   ├── post_fish.py            # 结束检查
│   ├── change_bait.py          # 更换鱼饵
│   └── exit_state.py           # 退出
└── utils/
    ├── __init__.py
    └── logger.py               # 日志工具
```

### 3.2 状态基类接口

```python
# states/base.py
from abc import ABC, abstractmethod
from enum import Enum

class BaseState(ABC):
    """所有状态的基类"""

    def __init__(self, bot: "FishingBot"):
        self.bot = bot
        self.max_retries: int = 3       # 最大重试次数（子类可覆盖）
        self.retry_count: int = 0

    @abstractmethod
    def execute(self) -> Enum | None:
        """
        执行当前状态的逻辑。
        
        Returns:
            FishingState: 下一个要转入的状态
            None: 表示保持在当前状态（需要被重新调度）
        """
        ...

    def can_retry(self) -> bool:
        """是否还能重试"""
        self.retry_count += 1
        return self.retry_count <= self.max_retries

    def reset_retry(self) -> None:
        """重置重试计数"""
        self.retry_count = 0
```

### 3.3 图像识别模块接口

```python
# detector.py
import numpy as np
from dataclasses import dataclass

@dataclass
class MatchResult:
    """图像匹配结果"""
    found: bool              # 是否匹配成功
    confidence: float        # 置信度 (0.0 ~ 1.0)
    center: tuple[int, int]  # 匹配中心坐标 (x, y)，未匹配时为 (0, 0)
    rect: tuple[int, int, int, int]  # 匹配区域 (x, y, w, h)

class ImageDetector:
    """图像识别模块 - 负责所有模板匹配操作"""

    def __init__(self, confidence_threshold: float = 0.8):
        self.threshold = confidence_threshold

    def capture_screen(self) -> np.ndarray:
        """截取当前屏幕，返回 BGR numpy 数组"""
        ...

    def find(self, template_name: str, screen: np.ndarray | None = None) -> MatchResult:
        """
        在屏幕上查找模板图片。
        
        Args:
            template_name: 模板图片文件名（不含路径，如 "Cast.png"）
            screen: 可选的屏幕截图，若为None则自动截屏
        
        Returns:
            MatchResult 匹配结果
        """
        ...

    def find_any(self, template_names: list[str], screen: np.ndarray | None = None) -> MatchResult | None:
        """
        在屏幕上查找多个模板，返回第一个匹配到的结果。
        
        Args:
            template_names: 模板文件名列表
            screen: 可选的屏幕截图
        
        Returns:
            第一个匹配到的 MatchResult，全部未匹配返回 None
        """
        ...

    def find_all(self, template_names: list[str], screen: np.ndarray | None = None) -> dict[str, MatchResult]:
        """
        批量查找多个模板。
        
        Args:
            template_names: 模板文件名列表
            screen: 可选的屏幕截图
        
        Returns:
            {template_name: MatchResult} 字典
        """
        ...
```

### 3.4 键鼠控制模块接口

```python
# controller.py
from dataclasses import dataclass

@dataclass
class Point:
    """坐标点"""
    x: int
    y: int

class GameController:
    """键鼠控制模块 - 负责所有游戏输入操作"""

    def key_press(self, key: str) -> None:
        """点按按键"""
        ...

    def key_long_press(self, key: str, duration: float) -> None:
        """
        长按按键。
        
        Args:
            key: 按键名
            duration: 持续时间（秒）
        """
        ...

    def key_combo(self, keys: list[str], interval: float = 0.2, count: int = 1) -> None:
        """
        连续按键序列。
        
        Args:
            keys: 按键列表
            interval: 每次按键间隔（秒）
            count: 重复次数
        """
        ...

    def mouse_click(self, button: str = "left") -> None:
        """点击鼠标"""
        ...

    def mouse_click_at(self, point: Point, button: str = "left") -> None:
        """在指定坐标点击鼠标"""
        ...

    def mouse_move(self, dx: int, dy: int) -> Point:
        """
        移动鼠标光标。
        
        Args:
            dx: 水平偏移（正=右，负=左）
            dy: 垂直偏移（正=下，负=上）
        
        Returns:
            移动后的坐标
        """
        ...

    def bring_window_to_front(self, process_name: str) -> bool:
        """将指定进程窗口前置"""
        ...
```

### 3.5 状态机调度器接口

```python
# fishing_bot.py
import logging
from detector import ImageDetector
from controller import GameController
from states.base import BaseState
from states import FishingState
from config import FishingConfig

class FishingBot:
    """钓鱼机器人 - 状态机调度核心"""

    def __init__(self, config: FishingConfig | None = None):
        self.config = config or FishingConfig()
        self.detector = ImageDetector(confidence_threshold=self.config.confidence_threshold)
        self.controller = GameController()
        self.logger = logging.getLogger("FishingBot")
        self._current_state: FishingState = FishingState.INIT
        self._state_map: dict[FishingState, BaseState] = {}
        self._running: bool = False
        self._setup_states()

    def _setup_states(self) -> None:
        """初始化所有状态实例"""
        ...

    def start(self) -> None:
        """启动状态机"""
        self._running = True
        while self._running:
            state_handler = self._state_map[self._current_state]
            self.logger.info(f"[当前状态] {self._current_state.name}")
            next_state = state_handler.execute()
            if next_state is None:
                continue
            self._transition(next_state)

    def stop(self) -> None:
        """停止状态机"""
        self._running = False

    def _transition(self, next_state: FishingState) -> None:
        """状态转移"""
        self.logger.info(f"[状态转移] {self._current_state.name} → {next_state.name}")
        self._current_state = next_state

    @property
    def current_state(self) -> FishingState:
        return self._current_state
```

### 3.6 配置模块接口

```python
# config.py
from dataclasses import dataclass, field

@dataclass
class FishingConfig:
    """全局配置 - 所有可调参数集中管理"""

    # ---- 图像识别 ----
    confidence_threshold: float = 0.8          # 模板匹配置信度阈值
    template_dir: str = "png"                  # 模板图片目录（相对于fishing/）

    # ---- 进程检测 ----
    process_name: str = "王者荣耀世界"           # 目标进程名
    process_check_interval: float = 3.0        # 进程检测间隔（秒）
    process_max_retries: int = 10              # 进程不存在最大重试次数

    # ---- 主界面检测 ----
    esc_max_attempts: int = 20                 # ESC最大按键次数

    # ---- 装备鱼竿 ----
    rod_long_press_key: str = "4"              # 拿杆按键
    rod_long_press_duration: float = 3.0       # 长按时长（秒）

    # ---- 抛竿流程 ----
    cast_key: str = "4"                        # 抛竿按键
    condition_retry_delay: float = 1.0         # 条件不满足重试延迟
    cast_max_retries: int = 10                 # 抛竿最大重试次数
    cursor_adjust_close: int = 100             # LandingClose 光标上移量
    cursor_adjust_beyond: int = 100            # BeyondCastRange 光标下移量
    cursor_adjust_depth: int = 100             # DepthTooLow 光标上移量
    cursor_adjust_nowater: int = 200           # LandNotWater 光标右移量

    # ---- 钓鱼A状态 ----
    rapid_tap_interval: float = 0.2            # 连按间隔（秒）
    rapid_tap_count: int = 5                   # 连按次数
    qte_delay: float = 1.2                     # QTE反应延迟（秒）

    # ---- 等待上鱼 ----
    hooked_check_interval: float = 0.5         # 上鱼检测间隔（秒）
    hooked_timeout: float = 120.0              # 等待上鱼超时（秒）

    # ---- 鱼饵更换 ----
    bait_key: str = "1"                        # 鱼饵切换按键

    # ---- 通用 ----
    action_delay: float = 0.3                  # 操作间通用延迟（秒）
    debug_mode: bool = False                   # 调试模式（显示识别框等）
```

## 4. 各状态详细设计

### 4.1 CHECK_PROC - 进程检测

```
进入条件: INIT 完成 / 任意阶段检测到进程丢失
退出条件: 进程存在 → MAIN_MENU | 超限重试 → EXIT
```

| 步骤 | 操作 | 超时/重试 |
|------|------|-----------|
| 1 | `controller.bring_window_to_front(process_name)` | - |
| 2 | 成功 → 返回 `MAIN_MENU` | - |
| 3 | 失败 → 等待 `process_check_interval` → 重试 | `process_max_retries` 次 |

### 4.2 MAIN_MENU - 主界面检测

```
进入条件: CHECK_PROC 成功
退出条件: 无菜单UI可见 → EQUIP_ROD
```

| 步骤 | 操作 | 说明 |
|------|------|------|
| 1 | 截屏，查找 `back.png` / `SysExtension-setting.png` | 使用 `find_any` |
| 2 | 识别到 → 按 `ESC`，等待 `action_delay`，重复步骤1 | 最多 `esc_max_attempts` 次 |
| 3 | 未识别到 → 返回 `EQUIP_ROD` | 界面已清理 |

### 4.3 EQUIP_ROD - 装备鱼竿

```
进入条件: MAIN_MENU 完成
退出条件: 鱼竿已装备 → CASTING
```

| 步骤 | 操作 | 条件 |
|------|------|------|
| 1 | 查找 `FishingRod-1.png` / `FishingRod-2.png` | 匹配到 → 返回 `CASTING` |
| 2 | 未匹配 → 长按 `4` 键 3 秒 | - |
| 3 | 再次查找 `FishingRod-1.png` / `FishingRod-2.png` | 未匹配 → 返回 `None`（重试） |
| 4 | 匹配到 → `mouse_click_at(center)` 点击 | - |
| 5 | 查找 `RodReady.png` | 匹配到 → 返回 `CASTING`，否则返回 `None` |

### 4.4 CASTING - 抛竿流程

```
进入条件: EQUIP_ROD 完成
退出条件: 抛竿成功(CastLanded) → WAITING | 被阻挡 → 重新进入CASTING | 超限 → EXIT
```

**主流程**:

| 步骤 | 操作 | 条件 |
|------|------|------|
| 1 | 按键 `4` 进入拿杆 | - |
| 2 | 查找 `ConditionNotMet.png` | 匹配到 → 等1s，返回 `None`（重试） |
| 3 | 查找 `Cast.png` | 未匹配到 → 返回 `None` |
| 4 | 查找 `Landingvalid.png` | 匹配到 → 左键点击，返回 `WAITING` |
| 5 | 查找 `LandingInvalid.png` | 未匹配到 → 返回 `WAITING`（无异常提示视为成功） |
| 6 | 进入提示处理子流程 | 见下 |

**提示处理子流程**:

```
while True:
    result = find_any([
        "LandingClose.png",
        "BeyondCastRange.png", 
        "DepthTooLow.png",
        "FishingBlocked.png",
        "LandNotWater.png",
        "CastLanded.png"
    ])
    
    if result is None or result.name == "CastLanded.png":
        return WAITING  # 无新提示或已落地
    
    match result.name:
        "LandingClose.png"     → mouse_move(0, -100), mouse_click()
        "BeyondCastRange.png"  → mouse_move(0, +100), mouse_click()
        "DepthTooLow.png"      → mouse_move(0, -100), mouse_click()
        "FishingBlocked.png"   → key_press("esc"), 确认无Cast.png, key_long_press("s", 1), return CASTING
        "LandNotWater.png"     → find("Landingvalid.png"), 有则无视; 无则 mouse_move(+200, 0), mouse_click()
```

### 4.5 WAITING - 等待上鱼

```
进入条件: CASTING 成功 / POST_FISH 继续钓鱼
退出条件: Hooked → FISHING_JUDGE | 超时 → POST_FISH（视为逃鱼）
```

| 步骤 | 操作 | 说明 |
|------|------|------|
| 1 | 循环查找 `Hooked.png`，间隔 `hooked_check_interval` | - |
| 2 | 匹配到 → 左键点击，返回 `FISHING_JUDGE` | - |
| 3 | 超过 `hooked_timeout` → 记录日志，返回 `POST_FISH` | 超时处理 |

### 4.6 FISHING_JUDGE - 钓鱼判定

```
进入条件: WAITING 识别到Hooked
退出条件: 判定结果 → FISHING_A / FISHING_B / FISHING_C
```

| 步骤 | 操作 | 条件 |
|------|------|------|
| 1 | 短暂延迟后截屏 | 等待UI稳定 |
| 2 | 查找 `Mash.png` | 匹配到 → 返回 `FISHING_A` |
| 3 | 查找 `StoreBag.png` | 匹配到 → 返回 `FISHING_B` |
| 4 | 查找 `Cast.png` | 匹配到 → 返回 `FISHING_C` |
| 5 | 以上均未匹配 → 返回 `None`（继续等待判定） | - |

### 4.7 FISHING_A - A状态（斗鱼）

```
进入条件: FISHING_JUDGE 判定为斗鱼
退出条件: StoreBag → POST_FISH
```

| 步骤 | 操作 | 说明 |
|------|------|------|
| 1 | 循环检测（间隔0.1s）: | - |
| 2 | `RapidTapA.png` → `key_combo(["a"], interval=0.2, count=5)` | 连按A |
| 3 | `RapidTapD.png` → `key_combo(["d"], interval=0.2, count=5)` | 连按D |
| 4 | `QTE-A.png` → 延迟1.2s → `key_press("a")` | QTE-A |
| 5 | `QTE-D.png` → 延迟1.2s → `key_press("d")` | QTE-D |
| 6 | `QTE-S.png` → 延迟1.2s → `key_press("s")` | QTE-S |
| 7 | `QTE-W.png` → 延迟1.2s → `key_press("w")` | QTE-W |
| 8 | `StoreBag.png` → `key_press("f")`, 返回 `POST_FISH` | 钓鱼结束 |

**注意**: QTE延迟使用异步方式，避免阻塞其他检测。

### 4.8 FISHING_B - B状态（普通大鱼）

```
进入条件: FISHING_JUDGE 判定为普通大鱼
退出条件: StoreBag → POST_FISH
```

| 步骤 | 操作 | 说明 |
|------|------|------|
| 1 | 查找 `StoreBag.png` | 匹配到 → 按F，返回 `POST_FISH` |
| 2 | 未匹配到 → 返回 `None`（等待） | 简单等待即可 |

### 4.9 FISHING_C - C状态（小鱼）

```
进入条件: FISHING_JUDGE 判定为小鱼
退出条件: 直接结束 → POST_FISH
```

小鱼无需额外操作，直接返回 `POST_FISH`。

### 4.10 POST_FISH - 结束检查

```
进入条件: FISHING_A/B/C 结束
退出条件: LevelUp → EXIT | MissingBait → CHANGE_BAIT | 正常 → WAITING
```

| 步骤 | 操作 | 条件 |
|------|------|------|
| 1 | 查找 `LevelUpgradable.png` | 匹配到 → 按ESC，返回 `EXIT` |
| 2 | 查找 `MissingBait.png` | 匹配到 → 返回 `CHANGE_BAIT` |
| 3 | 左键点击 | 重新抛竿 |
| 4 | 返回 `WAITING` | 继续钓鱼 |

### 4.11 CHANGE_BAIT - 更换鱼饵

```
进入条件: POST_FISH 检测到MissingBait
退出条件: 换饵成功 → WAITING | 无饵 → EXIT
```

| 步骤 | 操作 | 条件 |
|------|------|------|
| 1 | 按 `1` 键 | 打开鱼饵面板 |
| 2 | 查找 `Bait1.png` → 点击 | - |
| 3 | 查找 `using.png` | 进入步骤4 |
| 3' | 查找 `use.png`（未识别到using.png时） | 进入步骤7 |
| 4 | 识别到 `using.png` → 按ESC，按1 | 当前饵料使用中 |
| 5 | 查找 `Bait2.png` → 点击 | 选择第二种饵 |
| 6 | 查找 `use.png` → 点击，按ESC | 确认使用，返回 `WAITING` |
| 7 | 查找 `use.png` → 点击，按ESC | 直接使用第一种饵，返回 `WAITING` |
| 8 | 左键重新抛竿 | - |
| 9 | 查找 `MissingBait.png` | 匹配到 → 按ESC，返回 `EXIT` |

### 4.12 EXIT - 退出

```
进入条件: LevelUp / 无鱼饵 / 进程丢失 / 超限重试
退出条件: 无（状态机终止）
```

记录日志，停止状态机循环。

## 5. 编码规范

### 5.1 命名约定

| 类型 | 风格 | 示例 |
|------|------|------|
| 文件名 | snake_case | `fishing_bot.py`, `equip_rod.py` |
| 类名 | PascalCase | `ImageDetector`, `FishingBot` |
| 函数/方法 | snake_case | `find_template()`, `execute()` |
| 常量 | UPPER_SNAKE | `CONFIDENCE_THRESHOLD` |
| 状态变量 | snake_case | `current_state`, `retry_count` |

### 5.2 日志规范

```python
# 统一日志格式: [模块名] [状态名] 具体信息
self.logger.info("[EQUIP_ROD] 鱼竿已就绪")
self.logger.warning("[CASTING] 抛竿条件不满足，1s后重试")
self.logger.error("[CHECK_PROC] 进程不存在，已达到最大重试次数")
```

### 5.3 代码风格

- 遵循 PEP 8
- 使用 type hints
- 每个状态类单文件，职责单一
- 配置与逻辑分离
- 操作间统一使用 `action_delay` 等待，避免过快操作

## 6. 扩展性设计

- **新增识别图片**: 在 `config.py` 中添加路径，`detector.py` 自动加载
- **新增状态**: 继承 `BaseState`，在 `FishingState` 枚举中注册，在 `FishingBot._setup_states()` 中映射
- **调整参数**: 修改 `FishingConfig` 即可，无需改动逻辑代码
- **调试模式**: `debug_mode=True` 时在截图上绘制识别框和匹配分数
