"""Token-efficient Windows vision: UI Automation tree + cropped/compressed screenshots."""
import base64
from collections import deque
import io
import time

from win_input import get_virtual_screen, resolve_window

INTERACTIVE_TYPES = {
    "ButtonControl", "EditControl", "MenuItemControl", "TabItemControl",
    "HyperlinkControl", "ListItemControl", "CheckBoxControl", "RadioButtonControl",
    "ComboBoxControl", "TreeItemControl", "SliderControl", "DocumentControl",
    "SplitButtonControl", "DataItemControl",
}


def inspect_ui(target=None, query="", max_depth=8, max_items=60, interactive_only=True, timeout_s=2.5):
    try:
        import uiautomation as auto
    except ImportError:
        return {"error": "uiautomation is not installed. Run: pip install uiautomation"}

    win = resolve_window(target)
    if not win:
        return {"error": f"Window not found: {target}"}

    q = (query or "").lower().strip()
    q_terms = q.split() if q else []
    max_depth = max(1, min(int(max_depth), 12))
    max_items = max(1, min(int(max_items), 150))
    deadline = time.monotonic() + timeout_s
    lines = []
    visited = 0
    max_visited = 900

    with auto.UIAutomationInitializerInThread():
        root = auto.ControlFromHandle(win["hwnd"])
        if not root:
            return {"error": f"UI Automation handle unavailable for hwnd={win['hwnd']}"}

        queue = deque([(root, 0)])
        while queue and len(lines) < max_items and visited < max_visited:
            if time.monotonic() > deadline:
                break
            ctrl, depth = queue.popleft()
            visited += 1
            try:
                ctype = ctrl.ControlTypeName or ""
                name = (ctrl.Name or "").strip().replace("\r", " ").replace("\n", " ")
                rect = ctrl.BoundingRectangle
            except Exception:
                continue

            valid_rect = rect and (rect.right - rect.left) > 1 and (rect.bottom - rect.top) > 1
            if valid_rect:
                keep_type = (not interactive_only) or (ctype in INTERACTIVE_TYPES) or bool(q_terms)
                if keep_type and (name or ctype in ("EditControl", "DocumentControl")):
                    short_type = ctype.replace("Control", "")
                    haystack = f"{short_type} {name}".lower()
                    if not q_terms or all(t in haystack for t in q_terms):
                        w, h = rect.right - rect.left, rect.bottom - rect.top
                        cx, cy = rect.left + w // 2, rect.top + h // 2
                        label = name[:70] + ("..." if len(name) > 70 else "")
                        lines.append(f"[{len(lines)}] {short_type} \"{label}\" @({cx},{cy}) [{rect.left},{rect.top},{w},{h}]")

            if depth < max_depth:
                try:
                    for child in ctrl.GetChildren():
                        queue.append((child, depth + 1))
                except Exception:
                    pass

    return {
        "window": win,
        "count": len(lines),
        "visited": visited,
        "truncated": visited >= max_visited or time.monotonic() > deadline or len(lines) >= max_items,
        "elements": "\n".join(lines) if lines else "(no matching UI elements found)",
    }


def _draw_grid(img, orig_x, orig_y, scale):
    from PIL import ImageDraw
    draw = ImageDraw.Draw(img)
    w, h = img.size
    step = max(80, min(160, w // 6))
    for px in range(step, w, step):
        real_x = int(orig_x + px * scale)
        draw.line([(px, 0), (px, h)], fill=(255, 60, 60), width=1)
        draw.rectangle([px + 2, 2, px + 44, 15], fill=(0, 0, 0))
        draw.text((px + 4, 3), str(real_x), fill=(255, 255, 0))
    for py in range(step, h, step):
        real_y = int(orig_y + py * scale)
        draw.line([(0, py), (w, py)], fill=(255, 60, 60), width=1)
        draw.rectangle([2, py + 2, 44, py + 15], fill=(0, 0, 0))
        draw.text((4, py + 3), str(real_y), fill=(255, 255, 0))
    return img


def capture_screenshot(window=None, region=None, max_width=1024, quality=65, grid=False):
    try:
        import mss
        from PIL import Image
    except ImportError:
        return {"error": "mss and Pillow are required. Run: pip install mss Pillow"}

    vscr = get_virtual_screen()
    vx1, vy1 = vscr["x"], vscr["y"]
    vx2, vy2 = vx1 + vscr["width"], vy1 + vscr["height"]

    with mss.mss() as sct:
        if region and len(region) == 4:
            rx, ry, rw, rh = [int(v) for v in region]
            x1, y1 = max(vx1, rx), max(vy1, ry)
            x2, y2 = min(vx2, rx + rw), min(vy2, ry + rh)
            mon = {"left": x1, "top": y1, "width": max(1, x2 - x1), "height": max(1, y2 - y1)}
        elif window is not None and window != "":
            win = resolve_window(window)
            if not win:
                return {"error": f"Window not found: {window}"}
            if win.get("minimized"):
                return {"error": f"Window is minimized: {win['title']}. Call pc_focus_window first."}
            rx, ry, rw, rh = win["rect"]
            x1, y1 = max(vx1, rx), max(vy1, ry)
            x2, y2 = min(vx2, rx + rw), min(vy2, ry + rh)
            mon = {"left": x1, "top": y1, "width": max(1, x2 - x1), "height": max(1, y2 - y1)}
        else:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]

        shot = sct.grab(mon)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    orig_w, orig_h = img.size
    max_width = max(256, min(int(max_width), 1920))
    scale = 1.0
    if orig_w > max_width:
        scale = orig_w / float(max_width)
        new_h = max(1, int(round(orig_h / scale)))
        img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)

    if grid:
        img = _draw_grid(img, mon["left"], mon["top"], scale)

    buf = io.BytesIO()
    q = max(25, min(int(quality), 90))
    img.save(buf, format="JPEG", quality=q, optimize=True)
    raw = buf.getvalue()
    return {
        "origin": [mon["left"], mon["top"]],
        "orig_size": [orig_w, orig_h],
        "sent_size": [img.size[0], img.size[1]],
        "scale": round(scale, 4),
        "kb": round(len(raw) / 1024.0, 1),
        "mime": "image/jpeg",
        "data_b64": base64.b64encode(raw).decode("ascii"),
    }
