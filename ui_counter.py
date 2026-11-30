"""实战记牌助手（默认关闭，按需开启）：严格基于玩家可见牌实时统计剩余未见张数、绝张、禁吃与当前听口。"""

import tkinter as tk

from card import Card
from ui_dialogs import CARD_FONT, COLORS, draw_rounded_rect


def compute_card_counter_state(game, player, active_card=None):
    """只使用 player 手牌、三家明牌、三家废牌堆与当前桌面亮牌计算记牌数据（绝不读取对手暗牌或底牌顺序）。"""
    ps = game._ai_public_state(player, visible_card=active_card)

    # 区分「在我手牌里」和「在场上公开牌里」的张数，方便一眼分辨
    hand_counts = [0] * 20
    for c in player.raw_cards:
        hand_counts[(c.value - 1) * 2 + int(c.is_upper)] += 1

    # 当前若处于非出牌态，计算当前直接听口（用来给听牌加金色「听」框）
    waiting_faces = set()
    waiting_summary = []
    if player.raw_cards:
        for v, u, rem, xi, tier, pts in player.get_waiting_details(ps):
            waiting_faces.add((v, u))
            waiting_summary.append((Card(v, u), rem, tier))

    entries = []
    dead_cards = []
    thin_cards = []
    for upper in (False, True):
        for value in range(1, 11):
            idx = (value - 1) * 2 + int(upper)
            seen = int(ps.visible_counts[idx])
            unseen = max(0, 4 - seen)
            in_hand = hand_counts[idx]
            on_table = max(0, seen - in_hand)
            card = Card(value, upper)
            is_wait = (value, upper) in waiting_faces
            is_banned = (value, upper) in player.passed_chi
            if unseen == 0:
                dead_cards.append(card)
            elif unseen == 1:
                thin_cards.append(card)
            entries.append({
                "card": card,
                "value": value,
                "is_upper": upper,
                "seen": seen,
                "unseen": unseen,
                "in_hand": in_hand,
                "on_table": on_table,
                "is_wait": is_wait,
                "is_banned": is_banned,
            })

    total_seen_table = sum(e["on_table"] for e in entries)
    return {
        "bottom_count": ps.bottom_count,
        "total_seen_table": total_seen_table,
        "entries": entries,
        "dead_cards": dead_cards,
        "thin_cards": thin_cards,
        "waiting_summary": waiting_summary,
    }


