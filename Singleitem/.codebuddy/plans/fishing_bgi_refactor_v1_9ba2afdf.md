---
name: fishing_bgi_refactor_v1
overview: 基于 BetterGI 思路对 fishing Python 项目进行最小侵入改造：引入 Blackboard 共享状态、按模板配置的 ROI 裁剪、螺旋扫描兜底/粗定位，并用 OpenCV 向量化 + 多线程并行匹配优化 CPU 性能。不引入行为树，不引入 GPU 加速。
todos:
  - id: scan-templates
    content: 使用 [subagent:code-explorer] 扫描 states/ 下所有 find/find_any 调用，生成「状态-模板」映射表作为 ROI 配置骨架
    status: completed
  - id: blackboard-roi-config
    content: 新建 blackboard.py（共享状态容器+帧缓存+Lock）与 roi.py（TEMPLATE_ROI_MAP / STATE_ROI_MAP / resolve_roi / crop / offset_result），在 config.py 添加性能开关
    status: completed
    dependencies:
      - scan-templates
  - id: detector-upgrade
    content: 改造 detector.py：模板预缩放缓存、find 支持 roi/state_group、新增 spiral_scan 与 find_any_parallel，保持旧签名兼容
    status: completed
    dependencies:
      - blackboard-roi-config
  - id: bot-base-integration
    content: 在 fishing_bot.py 注入 Blackboard 实例并提供 last_fish_type property 代理；BaseState 增加 state_group 与 bb 快捷访问
    status: completed
    dependencies:
      - detector-upgrade
  - id: migrate-hot-states
    content: 迁移性能热点 casting.py / waiting.py / fishing_a.py：改用 find_any_parallel + state_group + bb 帧缓存，QTE 状态迁入 blackboard
    status: completed
    dependencies:
      - bot-base-integration
  - id: migrate-rest-states
    content: 迁移其余状态 fishing_b/c/judge/post_fish/change_bait/equip_rod/main_menu：标注 state_group、equip_rod 使用 spiral_scan 粗定位大模板
    status: completed
    dependencies:
      - bot-base-integration
  - id: roi-picker-tool
    content: 新建 tools/roi_picker.py 交互式 ROI 标定工具（cv2.selectROI），输出可粘贴的 ROI 字典片段
    status: completed
    dependencies:
      - blackboard-roi-config
  - id: fill-roi-benchmark
    content: 使用 roi_picker 在真实截图上标定所有模板 ROI，填充 TEMPLATE_ROI_MAP/STATE_ROI_MAP；对比改造前后 casting/waiting/fishing_a 单轮耗时并记录到 BetterGI_AutoFishing_Analysis.md
    status: completed
    dependencies:
      - migrate-hot-states
      - migrate-rest-states
      - roi-picker-tool
---

## 产品概述

针对现有 Python 自动钓鱼机器人（基于 Win32 BitBlt 截图 + OpenCV 模板匹配 + 状态机）进行识别性能与鲁棒性改造。在保持原有 13 个状态机骨架不变的前提下，引入 **ROI 区域裁剪、螺旋扫描、Blackboard 共享状态、CPU 并行优化** 四大能力，显著降低全屏匹配开销、提升关键 UI（Hooked/CastLanded/QTE/Mash）的识别速度与准确率。

## 核心功能

