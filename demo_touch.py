"""第三步：觸控。

python3 demo_touch.py --no-adc     還沒買 MCP3008：按住變綠，放開變紅
python3 demo_touch.py              有 MCP3008：第一次會先校正，之後是小畫板
python3 demo_touch.py --calibrate  重新校正
"""
import sys
import time

import config
import lcd as L
from touch import Touch


def calibrate(lcd, touch):
    w, h = lcd.width, lcd.height
    points = [(w // 10, h // 10), (w * 9 // 10, h // 2), (w // 2, h * 9 // 10)]
    raws = []
    for x, y in points:
        lcd.fill(L.BLACK)
        lcd.rect(x - 10, y, 21, 1, L.WHITE)
        lcd.rect(x, y - 10, 1, 21, L.WHITE)
        print("請用筆尖按住十字中心…")
        samples = []
        while len(samples) < 15:
            p = touch.raw()
            samples = samples + [p] if p else []      # 中途放開就重來
            time.sleep(0.02)
        raws.append(tuple(sorted(s[i] for s in samples)[7] for i in (0, 1)))
        lcd.fill(L.GREEN)
        while touch.pressed():
            time.sleep(0.02)
        time.sleep(0.3)
    touch.calibrate(raws, points)
    print("校正完成，原始值：", raws)


def button_demo(lcd, touch):
    x, y, w, h = lcd.width // 4, lcd.height // 3, lcd.width // 2, lcd.height // 4
    lcd.fill(L.BLACK)
    print("螢幕中間應該有一個紅色方塊。請用指甲或筆尖用力按螢幕，按 Ctrl+C 結束。")
    last = None
    while True:
        now = touch.pressed()
        if now != last:
            lcd.rect(x, y, w, h, L.GREEN if now else L.RED)
            print("按下" if now else "放開")
            last = now
        time.sleep(0.02)


def paint(lcd, touch):
    colors = [L.WHITE, L.RED, L.GREEN, L.BLUE, L.YELLOW]
    bar, cell = 40, lcd.width // (len(colors) + 1)      # 最後一格是清除鍵

    def draw_screen():
        lcd.fill(L.BLACK)
        for i, c in enumerate(colors):
            lcd.rect(i * cell, 0, cell - 2, bar, c)
        lcd.rect(len(colors) * cell, 0, cell, bar, L.GRAY)

    draw_screen()
    color = colors[0]
    while True:
        p = touch.position()
        if p is None:
            time.sleep(0.005)
        elif p[1] < bar:
            i = p[0] // cell
            if i < len(colors):
                color = colors[i]
            else:
                draw_screen()
        else:
            y = max(p[1] - 2, bar)
            lcd.rect(p[0] - 2, y, 5, p[1] + 3 - y, color)


def main():
    no_adc = "--no-adc" in sys.argv
    lcd = L.LCD()
    touch = Touch(lcd, use_adc=not no_adc)
    try:
        if no_adc:
            button_demo(lcd, touch)
        if ("--calibrate" in sys.argv or not touch.cal
                or touch.cal["rotation"] != config.ROTATION):
            calibrate(lcd, touch)
        paint(lcd, touch)
    except KeyboardInterrupt:
        print("\n結束")
    finally:
        lcd.claim_bus()
        lcd.close()


if __name__ == "__main__":
    main()
