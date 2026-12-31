"""查詢 Claude 和 Codex 的方案用量。

只呼叫官方程式 (claude /usage、codex app-server)，由它們使用自己的登入。
這裡不會讀取、保存或傳送任何登入憑證，也不會送出對話，所以不消耗用量。
"""
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

INTERVAL = 300                  # 每 5 分鐘查一次
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CLAUDE_LINE = re.compile(
    r"Current (session|week \(all models\))\D{0,80}?(\d+(?:\.\d+)?)% used"
    r"(?:[^\n%]{0,20}?\n?[^\n%]{0,20}?[Rr]esets?\s+([^\n]+))?")


class UsageError(Exception):
    """訊息會直接顯示在面板上。"""


def parse_claude(text):
    windows = []
    for name, percent, reset in CLAUDE_LINE.findall(text):
        windows.append({"label": "5 小時" if name == "session" else "本週",
                        "percent": float(percent),
                        "reset": re.sub(r"\s*\(.*?\)", "", reset).strip()})
    return windows


def run_claude(*args):
    exe = shutil.which("claude")
    if not exe:
        raise UsageError("桌機沒有安裝 claude 命令列")
    try:
        out = subprocess.run([exe, *args], stdin=subprocess.DEVNULL, capture_output=True,
                             encoding="utf-8", errors="replace", timeout=60,
                             cwd=tempfile.gettempdir(), creationflags=NO_WINDOW).stdout
        reply = json.loads(out)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        raise UsageError("claude 沒有回應") from None
    return reply if isinstance(reply, dict) else {}


def read_claude():
    reply = run_claude("-p", "/usage", "--output-format", "json", "--no-session-persistence")
    windows = parse_claude(str(reply.get("result", "")))
    if windows:
        return windows
    if not run_claude("auth", "status").get("loggedIn"):
        raise UsageError("請在桌機登入 claude")
    raise UsageError("claude 沒有提供用量")


def find_codex():
    """Codex App 更新後資料夾名稱會變，所以每次都找最新的。"""
    found = glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\OpenAI\Codex\bin\*\codex.exe"))
    return max(found, key=os.path.getmtime) if found else shutil.which("codex")


def parse_codex(limits):
    windows = []
    for w in (limits.get("primary"), limits.get("secondary")):
        if not w:
            continue
        minutes = w.get("windowDurationMins") or 0
        label = {300: "5 小時", 10080: "本週"}.get(minutes, f"{minutes // 60} 小時")
        reset = w.get("resetsAt")
        windows.append({"label": label, "percent": float(w["usedPercent"]),
                        "reset": time.strftime("%m/%d %H:%M", time.localtime(reset)) if reset else ""})
    return windows


def read_codex():
    exe = find_codex()
    if not exe:
        raise UsageError("桌機沒有安裝 Codex")
    try:
        p = subprocess.Popen([exe, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                             cwd=tempfile.gettempdir(), creationflags=NO_WINDOW)
    except OSError:
        raise UsageError("無法啟動 Codex") from None
    watchdog = threading.Timer(20, p.kill)
    watchdog.start()

    def send(message):
        p.stdin.write(json.dumps(message) + "\n")
        p.stdin.flush()

    try:
        send({"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "pi-panel", "title": "Pi Panel", "version": "1.0"}}})
        for line in p.stdout:
            reply = json.loads(line)
            if reply.get("id") == 1:
                send({"method": "initialized"})
                send({"id": 2, "method": "account/rateLimits/read"})
            elif reply.get("id") == 2:
                if "error" in reply:
                    raise UsageError("請在桌機登入 Codex")
                windows = parse_codex(reply["result"]["rateLimits"])
                if not windows:
                    raise UsageError("Codex 沒有提供用量")
                return windows
        raise UsageError("Codex 沒有回應")
    except (OSError, ValueError, KeyError, TypeError):
        raise UsageError("看不懂 Codex 的回覆") from None
    finally:
        watchdog.cancel()
        p.kill()
        p.wait()


class UsagePoller:
    """在背景定期更新；沒有面板在讀的時候就不查。"""

    def __init__(self):
        self.data = {"claude": {"windows": [], "error": "查詢中…"},
                     "codex": {"windows": [], "error": "查詢中…"}}
        self.wanted_at = 0
        threading.Thread(target=self._loop, daemon=True).start()

    def get(self):
        self.wanted_at = time.monotonic()
        return self.data

    def update(self):
        for name, read in (("claude", read_claude), ("codex", read_codex)):
            now = time.strftime("%H:%M")
            try:
                fresh = {"windows": read(), "error": None, "updated": now}
            except UsageError as e:
                fresh = {"windows": [], "error": str(e), "updated": now}
            except Exception as e:      # 單一來源出錯不能讓整個執行緒停掉
                print(f"{name} 用量查詢失敗：{e!r}")
                fresh = {"windows": [], "error": "查詢失敗", "updated": now}
            self.data = {**self.data, name: fresh}

    def _loop(self):
        last = None
        while True:
            now = time.monotonic()
            active = self.wanted_at and now - self.wanted_at < 60
            if active and (last is None or now - last >= INTERVAL):
                self.update()
                last = time.monotonic()
            time.sleep(1)


if __name__ == "__main__":      # 直接執行可以單獨測試：python usage.py
    for title, reader in (("Claude", read_claude), ("Codex", read_codex)):
        try:
            for w in reader():
                print(f"{title} {w['label']}：已用 {w['percent']:.0f}%，重置 {w['reset'] or '--'}")
        except UsageError as e:
            print(f"{title}：{e}")
