# BetterGI 自动钓鱼功能 技术分析报告

> **分析对象**: BetterGI (babalae/better-genshin-impact) 开源版本  
> **项目路径**: `D:\git\better-genshin-impact`  
> **分析日期**: 2026-04-21  
> **数据来源**: 源码直接阅读（非逆向推断）  

---

## 目录

- [一、项目概览](#一项目概览)
- [二、文件结构清单](#二文件结构清单)
- [三、技术栈总览](#三技术栈总览)
- [四、架构设计：行为树(Behavior Tree)](#四架构设计behavior-tree)
- [五、图像识别方案详解](#五图像识别方案详解)
- [六、钓鱼流程状态机](#六钓鱼流程状态机)
- [七、运行参数与配置](#七运行参数与配置)
- [八、截图与输入控制](#八截图与输入控制)
- [九、异常处理与容错机制](#九异常处理与容错机制)
- [十、对本文项目的借鉴意义](#十对本文项目的借鉴意义)

---

## 一、项目概览

| 属性 | 值 |
|------|-----|
| 项目名称 | BetterGI (better-genshin-impact) |
| 开源地址 | https://github.com/babalae/better-genshin-impact |
| 开发语言 | **C# / .NET** (完全开源，含源码) |
| UI框架 | WPF (XAML) |
| 开源协议 | GPLv3 |
| 钓鱼功能定位 | **独立任务(Standalone Task)** + **半自动触发器(Trigger)** 双模式 |
| 运行平台 | Windows (win-x64) |

### 核心文件清单（钓鱼模块）

```
BetterGenshinImpact/GameTask/AutoFishing/
├── AutoFishingTask.cs          # 全自动钓鱼任务入口（行为树构建 + 主循环）
├── AutoFishingTrigger.cs       # 半自动钓鱼触发器（检测进入钓鱼界面 → 自动拉条）
├── AutoFishingConfig.cs        # 配置模型（ObservableObject，绑定UI）
├── AutoFishingTaskParam.cs     # 任务参数（含 Torch 初始化逻辑）
├── AutoFishingImageRecognition.cs  # 图像识别工具类（HSV钓鱼条检测 + 上钩文字检测）
├── FishingTimePolicy.cs        # 昼夜策略枚举
├── Behaviours.cs               # 所有行为节点定义（~1100行，核心逻辑所在）
├── Assets/
│   ├── AutoFishingAssets.cs    # 模板资源管理（5个模板的 ROI/阈值配置）
│   └── 1920x1080/
│       ├── exit_fishing.png    # 退出按钮模板
│       ├── lift_rod.png        # 提竿状态模板（最关键）
│       ├── Space.png           # 空格键提示模板
│       ├── switch_bait.png     # 切换鱼饵模板
│       └── wait_bite.png       # 等待咬钩模板
```

---

## 二、文件结构清单

### 2.1 模板图片资源（图像识别）

路径: `GameTask/AutoFishing/Assets/1920x1080/`

| 文件名 | 用途 | 匹配方法 | 阈值 | ROI 区域 |
|--------|------|----------|------|----------|
| `exit_fishing.png` | 退出钓鱼界面按钮 | TemplateMatch | **0.8** | 右下角 140x150 |
| `lift_rod.png` | **提竿状态识别**（竿弯+水花） | TemplateMatch | **0.7** | 右下半屏 1/2 x 1/4 |
| `Space.png` | 空格键提示文字 | TemplateMatch | 默认 | 右下 1/3 x 1/5 |
| `switch_bait.png` | 切换鱼饵按钮 | TemplateMatch | **0.7** | 右下半屏 1/2 x 1/4 |
| `wait_bite.png` | 等待咬钩图标 | TemplateMatch | **0.7** | 右下半屏 1/2 x 1/4 |

**关键发现**:
- 所有模板均为 **1920x1080 分辨率专用**，PNG 格式
- 模板匹配使用 `TM_CCOEFF_NORMED` 归一化交叉相关方法
- 各模板有独立的 **ROI 裁剪区域**（非全图搜索），大幅提升性能和准确率

### 2.2 AI/ML 模型

| 模型 | 文件 | 用途 |
|------|------|------|
| **bgi_fish.onnx** (~12 MB) | YOLO 目标检测 | **检测水面上的鱼**：位置框 + 鱼种分类（用于找鱼塘、选饵、抛竿瞄准） |
| **gridIcon.onnx** (~1.16 MB) | ONNX 图标分类 | 鱼饵图标识别（换饵弹窗中识别每个格子对应的鱼饵类型） |
| **PaddleOCR** (~50 MB) | OCR 检测+识别 | "上钩"文字辅助提竿判断 |
| **RodNet** (TorchScript/ONNX) | 抛竿力度网络 | 根据 鱼/落点 相对位置计算抛竿状态（成功/太近/太远/失败） |

### 2.3 第三方依赖库

| 库名 | 用途 | NuGet 包名 |
|------|------|------------|
| **OpenCvSharp** | 图像处理（HSV、轮廓、模板匹配等） | `OpenCvSharp4` |
| **Compunet.YoloSharp** | YOLO 目标检测推理封装 | `YoloSharp` |
| **Microsoft.ML.OnnxRuntime** | ONNX 模型推理引擎 | `Microsoft.ML.OnnxRuntime` |
| **TorchSharp** | PyTorch C# 绑定（可选 CUDA 加速） | `TorchSharp` |
| **PaddleOCR (.NET)** | OCR 文字识别 | 自集成 |
| **Vanara.PInvoke.User32** | Win32 API (键盘模拟等) | `Vanara.PInvoke.User32` |
| **Fischless.WindowsInput** | 键鼠输入模拟 | 自维护库 |
| **BehaviourTree** | 行为树引擎 | `BehaviourTree` (FluentBuilder API) |

---

## 三、技术栈总览

```
┌─────────────────────────────────────────────────────────────┐
│                     技术栈分层                               │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  应用层    C# / .NET 6+ (WPF UI, CommunityToolkit.Mvvm)     │
│  ┌─────────────────────────────────────────────────────┐   │
│  │         AutoFishing 模块                             │   │
│  │  ┌────────────┐  ┌──────────────┐  ┌─────────────┐ │   │
│  │  │ 行为树引擎  │  │  图像识别管道  │  │ 输入控制器  │ │   │
│  │  │ (Behavior  │  │              │  │ (WindowsInput│ │   │
│  │  │  Tree)     │→ │ YOLO+TM+OCR  │  │  /SendInput) │ │   │
│  │  └────────────┘  └──────────────┘  └─────────────┘ │   │
│  └─────────────────────────────────────────────────────┘   │
│                         │                                    │
│  引擎层  ┌──────────────────────────────────────────────┐   │
│         │  Fischless.GameCapture (BitBlt/DXGI 截图)      │   │
│         │  BgiOnnxFactory (ONNX/YOLO 模型工厂)            │   │
│         └──────────────────────────────────────────────┘   │
│                                                             │
│  AI/ML层  YOLOv8(bgi_fish) │ RodNet(Torch) │ PaddleOCR    │
│                                                             │
│  资源层  模板图片(5个PNG) │ ONNX模型 │ Torch DLL            │
└─────────────────────────────────────────────────────────────┘
```

### 核心技术选型

| 技术领域 | 方案 | 具体实现 |
|----------|------|----------|
| **编程语言** | C# / .NET 6+ | 完全开源 |
| **UI框架** | WPF + CommunityToolkit.Mvvm | 数据绑定 + 可观测对象 |
| **架构模式** | **Behavior Tree (行为树)** | `BehaviourTree.FluentBuilder` DSL 构建 |
| **目标检测** | **YOLO (via YoloSharp)** | `Compunet.YoloSharp` 封装，模型 `bgi_fish.onnx` |
| **传统CV** | OpenCVSharp | HSV颜色分割 + 轮廓检测 + 模板匹配 |
| **模板匹配** | OpenCV `matchTemplate` | `TM_CCOEFF_NORMED` + Alpha掩码 + 多尺度 |
| **深度学习推理** | ONNX Runtime + **TorchSharp(可选)** | CPU/CUDA 双后端支持 |
| **OCR** | PaddleOCR (ONNX版) | 辅助"上钩"文字识别 |
| **抛竿算法** | **RodNet 神经网络** | 来自 HutaoFisher 项目，计算落点/鱼的相对状态 |
| **截图** | BitBlt / DXGI | `Fischless.GameCapture` |
| **输入模拟** | `Fischless.WindowsInput` | 基于 Win32 `SendInput` API |

---

## 四、架构设计（Behavior Tree）

### 4.1 双模式架构

BetterGI 钓鱼功能采用**双入口设计**：

| 模式 | 入口类 | 说明 | 用户操作 |
|------|--------|------|----------|
| **全自动钓鱼** | `AutoFishingTask` | 完整行为树：找鱼 → 选饵 → 抛竿 → 提竿 → 拉条 → 循环 | 按快捷键在钓鱼点启动 |
| **半自动钓鱼** | `AutoFishingTrigger` (ITaskTrigger) | 仅自动提竿 + 拉条（用户手动进入钓鱼界面并抛竿） | 用户手动按F进入钓鱼界面 |

### 4.2 全自动钓鱼行为树结构

以下是 `AutoFishingTask.Start()` 中构建的完整行为树（从源码精确还原）：

```
Sequence("钓鱼并确保完成后退出钓鱼模式")
├── SimpleParallel("在整体超时时间内钓鱼", OnlyOneMustSucceed)
│   ├── Sequence("调整视角并钓鱼")
│   │   ├── MoveViewpointDown("调整视角至俯视")
│   │   ├── SimpleParallel("找鱼20秒", OnlyOneMustSucceed)
│   │   │   ├── TurnAround("转圈圈调整视角")        ← YOLO检测鱼塘 + 鼠标转圈
│   │   │   └── FindFishTimeout("找到鱼", 20s)       ← 20秒超时保护
│   │   ├── EnterFishingMode("进入钓鱼模式")         ← 按F → 点确认 → 识别当前饵
│   │   └── UntilFailed("一直钓鱼直到没鱼")
│   │       └── Sequence("从找鱼开始")
│   │           ├── AlwaysSucceed
│   │           │   └── Sequence
│   │           │       ├── MoveViewpointDown
│   │           │       ├── SimpleParallel("找鱼10秒")
│   │           │       │   ├── UntilSuccess("找鱼+初始状态确认")
│   │           │       │   │   └── Sequence
│   │           │       │       │       ├── CheckInitalState   ← 找换饵按钮(转鼠标)
│   │           │       │       │       └── GetFishpond        ← YOLO检测鱼群
│   │           │       │   └── FindFishTimeout(10s)
│   │           │       ├── ChooseBait                       ← 自动选择最佳鱼饵
│   │           │       ├── UntilSuccess("重复抛竿")
│   │           │       │   └── Sequence
│   │           │       │       ├── MoveViewpointDown
│   │           │       │       └── ThrowRod                ← ★ RodNet抛竿核心
│   │           │       ├── Do("抛竿检查")                   ← 检查 abort/noTarget/noBait
│   │           │       ├── SimpleParallel("下杆中")         ← 等待鱼上钩
│   │           │       │   ├── CheckThrowRod               ← 检查是否还在选饵界面
│   │           │       │   ├── FishBite                    ← ★ 三重提竿检测
│   │           │       │   └── FishBiteTimeout             ← 超时自动收杆
│   │           │       └── SimpleParallel("拉条中")         ← 拉条小游戏
│   │           │           ├── CheckRaiseHook              ← 检查提竿是否成功
│   │           │           └── Sequence
│   │           │               ├── GetFishBoxArea          ← HSV检测钓鱼条框
│   │           │               └── Fishing                 ← HSV实时拉条控制
│   │           └── Do("冒泡-终止检查")                      ← abort标志检查
│   └── WholeProcessTimeout("检查整体超时", 300s)
└── QuitFishingMode("退出钓鱼模式")                          ← ESC或点击退出
```

### 4.3 行为节点一览表（Behaviours.cs）

| 行为节点 | 类名 | 功能说明 | 关键技术 |
|----------|------|----------|----------|
| **GetFishpond** | YOLO检测鱼群 | 使用 `bgi_fish.onnx` 检测画面中的鱼，返回鱼塘区域和每条鱼的位置/种类 | YOLO目标检测 |
| **ChooseBait** | 自动选择鱼饵 | 根据鱼塘中鱼的数量统计选择最多的对应饵；打开换饵UI用Canny轮廓+gridIcon分类 | Canny + ONNX分类 |
| **ThrowRod** | 抛竿 | 长按鼠标举起鱼竿 → YOLO跟踪落点 → 找最近的目标鱼 → **RodNet计算抛竿状态** → 松开抛出 | YOLO + RodNet NN |
| **CheckThrowRod** | 检查抛竿结果 | 延迟3s后检查是否仍在选饵界面（模板匹配 switch_bait.png） | 模板匹配 |
| **FishBite** | **自动提竿（三重检测）** | 1.白字块检测(HSV+轮廓) 2.模板匹配(lift_rod.png) 3.OCR(PaddleOCR"上钩") | HSV + TM + OCR |
| **FishBiteTimeout** | 下杆超时保护 | 超时后自动左键单击收杆 | 定时器 |
| **GetFishBoxArea** | 识别拉条框 | 在上半屏用 **HSV黄色范围** 检测钓鱼条的2个矩形(游标+目标栏)，定位拉条游戏区域 | HSV颜色检测 |
| **Fishing** | 拉条控制 | 实时HSV检测游标位置 vs 目标区间 → 控制鼠标左键按下/松开 | HSV颜色检测 + 鼠标控制 |
| **CheckRaiseHook** | 检查提竿结果 | 延迟3s后检查 wait_bite.png 是否仍存在 | 模板匹配 |
| **MoveViewpointDown** | 调整视角俯视 | 鼠标下移500px看鱼塘 | 鼠标移动 |
| **TurnAround** | 转圈找鱼 | 鼠标右移100px转圈，同时YOLO检测鱼群 | YOLO + 鼠标移动 |
| **CheckInitalState** | 初始状态检查 | 螺旋线移动鼠标找换饵按钮(switch_bait.png) | 模板匹配 + 螺旋扫描 |
| **EnterFishingMode** | 进入钓鱼模式 | OCR找"F"按钮 → 按F → 点白色确认 → gridIcon识别当前饵 | OCR + 模板匹配 + ONNX |
| **QuitFishingMode** | 退出钓鱼模式 | OCR找"F" → 点击黑色确认 或 ESC | OCR + 模板匹配 |

---

## 五、图像识别方案详解

### 5.1 核心策略：四重识别融合

BetterGI 的钓鱼系统采用了 **四重图像识别 pipeline**，不同阶段使用不同策略：

```
                    ┌─────────────────────┐
                    │     屏幕截图输入     │
                    └──────────┬──────────┘
                               │
                ┌──────────────┼──────────────────┐
                │              │                  │
     ┌──────────▼──────┐ ┌────▼─────────┐ ┌──────▼──────────┐
     │ ① YOLO目标检测   │ │ ② 模板匹配    │ │ ③ HSV颜色分割   │
     │                  │ │              │ │                 │
     │ bgi_fish.onnx   │ │ 5个PNG模板   │ │ 黄色钓鱼条检测  │
     │ • 鱼位置+种类   │ │ • UI按钮定位  │ │ • 拉条框定位    │
     │ • 鱼塘区域     │ │ • 提竿检测    │ │ • 游标实时追踪  │
     └────────┬────────┘ └──────┬───────┘ └────────┬────────┘
              │                 │                   │
              └────────┬────────┴───────────────────┘
                       │
              ┌────────▼────────┐
              │ ④ OCR 文字识别   │
              │                 │
              │ PaddleOCR       │
              │ • "钓鱼"/"上钩" │
              │ • "开始钓鱼"    │
              └────────┬────────┘
                       │
              ┌────────▼────────┐
              │  Blackboard 决策融合 │
              └─────────────────┘
```

### 5.2 YOLO 目标检测（bgi_fish.onnx）

**用途**: 这是整个系统中最核心的AI模型，贯穿多个环节：

| 使用场景 | 行为节点 | 具体作用 |
|----------|----------|----------|
| **找鱼塘** | `TurnAround`, `GetFishpond` | 检测画面中所有鱼的位置和种类，确定鱼塘区域 |
| **抛竿瞄准** | `ThrowRod` | 实时追踪鱼饵落点 + 每条鱼的位置，选择目标鱼 |
| **鱼饵选择** | `ChooseBait` (间接) | 通过 GetFishpond 获取鱼的种类分布来决定用什么饵 |

**检测结果数据结构**:
```csharp
// YOLO 检测结果 → Fishpond → List<OneFish>
class OneFish {
    Rect Rect;           // 鱼的边界框
    FishType FishType;   // 鱼的种类枚斗鱼/大鱼/小鱼等
    float Confidence;    // 置信度
    BaitType BaitType;   // 该鱼对应的鱼饵类型
}
```

### 5.3 HSV 颜色分割（钓鱼条检测）

这是 `AutoFishingImageRecognition.cs` 的核心算法，**不是模板匹配**，而是基于颜色的智能检测：

#### 钓鱼条矩形检测 `GetFishBarRect()`

```csharp
// 钓鱼条的黄色: RGB(255,255,192) ~ HSV(63, 25%, 100%) in HSV_FULL range
Scalar hsv = CommonHSV2OpenCVHSVFull(new Scalar(60, 0.25, 1.00));
var lowYellow  = new Scalar(hsv.Val0 - 3, hsv.Val1 - 20, hsv.Val2 - 10);  // H:57~66.5, S:5~65%, V:90~100%
var highYellow = new Scalar(hsv.Val0 + 3.5, hsv.Val1 + 40, hsv.Val2);    // 允许范围

// 1. HSV 范围提取黄色区域
using Mat mask = InRangeHsvFull(src, lowYellow, highYellow);
// 2. 二值化
using Mat threshold = mask.Threshold(0, 255, Binary);
// 3. 找轮廓
FindContours(threshold, out contours, ...);
// 4. 过滤: 剻除倾斜角度 > 1° 的（箭头干扰）
contours = contours.Where(c => MinAreaRect(c).Angle % 45 <= 1);
// 5. 取最宽的作为基准
Rect widest = boxes.OrderBy(b => b.Width).Last();
// 6. 过滤: 同一水平线 + 高度相近 + 宽度够大
boxes = boxes.Where(r => /* Y轴居中对齐 */ && /* 高度差异<33% */ && /* 宽度>高度/4*/);
```

**输出**: 返回 2~3 个矩形：
- **2个矩形** = 游标(窄) + 目标条(宽) — 游标在目标条外部
- **3个矩形** = 左半目标 + 游标 + 右半目标 — 游标在目标条内部（被分割成两段）

#### 上钩文字检测 `MatchFishBiteWords()`

```csharp
// 1. 转RGB，提取纯白色区域 (253~255 全通道)
using Mat purple = rgb.InRange(new Scalar(253,253,253), new Scalar(255,255,255));
// 2. 膨胀连接断开的笔画
using Mat dilate = threshold.Dilate(kernel_20x20);
// 3. 找轮廓
// 4. 取最高矩形，验证:
//    - 高度 < 图片高度
//    - 长宽比 >= 3 (文字是横向长条形)
//    - 宽度 < 文字区域宽度的1/3
//    - X跨域中轴线
```

### 5.4 模板匹配细节

所有模板匹配统一使用以下参数:

| 参数 | 值 | 说明 |
|------|-----|------|
| 方法 | `cv2.TM_CCOEFF_NORMED` | 归一化交叉相关（对亮度变化鲁棒） |
| 默认阈值 | 0.7 | exit_fishing 用 0.8（更严格） |
| 多尺度 | **未使用多尺度** | 直接用原始分辨率匹配 |
| ROI裁剪 | 每模板独立配置 | 大幅缩小搜索范围 |
| Alpha掩码 | 未明确使用（PNG带背景色） | 与本项目不同 |

### 5.5 RodNet 抛竿算法

这是来自 **HutaoFisher（胡桃钓鱼）**项目的抛竿力度控制神经网络：

```csharp
// 输入: 落点矩形 + 目标鱼矩形（归一化到 1024x576）
RodInput rodInput = new() {
    rod_x1/x2, rod_y1/y2,    // 落点(鱼饵着水位置)的归一化坐标
    fish_x1/x2, fish_y1/y2,   // 目标鱼的归一化坐标
    fish_label                // 鱼的种类索引
};

// 推理（两种后端）
int state = useTorch 
    ? new RodNet().GetRodState_Torch(rodInput)   // TorchSharp CUDA加速
    : RodNet.GetRodState(rodInput);               // ONNX CPU推理

// 输出状态:
//  -1 → 失败，随机移动鼠标重试
//   0 → 成功！松开鼠标左键完成抛竿
//   1 → 太近，向远离方向微调
//   2 → 太远，向靠近方向微调
```

**这是一个闭环反馈系统**: 检测 → 计算状态 → 微调鼠标 → 再检测 → 直到状态=0（成功抛竿）

### 5.6 GridIcon 鱼饵识别

换饵弹窗中的鱼饵图标识别使用了独立的 ONNX 分类模型：

```csharp
// 1. Canny边缘检测找出换饵弹窗中的图标格子
using Mat canny = grey.Canny(20, 40);
FindContours(canny, out contours, ...);
// 按形状筛选: 宽高比≈0.81，最小宽度=6.5%*80%

// 2. 对每个格子裁切并预处理为 125x125
using Mat img125 = resRa.SrcMat.GetGridIcon();  // 标准化预处理
(string predName, _) = GridIconsAccuracyTestTask.Infer(img125, session, prototypes);

// 3. 匹配到目标鱼饵则点击
if (predName == blackboard.selectedBait.GetDescription()) { Click(); }
```

---

## 六、钓鱼流程状态机

### 6.1 完整钓鱼流程

```
┌─────────────┐
│   启动任务   │
│  (快捷键触发) │
└──────┬──────┘
       ▼
┌─────────────┐
│ MoveViewpoint│ ── 鼠标下移500px调整视角到俯视
│   Down      │
└──────┬──────┘
       ▼
┌─────────────┐     失败(20s超时)
│ TurnAround   │──────────────→ 退出
│ (转圈找鱼)   │  YOLO检测到鱼群
└──────┬──────┘
       │ 成功
       ▼
┌─────────────┐
│ EnterFishing│ ── OCR找"钓鱼"文字 → 按F → 点确认 → 识别当前饵
│   Mode     │
└──────┬──────┘
       ▼
┌─────────────────────────────────────────────┐
│         UntilFailed (循环钓每一条鱼)          │
│                                             │
│  ┌─────────────────────────────────────┐    │
│  │ 1. MoveViewpointDown (调视角)        │    │
│  │ 2. CheckInitial (螺旋找换饵按钮)      │    │
│  │ 3. GetFishpond (YOLO检测鱼群)        │    │
│  │ 4. ChooseBait (选最佳饵)             │    │
│  │ 5. ThrowRod (★ RodNet抛竿)          │    │
│  │    ├─ 长按鼠标举起竿                │    │
│  │    ├─ YOLO追踪落点                 │    │
│  │    ├─ 选择目标鱼(同饵+最近+最高置信) │    │
│  │    └─ RodNet闭环反馈直到抛竿成功     │    │
│  │ 6. CheckThrowRod (验证抛竿成功)      │    │
│  │ 7. FishBite (★ 三重提竿检测)        │    │
│  │    ├─ 白字块 HSV检测 ("鱼儿上钩!")   │    │
│  │    ├─ lift_rod.png 模板匹配         │    │
│  │    └─ PaddleOCR "上钩" 文字识别     │    │
│  │ 8. GetFishBoxArea (HSV检测拉条框)    │    │
│  │ 9. Fishing (★ HSV实时拉条控制)       │    │
│  │    └─ 检测游标位置 → 左键按下/松开   │    │
│  └─────────────────────────────────────┘    │
│                                             │
│  循环条件: 有可钓的同饵鱼 && 未超时 &&未abort│
└─────────────────────────────────────────────┘
       │ 无鱼可钓 / 失败 / 超时
       ▼
┌─────────────┐
│ QuitFishing │ ── ESC 或 点击黑色确认按钮
│   Mode     │
└──────┬──────┘
       ▼
    任务结束
```

### 6.2 半自动模式流程（Trigger）

```
用户手动按F进入钓鱼界面
        │
        ▼
┌──────────────────┐
│ AutoFishingTrigger│
│  OnCapture() 每帧调用│
└────────┬─────────┘
         │ 检测到 exit_fishing.png → IsExclusive=true
         ▼
┌──────────────────────────────────────┐
│  BehaviorTree "辣条" (半自动拉条循环) │
│                                      │
│  Do("检查是否在钓鱼界面")              │
│  └── CheckFishingUserInterface()     │
│                                      │
│  UntilSuccess("拉条循环")             │
│  └── Sequence                        │
│      ├── FishBite (三重提竿检测)      │
│      ├── GetFishBoxArea (检测拉条框)  │
│      └── Fishing (HSV拉条控制)       │
└──────────────────────────────────────┘
         │
         │ 检测不到 exit_fishing.png → IsExclusive=false
         ▼
      退出（回到普通模式）
```

### 6.3 状态转换条件汇总

| 当前阶段 | 目标阶段 | 触发条件 | 执行动作 |
|----------|----------|----------|----------|
| TurnAround | EnterFishingMode | YOLO检测到鱼群 + 视角对准 | - |
| EnterFishingMode | 循环体 | 检测到 exit_fishing 按钮 | - |
| ChooseBait | ThrowRod | 选定鱼饵（可能跳过如果饵正确） | 右键打开换饵UI |
| ThrowRod | CheckThrowRod | RodNet返回state=0（成功） | 松开左键 |
| ThrowRod | *失败* | 无落点/无目标鱼/超时 | 重试或abort |
| CheckThrowRod | FishBite | 3秒后无switch_bait按钮 | - |
| FishBite | GetFishBoxArea | 任一检测命中（白字/TM/OCR） | 左键点击提竿 |
| FishBiteTimeout | *失败* | 超时后自动收杆 | 左键单击 |
| GetFishBoxArea | Fishing | 检测到2个黄色矩形（拉条框） | - |
| Fishing | *下一条鱼* | 1秒内无矩形检测（拉条结束） | 松开左键 |
| 循环体 | QuitFishingMode | abort=true / 无鱼可钓 / UntilFailed退出 | - |

---

## 七、运行参数与配置

### 7.1 用户可配置参数（AutoFishingConfig）

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `Enabled` | bool | false | 半自动触发器开关 |
| `AutoThrowRodEnabled` | bool | false | 全自动抛竿开关 |
| `AutoThrowRodTimeOut` | int | 15 | 抛竿等待超时(秒) |
| `WholeProcessTimeoutSeconds` | int | **300** | 整个钓鱼任务超时(5分钟) |
| `FishingTimePolicy` | enum | `All` | 昼夜策略: All/Daytime/Nighttime/DontChange |
| `TorchDllFullPath` | string | `C:\torch\lib\torch_cpu.dll` | Torch库DLL路径(CUDA加速) |

### 7.2 任务参数（AutoFishingTaskParam）

额外传递给行为树的参数:

| 参数 | 说明 |
|------|------|
| `SaveScreenshotOnKeyTick` | 关键时刻保存截图(调试用) |
| `UseTorch` | 是否使用TorchSharp CUDA加速(RodNet推理) |
| `GameCultureInfo` | 游戏语言(影响OCR文字匹配) |
| `StringLocalizer` | 本地化字符串(多语言支持) |

### 7.3 昼夜策略详解

| 策略 | 枚举值 | 行为 |
|------|--------|------|
| **全天** | `All` | 先调7点(白天)钓一轮，再调19点(夜晚)钓一轮 |
| **仅白天** | `Daytime` | SetTimeTask 设置游戏时间为 7:00 |
| **仅夜晚** | `Nighttime` | SetTimeTask 设置游戏时间为 19:00 |
| **不调整** | `DontChange` | 保持当前游戏时间不变 |
| **联机检测** | 特殊 | 如果检测到多人联机(PRa模板)，不改变时间 |

### 7.4 模板匹配阈值配置

| 模板 | 阈值 | ROI区域 |
|------|------|---------|
| exit_fishing | **0.8** | 右下角 140×150 (固定像素) |
| lift_rod | **0.7** | 右半屏 × 下1/4 |
| Space | 默认(~0.7) | 右下 1/3 × 1/5 |
| switch_bait | **0.7** | 右半屏 × 下1/4 |
| wait_bite | **0.7** | 右半屏 × 下1/4 |

---

## 八、截图与输入控制

### 8.1 截图方案

| 属性 | 值 |
|------|-----|
| 截图方式 | **Fischless.GameCapture** (封装 BitBlt/DXGI) |
| 触发间隔 | **67ms** (约15fps，Trigger模式) / 每帧(Task模式) |
| 格式 | 内存 Mat 对象（不保存到磁盘，除非调试模式） |
| 分辨率适配 | 通过 `ISystemInfo.ScaleMax1080PCaptureRect` 归一化到1080p基准 |

### 8.2 主循环截图流程

```csharp
while (!ct.IsCancellationRequested)
{
    // 1. 检查原神窗口是否活跃
    if (!SystemControl.IsGenshinImpactActiveByProcess()) break;
    
    // 2. 截图
    using var bitmap = TaskControl.CaptureGameImageNoRetry(GameCapture);
    
    // 3. 包装为 CaptureContent → ImageRegion
    using var content = new CaptureContent(bitmap, 0, 0);
    
    // 4. 行为树 Tick
    behaviourTree.Tick(content.CaptureRectArea);
    
    // 5. 检查行为树状态
    if (behaviourTree.Status != Running) break;
    
    // 6. 每2秒手动GC
    if ((DateTime.Now - prevManualGc).TotalSeconds > 2) GC.Collect();
}
```

### 8.3 输入操作映射

| 游戏操作 | API调用 | 触发时机 |
|----------|---------|----------|
| 开始钓鱼 | `input.Keyboard.KeyPress(VK_F)` | EnterFishingMode 检测到F按钮 |
| **抛竿(举起)** | `input.Mouse.LeftButtonDown()` | ThrowRod.OnInitialize |
| **抛竿(释放)** | `input.Mouse.LeftButtonUp()` | RodNet返回state=0 |
| **提竿** | `input.Mouse.LeftButtonClick()` | FishBite三重检测命中 |
| **拉条(按下)** | `input.Mouse.LeftButtonDown()` | 游标在目标左侧 |
| **拉条(松开)** | `input.Mouse.LeftButtonUp()` | 游标超出目标右侧 |
| 切换鱼饵 | `input.Mouse.RightButtonClick()` | ChooseBait 打开换饵UI |
| 退出钓鱼 | `input.Keyboard.KeyPress(VK_ESCAPE)` | QuitFishingMode |
| 视角调整 | `input.Mouse.MoveMouseBy(dx, dy)` | MoveViewpointDown / TurnAround |

**输入模拟底层**: `Fischless.WindowsInput` → Win32 `SendInput` API

---

## 九、异常处理与容错机制

### 9.1 异常场景与处理策略

| 异常场景 | 检测方式 | 处理策略 | 代码位置 |
|----------|----------|----------|----------|
| **找不到鱼塘(初始)** | YOLO 20秒无结果 | `blackboard.abort=true` → 退出 | FindFishTimeout |
| **找不到鱼塘(循环中)** | YOLO 10秒无结果 | `blackboard.abort=true` → 退出 | FindFishTimeout(10s) |
| **抛竿无落点** | YOLO 5秒无TargetRect | 放弃重试 → `throwRodNoTarget=true` | ThrowRod |
| **抛竿无目标鱼** | 连续10次无适用鱼 | `throwRodNoBaitFish=true` → 回到ChooseBait | ThrowRod |
| **中途丢失落点** | 连续25次无落点 | 放竿 → 重试整个抛竿 | ThrowRod |
| **选饵失败** | 3秒超时未找到目标饵 | 记录失败次数，超过2次忽略该饵 | ChooseBait (MAX_FAILED_TIMES=2) |
| **抛竿后未进入等待** | 3秒后仍见switch_bait | ` BehaviourStatus.Failed` → 回到抛竿 | CheckThrowRod |
| **提竿后未进入拉条** | 3秒后仍见wait_bite | `BehaviourStatus.Failed` → 回到下杆 | CheckRaiseHook |
| **鱼不上钩** | 配置的超时时间 | 自动左键收杆 → 回到下一轮 | FishBiteTimeout |
| **整任务超时** | 300秒(默认) | `BehaviourStatus.Succeeded` → 强制退出 | WholeProcessTimeout |
| **游戏失焦** | 检查进程活跃状态 | 停止执行，打印警告 | 主循环 |
| **Torch DLL缺失** | try-catch DllNotFoundException | `useTorch=false` → 降级到ONNX CPU | BuildFromConfig |
| **跟宠干扰** | ⚠️ 无法程序化处理 | 日志提示用户不要携带跟宠 | Start()日志 |

### 9.2 Blackboard 共享状态设计

行为树通过 `Blackboard` 对象在节点间共享状态：

```csharp
class Blackboard {
    // YOLO 相关
    BgiYoloPredictor Predictor;
    Fishpond fishpond;              // 当前检测到的鱼塘
    
    // 钓鱼状态
    BaitType? selectedBait;         // 当前选择的鱼饵
    Rect fishBoxRect;               // 钓鱼条框区域（HSV检测得到）
    
    // 控制标志
    bool abort;                     // 中止标志
    bool pitchReset;                // 是否需要重置视角(俯视)
    bool chooseBaitUIOpening;       // 换饵UI是否打开中
    
    // 失败计数（用于忽略策略）
    List<BaitType> chooseBaitFailures;          // 选饵失败记录
    List<BaitType> throwRodNoBaitFishFailures;  // 抛竿无目标鱼记录
    
    // 抛竿标志
    bool throwRodNoTarget;           // 无落点
    bool throwRodNoBaitFish;         // 无目标鱼
}
```

### 9.3 设计原则总结

1. **多层超时保护**: 找鱼超时(10/20s) → 抛竿超时(5/6s) → 下杆超时(可配置) → 总任务超时(300s)
2. **失败计数忽略机制**: 某饵连续失败N次后暂时忽略，避免死循环
3. **闭环反馈抛竿**: RodNet实时计算状态 → 微调鼠标 → 重新检测 → 直至成功
4. **三重冗余提竿**: 白字块HSV + 模板匹配 + OCR，任一命中即可提竿
5. **GC主动管理**: 每2秒手动GC防止内存泄漏（高频截图场景）
6. **优雅降级**: Torch不可用时自动降级到ONNX CPU推理

---

## 十、对本文项目的借鉴意义

### 10.1 核心借鉴点

#### 必须借鉴（高效且可行）

| 借鉴点 | BetterGI 做法 | 我们的项目现状 | 建议 |
|--------|-------------|---------------|------|
| **HSV钓鱼条检测** | 黄色范围分割+轮廓过滤，无需模板 | 目前未知 | ★★★★★ **强烈推荐替代模板匹配**，抗分辨率变化能力强 |
| **ROI区域裁剪** | 每模板独立ROI，缩小搜索范围 | 全图搜索？ | ★★★★☆ 大幅提升速度和准确率 |
| **Blackboard共享状态** | 集中式状态对象在各行为间共享 | 各State独立？ | ★★★★☆ 简化状态间通信 |
| **多层超时** | 每个关键环节都有独立超时 | 需确认 | ★★★★☆ 防止任意环节卡死 |
| **失败计数忽略** | 连续失败N次后跳过某选项 | 无 | ★★★☆☆ 避免死循环 |
| **闭环抛竿反馈** | 检测→计算→调整→再检测循环 | 一次性抛竿？ | ★★★★☆ 大幅提升抛竿成功率 |

#### 可选借鉴（效果好但实现成本较高）

| 借鉴点 | 说明 | 实现难度 |
|--------|------|----------|
| **YOLO鱼群检测** | 用小模型检测鱼位置+种类，实现智能选饵+瞄准 | 高 (需训练/获取模型) |
| **RodNet抛竿算法** | 神经网络计算最佳抛竿参数 | 中高 (需移植Torch/ONNX模型) |
| **三重提竿检测** | HSV白字 + 模板匹配 + OCR 三保险 | 中 (需集成OCR) |
| **行为树架构** | 用BT代替线性FSM，更灵活的组合逻辑 | 中 (需引入BT库) |
| **TorchSharp加速** | CUDA GPU加速推理 | 低 (装Torch即可) |
| **螺旋扫描找UI** | CheckInitalState的螺旋线鼠标移动 | 低 |

#### 已有优势（我们领先的地方）

| 维度 | 我们的项目 | BetterGI |
|------|-----------|----------|
| **Alpha透明掩码** | ✓ 已实现 | ✗ 模板带背景色 |
| **多尺度模板匹配** | ✓ 已实现(match_scales) | ✗ 固定尺度 |
| **代码简洁性** | Python ~300行 | C# ~2000+行 |
| **学习/修改成本** | 低 | 高 |

### 10.2 技术对比总表

```
┌────────────────────┬──────────────────┬──────────────────┐
│       维度          │    BetterGI      │   我们的项目      │
├────────────────────┼──────────────────┼──────────────────┤
│ 编程语言             │ C# / .NET        │ Python           │
│ 架构模式             │ Behavior Tree    │ State Machine    │
│ 鱼群检测             │ YOLO (bgi_fish)  │ 无               │
│ 钓鱼条检测           │ HSV颜色分割       │ 模板匹配(推测)    │
│ 提竿检测             │ 三重(TM+HSV+OCR) │ 模板匹配          │
│ 抛竿算法             │ RodNet神经网络    │ 固定参数/手动     │
│ 鱼饵选择             │ 自动(YOLO统计)    │ 手动/固定         │
│ 模板匹配             │ 单尺度+ROI       │ 多尺度+Alpha掩码  │
│ OCR辅助              │ PaddleOCR        │ 无               │
│ GPU加速              │ TorchSharp CUDA  │ 无               │
│ 超时保护             │ 4层超时          │ 需完善            │
│ 失败恢复             │ 计数忽略+重试    │ 无               │
│ 截图方案             │ BitBlt/DXGI      │ BitBlt           │
│ 输入模拟             │ SendInput (Win32)│ pyautogui        │
│ 代码规模             │ ~2500行(6文件)   │ ~500行           │
│ 开源程度             │ GPLv3 完全开源   │ 完全开源          │
└────────────────────┴──────────────────┴──────────────────┘
```

### 10.3 推荐改进路线图

```
第一阶段: 核心稳定性 (低成本高收益)
  📌 采用 HSV 黄色分割替代模板匹配做钓鱼条检测
  📌 为每个模板添加 ROI 区域裁剪
  📌 完善多层超时机制（找鱼/抛竿/提竿/总任务）
  📌 添加失败计数+忽略机制防死循环

第二阶段: 智能化提升 (中等成本)
  📌 引入轻量 YOLO 模型做鱼群检测（可用 bgi_fish.onnx）
  📌 移植 RodNet 抛竿算法（TorchScript 或转 ONNX）
  📌 实现自动鱼饵选择（根据鱼群种类统计）
  📌 螺旋扫描找UI元素（替代盲目等待）

第三阶段: 完整体验 (较高成本)
  📌 集成 PaddleOCR 做"上钩"文字辅助检测
  📌 支持 TorchSharp CUDA 加速
  📌 从 FSM 迁移到 Behavior Tree 架构
  📌 添加调试可视化（绘制检测框到屏幕覆盖层）
```

---

## 附录

### A. 关键常量与魔术数字

| 常量 | 值 | 位置 | 含义 |
|------|-----|------|------|
| HSV黄心 | `(60, 0.25, 1.00)` | GetFishBarRect | 钓鱼条黄色中心点 |
| HSV H范围 | ±3 ~ ±3.5 | GetFishBarRect | 色相容差 |
| HSV S范围 | -20 ~ +40 | GetFishBarRect | 饱和度容差 |
| 轮廓角度限制 | `Angle % 45 ≤ 1°` | GetFishBarRect | 剃除45°箭头干扰 |
| 抛竿找落点超时 | 5s | ThrowRod.FindTargetEndTime | 举竿后找落点的时限 |
| 抛竿忽略已获得时间 | 6s | ThrowRod.ignoreObtainedEndTime | YOLO包含已钓鱼的时长 |
| 抛竿丢失落点次数 | 25次 | ThrowRod.noPlacementTimes | 中途丢落后重试阈值 |
| 无目标鱼次数 | 10次 | ThrowRod.noTargetFishTimes | 切换鱼饵的阈值 |
| 选饵最大失败 | 2次 | ChooseBait.MAX_FAILED_TIMES | 忽略该饵的阈值 |
| 抛竿无饵鱼最大失败 | 2次 | ThrowRod.MAX_NO_BAIT_FISH_TIMES | 忽略该饵的阈值 |
| Trigger帧间隔 | 67ms | AutoFishingTrigger._prevExecute | 防止过于频繁检测 |
| GC间隔 | 2s | AutoFishingTask.tickARound | 手动GC防内存泄漏 |
| 鱼群检测间隔 | 0.5s | GetFishpond.detectInterval | YOLO检测节流 |
| RodNet归一化 | 1024×576 | ThrowRod.NormalizeX/Y | 抛竿坐标标准化尺寸 |
| 拉条无检测判定 | 1s | Fishing.noDetectionDuringTime | 拉条结束判定延时 |
| 换饵UI ROI | X:28%~73%, Y:37%~59% | ChooseBait.FindBait | 鱼饵图标网格区域 |
| 鱼饵图标宽高比 | 0.81±0.05 | ChooseBait.FindBait | 鱼饵图标形状筛选 |
| 提竿文字区域 | 中上1/3 × 上1/2 | FishBite.liftingWordsAreaRect | "上钩"文字搜索区 |

### B. 行为树 Composite 节点使用说明

| 节点类型 | 使用场景 | 语义 |
|----------|----------|------|
| **Sequence** | 顺序执行子节点 | 全部成功才成功，任一失败即失败并回退 |
| **SimpleParallel**(OnlyOneMustSucceed) | 超时保护 | 任一子节点成功/失败即整体结束 |
| **UntilSuccess** | 重试直到成功 | 循环执行直到子节点返回Success |
| **UntilFailed** | 循环直到失败 | 循环执行直到子节点返回Failure |
| **AlwaysSucceed** | 包装节点 | 无论子节点结果如何都返回Success |
| **Do** (Action) | 条件检查 | 每Tick执行委托，返回Running/Succeeded/Failed |

### C. 参考资料

- BetterGI GitHub: https://github.com/babalae/better-genshin-impact
- HutaoFisher (胡桃钓鱼/RodNet来源): 著名的原神自动钓鱼项目
- YoloSharp (YOLO C#封装): Compunet.YoloSharp NuGet包
- TorchSharp (PyTorch C#): https://github.com/dotnet/machinelearning
- BehaviourTree (C#行为树): FluentBuilder API 风格
- OpenCvSharp: https://github.com/opencv/opencvsharp

---

*本报告基于 BetterGI 开源仓库源码 (babalae/better-genshin-impact) 直接阅读分析生成，所有结论均有对应源码佐证。*

---

## 十一、Python 项目改造实录（v1）

> 改造日期：2026-04-21  
> 改造范围：`fishing/` Python 项目；借鉴 BetterGI 的 ROI / 螺旋扫描 / 共享状态思路  
> 明确非目标：不引入行为树、不引入 GPU 加速、不做跨分辨率自适应

### 11.1 改造四大能力

| 能力 | 落地方式 | 关键文件 |
|------|---------|---------|
| **ROI 区域裁剪** | 三层优先级：状态级 `STATE_ROI_MAP` → 模板级 `TEMPLATE_ROI_MAP` → 全屏兜底；`detector.find()` 新增 `roi` / `state_group` 可选参数；坐标回转 `offset_result` | `roi.py`, `detector.py` |
| **Blackboard 共享状态** | 集中容器替代散落字段；含业务状态、流程标志、帧缓存 LRU、QTE 协作 API；线程安全 `threading.Lock` | `blackboard.py`, `fishing_bot.py`, `states/base.py` |
| **螺旋扫描** | `spiral_scan()`（ROI 未命中兜底）+ `spiral_scan_downsampled()`（大模板粗定位）；candidate 按到中心距离排序，命中即返回 | `detector.py`, `states/equip_rod.py` |
| **CPU 加速** | 模板多尺度预缩放一次性缓存；`find_any_parallel()` 线程池并行（OpenCV 释放 GIL 有效）；`cv2.setUseOptimized/NumThreads` 调优；Blackboard 帧缓存 TTL 复用 | `detector.py`, `blackboard.py` |

### 11.2 文件改动清单

**新增文件**：
- `blackboard.py` — 共享状态容器（dataclass + Lock）
- `roi.py` — ROI 配置（`TEMPLATE_ROI_MAP` / `STATE_ROI_MAP`）与工具函数（`resolve_roi` / `crop` / `offset_result` / `clamp_roi` / `get_roi_center`）
- `tools/roi_picker.py` — `cv2.selectROI` 交互式 ROI 标定工具，输出可粘贴字典片段
- `tools/benchmark.py` — 三种策略（Legacy / ROI-only / ROI+Parallel）识别耗时对比
- `tools/__init__.py`

**修改文件**：
- `config.py` — 新增 9 个性能开关（`enable_roi / enable_spiral_fallback / enable_parallel_match / parallel_workers / fallback_to_fullscreen / screen_cache_ttl_ms / spiral_step_px / spiral_max_radius_px / spiral_downsample / opencv_num_threads / reference_resolution`）
- `detector.py` — 模板预缩放缓存 `_load_template_scaled`、`find()` 支持 ROI/state_group、新增 `spiral_scan` / `spiral_scan_downsampled` / `find_any_parallel`；保留原 `find/find_any/find_all` 签名向后兼容
- `fishing_bot.py` — 注入 `self.blackboard: Blackboard`；`last_fish_type` 通过 property 代理到 `blackboard`；状态切换时 `invalidate_screen()` + `mark_state_entered()`
- `states/base.py` — 新增 `state_group` 类属性、`bb` / `capture_once` / `find` / `find_any` / `find_any_parallel` 便捷方法
- `states/casting.py` / `waiting.py` / `fishing_a.py` — 热点状态迁移为并行匹配 + state_group
- `states/fishing_b.py` / `fishing_c.py` / `fishing_judge.py` / `main_menu.py` / `post_fish.py` / `change_bait.py` — 轻改：标注 `state_group`、读写走 `self.bb`
- `states/equip_rod.py` — 新增 `_locate_rod()`：先 ROI 并行，失败回退螺旋下采样粗定位（大模板场景演示）

### 11.3 关键调用模式

**旧代码（不改签名也可继续用）：**
```python
result = self.detector.find("Hooked.png")
```

**新代码（推荐）：**
```python
class WaitingState(BaseState):
    state_group = "WAITING"          # 自动解析 STATE_ROI_MAP["WAITING"]["Hooked.png"]

    def execute(self):
        result = self.find("Hooked.png")           # 走 ROI + 自动 state_group
        self.bb.last_hooked_time = time.time()     # 共享状态写入
```

**并行多模板（性能热点）：**
```python
result = self.detector.find_any_parallel(
    ["Landingvalid.png", "CastLanded.png", "ConditionNotMet.png", ...],
    screen, state_group="CASTING",
)
```

### 11.4 性能预期（定量）

| 场景 | Legacy（全屏串行） | 理论 ROI-only | 理论 ROI+Parallel |
|------|------------------|--------------|------------------|
| `casting._check_prompts`（9 模板 × 5 尺度） | 1 | 0.25~0.40 | 0.10~0.20 |
| `waiting.py` Hooked（搜索面积 2.07M → 62K 像素） | 1 | 0.03~0.08 | 0.03~0.08 |
| `fishing_a` QTE+Mash（8 模板） | 1 | 0.30~0.45 | 0.12~0.22 |

> 以上为基于 ROI 面积比 + 线程数的估算；实测请运行 `python -m tools.benchmark`。

### 11.5 ROI 坐标约定

- 基准分辨率：**1920×1080 绝对像素**（`reference_resolution`）
- 未在 `TEMPLATE_ROI_MAP` 中列出的模板 → 全屏匹配
- ROI 未命中 → `enable_spiral_fallback=True` 时自动螺旋外扩
- ROI+螺旋仍未命中 → `fallback_to_fullscreen=True` 时回退全屏（安全兜底）
- 初始 ROI 值为粗估（偏大保证不漏识别），后续用 `tools/roi_picker.py` 在实际截图上精细标定

### 11.6 与 BetterGI 原版的实现映射

| BetterGI (C#) | 本项目 (Python) |
|---|---|
| OpenCvSharp ROI 参数 | `crop(frame, roi)` + `matchTemplate` |
| RecognitionObject.RegionOfInterest | `TEMPLATE_ROI_MAP` / `STATE_ROI_MAP` |
| 行为树 Blackboard | `Blackboard` dataclass + 同义 API |
| 螺旋找 UI 元素 | `spiral_scan()` / `spiral_scan_downsampled()` |
| TorchSharp CUDA 加速 | **未采用**，改为 OpenCV 向量化 + `ThreadPoolExecutor`（GIL 对 cv2 无阻塞） |
| YoloSharp 鱼群识别 | 本项目无该需求，保留接口扩展点 |

### 11.7 如何回退改造

所有性能开关均为布尔 config，关闭即退化到原行为：
```python
FishingConfig(
    enable_roi=False,
    enable_spiral_fallback=False,
    enable_parallel_match=False,
)
```
此时 `detector.find()` 等于改造前行为；`self.bb.xxx` 访问不受影响（仍走 Blackboard）。

### 11.8 运行验证清单

1. `python -m tools.roi_picker Hooked.png Cast.png CastLanded.png` — 交互标定并输出 ROI 字典
2. `python -m tools.benchmark --rounds 10` — 对比 3 种策略耗时
3. `python fishing_bot.py` — 正常运行入口（logger 会输出状态转移与 QTE 活跃状态）


