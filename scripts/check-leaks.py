import argparse
import fnmatch
import re
import subprocess
import sys
from pathlib import Path

SECRET_PATTERNS = [
    ("秘密鍵", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----")),
    ("AWS アクセスキー", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub トークン", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b")),
    ("Google API キー", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Slack トークン", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b")),
    ("Stripe キー", re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{20,}\b")),
    ("Anthropic / OpenAI キー", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{32,}\b")),
    ("パスワード・トークンの直書き", re.compile(r"(?i)\b(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)\b\s*[:=]\s*['\"][^'\"\s$<>{}]{8,}['\"]")),
]

PII_PATTERNS = [
    ("メールアドレス", re.compile(r"(?<![\w.])(?!(?:this|super|return|break|continue)@)[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    ("電話番号", re.compile(r"(?<![\d.\-])(?:0\d{1,4}-\d{1,4}-\d{3,4}|0[789]0-?\d{4}-?\d{4})(?![\d\-])")),
    ("プライベート IP アドレス", re.compile(r"(?<![\d.])(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3})(?![\d.])")),
    ("ユーザー名を含むパス", re.compile(r"(?i)(?:[A-Z]\\?:\\{1,2}Users\\{1,2}(?!Public\b|Default\b|%|\$|<|\{|\()[^\\/\s\"'<>]+|(?:(?<![\w.\-])|(?<=(?<![\w.\-])/[a-z])|(?<=/mnt/[a-z]))/Users/(?!Shared\b|\$|<|\{|\*|\()[^/\s\"'<>]+|(?<![\w.\-])/home/(?!runner\b|user\b|web_user\b|\$|<|\{|\*|\()[^/\s\"'<>]+)")),
]

SERIAL_CONTEXT = re.compile(r"(?i)\badb\b|\busb\b|serial|シリアル|製造番号|端末番号")
SERIAL_WINDOW = 60
SERIAL_TOKEN = re.compile(r"(?<![\w.\-])(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{8,20}(?![\w.\-])")

EMAIL_OK = re.compile(r"(?i)@(?:users\.noreply\.github\.com|example\.(?:com|org|net)|[A-Za-z0-9.\-]+\.example|localhost)$|noreply@|no-reply@|^git@")

CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")

SELF_FILES = {"check-leaks.py", ".leaks-allow"}

SENSITIVE_FILES = [
    ("環境変数ファイル", ["*.env", ".env", ".env.*"], [".env.example", ".env.sample", ".env.template", ".dev.vars.example"]),
    ("署名鍵・証明書", ["*.jks", "*.keystore", "*.p12", "*.pfx", "id_rsa", "id_ed25519"], ["debug.keystore"]),
    ("ローカル設定（ユーザー名や SDK のパスを含みやすい）", ["local.properties", "CLAUDE.local.md", ".claude/settings.local.json"], []),
    ("認証情報のファイル", ["credentials.json", "*service-account*.json", "keystore.properties"], []),
]

PII_SKIP_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "gradle.lockfile", "Cargo.lock", "poetry.lock", "uv.lock", "go.sum", "composer.lock", "Gemfile.lock"}

BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".jar", ".apk", ".aab", ".woff", ".woff2", ".ttf", ".otf", ".mp3", ".mp4", ".skill", ".msi", ".exe", ".dll", ".so", ".class"}


def git(args, cwd, check=False):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"git {args[0]} が失敗しました: {r.stderr.strip()}")
    return r.stdout


def load_allow(root):
    path = root / ".leaks-allow"
    if not path.exists():
        return []
    rules = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rules.append(re.compile(line))
    return rules


def allowed(text, rules):
    return any(r.search(text) for r in rules)


def phone_like(hit):
    digits = re.sub(r"\D", "", hit)
    return len(digits) in (10, 11)


