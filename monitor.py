"""在背景執行緒收集桌機與網路狀態，畫面不會因為網路慢而卡住。"""
import hashlib
import hmac
import json
import pathlib
import re
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections import deque

import panel_config as cfg

STATE_FILE = pathlib.Path(__file__).with_name("panel_state.json")
KEY_FILE = pathlib.Path(__file__).with_name("panel_key.txt")
ACTION_ERRORS = {"bad_key": "密鑰不符", "clock": "兩台電腦時間不一致", "unknown": "桌機沒有這個動作",
                 "not_found": "桌機沒有啟用快捷鍵", "not_allowed": "桌機拒絕這台樹莓派"}
MAC_RE = re.compile(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")


def ping(host):
    """回傳延遲毫秒，不通則回傳 None。"""
    try:
        out = subprocess.run(["ping", "-n", "-c", "1", "-W", "1", host],
                             capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"time[=<]([\d.]+)", out)
    return float(m[1]) if m else None


def local_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))         # UDP connect 只查路由，不會送出封包
            return s.getsockname()[0]
        except OSError:
            return None


def gateway(route_file="/proc/net/route"):
    try:
        lines = pathlib.Path(route_file).read_text().splitlines()[1:]
    except OSError:
        return None
    for f in (line.split() for line in lines):
        if f[1] == "00000000" and int(f[3], 16) & 2:
            return socket.inet_ntoa(bytes.fromhex(f[2])[::-1])
    return None


def dns_ok():
    try:
        socket.getaddrinfo("github.com", 443)
        return True
    except OSError:
        return False


def arp_mac(ip, arp_file="/proc/net/arp"):
    try:
        lines = pathlib.Path(arp_file).read_text().splitlines()[1:]
    except OSError:
        return None
    for f in (line.split() for line in lines):
        if f[0] == ip and MAC_RE.match(f[3].lower()) and f[3] != "00:00:00:00:00:00":
            return f[3].lower()
    return None


def send_wol(mac):
    payload = b"\xff" * 6 + bytes.fromhex(mac.replace(":", "")) * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(3):
            s.sendto(payload, ("255.255.255.255", 9))


def send_action(action_id):
    """請桌機執行快捷鍵，成功回傳 None，失敗回傳原因。密鑰只用來簽章，不會傳出去。"""
    try:
        key = KEY_FILE.read_text(encoding="ascii").strip().encode()
    except OSError:
        return "找不到 panel_key.txt"
    ts = int(time.time())
    sig = hmac.new(key, f"{action_id}\n{ts}".encode(), hashlib.sha256).hexdigest()
    request = urllib.request.Request(
        f"http://{cfg.PC_IP}:{cfg.PC_PORT}/action", method="POST",
        data=json.dumps({"id": action_id, "ts": ts, "sig": sig}).encode())
    try:
        with urllib.request.urlopen(request, timeout=5):
            return None
    except urllib.error.HTTPError as e:
        try:
            return ACTION_ERRORS.get(json.load(e).get("error"), "桌機拒絕執行")
        except (OSError, ValueError, AttributeError):
            return "桌機拒絕執行"
    except OSError:
        return "連不上桌機"


class Monitor:
    def __init__(self):
        self.pc = None                  # 最近一次的桌機資料；離線時是 None
        self.pc_checked = False
        self.gpu_history = deque(maxlen=60)
        self.net = None
        self.notice = None              # (文字, 是否成功, 時間)
        self.ping_history = deque(maxlen=60)
        self.mac = cfg.PC_MAC.lower().replace("-", ":") or self._saved_mac()

    def start(self):
        for step, interval in ((self.update_pc, 2), (self.update_net, 5)):
            threading.Thread(target=self._loop, args=(step, interval), daemon=True).start()

    @staticmethod
    def _loop(step, interval):
        while True:
            try:
                step()
            except Exception as e:      # 單次失敗不能讓整個執行緒停掉
                print(f"{step.__name__} 失敗：{e!r}")
            time.sleep(interval)

    # ---- 快捷鍵 ----
    def notify(self, text, ok):
        self.notice = (text, ok, time.monotonic())

    def run_action(self, action):
        """在背景送出，畫面不用等網路。"""
        def work():
            error = send_action(action["id"])
            self.notify(error or f"已執行：{action['name']}", not error)

        self.notify(f"送出中：{action['name']}", True)
        threading.Thread(target=work, daemon=True).start()

    # ---- 桌機 ----
    def update_pc(self):
        if not cfg.PC_IP:
            return
        try:
            url = f"http://{cfg.PC_IP}:{cfg.PC_PORT}/stats"
            with urllib.request.urlopen(url, timeout=2) as r:
                self.pc = json.load(r)
        except (OSError, ValueError):
            self.pc = None
        self.pc_checked = True
        gpu = (self.pc or {}).get("gpu") or {}
        self.gpu_history.append(gpu.get("usage"))
        if self.pc and not cfg.PC_MAC:
            mac = arp_mac(cfg.PC_IP)
            if mac and mac != self.mac:
                self.mac = mac
                STATE_FILE.write_text(json.dumps({"ip": cfg.PC_IP, "mac": mac}))

    @staticmethod
    def _saved_mac():
        try:
            saved = json.loads(STATE_FILE.read_text())
            return saved["mac"] if saved["ip"] == cfg.PC_IP else ""
        except (OSError, ValueError, KeyError):
            return ""

    # ---- 網路 ----
    def update_net(self):
        gw = gateway()
        internet = ping(cfg.INTERNET_HOST)
        self.net = {"ip": local_ip(), "gateway": gw, "gateway_ms": ping(gw) if gw else None,
                    "internet_ms": internet, "dns": dns_ok()}
        self.ping_history.append(internet)
