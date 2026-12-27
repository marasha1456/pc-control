# PC Control Plugin for Antigravity

Fast, token-efficient Windows desktop automation plugin with a zero-dependency MCP stdio server.

## Why it is fast and saves token limits

- **UI Automation first, screenshots second**: `pc_inspect_ui` queries Windows UI Automation for a specific window and filters by `query` keywords, returning compact text lines with exact click coordinates `@(cx,cy)` instead of heavy full-screen images.
- **Cropped and compressed screenshots**: `pc_screenshot` crops to a specific `window` or `region`, downscales (`max_width`), compresses to JPEG, and optionally draws a real-screen-coordinate grid (`grid: true`).
- **Batched input**: `pc_batch` executes multi-step mouse and keyboard sequences (including layout-independent Unicode typing) in one tool call.
- **Instant startup**: pure Python stdlib JSON-RPC 2.0 MCP server + native Win32 `ctypes` input.
- **Fail-safe**: move the physical mouse to the top-left corner `(<=2, <=2)` to abort `pc_batch` immediately.
- **Side-edge gradient overlay**: native click-through Win32 glow along left and right screen edges (hidden from screenshots via `WDA_EXCLUDEFROMCAPTURE`) that auto-activates during control and matches your Antigravity theme accent (override via `PC_CONTROL_ACCENT="#RRGGBB"` or `#TOP,#BOTTOM`).

## Requirements

- Windows 10/11
- Python 3.10+

Install lightweight vision dependencies:

```powershell
pip install -r requirements.txt
```

## Installation (Antigravity)

Clone or link this repository into your Antigravity plugins directory:

```powershell
git clone <repo-url> "$env:USERPROFILE\.gemini\config\plugins\pc-control"
```

Then enable **PC Control** in Antigravity Plugins / Customizations if needed.

## MCP Tools

| Tool | Purpose |
| :--- | :--- |
| `pc_list_windows` | List visible windows with `hwnd`, title, rect, active flag |
| `pc_focus_window` | Restore and focus a window by `hwnd` or title substring |
| `pc_inspect_ui` | Query filtered Windows UI Automation elements with exact `@(cx,cy)` |
| `pc_screenshot` | Capture cropped, compressed JPEG screenshot (optional coordinate grid) |
| `pc_batch` | Run a batch of mouse/keyboard/wait actions with fail-safe check |
| `pc_get_cursor` | Get cursor coordinates and virtual desktop bounds |
| `pc_overlay` | Show, hide, or customize the glowing side-edge gradient overlay |
