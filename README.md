# PC Control Plugin for Antigravity

English | [Русский (Russian)](README.ru.md)

Fast, token-efficient Windows desktop automation plugin for Antigravity with a lightweight zero-dependency MCP stdio server and a native side-edge gradient overlay.

## Features

- **UI Automation first, screenshots second**: `pc_inspect_ui` queries Windows UI Automation for a target window and filters by `query` keywords, returning compact text lines with exact `@(cx,cy)` click coordinates instead of heavy full-screen images.
- **Cropped and compressed screenshots**: `pc_screenshot` crops to a specific `window` or `region`, downscales (`max_width`), compresses to JPEG, and optionally draws a real-screen-coordinate grid (`grid: true`).
- **Batched input**: `pc_batch` runs multi-step mouse and keyboard actions (with layout-independent Unicode typing) in a single tool call.
- **3-sided gradient overlay and status banner**: native click-through Win32 glow on the top, left, and right edges of the screen with a localized top status pill (`WDA_EXCLUDEFROMCAPTURE` keeps it invisible to screenshots). Automatically matches your Antigravity theme accent.
- **Fail-safe**: press `Esc` or move the physical mouse to the top-left corner `(<=2, <=2)` to abort `pc_batch` immediately.

## Installation Guide

### Prerequisites

- Windows 10 or Windows 11
- Python 3.10+ (available in `PATH` as `python`)
- Git

### Step 1. Clone into the Antigravity plugins folder

Open PowerShell and run:

```powershell
git clone https://github.com/marasha1456/pc-control.git "$env:USERPROFILE\.gemini\config\plugins\pc-control"
```

### Step 2. Install Python dependencies

```powershell
cd "$env:USERPROFILE\.gemini\config\plugins\pc-control"
pip install -r requirements.txt
```

This installs only three lightweight packages: `mss`, `Pillow`, and `uiautomation`.

### Step 3. Enable the plugin in Antigravity

1. Open Antigravity and go to **Plugins** (Customizations).
2. Find **PC Control** and make sure it is enabled.
3. If it does not appear immediately, restart Antigravity once so the UI refreshes its plugin cache.

### Step 4. Customize the side-edge gradient (optional)

By default, the overlay reads `seeds.primary` from any installed Antigravity theme plugin (`~/.gemini/config/plugins/*/themes/*.json`), or falls back to the default Antigravity accent (`#4E8CFF`).

To force a custom color (or a two-color top/bottom gradient), edit `mcp_config.json` and add `PC_CONTROL_ACCENT` under `env`:

```json
"env": {
  "PYTHONUNBUFFERED": "1",
  "PYTHONUTF8": "1",
  "PC_CONTROL_ACCENT": "#4E8CFF,#7C5CFF"
}
```

### Step 5. Verify it works

Ask Antigravity:
- `"List my open windows"`
- `"Open Notepad and type Hello world"`
- `"Show the side gradient overlay for 5 seconds"`

To stop automated input at any time, slam your mouse cursor into the top-left corner of the screen `(0, 0)`.

## MCP Tools

| Tool | Purpose |
| :--- | :--- |
| `pc_list_windows` | List visible windows with `hwnd`, title, rect, active and minimized flags |
| `pc_focus_window` | Restore and focus a window by `hwnd` or title substring |
| `pc_inspect_ui` | Query filtered Windows UI Automation elements with exact `@(cx,cy)` |
| `pc_screenshot` | Capture cropped, compressed JPEG screenshot (optional coordinate grid) |
| `pc_batch` | Run a batch of mouse/keyboard/wait actions with fail-safe check |
| `pc_get_cursor` | Get cursor coordinates and virtual desktop bounds |
| `pc_overlay` | Show, hide, or customize the glowing side-edge gradient overlay |

## Authors

- [@marasha1456](https://github.com/marasha1456)
- [Google Antigravity](https://github.com/google-antigravity) / [Google Gemini](https://github.com/google-gemini)
