from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import sys
from typing import List, Optional, Tuple

from core.behavior import RectBox, is_in_central_workspace


@dataclass(frozen=True)
class WindowSurface:
    """Logical-coordinate top-level window rectangle eligible for perching."""
    hwnd: int
    left: float
    top: float
    right: float
    bottom: float
    title: str = ""

    @property
    def width(self) -> float:
        return max(0.0, self.right - self.left)

    @property
    def height(self) -> float:
        return max(0.0, self.bottom - self.top)


def physical_rect_to_logical(
    hwnd: int,
    rect: Tuple[int, int, int, int],
    dpr: float = 1.0,
    title: str = "",
) -> WindowSurface:
    scale = float(dpr) if dpr and dpr > 0.0 else 1.0
    l, t, r, b = rect
    return WindowSurface(
        hwnd=int(hwnd),
        left=l / scale,
        top=t / scale,
        right=r / scale,
        bottom=b / scale,
        title=title,
    )


def compute_perch_walk_bounds(
    surface: WindowSurface,
    cat_width: float,
    margin: float = 12.0,
) -> Tuple[float, float]:
    """Return widget top-left (min_x, max_x) so cat center stays inside [left+margin, right-margin]."""
    half = cat_width * 0.5
    min_center = surface.left + max(margin, cat_width * 0.28)
    max_center = surface.right - max(margin, cat_width * 0.28)
    if max_center < min_center:
        mid = (surface.left + surface.right) * 0.5
        return mid - half, mid - half
    return min_center - half, max_center - half


def select_perch_surface(
    cat_center_x: float,
    cat_foot_y: float,
    cat_width: float,
    surfaces: List[WindowSurface],
    snap_distance: float = 26.0,
    screen_box: Optional[RectBox] = None,
    avoid_central: bool = False,
) -> Optional[WindowSurface]:
    """Select the frontmost visible window top edge beneath/near the cat's paws."""
    min_span = max(120.0, cat_width * 0.72)
    edge_pad = cat_width * 0.22

    for surf in surfaces:
        if surf.width < min_span or surf.height < 60.0:
            continue
        if not (surf.left + edge_pad <= cat_center_x <= surf.right - edge_pad):
            continue
        # Cat foot is just above or slightly overlapping the window top edge
        dy = surf.top - cat_foot_y
        if -14.0 <= dy <= snap_distance:
            if avoid_central and screen_box is not None:
                if is_in_central_workspace(cat_center_x, surf.top, screen_box):
                    continue
            return surf
    return None


def is_fullscreen_rect(rect: RectBox, full_screen: RectBox) -> bool:
    """Return True if a foreground window covers practically the entire physical screen (video/game/PPT)."""
    if full_screen.width <= 0.0 or full_screen.height <= 0.0:
        return False
    return (
        rect.left <= full_screen.left + 12.0
        and rect.top <= full_screen.top + 12.0
        and rect.width >= full_screen.width * 0.985
        and rect.height >= full_screen.height * 0.985
    )


GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020


def compute_click_through_ex_style(ex_style: int, enabled: bool) -> int:
    """Set or clear Win32 WS_EX_TRANSPARENT while preserving all other extended styles."""
    return (int(ex_style) | WS_EX_TRANSPARENT) if enabled else (int(ex_style) & ~WS_EX_TRANSPARENT)


_IGNORED_CLASSES = frozenset({
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow",
    "ApplicationManager_DesktopShellWindow",
    "ForegroundStaging",
    "TaskListThumbnailWnd",
})


