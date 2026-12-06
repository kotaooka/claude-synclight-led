<div align="center">

<h1>claude-synclight-led</h1>

<p><b>Show the status of <a href="https://claude.com/claude-code">Claude Code</a> on a Robobloq <a href="https://quiklight.robobloq.com/sync-lights">SyncLight</a> LED strip (e.g. a monitor backlight).</b></p>

<p>
<a href="https://kotaooka.github.io/claude-synclight-led/en/"><b>Project page</b></a> ·
<a href="#install"><b>Install</b></a> ·
<a href="#how-it-works"><b>How it works</b></a> ·
<a href="README.md"><b>日本語</b></a>
</p>

<p>
<a href="https://github.com/kotaooka/claude-synclight-led/releases/latest"><img src="https://img.shields.io/github/v/release/kotaooka/claude-synclight-led?style=flat&color=E8833A" alt="Release"></a>
<a href="https://github.com/kotaooka/claude-synclight-led/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/kotaooka/claude-synclight-led/ci.yml?branch=main&style=flat&label=ci" alt="ci"></a>
<img src="https://img.shields.io/badge/Windows-USB%20HID-E8833A?style=flat" alt="Windows USB HID">
<a href="LICENSE"><img src="https://img.shields.io/github/license/kotaooka/claude-synclight-led?style=flat&color=E8833A" alt="License"></a>
</p>

<p>
<img src="docs/led-states.en.svg" width="720" alt="Illustration of a monitor backlight: orange breathing while working, yellow blinking while waiting for permission, and green for 3 minutes when done">
</p>

</div>

| Claude Code status | LED |
|---|---|
| Working (prompt sent / tools running) | 🟠 Orange, slowly breathing |
| Waiting for permission | 🟡 Blinking yellow |
| Response finished (also when interrupted with Esc) | 🟢 Green (for 3 minutes) |
| Idle (session open) | 🔵 Dim blue |
| No sessions | Off |

With several sessions running, the strip shows the highest-priority state: **waiting > working > done > idle**, so a session asking for permission is never hidden.

## How it works

```mermaid
flowchart TB
    CC["Claude Code<br>(sessions on this PC)"] -->|hooks| H["claude_hook.py<br>only writes state"]
    H --> S[("sessions/*.json<br>state per session")]
    H -.->|starts if needed| D
    S --> D["synclight_daemon.py<br>daemon"]
    T[("transcript")] -->|Esc interrupts| D
    D -->|USB HID| L["LED strip"]
    D -.->|takeover: quit while working, relaunch after| SL["SyncLight app"]
```

- **Hook** (`claude_hook.py`): only writes each session's state to a file, so it is fast (~0.1 s per call).
- **Daemon** (`synclight_daemon.py`): merges all session states and drives the LEDs. The hook starts it on demand and it exits by itself when no sessions remain.

## Requirements

- Windows 10 / 11
- Python 3.8+ (no extra packages; it calls the Windows HID API through `ctypes`). The settings window uses tkinter, which python.org Python includes by default
- A SyncLight light connected over USB HID (VID `1A86` / PID `FE07`)

## Install

```bash
git clone https://github.com/kotaooka/claude-synclight-led.git
cd claude-synclight-led
python install.py --takeover
```

