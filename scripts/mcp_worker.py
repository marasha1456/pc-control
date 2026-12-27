"""Lightweight zero-dependency MCP stdio server for token-efficient Windows PC control."""
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from win_input import focus_window, get_cursor, get_virtual_screen, list_windows, run_batch
from win_overlay import get_overlay
from win_vision import capture_screenshot, inspect_ui

SERVER_INFO = {"name": "pc-control", "version": "0.1.0"}

TOOLS = [
    {
        "name": "pc_list_windows",
        "description": "List visible Windows desktop windows with hwnd, title, rect [x,y,w,h], and active flag. Cheap text call; use first before UI inspection or screenshots.",
        "inputSchema": {
            "type": "object",
            "properties": {"filter": {"type": "string", "description": "Optional case-insensitive title substring."}},
        },
    },
    {
        "name": "pc_focus_window",
        "description": "Bring a window to foreground (and restore if minimized) by hwnd or title substring.",
        "inputSchema": {
            "type": "object",
            "properties": {"target": {"type": "string", "description": "Window hwnd or title substring."}},
            "required": ["target"],
        },
    },
    {
        "name": "pc_inspect_ui",
        "description": "Read compact Windows UI Automation elements (buttons, inputs, tabs, links) and their exact click coordinates @(cx,cy) for a window. Use query to return ONLY elements relevant to the user's request.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Window hwnd or title substring. Omit for active window."},
                "query": {"type": "string", "description": "Space-separated keywords to filter matching controls only."},
                "max_depth": {"type": "integer", "default": 8, "description": "Tree traversal depth (1-12)."},
                "max_items": {"type": "integer", "default": 60, "description": "Max matching elements to return (1-150)."},
                "interactive_only": {"type": "boolean", "default": True, "description": "Filter to clickable/editable controls."},
            },
        },
    },
    {
        "name": "pc_screenshot",
        "description": "Capture a compressed JPEG screenshot of a specific window or region [x,y,w,h] (avoid full screen unless necessary). Set grid=true to overlay real screen coordinates.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "window": {"type": "string", "description": "Window hwnd or title substring to crop to."},
                "region": {
                    "type": "array", "items": {"type": "integer"}, "minItems": 4, "maxItems": 4,
                    "description": "Exact screen crop [x, y, width, height]. Overrides window.",
                },
                "max_width": {"type": "integer", "default": 1024, "description": "Max output width in pixels (256-1920)."},
                "quality": {"type": "integer", "default": 65, "description": "JPEG quality (25-90)."},
                "grid": {"type": "boolean", "default": False, "description": "Overlay real screen coordinate grid."},
            },
        },
    },
    {
        "name": "pc_batch",
        "description": "Execute a sequence of mouse/keyboard actions in one call to minimize turns. Stops immediately if cursor is in top-left corner (<=2,<=2) fail-safe.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "actions": {
                    "type": "array",
                    "description": "List of action objects: {action: move|click|double_click|right_click|drag|scroll|type|press|hotkey|wait, ...}",
                    "items": {"type": "object"},
                }
            },
            "required": ["actions"],
        },
    },
    {
        "name": "pc_get_cursor",
        "description": "Return current cursor [x, y] and virtual desktop bounds.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "pc_overlay",
        "description": "Control the glowing side-edge gradient overlay (uses Antigravity theme accent by default, click-through, hidden from screenshots).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["show", "hide", "status"], "default": "show"},
                "color": {"type": "string", "description": "Optional top hex accent color, e.g. #4E8CFF."},
                "color2": {"type": "string", "description": "Optional bottom hex accent color."},
                "width": {"type": "integer", "description": "Edge glow width in pixels (16-200)."},
                "duration": {"type": "number", "description": "Auto-hide after N seconds (omit to stay visible until hide)."},
            },
        },
    },
]


def _text(txt):
    return {"content": [{"type": "text", "text": txt}]}


