"""找出背景破圖的原因：畫兩塊深色，由你判斷乾不乾淨。執行時不要碰螢幕。"""
import time

import panel                # 會套用 panel_config 的螢幕方向
import config
import lcd as L
import pages as P
from touch import Touch

SLOW = 3


def draw(lcd, delay):
    config.BUS_DELAY = delay
    half = lcd.height // 2
    lcd.rect(0, 0, lcd.width, half, P.BG)
    lcd.rect(0, half, lcd.width, lcd.height - half, P.CARD)


def clean(question):
    print("應該只有上下兩塊均勻的深色，沒有雜點、線條或色塊。")
    return input(f"{question} 乾淨輸入 y，有雜點直接按 Enter：").strip().lower() == "y"


def main():
    lcd = L.LCD()
    touch = Touch(lcd, use_adc=False)

    print("\n[1/3] 全速傳輸")
    draw(lcd, 0)
    fast = clean("畫面乾淨嗎？")

    print(f"\n[2/3] 放慢傳輸 (BUS_DELAY = {SLOW})")
    draw(lcd, SLOW)
    slow = clean("畫面乾淨嗎？")

    print("\n[3/3] 畫面不重畫，連續讀觸控 10 秒…")
    end = time.monotonic() + 10
    while time.monotonic() < end:
        touch.pressed()
    after = clean("和剛才比，沒有多出雜點嗎？")

    print("\n結論：")
    if not fast and slow:
        print(f"傳輸太快。panel_config.py 的 BUS_DELAY 保持 {SLOW} 就能解決。")
    if not fast and not slow:
        print("放慢也沒用，比較像接線問題。請把資料線和 LCD_WR、GND 插緊或換短，並拍照給 Claude。")
    if fast and not slow:
        print("結果不穩定，請再跑一次。")
    if slow and not after:
        print("讀觸控時干擾到螢幕。請把這個結果告訴 Claude。")
    if fast and slow and after:
        print("傳輸和觸控都正常，問題在面板的畫面。請拍照給 Claude。")
    lcd.close()


if __name__ == "__main__":
    main()