- Files are copied to `~/.claude/synclight/`, the settings window is added to the Start menu (Claude SyncLight 設定), and hooks are added to `~/.claude/settings.json` (the settings from before the first install are kept as `settings.json.bak` and never overwritten).
- Hooks use the full path of the Python that ran the installer, so they work even if `python` is not on PATH.
- Applies to every Claude Code session on the PC (CLI, desktop app Code tab, IDE extensions), starting with newly opened sessions.
- Cloud sessions (e.g. the claude.ai/code cloud environment) are not supported, since they cannot reach this PC's USB.
- To update, `git pull` and run `python install.py` again. `python install.py --version` shows your version; see [Releases](https://github.com/kotaooka/claude-synclight-led/releases) for what changed in each one.

Uninstall:

```bash
python install.py --uninstall
```

## Living with the SyncLight app

The SyncLight app and this tool both drive the strip, so there are two modes:

| Mode | Behavior |
|---|---|
| `--takeover` (recommended) | Quits SyncLight when Claude starts working, and relaunches it in the tray (back to screen sync) as soon as the green "done" display ends |
| `--no-takeover` (default) | Pauses the LED display while SyncLight is running and warns at session start |

## Configuration

Open the settings window from **Claude SyncLight 設定** in the Start menu (or run `python ~/.claude/synclight/synclight_settings.py`).

<p align="center"><img src="docs/settings.png" width="300" alt="The dark settings window, with boxes for the current state, the Claude link, night hours, state colors, other options and the version"></p>

 The window is in Japanese. It lets you turn the Claude link on or off, set night hours, and change the state colors, how long green stays on, the number of LEDs and the automatic switching with the SyncLight app. Press 保存 (Save) and changes apply within 5 seconds (if a Claude session exists but the background process has stopped, saving starts it).

- With the **Claude link off**, this tool stops driving the LEDs and leaves them to the SyncLight app (relaunching it if `--takeover` closed it).
- With **night hours** on, the LEDs stay dark during that time (e.g. 23:00–07:00; ranges past midnight work), even for permission prompts. With `--takeover`, the SyncLight app is closed too so the strip goes fully dark, and relaunched when night hours end. If start and end are the same, nothing is turned off.
  - The background process only runs while a Claude session exists, so if night starts with no session at all, the SyncLight app can't be closed.
- 初期の色に戻す (Reset colors) puts the four colors back to the defaults (applied when you save).
- The バージョン (Version) box in the settings window tells you when a newer version is out (checked when the window opens and when you press 更新を確かめる). It only tells you; update with `git pull` and `python install.py`.

Settings are saved to `~/.claude/synclight/config.json`. Editing that file directly also takes effect within 5 seconds.

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | Turn the Claude link on or off |
| `night` | `{"enabled": false, "start": "23:00", "end": "07:00"}` | Night hours with the LEDs off (`HH:MM`, PC local time) |
| `lamps` | `54` | Number of LEDs |
| `takeover` | `false` | Automatic switching described above |
| `done_seconds` | `180` | How long to show green after a response |
| `colors` | | RGB for `working` / `waiting` / `done` / `idle` |
| `debug` | `false` | When `true`, logs each hook call with a timestamp to `hook.log` |

## Manual use

```bash
python synclight_led.py "#ff00ff"   # any color (while the daemon is not running)
python examples/rainbow.py          # rainbow demo
```

The daemon logs to `~/.claude/synclight/daemon.log`.

## Development

```bash
python -m unittest discover -s tests
```

The tests never touch the LEDs, your real settings or SyncLight. The illustration at the top is generated by `python docs/make_figures.py` (using the default colors). The [project page](https://kotaooka.github.io/claude-synclight-led/en/) is generated from the `docs/_page.html` template by `python docs/make_pages.py`, which writes the Japanese and English pages (the text lives in `make_pages.py`). With `--og` it also re-renders the social share images (`docs/og.*.png`) from `docs/_og.html` using Edge or Chrome. GitHub Actions runs them on Windows (Python 3.8 and the latest) for every PR, along with a secrets/personal-data leak check. The version lives only in `VERSION` in `slcommon.py`; merging a PR that raises it into main creates the tag and the Release automatically.

## Protocol

Uses the section-lighting command found by observing SyncLight's traffic:

```
"RB" | length | seq | 0x86 | [first LED, R, G, B, last LED] × n | checksum (sum of all bytes % 256)
```

Each HID write is prefixed with report ID `0x00` and split into 64-byte chunks. LED numbers start at 1.

## Notes

- Unofficial tool, not affiliated with Robobloq.
- Tested only with one 54-LED monitor backlight ([product used](https://ja.aliexpress.com/item/1005009023785106.html)).
- Use at your own risk.
- The only network access is the update check in the settings window. It asks the GitHub API (`api.github.com/repos/kotaooka/claude-synclight-led/releases/latest`) for the latest version. No settings or Claude state are sent (GitHub sees your IP address and a User-Agent with the version number).

## License

MIT
