"""图形界面共用样式、字牌绘制、轻音效及独立弹窗组件。"""

from pathlib import Path
import sys
import threading
import tkinter as tk

SOUNDS_DIR = Path(__file__).resolve().parent / "sounds"

# 经典酒红牌桌 + 暖金木框 + 象牙字牌配色
COLORS = {
    "felt": "#73333d",
    "felt_light": "#853d49",
    "felt_dark": "#5c252e",
    "rail": "#b27c40",
    "rail_hi": "#d7a762",
    "rail_dark": "#6d451e",
    "room": "#233c42",
    "room_dark": "#182c31",
    "panel": "#3f1c23",
    "panel_deep": "#2f1419",
    "gold": "#f0c869",
    "text": "#f7f1e3",
    "muted": "#c9b3b7",
    "accent": "#e29a3b",
    "danger": "#c84337",
    "jade": "#2ab58d",
    "teal": "#3fd1c2",
    "card": "#f6efe0",
    "card_claim": "#d7d0c3",
    "card_edge": "#cbbba0",
    "card_back": "#a72330",
    "red_ink": "#c6281c",
    "ink": "#1a1a1a",
}

CARD_FONT = "楷体"

SOUND_TONES = {
    "select": ((660, 35),),
    "draw": ((520, 40),),
    "discard": ((420, 45),),
    "chi": ((587, 55), (740, 65)),
    "peng": ((659, 60), (880, 75)),
    "zhao": ((523, 55), (659, 55), (988, 90)),
    "long": ((440, 55), (587, 55), (880, 100)),
    "baopai": ((784, 70), (1046, 110)),
    "hu": ((523, 65), (659, 65), (784, 70), (1046, 150)),
}


def _play_mp3_win(path: Path):
    """使用 Windows 内置 winmm MCI 播放用户自行放入的 .mp3，零第三方依赖。"""
    import ctypes
    alias = f"daer_sfx_{threading.get_ident()}"
    mci = ctypes.windll.winmm.mciSendStringW
    mci(f'close {alias}', None, 0, 0)
    if mci(f'open "{path}" type mpegvideo alias {alias}', None, 0, 0) == 0:
        mci(f'play {alias} wait', None, 0, 0)
        mci(f'close {alias}', None, 0, 0)


def play_sound(event, enabled=True):
    """优先播放 sounds/<event>.wav（或 .mp3），缺失时退回轻微提示音，绝不阻塞界面。"""
    if not enabled or not sys.platform.startswith("win"):
        return
    wav_path = SOUNDS_DIR / f"{event}.wav"
    if wav_path.is_file():
        try:
            import winsound
            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            return
        except Exception:
            pass
    mp3_path = SOUNDS_DIR / f"{event}.mp3"
    if mp3_path.is_file():
        threading.Thread(target=_play_mp3_win, args=(mp3_path,), daemon=True).start()
        return

    tones = SOUND_TONES.get(event)
    if not tones:
        return
    try:
        import winsound
    except ImportError:
        return

    def _worker():
        for freq, dur in tones:
            try:
                winsound.Beep(freq, dur)
            except Exception:
                break

    threading.Thread(target=_worker, daemon=True).start()