class Win32WindowTracker:
    """Windows DWM-aware top-level window scanner (safe no-op on non-Windows platforms)."""

    def __init__(self) -> None:
        self._is_win = sys.platform == "win32"
        self._user32 = None
        self._dwmapi = None
        if self._is_win:
            try:
                self._user32 = ctypes.WinDLL("user32", use_last_error=True)
                self._dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
                self._user32.GetForegroundWindow.argtypes = []
                self._user32.GetForegroundWindow.restype = wintypes.HWND
                self._user32.IsWindow.argtypes = [wintypes.HWND]
                self._user32.IsWindow.restype = wintypes.BOOL
                self._user32.IsWindowVisible.argtypes = [wintypes.HWND]
                self._user32.IsWindowVisible.restype = wintypes.BOOL
                self._user32.IsIconic.argtypes = [wintypes.HWND]
                self._user32.IsIconic.restype = wintypes.BOOL
                self._user32.IsZoomed.argtypes = [wintypes.HWND]
                self._user32.IsZoomed.restype = wintypes.BOOL
                self._user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
                self._user32.GetWindowRect.restype = wintypes.BOOL
                self._user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
                self._user32.GetWindowLongW.restype = wintypes.LONG
                self._user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
                self._user32.SetWindowLongW.restype = wintypes.LONG
                self._user32.SetWindowPos.argtypes = [
                    wintypes.HWND, wintypes.HWND,
                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT,
                ]
                self._user32.SetWindowPos.restype = wintypes.BOOL
                self._user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
                self._user32.GetClassNameW.restype = ctypes.c_int
                self._user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
                self._user32.GetWindowTextLengthW.restype = ctypes.c_int
                self._user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
                self._user32.GetWindowTextW.restype = ctypes.c_int
                self._dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD]
                self._dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
            except Exception:
                self._is_win = False

    def _is_cloaked(self, hwnd: int) -> bool:
        if not self._dwmapi:
            return False
        cloaked = wintypes.DWORD(0)
        DWMWA_CLOAKED = 14
        try:
            hr = self._dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(hwnd),
                wintypes.DWORD(DWMWA_CLOAKED),
                ctypes.byref(cloaked),
                ctypes.sizeof(cloaked),
            )
            return hr == 0 and cloaked.value != 0
        except Exception:
            return False

    def _get_physical_rect(self, hwnd: int) -> Optional[Tuple[int, int, int, int]]:
        rect = wintypes.RECT()
        DWMWA_EXTENDED_FRAME_BOUNDS = 9
        if self._dwmapi:
            try:
                hr = self._dwmapi.DwmGetWindowAttribute(
                    wintypes.HWND(hwnd),
                    wintypes.DWORD(DWMWA_EXTENDED_FRAME_BOUNDS),
                    ctypes.byref(rect),
                    ctypes.sizeof(rect),
                )
                if hr == 0 and rect.right > rect.left and rect.bottom > rect.top:
                    return (rect.left, rect.top, rect.right, rect.bottom)
            except Exception:
                pass
        if self._user32 and self._user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
            if rect.right > rect.left and rect.bottom > rect.top:
                return (rect.left, rect.top, rect.right, rect.bottom)
        return None

    def _get_window_class(self, hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(128)
        if self._user32:
            self._user32.GetClassNameW(wintypes.HWND(hwnd), buf, 128)
        return buf.value

    def _get_window_title(self, hwnd: int) -> str:
        if not self._user32:
            return ""
        length = self._user32.GetWindowTextLengthW(wintypes.HWND(hwnd))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(min(length + 1, 256))
        self._user32.GetWindowTextW(wintypes.HWND(hwnd), buf, len(buf))
        return buf.value

    def _is_eligible_hwnd(self, hwnd: int, own_hwnd: int) -> bool:
        if not self._user32 or hwnd == own_hwnd or hwnd == 0:
            return False
        if not self._user32.IsWindow(wintypes.HWND(hwnd)):
            return False
        if not self._user32.IsWindowVisible(wintypes.HWND(hwnd)):
            return False
        if self._user32.IsIconic(wintypes.HWND(hwnd)):
            return False
        # Skip maximized windows so the cat never perches across top of full-screen IDE/browser
        if self._user32.IsZoomed(wintypes.HWND(hwnd)):
            return False
        if self._is_cloaked(hwnd):
            return False
        cls_name = self._get_window_class(hwnd)
        if cls_name in _IGNORED_CLASSES:
            return False
        # Skip tool/overlay windows (WS_EX_TOOLWINDOW = 0x00000080)
        GWL_EXSTYLE = -20
        WS_EX_TOOLWINDOW = 0x00000080
        ex_style = self._user32.GetWindowLongW(wintypes.HWND(hwnd), GWL_EXSTYLE)
        if ex_style & WS_EX_TOOLWINDOW:
            return False
        return True

    def get_surface_by_hwnd(
        self,
        hwnd: int,
        own_hwnd: int = 0,
        dpr: float = 1.0,
    ) -> Optional[WindowSurface]:
        if not self._is_win or not self._is_eligible_hwnd(hwnd, own_hwnd):
            return None
        rect = self._get_physical_rect(hwnd)
        if rect is None:
            return None
        title = self._get_window_title(hwnd)
        return physical_rect_to_logical(hwnd, rect, dpr=dpr, title=title)

    def list_visible_surfaces(
        self,
        own_hwnd: int = 0,
        dpr: float = 1.0,
        screen_box: Optional[RectBox] = None,
    ) -> List[WindowSurface]:
        """Enumerate non-maximized visible windows in front-to-back Z-order."""
        if not self._is_win or not self._user32:
            return []

        results: List[WindowSurface] = []
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _callback(hwnd: int, _lparam: int) -> bool:
            if not self._is_eligible_hwnd(hwnd, own_hwnd):
                return True
            rect = self._get_physical_rect(hwnd)
            if rect is None:
                return True
            title = self._get_window_title(hwnd)
            if not title:
                return True
            surf = physical_rect_to_logical(hwnd, rect, dpr=dpr, title=title)
            if surf.width < 160.0 or surf.height < 80.0:
                return True
            if screen_box is not None:
                # Skip borderless fullscreen windows covering >= 95% of the screen
                if surf.width >= screen_box.width * 0.95 and surf.height >= screen_box.height * 0.95:
                    return True
                # Skip windows whose top bar is above the visible screen
                if surf.top < screen_box.top + 28.0:
                    return True
            results.append(surf)
            return True

        try:
            self._user32.EnumWindows(WNDENUMPROC(_callback), 0)
        except Exception:
            return []
        return results

    def is_fullscreen_app_active(
        self,
        own_hwnd: int = 0,
        dpr: float = 1.0,
        full_screen: Optional[RectBox] = None,
    ) -> bool:
        """Return True when a fullscreen game, video, or presentation is active on Windows."""
        if not self._is_win or not self._user32:
            return False

        # 1. Fast Shell API check: QUNS_BUSY(2), QUNS_RUNNING_D3D_FULL_SCREEN(3), QUNS_PRESENTATION_MODE(4)
        try:
            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
            shell32.SHQueryUserNotificationState.restype = ctypes.c_long
            state = ctypes.c_int(0)
            if shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0:
                if state.value in (2, 3, 4):
                    return True
        except Exception:
            pass

        # 2. Foreground window borderless-fullscreen check (e.g. YouTube/Bilibili F11 or browser fullscreen)
        if full_screen is None:
            return False
        try:
            fg_hwnd = self._user32.GetForegroundWindow()
            fg = int(fg_hwnd or 0)
            if fg == 0 or fg == own_hwnd:
                return False
            cls_name = self._get_window_class(fg)
            if cls_name in _IGNORED_CLASSES:
                return False
            rect = self._get_physical_rect(fg)
            if rect is None:
                return False
            surf = physical_rect_to_logical(fg, rect, dpr=dpr)
            return is_fullscreen_rect(RectBox(surf.left, surf.top, surf.width, surf.height), full_screen)
        except Exception:
            return False

    def set_click_through(self, hwnd: int, enabled: bool) -> bool:
        """Toggle native Win32 WS_EX_TRANSPARENT cleanly without recreating the Qt window."""
        if not self._is_win or not self._user32 or not hwnd:
            return False
        try:
            h = wintypes.HWND(int(hwnd))
            cur = int(self._user32.GetWindowLongW(h, GWL_EXSTYLE))
            nxt = compute_click_through_ex_style(cur, bool(enabled))
            if nxt != cur:
                self._user32.SetWindowLongW(h, GWL_EXSTYLE, nxt)
                self._user32.SetWindowPos(
                    h, wintypes.HWND(0), 0, 0, 0, 0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
                )
            return True
        except Exception:
            return False
