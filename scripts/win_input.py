"""Low-level Windows input and window helpers via ctypes (zero external deps)."""
import ctypes
from ctypes import wintypes
import math
import time

user32 = ctypes.WinDLL("user32", use_last_error=True)

# Enable Per-Monitor V2 DPI awareness so coordinates match physical pixels.
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP = 0x0020, 0x0040
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0002, 0x0004
SW_RESTORE = 9

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


VK_MAP = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "return": 0x0D, "shift": 0x10,
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "pause": 0x13, "capslock": 0x14,
    "esc": 0x1B, "escape": 0x1B, "space": 0x20, "pgup": 0x21, "pageup": 0x21,
    "pgdn": 0x22, "pagedown": 0x22, "end": 0x23, "home": 0x24,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "printscreen": 0x2C,
    "insert": 0x2D, "delete": 0x2E, "del": 0x2E, "win": 0x5B, "lwin": 0x5B,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
    **{chr(c): c for c in range(ord("0"), ord("9") + 1)},
    **{chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)},
}


def _send_inputs(items):
    arr = (INPUT * len(items))(*items)
    user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))


def get_cursor():
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def get_virtual_screen():
    return {
        "x": user32.GetSystemMetrics(76),
        "y": user32.GetSystemMetrics(77),
        "width": user32.GetSystemMetrics(78),
        "height": user32.GetSystemMetrics(79),
    }


def is_esc_pressed():
    return bool(user32.GetAsyncKeyState(0x1B) & 0x8000)


def check_failsafe():
    if is_esc_pressed():
        raise RuntimeError("USER_ABORTED: User pressed Esc to take back control. Stop PC automation immediately.")
    x, y = get_cursor()
    if x <= 2 and y <= 2:
        raise RuntimeError("FAILSAFE_TRIGGERED: cursor is in top-left corner (<=2, <=2).")


def list_windows(filter_text=""):
    fg = user32.GetForegroundWindow()
    results = []
    flt = (filter_text or "").lower().strip()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _enum(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title:
            return True
        if flt and flt not in title.lower():
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        if w <= 1 or h <= 1:
            return True
        results.append({
            "hwnd": int(hwnd),
            "title": title,
            "rect": [rect.left, rect.top, w, h],
            "active": int(hwnd) == int(fg),
            "minimized": bool(user32.IsIconic(hwnd)),
        })
        return True

    user32.EnumWindows(_enum, 0)
    results.sort(key=lambda r: (not r["active"], r["title"].lower()))
    return results


def resolve_window(target):
    if target is None or target == "":
        fg = user32.GetForegroundWindow()
        for w in list_windows():
            if w["hwnd"] == int(fg):
                return w
        return None
    if isinstance(target, int) or (isinstance(target, str) and target.isdigit()):
        hwnd = int(target)
        for w in list_windows():
            if w["hwnd"] == hwnd:
                return w
        return None
    matches = list_windows(str(target))
    return matches[0] if matches else None


def focus_window(target):
    win = resolve_window(target)
    if not win:
        raise ValueError(f"Window not found: {target}")
    hwnd = win["hwnd"]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    # Alt key press/release unlocks SetForegroundWindow on modern Windows.
    _send_inputs([
        INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0x12)),
        INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0x12, dwFlags=KEYEVENTF_KEYUP)),
    ])
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.05)
    return win


def _mouse_click(button="left", double=False):
    down, up = {
        "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
        "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
        "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    }[button]
    seq = [INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dwFlags=down)),
           INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dwFlags=up))]
    _send_inputs(seq)
    if double:
        time.sleep(0.04)
        _send_inputs(seq)


def _type_unicode(text):
    for idx, ch in enumerate(text):
        if idx > 0 and idx % 8 == 0:
            check_failsafe()
        if ch == "\n":
            _send_inputs([
                INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0x0D)),
                INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0x0D, dwFlags=KEYEVENTF_KEYUP)),
            ])
        elif ch == "\t":
            _send_inputs([
                INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0x09)),
                INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0x09, dwFlags=KEYEVENTF_KEYUP)),
            ])
        else:
            raw = ch.encode("utf-16-le")
            pair = []
            for i in range(0, len(raw), 2):
                code = int.from_bytes(raw[i:i + 2], "little")
                pair.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wScan=code, dwFlags=KEYEVENTF_UNICODE)))
                pair.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)))
            _send_inputs(pair)
        time.sleep(0.008)