def draw_rounded_rect(canvas, x1, y1, x2, y2, r=8, **kwargs):
    """在 Canvas 上绘制圆角矩形。"""
    r = max(1, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    points = (
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    )
    return canvas.create_polygon(points, smooth=True, **kwargs)


def draw_hand_tile(canvas, x, y, w, h, card, tag=None, outline=None, outline_width=1,
                   is_bottom=True, lifted=False):
    """绘制手牌区的大号象牙字牌（仿经典竖列叠牌造型，楷体大字清晰易辨）。"""
    # 投影
    canvas.create_rectangle(x + 2, y + 3, x + w + 2, y + h + 3,
                            fill="#441b22", outline="", tags=tag)
    # 牌身
    bg = "#fffaf0" if lifted else COLORS["card"]
    rect = canvas.create_rectangle(
        x, y, x + w, y + h,
        fill=bg,
        outline=outline or COLORS["card_edge"],
        width=outline_width,
        tags=tag,
    )
    # 细内框增加纸牌质感
    if w >= 40:
        canvas.create_rectangle(x + 2, y + 2, x + w - 2, y + h - 2,
                                fill="", outline="#eadfca", width=1, tags=tag)
    ink = COLORS["red_ink"] if card.is_red else COLORS["ink"]
    font_size = max(18, min(34, int(w * 0.56)))
    text_y = y + (h * 0.45 if is_bottom else h * 0.46)
    canvas.create_text(
        x + w / 2, text_y,
        text=card.char,
        fill=ink,
        font=(CARD_FONT, font_size, "bold"),
        tags=tag,
    )
    if is_bottom and h >= 62:
        # 底部装饰三点（与参考图一致）
        canvas.create_text(
            x + w / 2, y + h - 7,
            text="· • ·",
            fill="#c9b89c",
            font=("微软雅黑", 7),
            tags=tag,
        )
    return rect


def draw_mini_tile(canvas, x, y, size, card, tag=None, claimed=False, outline=None, outline_width=1):
    """绘制紧凑型方形副露/废牌字牌（参考图两侧副露与顶部废牌样式）。"""
    bg = COLORS["card_claim"] if claimed else COLORS["card"]
    canvas.create_rectangle(x + 1, y + 1, x + size + 1, y + size + 1,
                            fill="#3e1820", outline="", tags=tag)
    rect = canvas.create_rectangle(
        x, y, x + size, y + size,
        fill=bg,
        outline=outline or "#bba98d",
        width=outline_width,
        tags=tag,
    )
    ink = COLORS["red_ink"] if card.is_red else COLORS["ink"]
    font_size = max(10, int(size * 0.62))
    canvas.create_text(
        x + size / 2, y + size / 2,
        text=card.char,
        fill=ink,
        font=(CARD_FONT, font_size, "bold"),
        tags=tag,
    )
    return rect


def draw_tall_active_card(canvas, x, y, w, h, card, tag=None, badge=None, outline=None):
    """绘制摸牌/出牌时亮在牌桌上的长条大字牌（上下呼应，视觉醒目）。"""
    border = outline or COLORS["gold"]
    canvas.create_rectangle(x + 3, y + 4, x + w + 3, y + h + 4,
                            fill="#3b151c", outline="", tags=tag)
    canvas.create_rectangle(x, y, x + w, y + h,
                            fill="#fbf6ea", outline=border, width=3, tags=tag)
    canvas.create_rectangle(x + 3, y + 3, x + w - 3, y + h - 3,
                            fill="", outline="#e2d4b8", width=1, tags=tag)
    ink = COLORS["red_ink"] if card.is_red else COLORS["ink"]
    font_size = max(18, int(w * 0.54))
    canvas.create_text(x + w / 2, y + h * 0.28, text=card.char,
                       fill=ink, font=(CARD_FONT, font_size, "bold"), tags=tag)
    canvas.create_line(x + 8, y + h * 0.5, x + w - 8, y + h * 0.5,
                       fill="#e5d8bf", width=1, tags=tag)
    canvas.create_text(x + w / 2, y + h * 0.72, text=card.char,
                       fill=ink, font=(CARD_FONT, font_size, "bold"), tags=tag)
    if badge:
        canvas.create_text(x + w / 2, y - 12, text=badge,
                           fill=border, font=("微软雅黑", 9, "bold"), tags=tag)


def draw_deck_center(canvas, cx, cy, bottom_count, top_card=None):
    """绘制桌面上方中央的底牌堆（红花牌背横压，参考图风格）。"""
    # 底层竖牌（展示当前摸牌或背影）
    vw, vh = 42, 92
    x0, y0 = cx - vw / 2, cy - vh / 2
    canvas.create_rectangle(x0 + 2, y0 + 3, x0 + vw + 2, y0 + vh + 3, fill="#3c161d", outline="")
    canvas.create_rectangle(x0, y0, x0 + vw, y0 + vh, fill=COLORS["card"], outline="#cbbba0", width=1)
    if top_card is not None:
        ink = COLORS["red_ink"] if top_card.is_red else COLORS["ink"]
        canvas.create_text(cx, y0 + 17, text=top_card.char, fill=ink, font=(CARD_FONT, 19, "bold"))
        canvas.create_text(cx, y0 + vh - 17, text=top_card.char, fill=ink, font=(CARD_FONT, 19, "bold"))
    else:
        canvas.create_text(cx, y0 + 18, text="大", fill="#9d8d76", font=(CARD_FONT, 15, "bold"))
        canvas.create_text(cx, y0 + vh - 18, text="贰", fill="#9d8d76", font=(CARD_FONT, 15, "bold"))

    # 横压红花牌背
    hw, hh = 96, 30
    hx, hy = cx - hw / 2, cy - hh / 2
    canvas.create_rectangle(hx + 2, hy + 3, hx + hw + 2, hy + hh + 3, fill="#3c161d", outline="")
    canvas.create_rectangle(hx, hy, hx + hw, hy + hh, fill="#f7f1e3", outline="#cbbba0", width=1)
    canvas.create_rectangle(hx + 3, hy + 3, hx + hw - 3, hy + hh - 3,
                            fill=COLORS["card_back"], outline="#e3a87b", width=1)
    # 简约菱纹点缀
    for dx in range(12, hw - 10, 14):
        canvas.create_oval(hx + dx - 3, cy - 3, hx + dx + 3, cy + 3,
                           outline="#f0b6a0", width=1)


def draw_card_shape(canvas, x, y, w, h, card, tag=None, partial=False, small=False,
                    outline=None, outline_width=1):
    """兼容弹窗与结算页使用的长条字牌绘制函数。"""
    canvas.create_rectangle(x + 1, y + 2, x + w + 1, y + h + 2, fill="#38141a",
                            outline="", tags=tag)
    canvas.create_rectangle(x, y, x + w, y + h, fill=COLORS["card"],
                            outline=outline or COLORS["card_edge"],
                            width=outline_width, tags=tag)
    big_color = COLORS["red_ink"] if card.is_red else COLORS["ink"]
    font_size = min(17, max(9, w - 4)) if small else 26
    text_y = y + h * 0.28
    canvas.create_text(x + w / 2, text_y, text=card.char,
                       fill=big_color, font=(CARD_FONT, font_size, "bold"), tags=tag)
    canvas.create_text(x + w / 2, y + h - 8, text=str(card.value),
                       fill="#a69a88", font=("微软雅黑", 6 if small else 7), tags=tag)


def center_dialog(dialog, parent, width, height):
    parent.update_idletasks()
    px, py = parent.winfo_rootx(), parent.winfo_rooty()
    pw, ph = parent.winfo_width(), parent.winfo_height()
    if not parent.winfo_viewable() or pw <= 1 or ph <= 1:
        sw, sh = dialog.winfo_screenwidth(), dialog.winfo_screenheight()
        x, y = max(0, (sw - width) // 2), max(0, (sh - height) // 2)
    else:
        x = max(0, px + (pw - width) // 2)
        y = max(0, py + (ph - height) // 2)
    dialog.geometry(f"{width}x{height}+{x}+{y}")


def show_setup_dialog(root, defaults=None):
    """开局设置弹窗：选择局数、座位、AI 难度、对手性格、提示与音效开关。"""
    from ai import AI_PERSONALITIES

    cfg = {
        "total_rounds": 3,
        "human_id": 1,
        "ai_strategy": "counting",
        "ai_personality": "random",
        "coach_enabled": False,
        "sound_enabled": True,
    }
    if defaults:
        cfg.update(defaults)

    parent_visible = bool(root.winfo_viewable())
    dialog = tk.Toplevel(root)
    dialog.title("泸州大贰 · 开局设置")
    dialog.configure(bg=COLORS["felt_dark"])
    if parent_visible:
        dialog.transient(root)
    dialog.resizable(False, False)
    center_dialog(dialog, root, 530, 520)

    panel = tk.Frame(dialog, bg=COLORS["felt_dark"], padx=26, pady=20)
    panel.pack(fill="both", expand=True)

    tk.Label(panel, text="泸州大贰 · 老八开", bg=COLORS["felt_dark"], fg=COLORS["gold"],
             font=(CARD_FONT, 24, "bold")).pack(anchor="w")
    tk.Label(panel, text="自定义牌局设置与对手牌风后开始对战", bg=COLORS["felt_dark"], fg=COLORS["muted"],
             font=("微软雅黑", 10)).pack(anchor="w", pady=(2, 12))

    rounds_var = tk.IntVar(value=cfg["total_rounds"])
    seat_var = tk.IntVar(value=cfg["human_id"])
    ai_var = tk.StringVar(value=cfg["ai_strategy"])
    persona_var = tk.StringVar(value=cfg.get("ai_personality", "random"))
    coach_var = tk.BooleanVar(value=cfg["coach_enabled"])
    sound_var = tk.BooleanVar(value=cfg["sound_enabled"])

    def add_row(label):
        row = tk.Frame(panel, bg=COLORS["panel"], padx=12, pady=8)
        row.pack(fill="x", pady=5)
        tk.Label(row, text=label, width=9, anchor="w", bg=COLORS["panel"], fg=COLORS["gold"],
                 font=("微软雅黑", 10, "bold")).pack(side="left")
        return row

    r_rounds = add_row("对战局数")
    for count in (1, 3, 5, 8):
        tk.Radiobutton(r_rounds, text=f"{count} 局", value=count, variable=rounds_var,
                       bg=COLORS["panel"], fg=COLORS["text"], selectcolor=COLORS["panel_deep"],
                       activebackground=COLORS["panel"], activeforeground=COLORS["gold"],
                       font=("微软雅黑", 10)).pack(side="left", padx=6)

    r_seat = add_row("你的座位")
    for seat, name in ((1, "玩家 1（首庄）"), (2, "玩家 2"), (3, "玩家 3")):
        tk.Radiobutton(r_seat, text=name, value=seat, variable=seat_var,
                       bg=COLORS["panel"], fg=COLORS["text"], selectcolor=COLORS["panel_deep"],
                       activebackground=COLORS["panel"], activeforeground=COLORS["gold"],
                       font=("微软雅黑", 10)).pack(side="left", padx=4)

    r_ai = add_row("AI 难度")
    for strategy, name in (("counting", "进阶（数牌）"), ("legacy", "休闲（基础）")):
        tk.Radiobutton(r_ai, text=name, value=strategy, variable=ai_var,
                       bg=COLORS["panel"], fg=COLORS["text"], selectcolor=COLORS["panel_deep"],
                       activebackground=COLORS["panel"], activeforeground=COLORS["gold"],
                       font=("微软雅黑", 10)).pack(side="left", padx=8)

    persona_box = tk.Frame(panel, bg=COLORS["panel"], padx=12, pady=8)
    persona_box.pack(fill="x", pady=5)
    p_top = tk.Frame(persona_box, bg=COLORS["panel"])
    p_top.pack(fill="x")
    tk.Label(p_top, text="对手性格", width=9, anchor="w", bg=COLORS["panel"], fg=COLORS["gold"],
             font=("微软雅黑", 10, "bold")).pack(side="left")

    persona_descs = {
        "random": "两位 AI 随机分配不同牌风（如快胡 + 大牌），最贴近真实牌桌",
        **{k: f"{v.name}：{v.description}" for k, v in AI_PERSONALITIES.items()},
    }
    persona_desc_var = tk.StringVar(value=persona_descs.get(persona_var.get(), persona_descs["random"]))

    def _on_persona_pick():
        persona_desc_var.set(persona_descs.get(persona_var.get(), ""))

    for key, label in (("random", "随机混搭"), ("balanced", "均衡"),
                       ("fast", "快胡"), ("big", "大牌"), ("stealth", "闷牌")):
        tk.Radiobutton(p_top, text=label, value=key, variable=persona_var,
                       command=_on_persona_pick,
                       bg=COLORS["panel"], fg=COLORS["text"], selectcolor=COLORS["panel_deep"],
                       activebackground=COLORS["panel"], activeforeground=COLORS["gold"],
                       font=("微软雅黑", 9)).pack(side="left", padx=3)
    tk.Label(persona_box, textvariable=persona_desc_var, bg=COLORS["panel"], fg=COLORS["teal"],
             font=("微软雅黑", 8), anchor="w").pack(fill="x", padx=(78, 0), pady=(4, 0))

    r_opts = add_row("辅助功能")
    tk.Checkbutton(r_opts, text="实战提示边框（局后默认可复盘）", variable=coach_var,
                   bg=COLORS["panel"], fg=COLORS["text"], selectcolor=COLORS["panel_deep"],
                   activebackground=COLORS["panel"], activeforeground=COLORS["gold"],
                   font=("微软雅黑", 9)).pack(side="left", padx=4)
    tk.Checkbutton(r_opts, text="轻提示音效", variable=sound_var,
                   bg=COLORS["panel"], fg=COLORS["text"], selectcolor=COLORS["panel_deep"],
                   activebackground=COLORS["panel"], activeforeground=COLORS["gold"],
                   font=("微软雅黑", 9)).pack(side="left", padx=4)

    result = {"value": None}
    done_var = tk.BooleanVar(master=dialog, value=False)

    def confirm():
        result["value"] = {
            "total_rounds": rounds_var.get(),
            "human_id": seat_var.get(),
            "ai_strategy": ai_var.get(),
            "ai_personality": persona_var.get(),
            "coach_enabled": coach_var.get(),
            "sound_enabled": sound_var.get(),
        }
        done_var.set(True)

    def cancel():
        result["value"] = None
        done_var.set(True)

    def open_training():
        from ui_training import open_training_studio
        studio = open_training_studio(dialog, sound_enabled=sound_var.get())
        studio.win.grab_set()
        dialog.wait_window(studio.win)
        if dialog.winfo_exists():
            if parent_visible:
                dialog.grab_set()
            dialog.lift()
            dialog.focus_force()

    btns = tk.Frame(panel, bg=COLORS["felt_dark"])
    btns.pack(fill="x", pady=(18, 0))
    tk.Button(btns, text="取消", command=cancel, bg=COLORS["panel"], fg=COLORS["muted"],
              relief="flat", padx=14, pady=7, font=("微软雅黑", 10), cursor="hand2").pack(side="left")
    tk.Button(btns, text="残局挑战 / 错题本", command=open_training, bg=COLORS["jade"],
              fg="white", activebackground="#35cc9f", relief="flat", padx=14, pady=7,
              font=("微软雅黑", 10, "bold"), cursor="hand2").pack(side="left", padx=10)
    start_btn = tk.Button(btns, text="开始牌局", command=confirm, bg=COLORS["accent"],
                          fg=COLORS["ink"], activebackground=COLORS["gold"], relief="flat",
                          padx=22, pady=7, font=("微软雅黑", 11, "bold"), cursor="hand2")
    start_btn.pack(side="right")

    dialog.protocol("WM_DELETE_WINDOW", cancel)
    dialog.bind("<Return>", lambda event: confirm())
    dialog.bind("<Escape>", lambda event: cancel())
    dialog.deiconify()
    dialog.update_idletasks()
    dialog.lift()
    dialog.focus_force()
    if parent_visible:
        dialog.grab_set()
    start_btn.focus_set()
    dialog.wait_variable(done_var)
    if dialog.winfo_exists():
        if parent_visible:
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
        dialog.destroy()
    return result["value"]


def _render_winning_groups(parent, settlement):
    """在结算弹窗内以微型字牌卡片展示赢家的完整胡牌拆牌。"""
    groups = settlement.get("groups") or []
    if not groups:
        return
    winning_card = settlement.get("winning_card")
    box = tk.LabelFrame(parent, text="  胡牌牌型拆解  ", bg=COLORS["panel"], fg=COLORS["gold"],
                        font=("微软雅黑", 9, "bold"), bd=0, padx=8, pady=6)
    box.pack(fill="x", pady=(0, 12))

    canvas = tk.Canvas(box, bg=COLORS["panel_deep"], height=106, highlightthickness=0, bd=0)
    canvas.pack(fill="x")
    x = 10
    for group in groups:
        cards = group.get("cards") or []
        kind = group.get("kind", "")
        xi = group.get("xi", 0)
        label = f"{kind}·{xi}息" if xi > 0 else kind
        group_w = max(54, len(cards) * 32 + 4)
        canvas.create_text(x + group_w / 2, 13, text=label,
                           fill=COLORS["gold"] if xi > 0 else COLORS["muted"],
                           font=("微软雅黑", 8, "bold"))
        cx = x + max(0, (group_w - len(cards) * 32) // 2)
        for card in cards:
            is_win = winning_card is not None and card is winning_card
            draw_card_shape(canvas, cx, 26, 28, 66, card, small=True,
                            outline=COLORS["gold"] if is_win else COLORS["card_edge"],
                            outline_width=2 if is_win else 1)
            if is_win:
                canvas.create_text(cx + 14, 98, text="胡", fill=COLORS["gold"],
                                   font=("微软雅黑", 7, "bold"))
            cx += 32
        x += group_w + 14
    canvas.configure(scrollregion=(0, 0, x + 6, 106))
    if x > 660:
        scroll = tk.Scrollbar(box, orient="horizontal", command=canvas.xview)
        scroll.pack(fill="x")
        canvas.configure(xscrollcommand=scroll.set)


def show_round_summary_dialog(ui, report):
    """每局结算弹窗：含胡牌牌型拆解、加档明细、得分表、复盘入口。"""
    dialog = tk.Toplevel(ui.root)
    ui._round_dialog = dialog
    dialog.title(f"第 {report['round']} 局结算")
    dialog.configure(bg=COLORS["felt_dark"])
    dialog.transient(ui.root)
    dialog.resizable(False, False)

    settlement = report["settlement"]
    height = 670 if (settlement and settlement.get("groups")) else 540
    center_dialog(dialog, ui.root, 720, height)

    panel = tk.Frame(dialog, bg=COLORS["felt_dark"], padx=24, pady=18)
    panel.pack(fill="both", expand=True)

    tk.Label(panel, text=f"第 {report['round']} / {report['total_rounds']} 局 · 得分汇报",
             bg=COLORS["felt_dark"], fg=COLORS["gold"], font=("微软雅黑", 18, "bold")).pack(anchor="w")

    if settlement is not None:
        hu_type = settlement.get("hu_type", "胡牌")
        dead_xi = settlement.get("dead_xi", 0)
        live_xi = settlement.get("live_xi", 0)
        red_count = settlement.get("red_count", 0)
        detail = (f"玩家 {settlement['winner']} {hu_type} · {settlement['tier']} 档"
                  f" · 每家付 {settlement['points']} 点 · 共 {settlement['xi']} 息"
                  f"（死息 {dead_xi} + 活息 {live_xi}，红字 {red_count}）")
    elif report["winner"] is None:
        detail = "流局 · 本局得分不变"
    else:
        detail = "牌局已结束 · 得分以实际结算为准"

    tk.Label(panel, text=detail, bg=COLORS["felt_dark"], fg=COLORS["text"],
             font=("微软雅黑", 11), wraplength=660, justify="left").pack(anchor="w", pady=(8, 10))

    if settlement is not None and settlement.get("bonuses"):
        tk.Label(panel, text="加档：" + "；".join(settlement["bonuses"]),
                 bg=COLORS["felt_dark"], fg=COLORS["gold"], font=("微软雅黑", 10),
                 wraplength=660, justify="left").pack(anchor="w", pady=(0, 10))

    if settlement is not None:
        _render_winning_groups(panel, settlement)

    table = tk.Frame(panel, bg=COLORS["panel"], padx=10, pady=8)
    table.pack(fill="x")
    for col, title in enumerate(("玩家", "本局得分", "累计得分", "胡牌次数")):
        table.columnconfigure(col, weight=1)
        tk.Label(table, text=title, bg=COLORS["panel"], fg=COLORS["muted"],
                 font=("微软雅黑", 10)).grid(row=0, column=col, sticky="ew", pady=(2, 8))
    for row, score in enumerate(report["scores"], start=1):
        delta = score["round_score"]
        if score["is_human"]:
            tag = "（你）"
        else:
            badge = score.get("personality_badge")
            tag = f"（AI·{badge}）" if badge else "（AI）"
        values = (f"玩家 {score['player_id']}{tag}",
                  f"{delta:+d}" if delta else "0", str(score["total_score"]), str(score["win_count"]))
        for col, value in enumerate(values):
            color = COLORS["gold"] if col == 1 and delta > 0 else (
                "#f0998a" if col == 1 and delta < 0 else COLORS["text"])
            tk.Label(table, text=value, bg=COLORS["panel"], fg=color,
                     font=("微软雅黑", 12, "bold")).grid(row=row, column=col, sticky="ew", pady=7)

    next_text = ("本次游戏已完成，点击查看总成绩" if report["is_final"]
                 else f"下一局庄家：玩家 {report['next_dealer']}")
    tk.Label(panel, text=next_text, bg=COLORS["felt_dark"], fg=COLORS["muted"],
             font=("微软雅黑", 10)).pack(anchor="w", pady=(14, 10))

    footer = tk.Frame(panel, bg=COLORS["felt_dark"])
    footer.pack(fill="x")
    err_cnt = sum(1 for r in ui._coach_reviews if not r.get("correct", True))
    review_btn_text = (
        f"本局可视化复盘（{len(ui._coach_reviews)} 步 · ❗{err_cnt} 分歧）"
        if err_cnt else f"本局可视化复盘（{len(ui._coach_reviews)} 步）"
    )
    tk.Button(footer, text=review_btn_text,
              command=ui._show_coach_details, bg=COLORS["panel"], fg=COLORS["teal"],
              relief="flat", padx=12, pady=7, font=("微软雅黑", 10, "bold"), cursor="hand2").pack(side="left")

    done_var = tk.BooleanVar(master=dialog, value=False)
    action_out = {"value": "back"}

    def finish(action):
        action_out["value"] = action
        done_var.set(True)

    button = tk.Button(footer, text="查看总成绩" if report["is_final"] else "开始下一局",
                       command=lambda: finish("next"), bg=COLORS["accent"], fg=COLORS["ink"],
                       activebackground=COLORS["gold"], relief="flat", padx=22, pady=7,
                       font=("微软雅黑", 11, "bold"), cursor="hand2")
    button.pack(side="right")
    tk.Button(footer, text="返回看全桌亮牌", command=lambda: finish("back"),
              bg=COLORS["panel"], fg=COLORS["text"], relief="flat", padx=14, pady=7,
              font=("微软雅黑", 10), cursor="hand2").pack(side="right", padx=(0, 8))

    dialog.protocol("WM_DELETE_WINDOW", lambda: finish("back"))
    dialog.bind("<Return>", lambda event: finish("next"))
    dialog.bind("<Escape>", lambda event: finish("back"))
    dialog.grab_set()
    button.focus_set()
    try:
        dialog.wait_variable(done_var)
    finally:
        ui._round_dialog = None
        if not ui._closed and dialog.winfo_exists():
            dialog.grab_release()
            dialog.destroy()
    return action_out["value"]


def show_match_finished_dialog(ui, game):
    """整场结束弹窗：展示最终排名，并提供“再来一局 / 修改设置 / 退出”。"""
    dialog = tk.Toplevel(ui.root)
    dialog.title("比赛结束 · 总成绩")
    dialog.configure(bg=COLORS["felt_dark"])
    dialog.transient(ui.root)
    dialog.resizable(False, False)
    center_dialog(dialog, ui.root, 540, 390)

    panel = tk.Frame(dialog, bg=COLORS["felt_dark"], padx=26, pady=22)
    panel.pack(fill="both", expand=True)

    ranked = sorted(game.players, key=lambda p: (p.total_score, p.win_count), reverse=True)
    champion = ranked[0]
    champ_tag = "（你）" if champion.is_human else "（AI）"
    tk.Label(panel, text="本场对战已结束", bg=COLORS["felt_dark"], fg=COLORS["gold"],
             font=("微软雅黑", 19, "bold")).pack(anchor="w")
    tk.Label(panel, text=f"总冠军：玩家 {champion.player_id}{champ_tag} · {champion.total_score:+d} 点",
             bg=COLORS["felt_dark"], fg=COLORS["text"], font=("微软雅黑", 12, "bold")).pack(anchor="w", pady=(6, 14))

    table = tk.Frame(panel, bg=COLORS["panel"], padx=12, pady=10)
    table.pack(fill="x")
    for col, title in enumerate(("名次", "玩家", "累计得分", "胡牌次数")):
        table.columnconfigure(col, weight=1)
        tk.Label(table, text=title, bg=COLORS["panel"], fg=COLORS["muted"],
                 font=("微软雅黑", 10)).grid(row=0, column=col, sticky="ew", pady=(0, 6))
    for rank_no, player in enumerate(ranked, start=1):
        if player.is_human:
            name = f"玩家 {player.player_id}（你）"
        else:
            badge = game.get_ai_personality(player.player_id).badge if hasattr(game, "get_ai_personality") else ""
            name = f"玩家 {player.player_id}（AI·{badge}）" if badge else f"玩家 {player.player_id}（AI）"
        score_str = f"{player.total_score:+d}" if player.total_score else "0"
        row_color = COLORS["gold"] if rank_no == 1 else COLORS["text"]
        for col, text in enumerate((f"第 {rank_no} 名", name, score_str, f"{player.win_count} 次")):
            tk.Label(table, text=text, bg=COLORS["panel"], fg=row_color,
                     font=("微软雅黑", 11, "bold")).grid(row=rank_no, column=col, sticky="ew", pady=6)

    choice = {"action": "quit"}
    done_var = tk.BooleanVar(master=dialog, value=False)

    def pick(action):
        choice["action"] = action
        done_var.set(True)

    btns = tk.Frame(panel, bg=COLORS["felt_dark"])
    btns.pack(fill="x", pady=(22, 0))
    tk.Button(btns, text="退出游戏", command=lambda: pick("quit"), bg=COLORS["danger"],
              fg="white", relief="flat", padx=16, pady=7, font=("微软雅黑", 10, "bold"),
              cursor="hand2").pack(side="left")
    tk.Button(btns, text="修改设置再开", command=lambda: pick("setup"), bg=COLORS["panel"],
              fg=COLORS["text"], relief="flat", padx=16, pady=7, font=("微软雅黑", 10, "bold"),
              cursor="hand2").pack(side="left", padx=10)
    again_btn = tk.Button(btns, text="再来一局", command=lambda: pick("replay"),
                          bg=COLORS["accent"], fg=COLORS["ink"], activebackground=COLORS["gold"],
                          relief="flat", padx=24, pady=7, font=("微软雅黑", 11, "bold"),
                          cursor="hand2")
    again_btn.pack(side="right")

    dialog.protocol("WM_DELETE_WINDOW", lambda: pick("quit"))
    dialog.bind("<Return>", lambda event: pick("replay"))
    dialog.bind("<Escape>", lambda event: pick("quit"))
    dialog.grab_set()
    again_btn.focus_set()
    dialog.wait_variable(done_var)
    if dialog.winfo_exists():
        dialog.grab_release()
        dialog.destroy()
    return choice["action"]
