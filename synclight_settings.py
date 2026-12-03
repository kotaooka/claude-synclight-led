"""claude-synclight-led の設定画面（tkinter・ダークテーマ）。

  python synclight_settings.py

~/.claude/synclight/config.json を読み書きする。保存すると常駐プログラムが 5 秒以内に反映する。
画面の値と設定の変換（form_values・apply_form）と状態の表示（status）は、テストできるよう画面と分けている。
"""
import ctypes
import datetime
import json
import sys
import time
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import slcommon as C  # noqa: E402

REPO = "https://github.com/kotaooka/claude-synclight-led"
TIMES = ["%02d:%02d" % (h, m) for h in range(24) for m in (0, 30)]
STATES = [("working", "作業中"), ("waiting", "許可待ち"), ("done", "完了"), ("idle", "待機")]

BG, CARD, LINE, FG, DIM, ACC = "#0f1115", "#181b22", "#2a2f3a", "#eef0f4", "#9aa2b0", "#ff6a1f"
FONT = "Yu Gothic UI"


def to_hex(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def form_values(cfg):
    """設定 → 画面に出す値。"""
    return {
        "enabled": cfg["enabled"],
        "night_enabled": cfg["night"]["enabled"],
        "start": cfg["night"]["start"],
        "end": cfg["night"]["end"],
        "colors": {k: to_hex(cfg["colors"][k]) for k, _ in STATES},
        "done_seconds": str(cfg["done_seconds"]),
        "lamps": str(cfg["lamps"]),
        "takeover": cfg["takeover"],
    }


def _int(text, name, lo, hi):
    try:
        n = int(str(text).strip())
    except ValueError:
        raise ValueError(f"{name}は整数で入れてください（{lo}〜{hi}）")
    if not lo <= n <= hi:
        raise ValueError(f"{name}は {lo}〜{hi} で入れてください")
    return n


def apply_form(cfg, form):
    """画面の値 → 設定。cfg は変えずに新しい設定を返す。ほかのキーはそのまま残す。
    数値が読めなければ ValueError（メッセージはそのまま画面に出す）。"""
    new = json.loads(json.dumps(cfg))
    new["enabled"] = bool(form["enabled"])
    for k in ("start", "end"):
        if C._hhmm(form[k]) is None:
            raise ValueError("時刻は 23:00 のように入れてください")
    new["night"] = {"enabled": bool(form["night_enabled"]),
                    "start": C._hhmm(form["start"]), "end": C._hhmm(form["end"])}
    for k, _ in STATES:
        rgb = C._color(form["colors"][k])
        if rgb is None:
            raise ValueError("色が読めません: " + str(form["colors"][k]))
        new["colors"][k] = rgb
    new["done_seconds"] = _int(form["done_seconds"], "完了を表示する秒数", 0, 86400)
    new["lamps"] = _int(form["lamps"], "LED の灯数", 1, 253)
    new["takeover"] = bool(form["takeover"])
    return new


def status(cfg, state, when):
    """いまの状態の表示（文言と点の色）。state は常駐プログラムと同じ判定の結果。"""
    if not cfg["enabled"]:
        return "連動オフ（LED は消しています）", None
    if C.lights_out(cfg, when):
        return "夜の消灯中（%s〜%s）" % (cfg["night"]["start"], cfg["night"]["end"]), None
    if state == "off":
        return "Claude のセッションはありません", None
    label = dict(STATES)[state]
    return label, to_hex(cfg["colors"][state])


def current_state(cfg, now):
    import synclight_daemon as D  # LED の DLL を読むので、画面を開くときだけ読む
    sessions = [D.resolve_interrupt(s) for s in D.read_sessions(now)]
    return D.overall_state(sessions, now, cfg)


# ---------------- 画面 ----------------

def _check_images(tk, size):
    """チェックボックスの印（ダークテーマ用）を描く。"""
    def box(checked):
        img = tk.PhotoImage(width=size, height=size)
        img.put(ACC if checked else "#5a6170", to=(0, 0, size, size))  # 枠
        if not checked:
            img.put(BG, to=(2, 2, size - 2, size - 2))
        else:  # オレンジの四角にレ点
            w = max(2, size // 8)
            pts = [(size * 0.22, size * 0.52), (size * 0.42, size * 0.72), (size * 0.78, size * 0.30)]
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                steps = int(max(abs(x1 - x0), abs(y1 - y0))) * 2
                for i in range(steps + 1):
                    x = x0 + (x1 - x0) * i / steps
                    y = y0 + (y1 - y0) * i / steps
                    img.put("#111111", to=(int(x - w / 2), int(y - w / 2), int(x + w / 2) + 1, int(y + w / 2) + 1))
        return img
    return box(False), box(True)


class App:
    def __init__(self):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # 文字をぼかさない
        except (AttributeError, OSError):
            pass
        self.root = root = tk.Tk()
        root.title("Claude SyncLight 設定")
        root.configure(bg=BG)
        root.resizable(False, False)
        self.scale = root.winfo_fpixels("1i") / 96
        self.cfg = C.load_config()
        self.vars = {}
        self._style()
        self._build(form_values(self.cfg))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.update_idletasks()
        self._dark_title_bar()
        self.refresh()

    def px(self, n):
        return int(round(n * self.scale))

    def _style(self):
        ttk, s = self.ttk, self.ttk.Style(self.root)
        s.theme_use("clam")
        f = (FONT, 10)
        s.configure(".", background=BG, foreground=FG, font=f, fieldbackground=CARD, bordercolor=LINE,
                    lightcolor=CARD, darkcolor=CARD, troughcolor=CARD, focuscolor=ACC,
                    selectbackground=ACC, selectforeground="#111111", insertcolor=FG)
        s.configure("Card.TFrame", background=CARD)
        s.configure("Card.TLabel", background=CARD, foreground=FG)
        s.configure("Dim.TLabel", background=CARD, foreground=DIM, font=(FONT, 9))
        s.configure("H.TLabel", background=BG, foreground=DIM, font=(FONT, 9, "bold"))
        s.configure("Foot.TLabel", background=BG, foreground=DIM, font=(FONT, 9))
        off, on = _check_images(self.tk, self.px(16))
        self._imgs = (off, on)
        s.element_create("Dark.indicator", "image", off, ("selected", on),
                         width=self.px(26), sticky="w")  # 印と文字の間をあける
        s.layout("Dark.TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("Dark.indicator", {"side": "left", "sticky": ""}),
            ("Checkbutton.label", {"side": "left", "sticky": "nswe", "children": [
                ("Checkbutton.text", {"sticky": "nswe"})]})]})])
        s.configure("Dark.TCheckbutton", background=CARD, foreground=FG, padding=(0, 2))
        s.map("Dark.TCheckbutton", background=[("active", CARD)], foreground=[("disabled", DIM)])
        s.configure("TSpinbox", foreground=FG, arrowcolor=DIM, padding=(6, 3), arrowsize=self.px(11))
        s.map("TSpinbox", fieldbackground=[("readonly", BG), ("!disabled", BG)],
              foreground=[("disabled", DIM)], arrowcolor=[("disabled", LINE)])
        s.configure("Accent.TButton", background=ACC, foreground="#111111", borderwidth=0,
                    padding=(22, 7), font=(FONT, 10, "bold"))
        s.map("Accent.TButton", background=[("active", "#ff8a4a")])
        s.configure("TButton", background=CARD, foreground=FG, borderwidth=0, padding=(16, 7))
        s.map("TButton", background=[("active", LINE)])

    def section(self, title):
        ttk = self.ttk
        ttk.Label(self.root, text=title, style="H.TLabel").pack(anchor="w", padx=16, pady=(14, 4))
        f = ttk.Frame(self.root, style="Card.TFrame", padding=12)
        f.pack(fill="x", padx=16)
        return f

    def check(self, parent, key, text, value, **grid):
        v = self.tk.BooleanVar(value=value)
        self.vars[key] = v
        w = self.ttk.Checkbutton(parent, text=text, variable=v, style="Dark.TCheckbutton",
                                 command=self.update_enabled)
        w.grid(sticky="w", **grid)
        return w

    def spin(self, parent, key, value, **kw):
        v = self.tk.StringVar(value=value)
        self.vars[key] = v
        return self.ttk.Spinbox(parent, textvariable=v, **kw)

    def _build(self, form):
        tk, ttk = self.tk, self.ttk
        # いまの状態
        f = self.section("いまの状態")
        self.dot = tk.Canvas(f, width=self.px(14), height=self.px(14), bg=CARD, highlightthickness=0)
        self.dot.grid(row=0, column=0, padx=(0, 8))
        self.state_label = ttk.Label(f, style="Card.TLabel")
        self.state_label.grid(row=0, column=1, sticky="w")

        # 連動
        f = self.section("Claude 連動")
        self.check(f, "enabled", "Claude の状態に合わせて LED を光らせる", form["enabled"], row=0, column=0)

        # 夜
        f = self.section("夜は光らせない")
        self.check(f, "night_enabled", "この時間は消灯する（許可待ちも光らせない）", form["night_enabled"],
                   row=0, column=0, columnspan=4)
        ttk.Label(f, text="開始", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.start = self.spin(f, "start", form["start"], values=TIMES, width=6, wrap=True, state="readonly")
        self.start.grid(row=1, column=1, padx=(8, 18), pady=(8, 0), sticky="w")
        ttk.Label(f, text="終了", style="Card.TLabel").grid(row=1, column=2, sticky="w", pady=(8, 0))
        self.end = self.spin(f, "end", form["end"], values=TIMES, width=6, wrap=True, state="readonly")
        self.end.grid(row=1, column=3, padx=8, pady=(8, 0), sticky="w")
        f.columnconfigure(4, weight=1)

        # 色
        f = self.section("状態の色（押すと変えられます）")
        self.colors = dict(form["colors"])
        self.swatches = {}
        for i, (k, label) in enumerate(STATES):
            cell = ttk.Frame(f, style="Card.TFrame")
            cell.grid(row=0, column=i, padx=(0, 16))
            sw = tk.Canvas(cell, width=self.px(52), height=self.px(26), bg=CARD, highlightthickness=0,
                           cursor="hand2")
            sw.pack()
            sw.bind("<Button-1>", lambda e, k=k, label=label: self.pick(k, label))
            self.swatches[k] = sw
            ttk.Label(cell, text=label, style="Card.TLabel").pack(pady=(5, 0))
        self.paint_swatches()

        # その他
        f = self.section("その他")
        ttk.Label(f, text="完了（緑）を表示する秒数", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        self.spin(f, "done_seconds", form["done_seconds"], from_=0, to=86400, increment=30,
                  width=7).grid(row=0, column=1, sticky="e", pady=2)
        ttk.Label(f, text="LED の灯数", style="Card.TLabel").grid(row=1, column=0, sticky="w")
        self.spin(f, "lamps", form["lamps"], from_=1, to=253, width=7).grid(row=1, column=1, sticky="e", pady=2)
        self.check(f, "takeover", "作業中は SyncLight アプリを終了し、終わったら起動し直す", form["takeover"],
                   row=2, column=0, columnspan=2, pady=(6, 0))
        f.columnconfigure(0, weight=1)

        # ボタン
        bar = ttk.Frame(self.root)
        bar.pack(fill="x", padx=16, pady=(16, 14))
        link = ttk.Label(bar, text="v%s ・ GitHub" % C.VERSION, style="Foot.TLabel", cursor="hand2")
        link.pack(side="left")
        link.bind("<Button-1>", lambda e: webbrowser.open(REPO))
        ttk.Button(bar, text="保存", style="Accent.TButton", command=self.save).pack(side="right")
        ttk.Button(bar, text="閉じる", command=self.close).pack(side="right", padx=8)
        self.update_enabled()

    def _dark_title_bar(self):
        try:  # Windows 10 (20H1) 以降。効かなくても困らない
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            on = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), ctypes.sizeof(on))
        except (AttributeError, OSError):
            pass

    def paint_swatches(self):
        for k, sw in self.swatches.items():
            sw.delete("all")
            sw.create_rectangle(1, 1, self.px(52) - 1, self.px(26) - 1, fill=self.colors[k],
                                outline=LINE)  # 暗い色でも見本の形が分かるように枠を付ける

    def pick(self, key, label):
        from tkinter import colorchooser
        rgb, hexcolor = colorchooser.askcolor(color=self.colors[key], parent=self.root, title=label + "の色")
        if hexcolor:
            self.colors[key] = hexcolor
            self.paint_swatches()

    def update_enabled(self):
        night = self.vars["night_enabled"].get()
        for w in (self.start, self.end):
            w.configure(state="readonly" if night else "disabled")

    def form(self):
        return dict({k: v.get() for k, v in self.vars.items()}, colors=dict(self.colors))

    def refresh(self):
        now = time.time()
        try:
            label, color = status(self.cfg, current_state(self.cfg, now), datetime.datetime.now())
        except Exception as e:  # 状態が読めなくても画面は使えるようにする
            label, color = "状態を読めません（%s）" % type(e).__name__, None
        self.state_label.configure(text=label)
        self.dot.delete("all")
        s = self.px(14)
        self.dot.create_oval(1, 1, s - 1, s - 1, fill=color or CARD, outline=color or "#5a6170", width=1.5)
        self.root.after(1000, self.refresh)

    def changed(self):
        try:
            return apply_form(self.cfg, self.form()) != self.cfg
        except ValueError:
            return True

    def save(self):
        from tkinter import messagebox
        try:
            new = apply_form(C.load_config(), self.form())  # 常駐プログラムが書いた値（synclight_exe など）を残す
        except ValueError as e:
            messagebox.showerror("保存できません", str(e), parent=self.root)
            return False
        C.save_config(new)
        self.cfg = new
        return True

    def close(self):
        from tkinter import messagebox
        if self.changed():
            ans = messagebox.askyesnocancel("Claude SyncLight 設定", "変更を保存しますか？", parent=self.root)
            if ans is None or (ans and not self.save()):
                return
        self.root.destroy()


def main():
    App().root.mainloop()


if __name__ == "__main__":
    main()
