# Implementation Plan: 写实沉浸版「国王小猫」桌面宠物 — V1

Source spec: SPEC.md

## Overview
将现有静态 6 帧写实桌宠重构为模块化、可单测的实拍级连续动画应用。首批（V1）交付 4 组高频连续动画（`idle`、`walk`、`pet_purr`、`paw_swat`）、本地合成低频呼噜音效（支持淡入淡出与一键静音）、桌面沉浸底座（接触阴影、Win32 窗口顶边停靠、环境光融合、中央 60% 工作区避让与零焦点抢占），最终打包为 ≤ 200 MB 的 Windows 单文件 `KingCatPet.exe`。

## Architecture Decisions
1. **高风险前置（Fail-Fast 资产验证）**：先仅针对 `idle` 动作生成 1 条实拍短片并走通抽帧、抠像、脚底对齐与循环修剪；确认毛发边缘无白边、皇冠/披风一致且循环无跳帧后，再批量生成其余 3 组动作，避免大面积返工。
2. **纯逻辑与 PyQt6 UI 解耦**：`core/animation.py` 与 `core/behavior.py` 不直接依赖 `QWidget`，用 Python 标准库 `unittest` 覆盖状态迁移、步频同步、工作区避让与冷却防刷屏。
3. **步频与位移强绑定**：`walk` 的水平移动速度不再硬编码，而是由 `assets/manifest.json` 的 `walk_px_per_cycle`、`fps` 与当前缩放尺寸动态换算，彻底消除“脚底打滑”。
4. **零额外运行时依赖**：
   - 呼噜声合成脚本 `tools/gen_purr_audio.py` 仅用标准库 `wave / math / struct` 生成 16-bit PCM WAV；
   - 运行时播放优先用 `PyQt6.QtMultimedia.QSoundEffect`；
   - 窗口扫描使用标准库 `ctypes` 调用 Win32 / DWM。
5. **格式与体积控制**：透明帧优先导出 320×320 RGBA `.webp`（Qt6 原生支持，体积约为 PNG 的 1/4~1/3），若环境缺失 WebP 插件则自动回退 `.png`，确保 `assets/` 严格 ≤ 40 MB、单文件 `.exe` ≤ 200 MB。

## Dependency Graph

```text
Task 1: core/animation.py + manifest 契约 + 单测
   |
   +---> Task 2 (高风险切片): idle 短片生成 + tools/build_frames.py + verify_assets.py
   |         |
   |         +---> [Checkpoint 1: 资产管线与待机连续帧实机确认]
   |
   +---> Task 3: 生成并清洗 walk / pet_purr / paw_swat 连续帧 + 步幅校准
   |
   +---> Task 4: core/behavior.py (状态机 + 轻抚/光标伸爪 + 中央60%避让) + 单测
   |
   +---> Task 5: tools/gen_purr_audio.py + core/audio.py (呼噜淡入淡出/静音) + 单测
             |
             +---> [Checkpoint 2: 全部核心模块单测 + 资产校验通过]
             |
             +---> Task 6: core/window_tracker.py + desktop_pet.py 桌面沉浸集成
             |
             +---> Task 7: 实机验收 + PyInstaller 单文件打包 (KingCatPet.exe)
                       |
                       +---> [Checkpoint 3: V1 完整交付]core/__init__.py