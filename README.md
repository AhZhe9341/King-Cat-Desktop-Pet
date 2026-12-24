# 👑 King Cat Desktop Pet（国王小猫桌宠）

一只安静、鲜活、零打扰的 **2D 手绘水粉分件骨骼** Windows 桌面宠物——平时静静蜷在任务栏或软件窗口顶边陪你写代码、看文档，摸头会眯眼呼噜，丢鱼干和毛线球会一路小跑去玩，全屏看剧或打游戏时自动隐身静音。

## 核心特点

- **2D 分件骨骼实时动画**：13 个透明手绘水粉分件实时驱动——四肢按真实猫步四拍独立迈步、久坐自然收腿坐下、每 3–5 秒眨眼、眼珠高光与脑袋柔顺追踪光标、2.5D 丝滑转身、拎起时四肢与披风随惯性晃荡、落地皇冠弹性回弹。
- **自然自主微动作**：醒来舒展伸懒腰、落地甩头抖毛、闲坐偶尔舔爪理毛、随本地昼夜作息犯困蜷卧打盹（头顶轻飘 `z Z`）。
- **克制顺手的互动**：
  - 鼠标轻抚头背触发眯眼呼噜声与小暖心；轻点抬起粉肉垫挥拍；
  - 右键 **「🐟 投喂小鱼干」** 看它跑去咔嚓啃食；
  - 右键 **「🧶 丢毛线球」** 撞墙反弹、滚动自转、追着拍飞；
  - 左键拎起可停靠在任意非最大化软件窗口顶边。
- **专注友好 & 轻量省电**：
  - 支持 **全屏应用自动躲避静音** 与 **鼠标穿透（仅观察模式）**；
  - 待机自动降至 25 Hz、骨骼部件按 HiDPI 预缓存、无后台截屏开销；
  - 全套资产仅约 **0.87 MB**，自动记忆尺寸、位置、静音与开机自启设置。

## 快速开始

### 方式一：直接下载 `.exe`（推荐）
前往本仓库右侧的 **[Releases](../../releases)** 页面下载最新的 `KingCatPet.exe`，无需安装 Python，双击即可运行。

### 方式二：从源码运行（Windows / Python 3.10+）

```powershell
git clone https://github.com/AhZhe9341/King-Cat-Desktop-Pet.git
cd King-Cat-Desktop-Pet
pip install -r requirements.txt
python desktop_pet.py
```

## 本地打包独立单文件 `.exe`

```powershell
pip install -r requirements.txt pyinstaller
python build_exe.py
```

打包产物位于 `dist\KingCatPet.exe`（已内嵌 `assets/king_cat.ico` 图标与全部资源，可直接复制到桌面双击运行）。如需冷启动更快的目录版，运行 `python build_exe.py --onedir`。

## 运行单元测试

```powershell
pip install -r requirements-dev.txt
python -m unittest discover -s tests -p "test_*.py" -v
```

## 项目结构

```text
├── desktop_pet.py          # 主窗口入口与事件协调
├── build_exe.py            # PyInstaller 单文件打包脚本
├── assets/
│   ├── king_cat.ico        # 多分辨率应用与托盘图标
│   ├── parts/              # 13 个水粉骨骼透明分件 (.webp)
│   ├── frames/sleep/       # 蜷卧呼吸打盹帧
│   ├── props/              # 小鱼干贴图
│   └── audio/              # 呼噜、啃食与轻哼微音效 (.wav)
├── core/                   # 骨骼运动学、行为状态机、物理、音频、设置、Win32 窗口追踪
├── ui/                     # PyQt6 骨骼渲染器、叠加层管理、右键托盘菜单
├── tools/                  # 绿幕分件切割、音效合成与资产校验工具
├── tests/                  # 单元测试套件
└── .github/workflows/      # CI 测试与 Windows .exe 自动发布流水线
```

## License

[MIT](LICENSE)
