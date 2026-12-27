"""Native Win32 layered edge-gradient overlay (click-through, hidden from screenshots)."""
import atexit
import colorsys
import ctypes
from ctypes import wintypes
import glob
import json
import math
import os
import re
import threading
import time

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
SW_SHOWNOACTIVATE = 4
SW_HIDE = 0
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
WDA_EXCLUDEFROMCAPTURE = 0x00000011
DIB_RGB_COLORS = 0
PM_REMOVE = 0x0001
HWND_TOPMOST = ctypes.c_void_p(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010

DEFAULT_ACCENT = "#4E8CFF"  # Antigravity default blue accent

LANG_ID_MAP = {
    0x19: "ru", 0x09: "en", 0x22: "uk", 0x07: "de", 0x0C: "fr",
    0x0A: "es", 0x04: "zh", 0x11: "ja", 0x12: "ko", 0x16: "pt",
}

BANNER_TEXTS = {
    "ru": "Компьютером управляет Antigravity  •  Нажмите Esc, чтобы забрать доступ",
    "en": "Antigravity is controlling your PC  •  Press Esc to take back control",
    "uk": "Комп'ютером керує Antigravity  •  Натисніть Esc, щоб забрати доступ",
    "de": "Antigravity steuert deinen PC  •  Drücke Esc, um die Kontrolle zu übernehmen",
    "fr": "Antigravity contrôle votre PC  •  Appuyez sur Échap pour reprendre le contrôle",
    "es": "Antigravity está controlando tu PC  •  Pulsa Esc para retomar el control",
    "zh": "Antigravity 正在控制你的电脑  •  按 Esc 收回控制权",
    "ja": "Antigravity がPCを操作中  •  Escキーで操作を取り戻す",
    "ko": "Antigravity가 PC를 제어 중  •  Esc를 눌러 제어권 되찾기",
    "pt": "Antigravity está controlando seu PC  •  Pressione Esc para retomar o controle",
}


def detect_ui_language():
    env_lang = os.environ.get("PC_CONTROL_LANG", "").strip().lower()[:2]
    if env_lang in BANNER_TEXTS:
        return env_lang
    try:
        lang_id = kernel32.GetUserDefaultUILanguage()
        primary = lang_id & 0x3FF
        if primary in LANG_ID_MAP:
            return LANG_ID_MAP[primary]
    except Exception:
        pass
    return "en"


def _build_banner_bgra(c1, c2, text):
    """Render a crisp rounded glass pill banner (2x supersampled) as premultiplied BGRA."""
    from PIL import Image, ImageDraw, ImageFont

    font_size = 15
    font_path = None
    for cand in ("seguisb.ttf", "segoeui.ttf", "arial.ttf"):
        p = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", cand)
        if os.path.exists(p):
            font_path = p
            break

    scale = 2
    font = ImageFont.truetype(font_path, font_size * scale) if font_path else ImageFont.load_default()
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bbox = tmp.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    pad_x, pad_y, dot_gap = 22 * scale, 11 * scale, 18 * scale
    w2 = tw + pad_x * 2 + dot_gap
    h2 = max(38 * scale, th + pad_y * 2)
    img = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    radius = h2 // 2
    draw.rounded_rectangle([2, 2, w2 - 3, h2 - 3], radius=radius, fill=(16, 18, 26, 226), outline=(*c1, 210), width=3)
    # Glowing status dot on the left
    dot_r = 5 * scale
    dot_cx = pad_x + dot_r
    dot_cy = h2 // 2
    draw.ellipse([dot_cx - dot_r - 3, dot_cy - dot_r - 3, dot_cx + dot_r + 3, dot_cy + dot_r + 3], fill=(*c1, 90))
    draw.ellipse([dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r], fill=(*c1, 255))

    tx = pad_x + dot_gap
    ty = (h2 - th) // 2 - bbox[1]
    draw.text((tx, ty), text, font=font, fill=(244, 247, 255, 255))

    w, h = w2 // scale, h2 // scale
    img = img.resize((w, h), Image.Resampling.LANCZOS)
    raw = img.tobytes("raw", "RGBA")
    out = bytearray(len(raw))
    for i in range(0, len(raw), 4):
        r, g, b, a = raw[i], raw[i + 1], raw[i + 2], raw[i + 3]
        f = a / 255.0
        out[i] = int(b * f)
        out[i + 1] = int(g * f)
        out[i + 2] = int(r * f)
        out[i + 3] = a
    return w, h, bytes(out)


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", wintypes.BYTE), ("BlendFlags", wintypes.BYTE),
                ("SourceConstantAlpha", wintypes.BYTE), ("AlphaFormat", wintypes.BYTE)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_longlong, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON),
    ]