- **ROI 区域裁剪识别**：每个模板绑定一个固定像素 ROI（1920×1080 基准），同时支持按状态分组 ROI；识别时仅在对应 ROI 内做多尺度 matchTemplate，减少 70%+ 的像素搜索面积。
- **Blackboard 共享状态**：引入集中式黑板替代散落在 `FishingBot` 上的 `last_fish_type` 等字段，统一管理跨状态共享数据（上次鱼类型、上次抛竿时间、连续失败计数、最近一次识别缓存等），供所有状态读写。
- **螺旋扫描兜底 + 全屏大模板粗定位**：对全屏大模板（如 Cast、FishingRod 系列）采用低分辨率缩略图粗定位（从中心螺旋外扩），找到候选区域后再在原图精匹配；当 ROI 裁剪未命中时，自动启用螺旋扫描扩大搜索范围作为兜底。
- **CPU 并行 + 向量化优化**：对高频并发场景（`casting._check_prompts` 的 9 模板查找、`fishing_a.execute` 的 8 模板查找），采用 `ThreadPoolExecutor` 并行 matchTemplate；模板预缩放缓存（消除每次 `cv2.resize` 开销），截图复用避免重复 BitBlt。
- **不改变行为语义**：所有状态机转移逻辑、按键/鼠标操作、时序参数保持不变；改造只动识别底座与数据共享层。

## 技术栈

- 语言：Python 3（沿用现有）
- 图像：`opencv-python`（cv2）— 已有
- 截图：Win32 BitBlt（已有，`detector._bitblt_capture`）
- 并发：`concurrent.futures.ThreadPoolExecutor`（标准库，GIL 对 OpenCV C 扩展无阻塞影响）
- 数据：`dataclasses` + 类型注解（与现有 `FishingConfig` 一致）
- 不引入：PyTorch / TorchSharp / ONNX / 行为树库（依据澄清结论）

## 实现策略

### 总体思路

"**识别底座换代 + 共享状态集中化**"。所有状态代码改动最小化——仅替换 `detector.find(...)` 的调用签名（新增 `roi` / `state_group` 可选参数）并用 `bot.blackboard.xxx` 替代 `bot.last_fish_type` 等散落字段。状态机循环、状态转移、按键逻辑零改动。

### 四大技术点落地

**1. ROI 区域裁剪（三层结构）**

- Layer 1: **模板级 ROI**（`TEMPLATE_ROI_MAP`）— 每个模板一个默认 ROI，如 `"Hooked.png": (700, 820, 520, 120)`。
- Layer 2: **状态级 ROI**（`STATE_ROI_MAP`）— 当状态显式传入 `state_group="CASTING"` 时，覆盖默认 ROI，用于同一模板在不同状态下出现位置不同的场景。
- Layer 3: **兜底全屏** — 未配置 ROI 的模板走全屏匹配（保持向后兼容）。
- 坐标定义：**绝对像素，基准 1920×1080**；截图后按 ROI 裁剪得到子图再调用 matchTemplate，命中后坐标偏移回全屏坐标系。

**2. Blackboard 共享状态**

- `Blackboard` dataclass，字段分三类：
- **业务状态**：`last_fish_type`, `last_cast_landed_time`, `last_hooked_time`, `consecutive_cast_failures`, `total_fish_caught`
- **识别缓存**：`last_screen`（本 tick 截图引用，避免一个 tick 内重复 BitBlt）, `last_screen_timestamp`, `recent_matches`（LRU，最近 N 次匹配结果）
- **流程标志**：`current_state_entered_at`, `should_stop`, `active_qte`（替代 `fishing_a` 中的实例字段）
- 挂载到 `FishingBot.blackboard`，`BaseState` 通过 `self.bot.blackboard` 访问；保留 `self.bot.last_fish_type` 的 property 代理一段时间，兼容旧代码。

**3. 螺旋扫描**

- `spiral_scan(screen, template, mask, start_center, step, max_radius)`：从给定中心点按阿基米德螺旋步进选取候选区域（每格 `step×step`，典型 step=160px），对每个候选窗做单尺度 matchTemplate，命中即返回。
- 场景 A（**粗定位**）：先在 1/2 或 1/4 下采样图上螺旋找大模板（如 `Cast.png`、`FishingRod-*.png`），定位到粗区域 → 原图精匹配。
- 场景 B（**ROI 兜底**）：`detector.find(name, roi=...)` 在 ROI 内未命中时，自动以 ROI 中心为起点螺旋外扩搜索，上限受 `spiral_max_radius` 控制。

