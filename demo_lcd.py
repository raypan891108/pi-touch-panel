"""第一步：點亮螢幕。看到紅、綠、藍、色條和文字就代表接線與晶片設定正確。"""
import time

import lcd as L


def main():
    lcd = L.LCD()
    for name, color in [("紅", L.RED), ("綠", L.GREEN), ("藍", L.BLUE)]:
        t = time.perf_counter()
        lcd.fill(color)
        print(f"{name}：全螢幕填色 {time.perf_counter() - t:.2f} 秒")
        time.sleep(0.5)

    bars = [L.WHITE, L.YELLOW, L.CYAN, L.GREEN, L.RED, L.BLUE, L.GRAY, L.BLACK]
    print("色條：由左到右應為 白、黃、青、綠、紅、藍、灰、黑，共 8 條直條（停 5 秒）")
    w = lcd.width // len(bars)
    for i, color in enumerate(bars):
        lcd.rect(i * w, 0, w, lcd.height, color)
    time.sleep(5)
    print("文字：左上角應出現黑底白字 Hello Pi 4，色條維持不變")
    try:
        lcd.text(10, 10, "Hello Pi 4", L.WHITE, L.BLACK, 32)
    except ImportError:
        print("沒有 Pillow，略過文字：sudo apt install python3-pil")
    lcd.close()
    print("完成。畫面會停在這裡，這是正常的。")


if __name__ == "__main__":
    main()
