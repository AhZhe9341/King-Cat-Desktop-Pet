from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import asdict, dataclass
import json
import os
import sys
from typing import Callable, MutableMapping, Optional, Tuple


ERROR_ALREADY_EXISTS = 183
AUTOSTART_VALUE_NAME = "KingCatPet"
AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def default_settings_path() -> str:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return os.path.join(appdata, "KingCatPet", "settings.json")
    return os.path.join(os.path.expanduser("~"), ".king_cat_pet_settings.json")


@dataclass
class PetSettings:
    display_size: int = 180
    muted: bool = False
    window_perch_enabled: bool = True
    click_through: bool = False
    auto_hide_fullscreen: bool = True
    last_x: Optional[int] = None
    last_y: Optional[int] = None


def _parse_opt_int(val) -> Optional[int]:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(round(float(val)))
    except Exception:
        return None


def load_settings(path: Optional[str] = None) -> PetSettings:
    target = path or default_settings_path()
    defaults = PetSettings()
    if not target or not os.path.exists(target):
        return defaults
    try:
        with open(target, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return defaults
        size = int(raw.get("display_size", defaults.display_size))
        if size < 96 or size > 320:
            size = defaults.display_size
        return PetSettings(
            display_size=size,
            muted=bool(raw.get("muted", defaults.muted)),
            window_perch_enabled=bool(raw.get("window_perch_enabled", defaults.window_perch_enabled)),
            click_through=bool(raw.get("click_through", defaults.click_through)),
            auto_hide_fullscreen=bool(raw.get("auto_hide_fullscreen", defaults.auto_hide_fullscreen)),
            last_x=_parse_opt_int(raw.get("last_x")),
            last_y=_parse_opt_int(raw.get("last_y")),
        )
    except Exception:
        return defaults


def save_settings(settings: PetSettings, path: Optional[str] = None) -> bool:
    target = path or default_settings_path()
    try:
        parent = os.path.dirname(target)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp_path = target + ".tmp"
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(asdict(settings), f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, target)
        return True
    except Exception:
        return False


def build_autostart_command(
    frozen: Optional[bool] = None,
    executable: Optional[str] = None,
    script_path: Optional[str] = None,
) -> str:
    """Build a console-free Windows Run command for either dev pythonw.exe or frozen .exe."""
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
    exe = executable or sys.executable
    if is_frozen:
        return f'"{exe}"'
    if exe.lower().endswith("python.exe"):
        exe = exe[:-10] + "pythonw.exe"
    script = script_path or os.path.abspath(sys.argv[0])
    return f'"{exe}" "{script}"'


def get_autostart_enabled(
    value_name: str = AUTOSTART_VALUE_NAME,
    _store: Optional[MutableMapping[str, str]] = None,
) -> bool:
    if _store is not None:
        return value_name in _store
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return bool(val)
    except Exception:
        return False


def set_autostart_enabled(
    enabled: bool,
    command: Optional[str] = None,
    value_name: str = AUTOSTART_VALUE_NAME,
    _store: Optional[MutableMapping[str, str]] = None,
) -> bool:
    cmd = command or build_autostart_command()
    if _store is not None:
        if enabled:
            _store[value_name] = cmd
        else:
            _store.pop(value_name, None)
        return True
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, value_name)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


def clamp_restored_position(
    last_x: int,
    last_y: int,
    win_w: int,
    win_h: int,
    avail_left: int,
    avail_top: int,
    avail_right: int,
    avail_bottom: int,
) -> Tuple[float, float]:
    """Clamp a saved window position strictly inside the current available screen area."""
    max_x = max(float(avail_left), float(avail_right - win_w))
    max_y = max(float(avail_top), float(avail_bottom - win_h))
    return min(max(float(last_x), float(avail_left)), max_x), min(max(float(last_y), float(avail_top)), max_y)


def choose_fish_drop_x(
    cat_cx: float,
    min_cx: float,
    max_cx: float,
    distance: float = 200.0,
) -> float:
    """Pick an inviting, reachable X coordinate along the current walking surface for a dried fish treat."""
    lo = min(float(min_cx), float(max_cx))
    hi = max(float(min_cx), float(max_cx))
    if hi - lo < 8.0:
        return (lo + hi) * 0.5
    room_left, room_right = float(cat_cx) - lo, hi - float(cat_cx)
    step = max(48.0, float(distance))
    if room_left >= room_right:
        target = float(cat_cx) - min(step, max(48.0, room_left * 0.72))
    else:
        target = float(cat_cx) + min(step, max(48.0, room_right * 0.72))
    return min(max(target, lo), hi)


class SingleInstanceGuard:
    """Prevent accidental duplicate pet processes on Windows using a 64-bit-safe named Win32 mutex."""

    def __init__(
        self,
        name: str = "Local\\KingCatPet_SingleInstance_v2",
        _win32_creator: Optional[Callable[[str], Tuple[int, int]]] = None,
        _win32_closer: Optional[Callable[[int], None]] = None,
    ) -> None:
        self.name = name
        self._handle: int = 0
        self._creator = _win32_creator
        self._closer = _win32_closer

    def acquire(self) -> bool:
        if self._creator is not None:
            handle, last_err = self._creator(self.name)
            self._handle = int(handle or 0)
            if last_err == ERROR_ALREADY_EXISTS:
                self.release()
                return False
            return self._handle != 0

        if sys.platform != "win32":
            return True

        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            ctypes.set_last_error(0)
            handle = kernel32.CreateMutexW(None, False, self.name)
            last_err = ctypes.get_last_error()
            if not handle:
                return True
            self._handle = int(handle)
            if last_err == ERROR_ALREADY_EXISTS:
                self.release()
                return False
            return True
        except Exception:
            return True

    def release(self) -> None:
        if not self._handle:
            return
        h = self._handle
        self._handle = 0
        if self._closer is not None:
            self._closer(h)
            return
        if sys.platform == "win32":
            try:
                k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                k32.CloseHandle.argtypes = [wintypes.HANDLE]
                k32.CloseHandle.restype = wintypes.BOOL
                k32.CloseHandle(wintypes.HANDLE(h))
            except Exception:
                pass
