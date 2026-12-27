---
name: pc-control
description: Fast, token-efficient Windows desktop automation (UI tree inspection, cropped screenshots with optional coordinate grid, batched mouse and keyboard input). Use when the user asks to control desktop apps, click UI elements, type text into Windows apps, or inspect what is on screen.
---

# PC Control (Token-Efficient Windows Automation)

Use the `pc-control` MCP server tools in a strict **text-first, crop-second, batch-always** workflow so desktop tasks run fast without burning context limits.

## Workflow

1. **Locate the target window first**: call `pc_list_windows` (with `filter` if you know the app name).
2. **Focus if needed**: call `pc_focus_window(target)` before interacting with a background or minimized window.
3. **Read only what you need (UI Automation)**: call `pc_inspect_ui(target=..., query="...")`.
   - Pass `query` with 1-2 keywords matching what the user asked for (button label, field name, tab).
   - Returned elements look like: `[0] Button "Save" @(450,820) [410,805,80,30]`. Click directly at `@(450,820)` without taking any screenshot.
4. **Screenshot only as fallback or for visual tasks**: call `pc_screenshot`.
   - Always pass `window` or `region: [x, y, w, h]` so only the relevant area is analyzed.
   - Keep `max_width: 800..1024` and `quality: 60..70`.
   - Pass `grid: true` when you need to click visual targets accurately; grid labels show **real screen coordinates** directly.
5. **Batch input actions & prefer visible cursor clicks**: combine clicks, typing, hotkeys, and short waits into a single `pc_batch` call. Prefer clicking real UI targets (buttons, tabs, input fields, send icons) with the smooth cursor instead of blind keyboard shortcuts whenever the control is visible in `pc_inspect_ui` or `pc_screenshot`.

## `pc_batch` action schemas

- `{"action": "move", "x": 400, "y": 300}`
- `{"action": "click", "x": 400, "y": 300}` (optional `"button": "left"|"right"|"middle"`)
- `{"action": "double_click", "x": 400, "y": 300}`
- `{"action": "right_click", "x": 400, "y": 300}`
- `{"action": "drag", "x1": 100, "y1": 100, "x2": 300, "y2": 300}`
- `{"action": "scroll", "x": 400, "y": 300, "delta": -360}` (negative = scroll down, positive = up)
- `{"action": "type", "text": "Привет, мир!\n"}` (Unicode-safe, layout-independent)
- `{"action": "press", "key": "enter"}` (`enter`, `tab`, `esc`, `backspace`, `del`, `up`, `down`, `left`, `right`, `f1`-`f12`, etc.)
- `{"action": "hotkey", "keys": ["ctrl", "a"]}`
- `{"action": "wait", "ms": 300}` (capped at 5000 ms)

## Visual indicator

- The 3-sided edge gradient and top Esc banner activate automatically during `pc_list_windows`, `pc_focus_window`, `pc_inspect_ui`, `pc_screenshot`, and `pc_batch` (with a 45s safety TTL so it never flickers off while thinking), and are excluded from screen capture (`WDA_EXCLUDEFROMCAPTURE`).
- **Always call `pc_overlay(action="hide")` as your final PC tool call** when you finish controlling the desktop so the user clearly sees control has ended.
- Use `pc_overlay(action="show"|"hide"|"status", color?, color2?, width?, duration?)` if the user asks to toggle or recolor the overlay.

## Safety

- **Esc abort & fail-safe**: pressing `Esc` or moving the physical mouse cursor to the top-left corner `(x <= 2, y <= 2)` aborts control immediately (`USER_ABORTED` / `FAILSAFE_TRIGGERED`). Stop immediately if either occurs.
- Never type blindly into a freshly opened app (e.g., Notepad, browser) before verifying what tab/file is currently open via `pc_inspect_ui` or a cropped `pc_screenshot`.
- Confirm with the user before destructive actions (deleting files, sending messages, purchases, system settings).
