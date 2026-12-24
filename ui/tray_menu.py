from __future__ import annotations

from typing import Callable

from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import QMenu


def build_pet_menu(
    *,
    mood_summary: str,
    is_sleeping: bool,
    yarn_active: bool,
    click_through: bool,
    auto_hide_fullscreen: bool,
    autostart_enabled: bool,
    muted: bool,
    window_perch_enabled: bool,
    display_size: int,
    is_visible: bool,
    on_feed: Callable[[], None],
    on_toggle_yarn: Callable[[], None],
    on_toggle_sleep: Callable[[], None],
    on_toggle_click_through: Callable[[], None],
    on_toggle_mute: Callable[[], None],
    on_toggle_perch: Callable[[], None],
    on_toggle_fullscreen_hide: Callable[[], None],
    on_toggle_autostart: Callable[[], None],
    on_set_size: Callable[[int], None],
    on_return_corner: Callable[[], None],
    on_toggle_visibility: Callable[[], None],
    on_quit: Callable[[], None],
) -> QMenu:
    """Build a crisp, uncluttered context menu for King Cat."""
    menu = QMenu()

    status_act = QAction(f"👑 {mood_summary}", menu)
    status_act.setEnabled(False)
    menu.addAction(status_act)
    menu.addSeparator()

    feed_act = QAction("🐟 投喂小鱼干", menu)
    feed_act.triggered.connect(on_feed)
    menu.addAction(feed_act)

    yarn_act = QAction("🧶 收起毛线球" if yarn_active else "🧶 丢毛线球", menu)
    yarn_act.triggered.connect(on_toggle_yarn)
    menu.addAction(yarn_act)

    sleep_act = QAction("☀️ 唤醒小猫" if is_sleeping else "😴 哄它打盹", menu)
    sleep_act.triggered.connect(on_toggle_sleep)
    menu.addAction(sleep_act)

    menu.addSeparator()

    for label, checked, callback in (
        ("🖱️ 鼠标穿透 (仅观察)", click_through, on_toggle_click_through),
        ("🔇 静音", muted, on_toggle_mute),
    ):
        act = QAction(label, menu)
        act.setCheckable(True)
        act.setChecked(checked)
        act.triggered.connect(callback)
        menu.addAction(act)

    size_menu = menu.addMenu("📏 尺寸")
    size_group = QActionGroup(size_menu)
    size_group.setExclusive(True)
    for label, px in (("小巧 (144px)", 144), ("标准 (180px)", 180), ("大号 (224px)", 224)):
        act = QAction(label, size_menu)
        act.setCheckable(True)
        act.setChecked(display_size == px)
        act.triggered.connect(lambda _checked=False, s=px: on_set_size(s))
        size_group.addAction(act)
        size_menu.addAction(act)

    prefs_menu = menu.addMenu("⚙️ 设置")
    for label, checked, callback in (
        ("窗口顶边停靠", window_perch_enabled, on_toggle_perch),
        ("全屏自动躲避静音", auto_hide_fullscreen, on_toggle_fullscreen_hide),
        ("开机自动启动", autostart_enabled, on_toggle_autostart),
    ):
        act = QAction(label, prefs_menu)
        act.setCheckable(True)
        act.setChecked(checked)
        act.triggered.connect(callback)
        prefs_menu.addAction(act)

    prefs_menu.addSeparator()
    home_act = QAction("回到右下角任务栏", prefs_menu)
    home_act.triggered.connect(on_return_corner)
    prefs_menu.addAction(home_act)

    vis_act = QAction("隐藏小猫" if is_visible else "显示小猫", prefs_menu)
    vis_act.triggered.connect(on_toggle_visibility)
    prefs_menu.addAction(vis_act)

    menu.addSeparator()

    quit_act = QAction("退出", menu)
    quit_act.triggered.connect(on_quit)
    menu.addAction(quit_act)

    return menu