**4. CPU 并行 + 向量化**

- `find_any_parallel(template_names, screen, state_group=None)`：对多模板场景用 `ThreadPoolExecutor(max_workers=4)` 并行跑 matchTemplate。由于 cv2 底层是 C 扩展会释放 GIL，Python 线程池对该场景有效。
- **模板预缩放缓存**：`_load_template` 扩展为 `_load_template_scaled(name)` → 返回 `{scale: (bgr, mask)}` 字典，首次调用时一次性把 `(0.8, 0.9, 1.0, 1.1, 1.2)` 五个尺度全部预 resize 并缓存，后续 `find()` 直接取用，消除每次 resize 开销。
- **tick 内截图复用**：状态内多次调用 `find()` 时，通过 `blackboard.last_screen` 复用同一帧（由状态显式 `capture_once()` 刷新，TTL 控制为 1 个监控间隔）。

### 性能预期

- `casting._check_prompts` 单轮：原 9 模板 × 5 尺度 × 全屏 matchTemplate ≈ 45 次全屏匹配；改造后若 7/9 模板有 ROI，剩余走全屏，理论时间降至 ~25-35%。
- `waiting.py` 高频 Hooked 检测：ROI 裁剪后搜索面积由 1920×1080=2.07M 像素降至 ~520×120=62K 像素（~3%），单次识别可由 20ms 降至 3-5ms。
- `fishing_a.execute`：8 模板并行 + ROI，QTE 响应延迟显著降低。

## 执行要点（Implementation Notes）

- **向后兼容**：`detector.find(name)` 原签名保留不变；新增 `roi` / `state_group` 为**可选参数**，默认行为与原来一致，保证逐步迁移不破坏旧状态。
- **坐标回转**：ROI 匹配命中后，`MatchResult.center` / `rect` 必须加上 ROI 左上角偏移，否则 `mouse_move_ratio` 等后续操作会错位。务必单元/手工验证。
- **掩码同步裁剪**：多尺度匹配时 template 与 mask 必须同步预缩放（当前 detector 已这样做，迁移时保留）。
- **线程安全**：`Blackboard` 的 `recent_matches`、`active_qte` 等字段需用 `threading.Lock`（`fishing_a` 已有 QTE 异步线程）。
- **日志控制**：ROI 未命中 → 螺旋兜底命中的路径要打 `INFO` 级日志（含耗时），便于观察 ROI 配置是否合理；每轮识别耗时建议 `DEBUG` 级，避免日志爆炸。
- **安全回退**：每条 ROI 配置给一个 `fallback_to_fullscreen: bool = True` 行为开关；出现异常/超界时回退到全屏匹配，避免因 ROI 错误导致整机卡死。
- **模板 ROI 标定**：提供一个 `tools/roi_picker.py` 简易工具（`cv2.selectROI` 交互式圈选），在截图上手动标定 ROI 坐标并打印到控制台，便于快速填充 `TEMPLATE_ROI_MAP`。
- **不触碰状态转移**：各 `states/*.py` 改动仅限于：(a) 把 `self.detector.find(name)` 改为 `self.detector.find(name, state_group="XXX")`；(b) 把 `self.bot.last_fish_type` 改为 `self.bot.blackboard.last_fish_type`；不改转移逻辑、不改时序。

## 架构设计

