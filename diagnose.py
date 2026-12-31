"""花屏診斷：依序嘗試幾種可能，每次都畫 8 條色條加文字，由你判斷哪一次正確。

不用拔線，程式會在軟體裡交換腳位。
"""
import config
import lcd as L
from gpio import GPIO

BARS = [L.WHITE, L.YELLOW, L.CYAN, L.GREEN, L.RED, L.BLUE, L.GRAY, L.BLACK]

# (說明, 要交換的兩條線, BUS_DELAY)
TESTS = [
    ("目前的設定", None, 0),
    ("D6 和 D7 對調", ("D6", "D7"), 0),
    ("D3 和 D5 對調", ("D3", "D5"), 0),
    ("D1 和 D6 對調", ("D1", "D6"), 0),
    ("腳位不變，放慢傳輸", None, 5),
]


def draw(gpio):
    lcd = L.LCD(gpio)
    lcd.fill(L.BLACK)
    w = lcd.width // len(BARS)
    for i, color in enumerate(BARS):
        lcd.rect(i * w, 0, w, lcd.height, color)
    try:
        lcd.text(10, 10, "Hello Pi 4", L.WHITE, L.BLACK, 32)
    except ImportError:
        pass


def main():
    gpio = GPIO()
    original = dict(config.PINS)
    print("正確畫面：8 條整齊的直條，左到右 白黃青綠紅藍灰黑，左上角有 Hello Pi 4\n")
    for n, (name, swap, delay) in enumerate(TESTS, 1):
        config.PINS.update(original)
        if swap:
            a, b = swap
            config.PINS[a], config.PINS[b] = original[b], original[a]
        config.BUS_DELAY = delay
        print(f"[{n}/{len(TESTS)}] {name}，繪製中…")
        draw(gpio)
        if input("    畫面正確嗎？正確輸入 y，不正確直接按 Enter：").strip().lower() == "y":
            break
    else:
        print("\n五種都不對。請拍下第 1 種和第 5 種的畫面，再檢查每條線有沒有插緊。")
        return

    if swap:
        print(f"\n找到了：{a} 和 {b} 的線接反了。二選一：\n"
              f"  1. 關機後把 {a}、{b} 兩條線對調\n"
              f"  2. 不動線，把 config.py 改成：\n"
              f'       "{a}": {config.PINS[a]},\n'
              f'       "{b}": {config.PINS[b]},')
    elif delay:
        print(f"\n找到了：線太長或接觸不穩。請換短線、插緊；或把 config.py 的 BUS_DELAY 改成 {delay}")
    else:
        print("\n目前的設定就是正確的，不用改。")


if __name__ == "__main__":
    main()