user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_longlong
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BITMAPINFO), wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
user32.UpdateLayeredWindow.argtypes = [
    wintypes.HWND, wintypes.HDC, ctypes.POINTER(POINT), ctypes.POINTER(SIZE),
    wintypes.HDC, ctypes.POINTER(POINT), wintypes.COLORREF, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD,
]


def _parse_hex(color):
    s = (color or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) >= 6 and re.fullmatch(r"[0-9a-fA-F]{6,8}", s):
        return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    return None


def _shift_hue(rgb, deg=26.0):
    r, g, b = [c / 255.0 for c in rgb]
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    h = (h + deg / 360.0) % 1.0
    s = min(1.0, max(0.55, s * 1.08))
    v = min(1.0, max(0.75, v * 1.05))
    nr, ng, nb = colorsys.hsv_to_rgb(h, s, v)
    return int(nr * 255), int(ng * 255), int(nb * 255)


def _strip_jsonc(text):
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r",\s*([}\]])", r"\1", text)


def detect_antigravity_accent():
    """Resolve accent colors: env override -> installed Antigravity theme plugin -> default."""
    env_c = os.environ.get("PC_CONTROL_ACCENT", "").strip()
    if env_c:
        parts = [p.strip() for p in env_c.split(",") if p.strip()]
        c1 = _parse_hex(parts[0])
        if c1:
            c2 = _parse_hex(parts[1]) if len(parts) > 1 else None
            return c1, (c2 or _shift_hue(c1))

    plugins_root = os.path.join(os.path.expanduser("~"), ".gemini", "config", "plugins")
    for path in sorted(glob.glob(os.path.join(plugins_root, "*", "themes", "*.json"))):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.loads(_strip_jsonc(f.read()))
            seeds = data.get("seeds") or {}
            c1 = _parse_hex(seeds.get("primary"))
            if c1:
                c2 = _parse_hex(seeds.get("homeGlow")) or _parse_hex(seeds.get("link")) or _shift_hue(c1)
                return c1, c2
        except Exception:
            continue

    c1 = _parse_hex(DEFAULT_ACCENT)
    return c1, _shift_hue(c1, 28.0)


def _build_edge_bgra(width, height, c_top, c_bot, side="left"):
    """Build premultiplied BGRA bytes for a smooth edge glow (left, right, or top)."""
    buf = bytearray(width * height * 4)
    if side == "top":
        # Top strip: width = screen_w, height = edge_w; taper corners so top blends seamlessly with left/right.
        y_alpha = []
        for y in range(height):
            t = y / float(max(1, height - 1))
            a = 215.0 * ((1.0 - t) ** 2.6)
            if y < 2:
                a = min(245.0, a + 55.0)
            y_alpha.append(a)
        for y, base_a in enumerate(y_alpha):
            if base_a < 1.0:
                continue
            row_off = y * width * 4
            for x in range(width):
                corner = 1.0
                if x < height:
                    corner = x / float(max(1, height))
                elif x >= width - height:
                    corner = (width - 1 - x) / float(max(1, height))
                a = int(max(0, min(255, base_a * corner)))
                if a == 0:
                    continue
                # Subtle horizontal shimmer from c_top at corners to blended c_bot at center.
                tx = 1.0 - abs(2.0 * (x / float(max(1, width - 1))) - 1.0)
                r = c_top[0] + (c_bot[0] - c_top[0]) * (tx * 0.55)
                g = c_top[1] + (c_bot[1] - c_top[1]) * (tx * 0.55)
                b = c_top[2] + (c_bot[2] - c_top[2]) * (tx * 0.55)
                f = a / 255.0
                off = row_off + x * 4
                buf[off] = int(b * f)
                buf[off + 1] = int(g * f)
                buf[off + 2] = int(r * f)
                buf[off + 3] = a
        return bytes(buf)

    # Left / right vertical strips.
    x_alpha = []
    for x in range(width):
        dist = x if side == "left" else (width - 1 - x)
        t = dist / float(max(1, width - 1))
        a = 215.0 * ((1.0 - t) ** 2.6)
        if dist < 2:
            a = min(245.0, a + 55.0)
        x_alpha.append(int(max(0, min(255, a))))

    for y in range(height):
        ty = y / float(max(1, height - 1))
        r = c_top[0] + (c_bot[0] - c_top[0]) * ty
        g = c_top[1] + (c_bot[1] - c_top[1]) * ty
        b = c_top[2] + (c_bot[2] - c_top[2]) * ty
        row_off = y * width * 4
        for x, a in enumerate(x_alpha):
            if a == 0:
                continue
            f = a / 255.0
            off = row_off + x * 4
            buf[off] = int(b * f)
            buf[off + 1] = int(g * f)
            buf[off + 2] = int(r * f)
            buf[off + 3] = a
    return bytes(buf)