```mermaid
flowchart TB
    subgraph Bot[FishingBot 调度层]
        SM[状态机循环]
        BB[Blackboard 共享状态]
    end

    subgraph Detect[识别底座]
        Cap[capture_screen BitBlt]
        Find[find / find_any]
        ROI[ROI 裁剪]
        Spiral[spiral_scan 螺旋扫描]
        Pool[ThreadPoolExecutor 并行]
        Cache[模板预缩放缓存]
    end

    subgraph Config[配置层]
        FC[FishingConfig]
        TRM[TEMPLATE_ROI_MAP]
        SRM[STATE_ROI_MAP]
    end

    subgraph States[13 个 State 实例]
        S1[CASTING / WAITING / FISHING_A ...]
    end

    SM --> S1
    S1 -->|读写| BB
    S1 -->|find name state_group| Find
    Find --> ROI
    ROI -->|命中| Cache
    ROI -.未命中.-> Spiral
    Spiral -->|兜底/粗定位| Cache
    Find --> Pool
    Cap --> Find
    TRM --> ROI
    SRM --> ROI
    FC --> Find
```

### 数据流

1. 状态 `execute()` 入口 → `blackboard.capture_once()` 刷新本 tick 截图
2. 状态调用 `detector.find_any([...], state_group="CASTING")` → 内部查 `STATE_ROI_MAP["CASTING"]` / `TEMPLATE_ROI_MAP[name]` 取 ROI → 裁剪子图 → 线程池并行 matchTemplate（预缩放模板）→ 未命中触发 spiral 兜底 → 坐标回转 → `MatchResult`
3. 状态根据结果做状态转移 + 读写 `blackboard`
4. 下一轮循环

## 目录结构

```
fishing/
├── blackboard.py                 # [NEW] Blackboard dataclass 共享状态容器。
│                                   字段包括 last_fish_type、total_fish_caught、last_screen(帧缓存)、
│                                   last_screen_timestamp、recent_matches、active_qte、should_stop 等；
│                                   提供 capture_once(detector) 方法刷新帧缓存（TTL 控制），
│                                   用 threading.Lock 保护可变字段。
│
├── roi.py                        # [NEW] ROI 配置与工具函数模块。
│                                   导出 TEMPLATE_ROI_MAP（{模板名: (x,y,w,h)}）、
│                                   STATE_ROI_MAP（{状态名: {模板名: (x,y,w,h)}}）；
│                                   提供 resolve_roi(template_name, state_group) → (x,y,w,h)|None、
│                                   crop(frame, roi) → 子图、offset_result(result, roi) → 坐标回转；
│                                   ROI 坐标基准 1920×1080 绝对像素。
│
├── detector.py                   # [MODIFY] 识别底座升级。
│                                   1) _load_template 升级为预缩放缓存 {scale: (bgr, mask)}；
│                                   2) find() 新增 roi/state_group 参数，走 ROI 裁剪 + 坐标回转；
│                                   3) 新增 spiral_scan() 螺旋扫描方法（粗定位+兜底）；
│                                   4) 新增 find_any_parallel() 用 ThreadPoolExecutor 并行匹配；
│                                   5) 保持原 find/find_any/find_all 签名向后兼容。
│
├── config.py                     # [MODIFY] 配置扩展。
│                                   新增性能开关：enable_roi、enable_spiral_fallback、
│                                   enable_parallel_match、parallel_workers(=4)、
│                                   spiral_step_px(=160)、spiral_max_radius_px(=800)、
│                                   screen_cache_ttl_ms(=30)、reference_resolution=(1920,1080)。
│                                   不改现有字段，保持向后兼容。
│
├── fishing_bot.py                # [MODIFY] 集成 Blackboard。
│                                   __init__ 里实例化 self.blackboard = Blackboard()；
│                                   保留 last_fish_type 的 property 代理（读写转发到 blackboard）
│                                   以兼容老状态代码；将 FishingState.name 传入状态 execute 上下文（可选）。
│
├── states/base.py                # [MODIFY] BaseState 增加便捷入口。
│                                   新增 self.state_group(类属性或 @property)，子类按需覆写为
│                                   "CASTING"/"WAITING"/"FISHING_A" 等；提供 self.bb → self.bot.blackboard 快捷访问。
│
├── states/casting.py             # [MODIFY] 性能热点改造。
│                                   _check_prompts 的 find_any 调用改为 find_any_parallel，
│                                   传入 state_group="CASTING"；捕获截图用 bb.capture_once() 复用。
│
├── states/waiting.py             # [MODIFY] 高频热点改造。
│                                   Hooked 检测用 state_group="WAITING"，ROI 锁定在屏幕中下方提示区；
│                                   写入 bb.last_hooked_time。
│
├── states/fishing_a.py           # [MODIFY] QTE/Mash 识别优化。
│                                   多模板搜索改 find_any_parallel(state_group="FISHING_A")；
│                                   _active_qte 字段迁移到 blackboard.active_qte（保持 Lock 保护）。
│
├── states/fishing_b.py           # [MODIFY] 引用 state_group="FISHING_B"，同理改造关键 find 调用。
├── states/fishing_c.py           # [MODIFY] 引用 state_group="FISHING_C"，同理改造。
├── states/fishing_judge.py       # [MODIFY] 引用 state_group="FISHING_JUDGE"；读写 bb.last_fish_type。
├── states/post_fish.py           # [MODIFY] 轻改：state_group 标记 + 读 bb.last_fish_type。
├── states/change_bait.py         # [MODIFY] 轻改：state_group 标记。
├── states/equip_rod.py           # [MODIFY] 大模板 FishingRod-*.png 识别改用螺旋粗定位（demo 本功能）。
├── states/main_menu.py           # [MODIFY] 轻改：state_group 标记。
├── states/check_proc.py          # [不改] 仅进程检测，不涉及图像匹配。
├── states/exit_state.py          # [不改]
│
└── tools/
    └── roi_picker.py             # [NEW] ROI 交互式标定小工具。
                                    cv2.selectROI 在截图上圈选，打印 {"模板名": (x,y,w,h)} 片段，
                                    便于批量填充 TEMPLATE_ROI_MAP；不参与运行时。
```

