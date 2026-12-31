"""桌機快捷鍵。面板只能傳動作的編號，不能傳指令，所以只會執行這裡列出的動作。"""
import ctypes
import hashlib
import hmac
import json
import os
import pathlib
import secrets
import threading
import time

HERE = pathlib.Path(__file__).parent
KEY_FILE = HERE / "panel_key.txt"
CUSTOM_FILE = HERE / "shortcuts.json"
MAX_AGE = 30                    # 指令超過幾秒就失效


def lock():
    ctypes.windll.user32.LockWorkStation()


def mute():
    for flags in (0, 2):        # 按下、放開「靜音」鍵
        ctypes.windll.user32.keybd_event(0xAD, 0, flags, 0)


def screen_off():
    ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)


def sleep():
    ctypes.windll.powrprof.SetSuspendState(0, 0, 0)


BUILTIN = [
    {"id": "lock", "name": "鎖定電腦", "run": lock},
    {"id": "mute", "name": "靜音切換", "run": mute},
    {"id": "screen_off", "name": "關閉螢幕", "run": screen_off},
    {"id": "sleep", "name": "睡眠", "run": sleep, "hold": True},
]


def load_actions():
    actions = list(BUILTIN)
    if CUSTOM_FILE.exists():
        for i, item in enumerate(json.loads(CUSTOM_FILE.read_text(encoding="utf-8"))):
            target = item["open"]
            actions.append({"id": f"custom{i}", "name": item["name"],
                            "hold": bool(item.get("hold")),
                            "run": lambda target=target: os.startfile(target)})
    return {a["id"]: a for a in actions}


def load_key():
    if not KEY_FILE.exists():
        KEY_FILE.write_text(secrets.token_hex(32), encoding="ascii")
        print(f"已產生密鑰 {KEY_FILE}\n請把這個檔案複製到樹莓派的面板資料夾，不要傳給別人。")
    return KEY_FILE.read_text(encoding="ascii").strip().encode()


def sign(key, action_id, ts):
    return hmac.new(key, f"{action_id}\n{ts}".encode(), hashlib.sha256).hexdigest()


class Controller:
    def __init__(self, key, actions):
        self.key, self.actions = key, actions
        self.used = {}                          # 用過的簽章，防止重送
        self.lock = threading.Lock()

    def listing(self):
        return [{"id": a["id"], "name": a["name"], "hold": a.get("hold", False)}
                for a in self.actions.values()]

    def handle(self, body):
        """回傳 (HTTP 狀態碼, 錯誤代號)。"""
        try:
            request = json.loads(body)
            action_id, ts, sig = str(request["id"]), int(request["ts"]), str(request["sig"])
        except (ValueError, KeyError, TypeError):
            return 400, "bad_request"
        if not hmac.compare_digest(sign(self.key, action_id, ts).encode(), sig.encode()):
            return 403, "bad_key"
        now = time.time()
        if abs(now - ts) > MAX_AGE:
            return 409, "clock"
        with self.lock:
            self.used = {s: t for s, t in self.used.items() if now - t < MAX_AGE * 2 + 5}
            if sig in self.used:
                return 409, "replay"
            self.used[sig] = now
        action = self.actions.get(action_id)
        if not action:
            return 404, "unknown"
        print(f"{time.strftime('%H:%M:%S')} 執行：{action['name']}")
        # 睡眠會卡到電腦醒來才返回，所以放到背景，先回覆面板
        threading.Timer(0.3, self._run, (action,)).start()
        return 200, None

    @staticmethod
    def _run(action):
        try:
            action["run"]()
        except OSError as e:
            print(f"{action['name']} 失敗：{e}")