def _handle_tool(name, args):
    args = args or {}
    if name == "pc_list_windows":
        get_overlay().pulse(45.0)
        wins = list_windows(args.get("filter", ""))
        lines = [
            f"{'*' if w['active'] else ' '} [{w['hwnd']}] \"{w['title']}\" rect={w['rect']}{' [minimized]' if w.get('minimized') else ''}"
            for w in wins
        ]
        return _text("\n".join(lines) if lines else "(no matching windows)")

    if name == "pc_focus_window":
        get_overlay().check_aborted()
        get_overlay().pulse(45.0)
        win = focus_window(args["target"])
        return _text(f"Focused [{win['hwnd']}] \"{win['title']}\" rect={win['rect']}")

    if name == "pc_inspect_ui":
        get_overlay().check_aborted()
        get_overlay().pulse(45.0)
        res = inspect_ui(
            target=args.get("target"),
            query=args.get("query", ""),
            max_depth=args.get("max_depth", 8),
            max_items=args.get("max_items", 60),
            interactive_only=args.get("interactive_only", True),
        )
        if "error" in res:
            return {"content": [{"type": "text", "text": res["error"]}], "isError": True}
        win = res["window"]
        hdr = f"Window [{win['hwnd']}] \"{win['title']}\" rect={win['rect']} | found={res['count']} visited={res['visited']} truncated={res['truncated']}"
        return _text(f"{hdr}\n{res['elements']}")

    if name == "pc_screenshot":
        get_overlay().check_aborted()
        get_overlay().pulse(45.0)
        res = capture_screenshot(
            window=args.get("window"),
            region=args.get("region"),
            max_width=args.get("max_width", 1024),
            quality=args.get("quality", 65),
            grid=bool(args.get("grid", False)),
        )
        if "error" in res:
            return {"content": [{"type": "text", "text": res["error"]}], "isError": True}
        meta = (f"origin={res['origin']} orig_size={res['orig_size']} sent_size={res['sent_size']} "
                f"scale={res['scale']} size={res['kb']}KB | screen_xy = origin + img_xy * scale")
        return {
            "content": [
                {"type": "text", "text": meta},
                {"type": "image", "data": res["data_b64"], "mimeType": res["mime"]},
            ]
        }

    if name == "pc_batch":
        get_overlay().check_aborted()
        get_overlay().pulse(45.0)
        done = run_batch(args.get("actions", []))
        x, y = get_cursor()
        return _text(f"Executed {len(done)} actions: {', '.join(done)} | cursor=({x},{y})")

    if name == "pc_get_cursor":
        x, y = get_cursor()
        return _text(json.dumps({"cursor": [x, y], "virtual_screen": get_virtual_screen()}))

    if name == "pc_overlay":
        ov = get_overlay()
        if any(k in args for k in ("color", "color2", "width")):
            ov.configure(color=args.get("color"), color2=args.get("color2"), width=args.get("width"))
        act = str(args.get("action", "show")).lower()
        if act == "show":
            ov.show(duration=args.get("duration"))
        elif act == "hide":
            ov.hide()
        return _text(json.dumps(ov.status()))

    return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}


def _send(obj):
    data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def main():
    for raw in sys.stdin.buffer:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line.decode("utf-8"))
        except Exception:
            continue
        req_id = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params") or {}

        if req_id is None:
            continue  # JSON-RPC notification, no reply

        try:
            if method == "initialize":
                proto = params.get("protocolVersion", "2024-11-05")
                result = {"protocolVersion": proto, "capabilities": {"tools": {}}, "serverInfo": SERVER_INFO}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = _handle_tool(params.get("name", ""), params.get("arguments"))
            else:
                _send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})
                continue
            _send({"jsonrpc": "2.0", "id": req_id, "result": result})
        except Exception as exc:
            if method == "tools/call":
                _send({"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True}})
            else:
                _send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(exc)}})


if __name__ == "__main__":
    main()