def _vk(name):
    key = str(name).lower().strip()
    if key not in VK_MAP:
        raise ValueError(f"Unknown key: {name}")
    return VK_MAP[key]


def _smooth_move(tx, ty, duration_s=None, instant=False):
    tx, ty = int(tx), int(ty)
    if instant or (duration_s is not None and duration_s <= 0):
        user32.SetCursorPos(tx, ty)
        return
    sx, sy = get_cursor()
    dist = math.hypot(tx - sx, ty - sy)
    if dist < 3.0:
        user32.SetCursorPos(tx, ty)
        return
    if duration_s is None:
        duration_s = min(0.28, max(0.08, dist / 2800.0))
    steps = max(8, min(40, int(duration_s / 0.008)))
    step_dt = duration_s / steps
    for i in range(1, steps + 1):
        if i % 4 == 0:
            check_failsafe()
        t = i / float(steps)
        e = t * t * (3.0 - 2.0 * t)  # smoothstep ease-in-out
        user32.SetCursorPos(int(round(sx + (tx - sx) * e)), int(round(sy + (ty - sy) * e)))
        time.sleep(step_dt)
    user32.SetCursorPos(tx, ty)


def run_batch(actions):
    done = []
    for idx, act in enumerate(actions):
        check_failsafe()
        kind = str(act.get("action", "")).lower()
        instant = bool(act.get("instant", False))
        dur = act.get("duration_ms")
        dur_s = (float(dur) / 1000.0) if dur is not None else None
        if kind == "move":
            _smooth_move(act["x"], act["y"], duration_s=dur_s, instant=instant)
        elif kind in ("click", "double_click", "right_click"):
            if "x" in act and "y" in act:
                _smooth_move(act["x"], act["y"], duration_s=dur_s, instant=instant)
                time.sleep(0.02)
            btn = "right" if kind == "right_click" else act.get("button", "left")
            _mouse_click(button=btn, double=(kind == "double_click"))
        elif kind == "drag":
            _smooth_move(act["x1"], act["y1"], instant=instant)
            time.sleep(0.03)
            _send_inputs([INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTDOWN))])
            try:
                time.sleep(0.04)
                drag_dur = dur_s if dur_s is not None else min(0.38, max(0.14, math.hypot(int(act["x2"]) - int(act["x1"]), int(act["y2"]) - int(act["y1"])) / 2200.0))
                _smooth_move(act["x2"], act["y2"], duration_s=drag_dur, instant=instant)
                time.sleep(0.04)
            finally:
                _send_inputs([INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTUP))])
        elif kind == "scroll":
            if "x" in act and "y" in act:
                _smooth_move(act["x"], act["y"], duration_s=dur_s, instant=instant)
            delta = int(act.get("delta", -360))
            _send_inputs([INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(mouseData=delta & 0xFFFFFFFF, dwFlags=MOUSEEVENTF_WHEEL))])
        elif kind == "type":
            _type_unicode(str(act.get("text", "")))
        elif kind == "press":
            vk = _vk(act["key"])
            _send_inputs([INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk)),
                          INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, dwFlags=KEYEVENTF_KEYUP))])
        elif kind == "hotkey":
            vks = [_vk(k) for k in act["keys"]]
            seq = [INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=k)) for k in vks]
            seq += [INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=k, dwFlags=KEYEVENTF_KEYUP)) for k in reversed(vks)]
            _send_inputs(seq)
        elif kind == "wait":
            ms = max(0, min(int(act.get("ms", 200)), 5000))
            time.sleep(ms / 1000.0)
        else:
            raise ValueError(f"Unknown action at index {idx}: {kind}")
        done.append(kind)
    return done