## 关键代码结构（接口级）

```python
# blackboard.py
@dataclass
class Blackboard:
    # 业务状态
    last_fish_type: str | None = None
    total_fish_caught: int = 0
    consecutive_cast_failures: int = 0
    last_cast_landed_time: float = 0.0
    last_hooked_time: float = 0.0
    # 流程标志
    active_qte: str | None = None
    should_stop: bool = False
    current_state_entered_at: float = 0.0
    # 识别缓存
    last_screen: np.ndarray | None = None
    last_screen_timestamp: float = 0.0
    # 内部
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def capture_once(self, detector, ttl_ms: int = 30) -> np.ndarray: ...

# roi.py
TEMPLATE_ROI_MAP: dict[str, tuple[int,int,int,int]] = { ... }
STATE_ROI_MAP: dict[str, dict[str, tuple[int,int,int,int]]] = { ... }
def resolve_roi(template_name: str, state_group: str | None) -> tuple[int,int,int,int] | None: ...

# detector.py（新增/修改方法签名）
def find(self, template_name: str, screen=None, *,
         roi: tuple[int,int,int,int] | None = None,
         state_group: str | None = None) -> MatchResult: ...
def find_any_parallel(self, template_names: list[str], screen=None, *,
                      state_group: str | None = None) -> MatchResult | None: ...
def spiral_scan(self, template_name: str, screen=None, *,
                start_center: tuple[int,int] | None = None,
                step: int = 160, max_radius: int = 800) -> MatchResult: ...
```

## Agent Extensions

### SubAgent

- **code-explorer**
- Purpose: 全量遍历 `fishing/states/` 下 13 个状态文件，抽取每个状态中实际使用的模板名清单，生成精确的 `TEMPLATE_ROI_MAP` 与 `STATE_ROI_MAP` 初始骨架（模板名集合、状态分组映射）。
- Expected outcome: 产出两份清单 —— ①按状态分组的模板调用表 `{state_name: [template_name, ...]}`；②所有出现过的模板名去重集合；供后续填充 ROI 坐标时避免遗漏任何状态中使用的模板。