"""面板的設定。螢幕接線和觸控設定仍在 config.py，不要混在一起。"""

PC_IP = ""              # 桌機的內網 IP，請填在 panel_local.py
PC_PORT = 8765          # 要和 agent.py 的 --port 一樣
PC_MAC = ""             # 桌機有線網卡，請填在 panel_local.py。留空則會在桌機開著時自動記住

ROTATION = 90           # 橫式畫面。上下顛倒就改成 270
BUS_DELAY = 3           # 傳輸放慢的程度。有雜點就加大，0 最快
LONG_PRESS = 1.2        # 按住幾秒算長按
INTERNET_HOST = "1.1.1.1"   # 用來測試外網的主機

# 中文字型，會用第一個找得到的 (路徑, ttc 內的編號)
FONTS = [
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 3),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 3),
    ("C:/Windows/Fonts/msjhbd.ttc", 0),
]

try:
    from panel_local import *   # 這台裝置自己的設定，不會提交到 git
except ModuleNotFoundError:
    pass