class CardCounterWindow:
    """独立可拖拽、可置顶、可缩放的 2×10 实战记牌助手小窗。"""

    def __init__(self, parent, on_visibility_change=None):
        self.parent = parent
        self.on_visibility_change = on_visibility_change
        self._state = None

        self.win = tk.Toplevel(parent)
        self.win.title("泸州大贰 · 实战记牌助手")
        self.win.configure(bg=COLORS["panel_deep"])
        self.win.minsize(620, 260)
        self.win.resizable(True, True)

        # 默认放在主窗口右上方，不遮挡手牌区
        parent.update_idletasks()
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        pw = parent.winfo_width() if parent.winfo_width() > 100 else 1360
        w, h = 680, 290
        x = max(20, px + pw - w - 24)
        y = max(20, py + 48)
        self.win.geometry(f"{w}x{h}+{x}+{y}")

        self.topmost_var = tk.BooleanVar(master=self.win, value=True)
        self._apply_topmost()

        self.win.withdraw()
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        self.win.bind("<Unmap>", lambda e: self._notify_vis())
        self.win.bind("<Map>", lambda e: self._notify_vis())

        self._build_ui()

    def _notify_vis(self):
        if callable(self.on_visibility_change):
            try:
                self.parent.after_idle(self.on_visibility_change)
            except tk.TclError:
                pass

    def _apply_topmost(self):
        try:
            self.win.attributes("-topmost", bool(self.topmost_var.get()))
        except tk.TclError:
            pass

    def is_visible(self):
        return self.win.winfo_exists() and self.win.state() == "normal"

    def show(self):
        if not self.win.winfo_exists():
            return
        self.win.deiconify()
        self.win.lift()
        self._apply_topmost()
        self._draw_grid()
        self._notify_vis()

    def hide(self):
        if self.win.winfo_exists():
            self.win.withdraw()
        self._notify_vis()

    def destroy(self):
        if self.win.winfo_exists():
            self.win.destroy()

    def _build_ui(self):
        top = tk.Frame(self.win, bg=COLORS["panel"], padx=10, pady=6)
        top.pack(fill="x")

        self.head_var = tk.StringVar(value="实战记牌助手 · 仅统计可见牌（未见张可能在底牌或对手暗牌中）")
        tk.Label(top, textvariable=self.head_var, bg=COLORS["panel"], fg=COLORS["gold"],
                 font=("微软雅黑", 9, "bold"), anchor="w").pack(side="left", fill="x", expand=True)

        tk.Checkbutton(
            top, text="窗口置顶", variable=self.topmost_var, command=self._apply_topmost,
            bg=COLORS["panel"], fg=COLORS["text"], selectcolor=COLORS["panel_deep"],
            activebackground=COLORS["panel"], activeforeground=COLORS["gold"],
            font=("微软雅黑", 8)
        ).pack(side="right")

        self.canvas = tk.Canvas(self.win, bg=COLORS["felt_dark"], highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True, padx=6, pady=6)
        self.canvas.bind("<Configure>", lambda e: self._draw_grid())

        footer = tk.Frame(self.win, bg=COLORS["panel"], padx=10, pady=5)
        footer.pack(fill="x")
        self.foot_var = tk.StringVar(value="图例：金框=当前听口 · 红标=绝张(剩0) · 橙标=剩1张 · 禁=已过吃")
        tk.Label(footer, textvariable=self.foot_var, bg=COLORS["panel"], fg=COLORS["muted"],
                 font=("微软雅黑", 8), anchor="w").pack(side="left", fill="x", expand=True)

    def update_state(self, state):
        self._state = state
        dead_n = len(state["dead_cards"])
        thin_n = len(state["thin_cards"])
        self.head_var.set(
            f"底牌剩 {state['bottom_count']} 张  ·  场上已亮 {state['total_seen_table']} 张  ·  "
            f"绝张 {dead_n} 种  ·  仅剩1张 {thin_n} 种"
        )

        parts = []
        if state["waiting_summary"]:
            waits = "、".join(f"{c.char}(剩{rem})" for c, rem, _ in state["waiting_summary"][:5])
            parts.append(f"当前听口：{waits}")
        if state["dead_cards"]:
            deads = "".join(c.char for c in state["dead_cards"][:10])
            parts.append(f"绝张：{deads}")
        if not parts:
            parts.append("当前尚无绝张 · 数字显示剩余未见张数（手=手牌，桌=场上已亮）")
        self.foot_var.set("   |   ".join(parts))

        if self.is_visible():
            self._draw_grid()

    def _draw_grid(self):
        if not self.canvas.winfo_exists():
            return
        c = self.canvas
        c.delete("all")
        if self._state is None:
            return

        W = c.winfo_width() if c.winfo_width() > 40 else 668
        H = c.winfo_height() if c.winfo_height() > 40 else 196

        pad_x = 8
        pad_y = 6
        label_w = 24
        gap_x = 5
        gap_y = 8
        cell_w = max(44, (W - pad_x * 2 - label_w - gap_x * 9) / 10.0)
        cell_h = max(72, (H - pad_y * 2 - gap_y) / 2.0)

        row_titles = ("小", "大")
        entries = self._state["entries"]
        for row_idx in range(2):
            ry = pad_y + row_idx * (cell_h + gap_y)
            c.create_text(
                pad_x + label_w / 2 - 2, ry + cell_h / 2,
                text=row_titles[row_idx], fill=COLORS["gold"],
                font=("微软雅黑", 10, "bold"),
            )
            for col_idx in range(10):
                item = entries[row_idx * 10 + col_idx]
                card = item["card"]
                unseen = item["unseen"]
                cx = pad_x + label_w + col_idx * (cell_w + gap_x)

                # 背景与边框配色：绝张灰暗红框、听口金框、其余象牙白
                if unseen == 0:
                    fill = "#4c383b"
                    outline = COLORS["danger"]
                    ow = 2
                elif item["is_wait"]:
                    fill = "#fff8e6"
                    outline = COLORS["gold"]
                    ow = 3
                else:
                    fill = COLORS["card"]
                    outline = "#bba98d"
                    ow = 1

                draw_rounded_rect(c, cx, ry, cx + cell_w, ry + cell_h, r=6,
                                  fill=fill, outline=outline, width=ow)

                # 字牌主字（楷体）
                if unseen == 0:
                    ink = "#b98d93"
                else:
                    ink = COLORS["red_ink"] if card.is_red else COLORS["ink"]
                char_size = max(16, min(25, int(min(cell_w * 0.44, cell_h * 0.34))))
                c.create_text(
                    cx + cell_w / 2, ry + cell_h * 0.33,
                    text=card.char, fill=ink,
                    font=(CARD_FONT, char_size, "bold"),
                )

                # 左上角小标：「听」或「禁」
                if item["is_wait"]:
                    c.create_text(cx + 9, ry + 10, text="听", fill="#c47f00",
                                  font=("微软雅黑", 8, "bold"))
                elif item["is_banned"]:
                    c.create_text(cx + 9, ry + 10, text="禁", fill="#c85a17",
                                  font=("微软雅黑", 7, "bold"))

                # 中下部：剩余未见张数胶囊
                pill_h = 18
                py1 = ry + cell_h - 33
                py2 = py1 + pill_h
                if unseen == 0:
                    p_bg, p_fg, p_txt = "#9e2b2b", "white", "绝张"
                elif unseen == 1:
                    p_bg, p_fg, p_txt = "#9b5816", "#ffe394", "剩 1"
                elif unseen == 4:
                    p_bg, p_fg, p_txt = "#1c5a4a", "#7cf0dc", "剩 4"
                else:
                    p_bg, p_fg, p_txt = "#3d2228", COLORS["text"], f"剩 {unseen}"

                draw_rounded_rect(c, cx + 4, py1, cx + cell_w - 4, py2, r=4,
                                  fill=p_bg, outline="")
                c.create_text(cx + cell_w / 2, (py1 + py2) / 2, text=p_txt,
                              fill=p_fg, font=("微软雅黑", 8, "bold"))

                # 最底行：手牌 / 场上分布明细
                sub = f"手{item['in_hand']} 桌{item['on_table']}" if (item["in_hand"] or item["on_table"]) else "未见"
                sub_color = "#c9b3b7" if unseen == 0 else "#756556"
                c.create_text(cx + cell_w / 2, ry + cell_h - 8, text=sub,
                              fill=sub_color, font=("微软雅黑", 7))
