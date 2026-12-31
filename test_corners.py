"""測試不用 MCP3008 能不能分辨按在螢幕的哪個角落。

第一輪按四個角落來學習方向，第二輪隨機出題驗證。成功會存成 touch_zone.json。
"""
import json
import pathlib
import random
import time
from collections import Counter

import panel                # 會套用 panel_config 的螢幕方向與傳輸速度
import lcd as L
import pages as P
from touch import Touch

ZONE_FILE = pathlib.Path(__file__).with_name("touch_zone.json")
CORNERS = {"左上": (0, 0), "右上": (1, 0), "左下": (0, 1), "右下": (1, 1)}


def draw(lcd, corner, inset, color=P.AMBER):
    """在指定象限畫方塊；inset 是方塊離螢幕邊緣的距離。"""
    lcd.fill(P.BG)
    size, (cx, cy) = 80, CORNERS[corner]
    x = lcd.width - inset - size if cx else inset
    y = lcd.height - inset - size if cy else inset
    lcd.rect(x, y, size, size, color)


def read_press(touch):
    """等一次按壓，回傳最常出現的 zone；放開後才結束。"""
    votes, released = Counter(), None
    while True:
        z = touch.zone()
        now = time.monotonic()
        if z is not None:
            votes[z] += 1
            released = None
        elif sum(votes.values()) >= 5:
            released = released or now
            if now - released > 0.3:
                return votes.most_common(1)[0][0]
        time.sleep(0.01)


def learn(seen):
    """由四個角落的讀值推出 {zone: 角落}，分不開則回傳 None。"""
    if len(set(seen.values())) != 4 or any(0 in z for z in seen.values()):
        return None
    return {zone: corner for corner, zone in seen.items()}


def main():
    lcd = L.LCD()
    touch = Touch(lcd, use_adc=False)

    print("[1/2] 請用指甲按住黃色方塊約 1 秒再放開")
    seen = {}
    for corner in CORNERS:
        draw(lcd, corner, 10)
        print(f"  按 {corner}…", end="", flush=True)
        seen[corner] = read_press(touch)
        print("", seen[corner])
    table = learn(seen)
    if not table:
        print("\n結果 X：四個角落分不開。請把上面的數字貼給 Claude。")
    else:
        print("\n[2/2] 驗證，一樣按黃色方塊")
        quiz, score = list(CORNERS) * 2, 0
        random.shuffle(quiz)
        for corner in quiz:
            draw(lcd, corner, 35)
            got = read_press(touch)
            ok = table.get(got) == corner
            score += ok
            print(f"  {corner} -> {table.get(got, '中間')} {'✓' if ok else '✗'}")
        print(f"\n答對 {score} / {len(quiz)}")
        if score >= len(quiz) - 1:
            ZONE_FILE.write_text(json.dumps({"rotation": panel.cfg.ROTATION,
                                             "corners": {c: z for z, c in table.items()}}))
            print("結果 O：可以分辨四個角落，不用買 MCP3008 就能做右上角選單。")
        else:
            print("結果 X：不夠準。請把上面的內容貼給 Claude。")
    lcd.fill(L.BLACK)
    lcd.close()


if __name__ == "__main__":
    main()