class EdgeOverlay:
    def __init__(self):
        self._lock = threading.Lock()
        self._thread = None
        self._running = False
        self._visible_until = 0.0
        self._aborted_until = 0.0
        self._pinned = False
        self._width = 64
        self._lang = detect_ui_language()
        self._c1, self._c2 = detect_antigravity_accent()
        self._dirty = True
        self._hwnds = []
        self._wndproc = None
        atexit.register(self.stop)

    def _ensure_thread(self):
        if self._thread and self._thread.is_alive():
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="pc-control-overlay", daemon=True)
        self._thread.start()

    def configure(self, color=None, color2=None, width=None):
        with self._lock:
            if color:
                parsed = _parse_hex(color)
                if not parsed:
                    raise ValueError(f"Invalid hex color: {color}")
                self._c1 = parsed
                self._c2 = _parse_hex(color2) if color2 else _shift_hue(parsed)
                self._dirty = True
            elif color2:
                parsed2 = _parse_hex(color2)
                if not parsed2:
                    raise ValueError(f"Invalid hex color2: {color2}")
                self._c2 = parsed2
                self._dirty = True
            if width is not None:
                self._width = max(16, min(int(width), 200))
                self._dirty = True

    def pulse(self, ttl=4.0):
        with self._lock:
            self._visible_until = max(self._visible_until, time.monotonic() + float(ttl))
        self._ensure_thread()

    def show(self, duration=None):
        with self._lock:
            if duration is not None and float(duration) > 0:
                self._pinned = False
                self._visible_until = time.monotonic() + float(duration)
            else:
                self._pinned = True
        self._ensure_thread()

    def hide(self):
        with self._lock:
            self._pinned = False
            self._visible_until = 0.0

    def stop(self):
        self._running = False

    def check_aborted(self):
        with self._lock:
            if time.monotonic() < self._aborted_until:
                self._aborted_until = 0.0
                raise RuntimeError("USER_ABORTED: User pressed Esc to take back control. Stop PC automation immediately.")

    def status(self):
        with self._lock:
            now = time.monotonic()
            active = self._pinned or now < self._visible_until
            return {
                "active": active,
                "pinned": self._pinned,
                "width": self._width,
                "lang": self._lang,
                "color": "#{:02X}{:02X}{:02X}".format(*self._c1),
                "color2": "#{:02X}{:02X}{:02X}".format(*self._c2),
            }

    def _create_windows(self):
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = f"PCControlEdgeOverlay_{os.getpid()}"
        self._wndproc = WNDPROC(lambda h, m, w, l: user32.DefWindowProcW(h, m, w, l))
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        ex = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        hwnds = []
        for _ in range(4):
            hwnd = user32.CreateWindowExW(ex, cls_name, None, WS_POPUP, 0, 0, 1, 1, None, None, hinst, None)
            if hwnd:
                user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
                hwnds.append(hwnd)
        return hwnds

    def _make_dib(self, width, height, bgra):
        scr_dc = user32.GetDC(None)
        mem_dc = gdi32.CreateCompatibleDC(scr_dc)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(scr_dc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
        old = gdi32.SelectObject(mem_dc, hbmp)
        ctypes.memmove(bits.value, bgra, len(bgra))
        user32.ReleaseDC(None, scr_dc)
        return mem_dc, hbmp, old

    def _free_dib(self, dib):
        if not dib:
            return
        mem_dc, hbmp, old = dib
        gdi32.SelectObject(mem_dc, old)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(mem_dc)

    def _loop(self):
        hwnds = self._create_windows()
        if len(hwnds) != 4:
            return
        dibs = [None, None, None, None]
        banner_sz = (1, 1)
        cur_alpha = 0.0
        shown = False
        last_topmost = 0.0
        msg = wintypes.MSG()
        scr_w = user32.GetSystemMetrics(0)
        scr_h = user32.GetSystemMetrics(1)
        w = self._width

        try:
            while self._running:
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))

                with self._lock:
                    dirty = self._dirty
                    self._dirty = False
                    c1, c2, w, lang = self._c1, self._c2, self._width, self._lang
                    want = self._pinned or (time.monotonic() < self._visible_until)
                    if want and (user32.GetAsyncKeyState(0x1B) & 0x8000):
                        self._pinned = False
                        self._visible_until = 0.0
                        self._aborted_until = time.monotonic() + 8.0
                        want = False
                        cur_alpha = 0.0

                if dirty or dibs[0] is None:
                    scr_w = user32.GetSystemMetrics(0)
                    scr_h = user32.GetSystemMetrics(1)
                    specs = [("left", w, scr_h), ("right", w, scr_h), ("top", scr_w, w)]
                    for i, (side, bw, bh) in enumerate(specs):
                        self._free_dib(dibs[i])
                        dibs[i] = self._make_dib(bw, bh, _build_edge_bgra(bw, bh, c1, c2, side))
                    self._free_dib(dibs[3])
                    txt = BANNER_TEXTS.get(lang, BANNER_TEXTS["en"])
                    try:
                        bw, bh, bgra = _build_banner_bgra(c1, c2, txt)
                        banner_sz = (bw, bh)
                        dibs[3] = self._make_dib(bw, bh, bgra)
                    except Exception:
                        dibs[3] = None

                # Smooth fade-in / breathing glow / fade-out
                if want:
                    breath = 205.0 + 45.0 * math.sin(time.monotonic() * 2.6)
                    cur_alpha = min(breath, cur_alpha + 28.0) if cur_alpha < breath - 28.0 else breath
                else:
                    cur_alpha = max(0.0, cur_alpha - 24.0)

                if cur_alpha > 1.0:
                    now_t = time.monotonic()
                    if not shown:
                        for h in hwnds:
                            user32.ShowWindow(h, SW_SHOWNOACTIVATE)
                        shown = True
                        last_topmost = 0.0
                    if now_t - last_topmost >= 0.5:
                        for h in hwnds:
                            user32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
                        last_topmost = now_t
                    scr_dc = user32.GetDC(None)
                    blend = BLENDFUNCTION(AC_SRC_OVER, 0, int(cur_alpha), AC_SRC_ALPHA)
                    banner_alpha = min(255, int(cur_alpha * 1.15))
                    blend_banner = BLENDFUNCTION(AC_SRC_OVER, 0, banner_alpha, AC_SRC_ALPHA)
                    pt_src = POINT(0, 0)
                    layouts = [(0, 0, w, scr_h), (max(0, scr_w - w), 0, w, scr_h), (0, 0, scr_w, w)]
                    for i, (px, py, bw, bh) in enumerate(layouts):
                        pt_dst = POINT(px, py)
                        sz = SIZE(bw, bh)
                        user32.UpdateLayeredWindow(
                            hwnds[i], scr_dc, ctypes.byref(pt_dst), ctypes.byref(sz),
                            dibs[i][0], ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA,
                        )
                    if dibs[3] is not None:
                        bw, bh = banner_sz
                        pt_dst = POINT(max(0, (scr_w - bw) // 2), 14)
                        sz = SIZE(bw, bh)
                        user32.UpdateLayeredWindow(
                            hwnds[3], scr_dc, ctypes.byref(pt_dst), ctypes.byref(sz),
                            dibs[3][0], ctypes.byref(pt_src), 0, ctypes.byref(blend_banner), ULW_ALPHA,
                        )
                    user32.ReleaseDC(None, scr_dc)
                elif shown:
                    for h in hwnds:
                        user32.ShowWindow(h, SW_HIDE)
                    shown = False

                time.sleep(0.045 if (want or cur_alpha > 0.0) else 0.15)
        finally:
            for d in dibs:
                self._free_dib(d)
            for h in hwnds:
                user32.DestroyWindow(h)


_OVERLAY = EdgeOverlay()


def get_overlay():
    return _OVERLAY
