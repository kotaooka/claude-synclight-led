"""README のイラスト（LED の見え方）を作る。

  python docs/make_figures.py

docs/led-states.ja.svg と docs/led-states.en.svg を書き出す。色は slcommon.py の既定の色を使う。
動きは SVG の中の CSS で描き、動きを減らす設定（prefers-reduced-motion）では止める。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import slcommon as C  # noqa: E402

W, H = 960, 360
PANEL = W // 3

LABELS = {
    "ja": {
        "title": "Claude Code の状態に合わせて光るモニターの背面ライト",
        "desc": "作業中はオレンジがゆっくり明滅し、許可待ちは黄色が点滅し、応答が終わると緑が 3 分間点灯する。",
        "states": [("作業中", "オレンジがゆっくり明滅"), ("許可待ち", "黄色が点滅"), ("完了", "緑が 3 分間点灯")],
    },
    "en": {
        "title": "A monitor backlight that follows Claude Code's status",
        "desc": "Orange breathes while working, yellow blinks while waiting for permission, and green stays on for 3 minutes when done.",
        "states": [("Working", "orange, breathing"), ("Needs permission", "yellow, blinking"), ("Done", "green for 3 minutes")],
    },
}

FONT = "'Segoe UI', 'Yu Gothic UI', 'Hiragino Sans', 'Noto Sans JP', system-ui, sans-serif"


def rgb(c):
    return "#%02x%02x%02x" % tuple(c)


def screen_working(x, y):
    """ターミナルの行が並ぶ画面。"""
    rows = [(0, 70), (0, 104), (10, 82), (10, 58), (0, 92)]
    out = []
    for i, (indent, w) in enumerate(rows):
        out.append(f'<rect x="{x + 14 + indent}" y="{y + 14 + i * 14}" width="{w}" height="6" rx="3" '
                   f'fill="#3a4150"/>')
    out.append(f'<rect class="caret" x="{x + 14}" y="{y + 14 + 5 * 14}" width="8" height="8" rx="1" fill="#9aa3b2"/>')
    return "".join(out)


def screen_waiting(x, y, color):
    """許可を求めるダイアログが出ている画面。"""
    return (f'<rect x="{x + 14}" y="{y + 14}" width="80" height="6" rx="3" fill="#3a4150"/>'
            f'<rect x="{x + 30}" y="{y + 32}" width="140" height="62" rx="8" fill="#1d222b" stroke="{color}" stroke-width="2"/>'
            f'<rect x="{x + 44}" y="{y + 44}" width="96" height="6" rx="3" fill="#5a6372"/>'
            f'<rect x="{x + 44}" y="{y + 56}" width="70" height="6" rx="3" fill="#5a6372"/>'
            f'<rect x="{x + 44}" y="{y + 72}" width="46" height="14" rx="7" fill="{color}"/>'
            f'<rect x="{x + 98}" y="{y + 72}" width="46" height="14" rx="7" fill="#3a4150"/>')


def screen_done(x, y, color):
    """チェックマークの画面。"""
    cx, cy = x + 100, y + 60
    return (f'<circle cx="{cx}" cy="{cy}" r="26" fill="none" stroke="{color}" stroke-width="4"/>'
            f'<path d="M{cx - 12} {cy + 1} l8 8 l16 -18" fill="none" stroke="{color}" stroke-width="5" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')


def panel(i, kind, color, label, sub):
    ox = i * PANEL
    mx, my, mw, mh = ox + 60, 64, 200, 128   # モニター
    glow = (f'<g class="{kind}">'
            f'<ellipse cx="{mx + mw / 2}" cy="{my + mh / 2}" rx="150" ry="110" fill="{color}" opacity="0.35" filter="url(#wide)"/>'
            f'<rect x="{mx - 10}" y="{my - 10}" width="{mw + 20}" height="{mh + 20}" rx="14" fill="{color}" filter="url(#near)"/>'
            f'</g>')
    stand = (f'<path d="M{mx + mw / 2 - 16} {my + mh} h32 l8 34 h-48 z" fill="#2a2e36"/>'
             f'<rect x="{mx + mw / 2 - 46}" y="{my + mh + 32}" width="92" height="8" rx="4" fill="#2a2e36"/>')  # 机（y=232）に載る
    monitor = (f'<rect x="{mx}" y="{my}" width="{mw}" height="{mh}" rx="10" fill="#22262e"/>'
               f'<rect x="{mx + 6}" y="{my + 6}" width="{mw - 12}" height="{mh - 12}" rx="6" fill="#0c0e12"/>')
    if kind == "breathe":
        screen = screen_working(mx, my)
    elif kind == "blink":
        screen = screen_waiting(mx, my, color)
    else:
        screen = screen_done(mx, my, color)
    text = (f'<text x="{ox + PANEL / 2}" y="282" text-anchor="middle" font-family="{FONT}" font-size="30" '
            f'font-weight="600" fill="#eef1f5">{label}</text>'
            f'<text x="{ox + PANEL / 2}" y="316" text-anchor="middle" font-family="{FONT}" font-size="21" '
            f'fill="#9aa3b2">{sub}</text>'
            f'<circle cx="{ox + PANEL / 2}" cy="340" r="5" fill="{color}"/>')
    return glow + stand + monitor + screen + text


def build(lang):
    L = LABELS[lang]
    colors = C.DEFAULT_CONFIG["colors"]
    kinds = [("breathe", rgb(colors["working"])), ("blink", rgb(colors["waiting"])), ("steady", rgb(colors["done"]))]
    panels = "".join(panel(i, kind, color, *L["states"][i]) for i, (kind, color) in enumerate(kinds))
    desk = f'<rect x="0" y="232" width="{W}" height="2" fill="#262a31"/>'
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t d">
<title id="t">{L["title"]}</title>
<desc id="d">{L["desc"]}</desc>
<style>
  .breathe {{ animation: breathe 2.4s ease-in-out infinite alternate; }}
  .blink {{ animation: blink 0.9s step-end infinite; }}
  .caret {{ animation: blink 1.1s step-end infinite; }}
  @keyframes breathe {{ from {{ opacity: 0.3; }} to {{ opacity: 1; }} }}
  @keyframes blink {{ 0% {{ opacity: 1; }} 61% {{ opacity: 0.06; }} }}
  @media (prefers-reduced-motion: reduce) {{ .breathe, .blink, .caret {{ animation: none; }} }}
</style>
<defs>
  <linearGradient id="wall" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#171a20"/><stop offset="1" stop-color="#0d0f13"/>
  </linearGradient>
  <filter id="near" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="14"/></filter>
  <filter id="wide" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="30"/></filter>
</defs>
<rect width="{W}" height="{H}" rx="18" fill="url(#wall)"/>
{desk}
{panels}
</svg>
'''


def main():
    out = ROOT / "docs"
    for lang in LABELS:
        path = out / f"led-states.{lang}.svg"
        path.write_text(build(lang), encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
