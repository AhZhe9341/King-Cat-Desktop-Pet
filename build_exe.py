"""One-click standalone Windows packager for KingCatPet.exe (PyInstaller).

Usage:
    python build_exe.py           # Single-file dist/KingCatPet.exe (default)
    python build_exe.py --onedir  # Folder build dist/KingCatPet/ (faster cold start)
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys


def _ensure_utf8_stdio() -> None:
    """Ensure stdout/stderr never fail with UnicodeEncodeError on English Windows (cp1252) runners."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def build_pyinstaller_cmd(onedir: bool = False) -> list[str]:
    sep = ";" if sys.platform == "win32" else ":"
    icon_path = os.path.join("assets", "king_cat.ico")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--noconsole",
        "--onedir" if onedir else "--onefile",
        "--name",
        "KingCatPet",
        "--add-data",
        f"assets{sep}assets",
        "--hidden-import",
        "PyQt6.QtMultimedia",
        "--collect-submodules",
        "PyQt6.QtMultimedia",
    ]
    if os.path.exists(icon_path):
        cmd.extend(["--icon", icon_path])

    for mod in ("cv2", "numpy", "PIL", "unittest", "tkinter", "matplotlib", "scipy", "pytest"):
        cmd.extend(["--exclude-module", mod])

    cmd.append("desktop_pet.py")
    return cmd


def main() -> int:
    _ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="打包国王小猫桌面宠物独立可执行文件")
    parser.add_argument("--onedir", action="store_true", help="打包为目录版（冷启动更快）而非单文件 .exe")
    args = parser.parse_args()

    if importlib.util.find_spec("PyInstaller") is None:
        print("[ERROR] 未检测到 PyInstaller，请先运行: pip install pyinstaller")
        return 1

    for req_dir in (os.path.join("assets", "parts"), os.path.join("assets", "frames", "sleep")):
        if not os.path.isdir(req_dir):
            print(f"[ERROR] 缺少必要资产目录: {req_dir}")
            return 1

    cmd = build_pyinstaller_cmd(onedir=args.onedir)
    mode_label = "目录版 dist/KingCatPet/" if args.onedir else "单文件 dist/KingCatPet.exe"
    print(f"[INFO] 正在打包 {mode_label} ...")
    subprocess.run(cmd, check=True)

    exe_name = "KingCatPet.exe" if sys.platform == "win32" else "KingCatPet"
    out_path = os.path.join("dist", "KingCatPet", exe_name) if args.onedir else os.path.join("dist", exe_name)
    if os.path.exists(out_path):
        mb = os.path.getsize(out_path) / (1024.0 * 1024.0)
        print(f"\n[SUCCESS] 打包完成: {out_path} ({mb:.1f} MB)")
        print("可直接复制到桌面或任意位置双击运行！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