def scan_line(text, where, rules, findings, pii=True):
    spans = []
    for name, pat in SECRET_PATTERNS:
        for m in pat.finditer(text):
            if any(m.start() < e and s < m.end() for s, e in spans):
                continue
            spans.append(m.span())
            hit = m.group(0)
            if not allowed(f"{where} {hit}", rules):
                findings.append(("FAIL", name, where, mask(hit)))
    c = CONTROL_CHARS.search(text)
    if c and not allowed(f"{where} 制御文字", rules):
        findings.append(("WARN", "制御文字", where, f"U+{ord(c.group(0)):04X}（{c.start() + 1} 文字目）"))
    if not pii:
        return
    serials = set()
    for ctx in SERIAL_CONTEXT.finditer(text):
        lo = max(0, ctx.start() - SERIAL_WINDOW)
        for m in SERIAL_TOKEN.finditer(text, lo):
            if m.start() > ctx.end() + SERIAL_WINDOW:
                break
            hit = m.group(0)
            if hit in serials:
                continue
            serials.add(hit)
            if not allowed(f"{where} {hit}", rules):
                findings.append(("WARN", "端末のシリアル番号の疑い", where, hit))
    for name, pat in PII_PATTERNS:
        for m in pat.finditer(text):
            hit = m.group(0)
            if name == "メールアドレス" and EMAIL_OK.search(hit):
                continue
            if name == "電話番号" and not phone_like(hit):
                continue
            if not allowed(f"{where} {hit}", rules):
                findings.append(("WARN", name, where, hit))


def mask(value):
    if len(value) <= 10:
        return value[:2] + "***"
    return value[:6] + "***" + value[-2:]


def scan_files(root, rules, findings):
    files = [f for f in git(["ls-files", "-z"], root, check=True).split("\0") if f]
    for rel in files:
        name = Path(rel).name
        for label, patterns, exceptions in SENSITIVE_FILES:
            if name in exceptions:
                continue
            if any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(rel, p) for p in patterns):
                if not allowed(rel, rules):
                    findings.append(("FAIL", label, rel, "リポジトリに入っている"))
        if name == "debug.keystore" and not allowed(rel, rules):
            findings.append(("WARN", "Android のデバッグ用の鍵", rel, "本番の署名に使っていないか確かめる"))
        if name in SELF_FILES:
            continue
        if Path(rel).suffix.lower() in BINARY_EXT:
            continue
        path = root / rel
        if Path(rel).suffix.lower() in (".pem", ".key", ".crt", ".cer"):
            try:
                head = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                head = ""
            if "PRIVATE KEY" not in head and not allowed(rel, rules):
                findings.append(("WARN", "証明書・鍵のファイル（秘密鍵は含まない）", rel, "公開してよいものか確かめる"))
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:4096]:
            continue
        for no, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            scan_line(line, f"{rel}:{no}", rules, findings, pii=name not in PII_SKIP_FILES)


def scan_history(root, rules, findings):
    out = git(["log", "--all", "-p", "--no-color", "--unified=0", "--format=commit %h"], root, check=True)
    commit = "?"
    current = "?"
    lineno = 0
    found = []
    hunk = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)")
    for line in out.splitlines():
        if line.startswith("commit "):
            commit = line.split(" ", 1)[1]
        elif line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else "?"
        elif line.startswith("@@"):
            m = hunk.match(line)
            lineno = int(m.group(1)) if m else 0
        elif line.startswith("+") and Path(current).suffix.lower() not in BINARY_EXT and Path(current).name not in SELF_FILES:
            scan_line(line[1:], f"{commit} {current}:{lineno}", rules, found, pii=Path(current).name not in PII_SKIP_FILES)
            lineno += 1
    seen = {(f[1], f[3]) for f in findings}
    for f in found:
        key = (f[1], f[3])
        if key not in seen:
            seen.add(key)
            findings.append(f)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="秘密情報・個人情報の漏れを探す")
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--history", action="store_true", help="過去のコミットの追加行も調べる")
    ap.add_argument("--strict", action="store_true", help="WARN（個人情報の疑い）でも終了コード 1")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"フォルダが見つかりません: {root}")
        sys.exit(2)
    if not (root / ".git").exists() and not git(["rev-parse", "--git-dir"], root).strip():
        print(f"git リポジトリではありません: {root}")
        sys.exit(2)
    rules = load_allow(root)
    findings = []
    scan_files(root, rules, findings)
    if args.history:
        scan_history(root, rules, findings)
    order = {"FAIL": 0, "WARN": 1}
    findings.sort(key=lambda f: (order[f[0]], f[1], f[2]))
    for level, name, where, detail in findings:
        print(f"{level}  {name}  {where}  {detail}")
    fails = sum(1 for f in findings if f[0] == "FAIL")
    warns = len(findings) - fails
    print(f"\nFAIL {fails} / WARN {warns}  対象：{'追跡中のファイルと履歴' if args.history else '追跡中のファイル'}  除外の設定：{'.leaks-allow' if rules else 'なし'}")
    sys.exit(1 if fails or (args.strict and warns) else 0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        print(f"検査を最後まで実行できませんでした: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(2)
