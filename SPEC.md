# Spec: 写实沉浸版「国王小猫」桌面宠物 — V1

## Objective
将「国王小猫」桌面宠物从静态 6 帧硬切升级为实拍级连续动画陪伴应用，彻底消除写实图像平移带来的“幻灯片僵硬感”，让一只佩戴复古黄铜皇冠与暗红丝绒披风的橘白小猫自然生活于 Windows 桌面边缘与软件窗口顶边。

**目标用户**：开发者本人在 Windows 电脑日常写代码、办公时的桌面陪伴。

**V1 交付范围（第一批核心闭环）**：
1. **核心连续动画序列（15~18 FPS 无缝循环/单次过渡）**：
   - `idle`（端坐待机微动）：自然眨眼、耳尖微动、胸腹轻呼吸、尾巴缓慢轻摆。
   - `walk`（真实四肢迈步）：四肢交替迈步、肩背自然起伏、披风随步态微摆，位移动画速度与步频严格匹配，禁止“滑冰式平移”。
   - `pet_purr`（轻抚反应）：鼠标悬停慢速轻擦时，过渡到眯眼放松/轻蹭姿态，同步淡入极轻真实猫呼噜声。
   - `paw_swat`（光标试探伸爪）：鼠标停留在小猫近处（非拖拽、非快速掠过）时，偶发好奇转头并轻抬前爪试探拍一下，不拦截点击、不抢焦点。
   - `sleep` / `drag` / `leap` / `crouch`：保留写实基线姿态，支持无缝升级为多帧目录（存在序列帧即自动播放，单帧则降级平滑展示）。
2. **沉浸式桌面底座**：
   - 实时脚底接触阴影（Ambient Occlusion），随离地高度自然扩散衰减。
   - Win32 + DWM 可见窗口顶边停靠与跟随移动（适配高 DPI 缩放）。
   - 屏幕周边环境光低频采样与暗部毛发柔化融合。
   - 办公防打扰机制：绝不抢夺键盘/鼠标输入焦点、自主巡逻避开屏幕中央 60% 工作区、托盘与右键菜单一键静音。

## Tech Stack
- **运行时环境**：Windows 10/11 (64-bit)，Python 3.12.10
- **核心运行依赖**：`PyQt6==6.12.1`（GUI、`QPainter`、`QtMultimedia.QSoundEffect`）、Python 标准库 `ctypes`（Win32/DWM 窗口感知）、`json`、`math`
- **打包工具**：`pyinstaller==6.22.3`（`--onefile --noconsole`）
- **动画与音频格式**：
  - 动画帧：`assets/frames/<state>/*.png` 或 `.webp`（单帧建议 320×320 RGBA，统一脚底基准线），由 `assets/manifest.json` 声明每个动作的 `fps`、`loop`、`foot_y_ratio` 与步速映射 `walk_px_per_cycle`。
  - 音效：`assets/audio/purr_loop.wav`（极轻真实呼噜声，16-bit PCM WAV，默认音量 ≤ 18%）。
- **离线素材工具（仅开发机预处理，不打入 `.exe`）**：视频抽帧与边缘去背脚本（`tools/build_frames.py`）。

## Commands
```powershell
# 运行桌面宠物（开发模式）
python desktop_pet.py

# 从源视频/图片构建透明连续帧资产包与 manifest.json
python tools/build_frames.py --input raw_clips --output assets/frames --size 320 --fps 16

# 运行自动化单元测试（状态机、工作区避让、manifest 校验、静音状态）
python -m unittest discover -s tests -p "test_*.py" -v

# 校验打包前资产完整性与总体积预算
python tools/verify_assets.py --assets assets --max-mb 40

# 打包 Windows 单文件 .exe（内嵌 assets 目录）
pyinstaller --noconsole --onefile --name "KingCatPet" --add-data "assets;assets" desktop_pet.py