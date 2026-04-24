"""
自动钓鱼系统 - 环境检查与依赖安装
首次运行时自动检测并安装缺失依赖，配置必要环境变量。
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import platform
import subprocess
import sys
from pathlib import Path

# 项目根目录
PROJECT_ROOT = Path(__file__).parent
REQUIREMENTS_FILE = PROJECT_ROOT / "requirements.txt"
CHECK_DONE_FLAG = PROJECT_ROOT / ".env_ready"


def _parse_requirements(path: Path) -> list[str]:
    """解析 requirements.txt，返回包名列表（去除版本号）"""
    packages: list[str] = []
    if not path.exists():
        return packages
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # 提取纯包名：opencv-python>=4.8.0 → opencv-python
            pkg = line.replace(" ", "").split(">=")[0].split("==")[0].split("<")[0].split(">")[0].split("[")[0]
            packages.append(pkg)
    return packages


def _pip_install(packages: list[str]) -> bool:
    """使用当前 Python 解释器 pip 安装缺失包"""
    if not packages:
        return True

    print()
    print("=" * 52)
    print("  正在安装缺失依赖...")
    print("=" * 52)

    pip_executable = [sys.executable, "-m", "pip", "install"]
    pip_executable.extend(packages)

    try:
        subprocess.check_call(pip_executable)
        print("  依赖安装完成!")
        return True
    except subprocess.CalledProcessError as e:
        print(f"  安装失败 (exit code {e.returncode})")
        print(f"  请手动执行: pip install {' '.join(packages)}")
        return False


def _check_package_installed(package_name: str) -> bool:
    """检查单个包是否已安装（通过 importlib 尝试导入）"""
    import_name = _get_import_name(package_name)
    try:
        importlib.import_module(import_name)
        return True
    except ImportError:
        return False


def _get_import_name(package_name: str) -> str:
    """将 pip 包名映射为 Python import 名"""
    mapping = {
        "opencv-python": "cv2",
        "Pillow": "PIL",
        "pyautogui": "pyautogui",
        "pygetwindow": "pygetwindow",
        "numpy": "numpy",
        "keyboard": "keyboard",
    }
    return mapping.get(package_name, package_name)


def _configure_environment() -> None:
    """配置系统环境变量（仅 Windows）"""
    if platform.system() != "Windows":
        return

    print()
    print("[环境配置] 检查系统环境变量...")

    # 1. 将 Python Scripts 目录加入 PATH（确保 pip 安装的包可执行）
    scripts_dir = Path(sys.executable).parent / "Scripts"
    if scripts_dir.exists():
        path_env = os.environ.get("PATH", "")
        scripts_str = str(scripts_dir)
        if scripts_str.lower() not in path_env.lower():
            os.environ["PATH"] = f"{scripts_str};{path_env}"
            print(f"[环境配置] 已添加 PATH: {scripts_str}")

    # 2. 配置 OPENCV_DIR（避免某些系统找不到 OpenCV DLL）
    cv2_spec = importlib.util.find_spec("cv2")
    if cv2_spec and cv2_spec.origin:
        cv2_dir = str(Path(cv2_spec.origin).parent)
        os.environ.setdefault("OPENCV_DIR", cv2_dir)
        print(f"[环境配置] OPENCV_DIR = {cv2_dir}")

    # 3. 设置 PyAutoogui 安全暂停为最小值（已在 controller.py 中配置）
    print("[环境配置] 环境变量配置完成")


def _check_python_version() -> bool:
    """检查 Python 版本是否符合要求"""
    major, minor = sys.version_info[:2]
    if major < 3 or (major == 3 and minor < 10):
        print(f"[检查失败] Python 版本过低: {major}.{minor}，需要 >= 3.10")
        return False
    print(f"[检查通过] Python {major}.{minor}.{sys.version_info[2]}")
    return True


def _check_pyautogui_display() -> bool:
    """检查 PyAutoGUI 能否正常截屏（Windows 基本都支持）"""
    try:
        import pyautogui
        size = pyautogui.size()
        print(f"[检查通过] 屏幕分辨率: {size.width}x{size.height}")
        return True
    except Exception as e:
        print(f"[检查警告] PyAutoGUI 截屏测试失败: {e}")
        return True  # 不阻塞启动


def _check_template_images() -> None:
    """检查模板图片目录是否存在且有文件"""
    png_dir = PROJECT_ROOT / "png"
    if not png_dir.exists():
        print(f"[检查警告] 模板图片目录不存在: {png_dir}")
        return
    count = len(list(png_dir.glob("*.png")))
    print(f"[检查通过] 模板图片: {count} 个")


def check_and_setup(force: bool = False) -> bool:
    """
    执行完整的首次运行检查。

    Args:
        force: 是否强制重新检查（忽略 .env_ready 标记）

    Returns:
        True: 环境就绪
        False: 环境检查失败
    """
    # 标记文件存在且非强制模式 → 跳过
    if not force and CHECK_DONE_FLAG.exists():
        print("[环境] 已通过检查 (跳过)")
        return True

    print()
    print("*" * 52)
    print("   自动钓鱼系统 - 首次运行环境检查")
    print("*" * 52)

    # 1. Python 版本
    if not _check_python_version():
        return False

    # 2. 解析依赖
    required = _parse_requirements(REQUIREMENTS_FILE)
    if not required:
        print("[检查警告] requirements.txt 为空或不存在")
        return False

    # 3. 逐个检查包
    missing: list[str] = []
    installed: list[str] = []

    for pkg in required:
        if _check_package_installed(pkg):
            installed.append(pkg)
            print(f"  [OK] {pkg}")
        else:
            missing.append(pkg)
            print(f"  [缺少] {pkg}")

    print()
    print(f"  已安装: {len(installed)}/{len(required)}")

    # 4. 安装缺失依赖
    if missing:
        success = _pip_install(missing)
        if not success:
            return False

        # 验证安装结果
        still_missing = [pkg for pkg in missing if not _check_package_installed(pkg)]
        if still_missing:
            print(f"[检查失败] 以下包安装后仍不可用: {still_missing}")
            return False

        print(f"[安装成功] {len(missing)} 个包已安装")

    # 5. 配置环境变量
    _configure_environment()

    # 6. 功能性检查
    print()
    print("[功能检查]")
    _check_pyautogui_display()
    _check_template_images()

    # 7. 写入标记文件
    CHECK_DONE_FLAG.write_text(f"{sys.version_info[:3]}", encoding="utf-8")
    print()
    print("*" * 52)
    print("   环境检查通过!")
    print("*" * 52)

    return True
