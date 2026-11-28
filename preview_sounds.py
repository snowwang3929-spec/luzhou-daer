"""泸州大贰音效试听小工具：一键点击试听 sounds/ 下的全部音效。"""

from pathlib import Path
import tkinter as tk
from ui_dialogs import COLORS, SOUNDS_DIR, play_sound

LABELS = [
    ("select", "选牌轻叩 (select)"),
    ("draw", "摸底牌滑牌 (draw)"),
    ("discard", "出牌拍桌 (discard)"),
    ("pass", "过牌轻响 (pass)"),
    ("chi", "吃牌喊牌 (chi)"),
    ("peng", "碰牌喊牌 (peng)"),
    ("zhao", "招牌喊牌 (zhao)"),
    ("long", "隆牌喊牌 (long)"),
    ("baopai", "爆牌喊牌 (baopai)"),
    ("hu", "胡牌庆祝 (hu)"),
]


def main():
    root = tk.Tk()
    root.title("泸州大贰 · 音效试听台")
    root.configure(bg=COLORS["felt_dark"])
    root.geometry("420x520")
    root.resizable(False, False)

    tk.Label(root, text="音效试听台", bg=COLORS["felt_dark"], fg=COLORS["gold"],
             font=("微软雅黑", 16, "bold")).pack(pady=(16, 4))
    tk.Label(root, text=f"音效目录：{SOUNDS_DIR}", bg=COLORS["felt_dark"], fg=COLORS["muted"],
             font=("微软雅黑", 8), wraplength=380).pack(pady=(0, 12))

    body = tk.Frame(root, bg=COLORS["felt_dark"], padx=24)
    body.pack(fill="both", expand=True)

    for key, label in LABELS:
        exists = (SOUNDS_DIR / f"{key}.wav").exists() or (SOUNDS_DIR / f"{key}.mp3").exists()
        status = "WAV" if (SOUNDS_DIR / f"{key}.wav").exists() else ("MP3" if exists else "Beep兜底")
        row = tk.Frame(body, bg=COLORS["panel"], padx=10, pady=5)
        row.pack(fill="x", pady=4)
        tk.Label(row, text=label, bg=COLORS["panel"], fg=COLORS["text"],
                 font=("微软雅黑", 10)).pack(side="left")
        tk.Label(row, text=status, bg=COLORS["panel"], fg=COLORS["muted"],
                 font=("微软雅黑", 8)).pack(side="left", padx=8)
        tk.Button(row, text="试听 ▶", command=lambda k=key: play_sound(k, enabled=True),
                  bg=COLORS["accent"], fg=COLORS["ink"], activebackground=COLORS["gold"],
                  relief="flat", padx=12, pady=2, font=("微软雅黑", 9, "bold"),
                  cursor="hand2").pack(side="right")

    tk.Label(root, text="提示：把你喜欢的 .wav 或 .mp3 按同名替换进 sounds/ 即可直接生效",
             bg=COLORS["felt_dark"], fg=COLORS["muted"], font=("微软雅黑", 8)).pack(pady=10)
    root.mainloop()


if __name__ == "__main__":
    main()
