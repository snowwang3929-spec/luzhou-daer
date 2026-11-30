"""可视化局后复盘仪：1:1 还原牌桌手牌、时间轴快切、精简三行对比、大贰口诀与一键重推演。"""

import tkinter as tk
from tkinter import messagebox

from card import Card
from coach import MODES, face
from training import (
    MistakeBook,
    _format_top_chi_lines,
    _format_top_discard_lines,
    _public_state_from_dict,
    _reconstruct_player,
    decode_card,
    extra_visible_cards_summary,
    group_hand_columns,
    pick_proverb,
    puzzle_from_review_record,
)
from ui_dialogs import (
    CARD_FONT,
    COLORS,
    center_dialog,
    draw_hand_tile,
    draw_mini_tile,
    draw_rounded_rect,
    draw_tall_active_card,
    play_sound,
)


def _is_record_optimal(record, mode):
    kind = record["snapshot"]["kind"]
    coach = record["coach"]
    chosen = record["chosen"]
    if kind == "discard":
        return face(chosen) in coach.recommended_faces(mode)
    if kind == "chi":
        best = coach.recommendation(mode)
        return chosen.rating(mode) == best.rating(mode)
    if kind == "baopai":
        return bool(chosen) == coach.recommend_baopai()
    return True


def _record_best_label(record, mode):
    kind = record["snapshot"]["kind"]
    coach = record["coach"]
    if kind == "discard":
        rec_faces = coach.recommended_faces(mode)
        if not rec_faces:
            return ""
        return "打 " + "/".join(Card(v, u).char for v, u in sorted(rec_faces))
    if kind == "chi":
        best = coach.recommendation(mode)
        return best.title
    if kind == "baopai":
        return "爆牌" if coach.recommend_baopai() else "不爆牌"
    return ""


def _record_chosen_label(record):
    kind = record["snapshot"]["kind"]
    chosen = record["chosen"]
    if kind == "discard":
        return f"打 {chosen.char}"
    if kind == "chi":
        return chosen.title
    if kind == "baopai":
        return "爆牌" if chosen else "不爆牌"
    return record.get("label", "")


class ReviewStudio:
    """独立可放大/全屏的可视化局后复盘窗口。"""

    def __init__(self, parent, records, mistake_book: MistakeBook = None,
                 initial_mode="平衡", sound_enabled=True,
                 on_replay_step=None, on_close=None):
        self.parent = parent
        self.records = list(records or [])
        self.mistake_book = mistake_book or MistakeBook()
        self.sound_enabled = bool(sound_enabled)
        self.on_replay_step = on_replay_step
        self.on_close = on_close

        self.win = tk.Toplevel(parent)
        self.win.title("泸州大贰 · 可视化局后复盘")
        self.win.configure(bg=COLORS["panel_deep"])
        self.win.minsize(1020, 700)
        # 不设 transient，保留 Windows 原生最小化/最大化按钮，支持自由放大
        self.win.resizable(True, True)
        center_dialog(self.win, parent, 1240, 820)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        self.mode_var = tk.StringVar(master=self.win, value=initial_mode if initial_mode in MODES else "平衡")
        self.only_mistakes_var = tk.BooleanVar(master=self.win, value=False)
        self.column_view = True
        self.visible_indices = []
        self.current_pos = 0  # 在 visible_indices 中的下标
        self._bookmarked_steps = set()
        self._current_full_text = ""
        self._current_proverb = None

        self._build_ui()
        self._bind_keys()
        # 如果本局有失误/分歧步，默认先跳到第一个分歧步（同时时间轴保留全部步骤，方便前后对照）
        self._refresh_timeline(prefer_first_mistake=True)

        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def close(self):
        if self.win.winfo_exists():
            self.win.destroy()
        if callable(self.on_close):
            self.on_close()

    # ================= 界面构建 =================
    def _build_ui(self):
        root = tk.Frame(self.win, bg=COLORS["felt_dark"], padx=14, pady=10)
        root.pack(fill="both", expand=True)
        self._root_box = root

        # ---- 1. 顶部体检总览栏 ----
        head = tk.Frame(root, bg=COLORS["felt_dark"])
        head.pack(fill="x")

        self.summary_var = tk.StringVar(value="本局可视化复盘")
        tk.Label(head, textvariable=self.summary_var, bg=COLORS["felt_dark"], fg=COLORS["gold"],
                 font=("微软雅黑", 14, "bold"), anchor="w").pack(side="left", fill="x", expand=True)

        self.btn_max = tk.Button(
            head, text="⛶ 最大化", command=self._toggle_maximize,
            bg=COLORS["panel"], fg=COLORS["text"], relief="flat", padx=10, pady=3,
            font=("微软雅黑", 9), cursor="hand2"
        )
        self.btn_max.pack(side="right", padx=(6, 0))

        self.btn_layout = tk.Button(
            head, text="切换平铺", command=self._toggle_hand_layout,
            bg=COLORS["panel"], fg=COLORS["text"], relief="flat", padx=10, pady=3,
            font=("微软雅黑", 9), cursor="hand2"
        )
        self.btn_layout.pack(side="right", padx=(6, 0))

        # ---- 2. 模式与筛选条 ----
        ctrl = tk.Frame(root, bg=COLORS["felt_dark"])
        ctrl.pack(fill="x", pady=(6, 6))

        tk.Label(ctrl, text="复盘目标：", bg=COLORS["felt_dark"], fg=COLORS["muted"],
                 font=("微软雅黑", 9)).pack(side="left")
        for m in MODES:
            tk.Radiobutton(
                ctrl, text=m, value=m, variable=self.mode_var,
                command=lambda: self._refresh_timeline(prefer_first_mistake=False),
                bg=COLORS["felt_dark"], fg=COLORS["text"], selectcolor=COLORS["panel_deep"],
                activebackground=COLORS["felt_dark"], activeforeground=COLORS["gold"],
                font=("微软雅黑", 9)
            ).pack(side="left", padx=3)

        tk.Checkbutton(
            ctrl, text="只看失误 / 分歧步", variable=self.only_mistakes_var,
            command=lambda: self._refresh_timeline(prefer_first_mistake=False),
            bg=COLORS["felt_dark"], fg="#ff9b8f", selectcolor=COLORS["panel_deep"],
            activebackground=COLORS["felt_dark"], activeforeground=COLORS["gold"],
            font=("微软雅黑", 9, "bold")
        ).pack(side="left", padx=(14, 0))

        tk.Label(
            ctrl, text="图例：★ 青色 = 推荐最优   × 红色 = 你当时所选   （支持 ← / → 键切换步骤）",
            bg=COLORS["felt_dark"], fg=COLORS["muted"], font=("微软雅黑", 8)
        ).pack(side="right")

        # ---- 3. 决策时间轴（横向可滚动按钮条） ----
        tl_outer = tk.Frame(root, bg=COLORS["panel"], padx=6, pady=6)
        tl_outer.pack(fill="x", pady=(0, 8))

        self.tl_canvas = tk.Canvas(tl_outer, bg=COLORS["panel"], height=40,
                                   highlightthickness=0, bd=0)
        self.tl_canvas.pack(side="top", fill="x")
        self.tl_scroll = tk.Scrollbar(tl_outer, orient="horizontal", command=self.tl_canvas.xview)
        self.tl_canvas.configure(xscrollcommand=self.tl_scroll.set)
        self.tl_inner = tk.Frame(self.tl_canvas, bg=COLORS["panel"])
        self.tl_window = self.tl_canvas.create_window((0, 0), window=self.tl_inner, anchor="nw")
        self.tl_inner.bind("<Configure>", self._sync_timeline_scroll)
        self.tl_canvas.bind("<Configure>", self._sync_timeline_scroll)

        # ---- 4. 中央 1:1 牌桌还原画布 ----
        self.canvas = tk.Canvas(root, bg=COLORS["felt"], height=360,
                                highlightthickness=2, highlightbackground=COLORS["rail"])
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._draw_board())

        # ---- 5. 底部精简对比 + 泸州大贰口诀 + 互动操作栏 ----
        card = tk.Frame(root, bg=COLORS["panel"], padx=14, pady=10)
        card.pack(fill="x", pady=(8, 0))

        self.verdict_var = tk.StringVar(value="")
        self.verdict_lbl = tk.Label(card, textvariable=self.verdict_var,
                                    bg=COLORS["panel"], fg=COLORS["gold"],
                                    font=("微软雅黑", 11, "bold"), anchor="w")
        self.verdict_lbl.pack(fill="x")

        # 醒目的「大贰口诀」横幅
        self.proverb_var = tk.StringVar(value="")
        self.proverb_lbl = tk.Label(
            card, textvariable=self.proverb_var,
            bg="#4f291c", fg=COLORS["gold"],
            font=("微软雅黑", 10, "bold"), anchor="w", justify="left",
            padx=10, pady=6, wraplength=1060
        )
        self.proverb_lbl.pack(fill="x", pady=(6, 6))

        # 精简三行对比与最优骨架（不堆长文本墙）
        cmp_wrap = tk.Frame(card, bg=COLORS["panel_deep"])
        cmp_wrap.pack(fill="x", pady=(0, 8))
        self.cmp_text = tk.Text(
            cmp_wrap, height=5, bg=COLORS["panel_deep"], fg=COLORS["text"],
            font=("微软雅黑", 9), wrap="word", bd=0, padx=10, pady=6, state="disabled"
        )
        cmp_sb = tk.Scrollbar(cmp_wrap, command=self.cmp_text.yview)
        cmp_sb.pack(side="right", fill="y")
        self.cmp_text.pack(side="left", fill="both", expand=True)
        self.cmp_text.configure(yscrollcommand=cmp_sb.set)

        # 底部操作按钮条
        btns = tk.Frame(card, bg=COLORS["panel"])
        btns.pack(fill="x")

        self.btn_prev = tk.Button(
            btns, text="← 上一步", command=lambda: self._step_by(-1),
            bg=COLORS["panel_deep"], fg=COLORS["text"], relief="flat", padx=12, pady=5,
            font=("微软雅黑", 9, "bold"), cursor="hand2"
        )
        self.btn_prev.pack(side="left")

        self.btn_next = tk.Button(
            btns, text="下一步 →", command=lambda: self._step_by(1),
            bg=COLORS["panel_deep"], fg=COLORS["text"], relief="flat", padx=12, pady=5,
            font=("微软雅黑", 9, "bold"), cursor="hand2"
        )
        self.btn_next.pack(side="left", padx=(6, 14))

        self.btn_full = tk.Button(
            btns, text="展开全部候选", command=self._show_full_details,
            bg=COLORS["panel_deep"], fg=COLORS["teal"], relief="flat", padx=12, pady=5,
            font=("微软雅黑", 9, "bold"), cursor="hand2"
        )
        self.btn_full.pack(side="left")

        self.btn_replay = tk.Button(
            btns, text="▶ 从这一手重推演", command=self._replay_current_step,
            bg=COLORS["jade"], fg="white", activebackground="#35cc9f",
            relief="flat", padx=14, pady=5, font=("微软雅黑", 9, "bold"), cursor="hand2"
        )
        self.btn_replay.pack(side="left", padx=8)

        self.btn_bookmark = tk.Button(
            btns, text="📕 收藏到错题本", command=self._bookmark_current_step,
            bg=COLORS["accent"], fg=COLORS["ink"], activebackground=COLORS["gold"],
            relief="flat", padx=14, pady=5, font=("微软雅黑", 9, "bold"), cursor="hand2"
        )
        self.btn_bookmark.pack(side="left")

        tk.Button(
            btns, text="返回牌桌", command=self.close,
            bg=COLORS["felt_light"], fg=COLORS["text"], relief="flat", padx=16, pady=5,
            font=("微软雅黑", 9, "bold"), cursor="hand2"
        ).pack(side="right")

        root.bind("<Configure>", self._on_resize)

    def _bind_keys(self):
        self.win.bind("<Left>", lambda e: self._step_by(-1))
        self.win.bind("<Right>", lambda e: self._step_by(1))
        self.win.bind("<Escape>", lambda e: self.close())

    def _on_resize(self, event):
        wrap = max(560, event.width - 64)
        self.proverb_lbl.configure(wraplength=wrap)

    def _sync_timeline_scroll(self, event=None):
        self.tl_canvas.configure(scrollregion=self.tl_canvas.bbox("all"))
        bbox = self.tl_canvas.bbox("all")
        if bbox and bbox[2] > self.tl_canvas.winfo_width():
            if not self.tl_scroll.winfo_ismapped():
                self.tl_scroll.pack(side="bottom", fill="x", pady=(4, 0))
        else:
            if self.tl_scroll.winfo_ismapped():
                self.tl_scroll.pack_forget()

    def _toggle_maximize(self):
        try:
            if self.win.state() == "zoomed":
                self.win.state("normal")
                self.btn_max.configure(text="⛶ 最大化")
            else:
                self.win.state("zoomed")
                self.btn_max.configure(text="❐ 还原")
        except tk.TclError:
            pass

    def _toggle_hand_layout(self):
        self.column_view = not self.column_view
        self.btn_layout.configure(text="切换平铺" if self.column_view else "切换竖列")
        self._draw_board()

    def _set_cmp_text(self, content):
        self.cmp_text.configure(state="normal")
        self.cmp_text.delete("1.0", "end")
        self.cmp_text.insert("1.0", content)
        self.cmp_text.configure(state="disabled")

    # ================= 时间轴与步骤切换 =================
    def _refresh_timeline(self, prefer_first_mistake=False):
        mode = self.mode_var.get()
        total = len(self.records)
        optimal_flags = [_is_record_optimal(rec, mode) for rec in self.records]
        matches = sum(1 for ok in optimal_flags if ok)
        mistakes = total - matches

        if total == 0:
            self.summary_var.set("本局可视化复盘 · 尚无决策记录")
        else:
            rate = int(round(matches * 100 / total))
            self.summary_var.set(
                f"本局可视化复盘 · 共 {total} 步 · 吻合率 {rate}% · 分歧/失误 {mistakes} 步"
            )

        only_err = self.only_mistakes_var.get()
        prev_record_idx = (
            self.visible_indices[self.current_pos]
            if self.visible_indices and 0 <= self.current_pos < len(self.visible_indices)
            else None
        )
        self.visible_indices = [
            idx for idx, ok in enumerate(optimal_flags)
            if (not only_err) or (not ok)
        ]

        if not self.visible_indices:
            self.current_pos = 0
        elif prefer_first_mistake:
            first_err = next((pos for pos, idx in enumerate(self.visible_indices) if not optimal_flags[idx]), 0)
            self.current_pos = first_err
        elif prev_record_idx in self.visible_indices:
            self.current_pos = self.visible_indices.index(prev_record_idx)
        else:
            self.current_pos = min(self.current_pos, len(self.visible_indices) - 1)

        self._rebuild_timeline_pills(optimal_flags)
        self._render_current_step()

    def _rebuild_timeline_pills(self, optimal_flags):
        for w in self.tl_inner.winfo_children():
            w.destroy()

        if not self.visible_indices:
            msg = "本局尚无决策记录。" if not self.records else "🎉 本局该目标下全部分析均吻合最优解，没有分歧步！"
            tk.Label(self.tl_inner, text=msg, bg=COLORS["panel"], fg=COLORS["teal"],
                     font=("微软雅黑", 9, "bold"), padx=8, pady=6).pack(side="left")
            return

        for pos, rec_idx in enumerate(self.visible_indices):
            rec = self.records[rec_idx]
            ok = optimal_flags[rec_idx]
            step_no = rec.get("step", rec_idx + 1)
            short = _record_chosen_label(rec)
            active = (pos == self.current_pos)
            icon = "✅" if ok else "❗"
            bg = COLORS["gold"] if active else (COLORS["panel_deep"] if ok else "#5b242a")
            fg = COLORS["ink"] if active else (COLORS["text"] if ok else "#ffaca3")
            btn = tk.Button(
                self.tl_inner,
                text=f"#{step_no} {short} {icon}",
                command=lambda p=pos: self._select_pos(p),
                bg=bg, fg=fg, activebackground=COLORS["gold"], activeforeground=COLORS["ink"],
                relief="flat", padx=9, pady=4,
                font=("微软雅黑", 9, "bold" if active or not ok else "normal"),
                cursor="hand2"
            )
            btn.pack(side="left", padx=3, pady=2)

    def _select_pos(self, pos):
        if not self.visible_indices:
            return
        self.current_pos = max(0, min(pos, len(self.visible_indices) - 1))
        mode = self.mode_var.get()
        optimal_flags = [_is_record_optimal(rec, mode) for rec in self.records]
        self._rebuild_timeline_pills(optimal_flags)
        self._render_current_step()

    def _step_by(self, delta):
        if not self.visible_indices:
            return
        nxt = self.current_pos + delta
        if 0 <= nxt < len(self.visible_indices):
            self._select_pos(nxt)

    def _current_record(self):
        if not self.visible_indices or not (0 <= self.current_pos < len(self.visible_indices)):
            return None
        return self.records[self.visible_indices[self.current_pos]]

    # ================= 当前步骤渲染 =================
    def _render_current_step(self):
        rec = self._current_record()
        has_rec = rec is not None

        for btn in (self.btn_full, self.btn_replay, self.btn_bookmark):
            btn.configure(state="normal" if has_rec else "disabled")
        self.btn_prev.configure(state="normal" if (has_rec and self.current_pos > 0) else "disabled")
        self.btn_next.configure(
            state="normal" if (has_rec and self.current_pos + 1 < len(self.visible_indices)) else "disabled"
        )

        if not has_rec:
            self._current_full_text = ""
            self._current_proverb = None
            if not self.records:
                self.verdict_var.set("本局还没有吃牌、出牌或爆牌记录——打完一手后再来复盘吧！")
                self.proverb_var.set("💡 【大局口诀】先定暗坎与二七十，再留两面大小搭 —— 实战时放心独立思考，打完一键回看全过程。")
                self._set_cmp_text("系统会在对战过程中静默记录你的每一次关键决策与当时完整牌面，不打扰出牌节奏。")
            else:
                self.verdict_var.set("🎉 当前筛选下没有失误或分歧步！取消勾选「只看失误/分歧步」可浏览全部步骤。")
                self.proverb_var.set("💡 【复盘心得】本局每一步都和最优策略高度吻合，继续保持这种大局观！")
                self._set_cmp_text("可以切换上方的「快胡 / 多赢」目标，看看在不同打法风格下是否还有可以进阶的细微取舍。")
            self._draw_board()
            return

        mode = self.mode_var.get()
        snap = rec["snapshot"]
        kind = snap["kind"]
        player = _reconstruct_player(snap)
        ps = _public_state_from_dict(snap)
        coach = rec["coach"]
        chosen = rec["chosen"]
        step_no = rec.get("step", self.visible_indices[self.current_pos] + 1)
        ok = _is_record_optimal(rec, mode)
        chosen_lbl = _record_chosen_label(rec)
        best_lbl = _record_best_label(rec, mode)

        # 手牌 >= 9 张自动默认竖列视图
        if len(snap["hand"]) < 9 and self.column_view:
            self.column_view = False
            self.btn_layout.configure(text="切换竖列")
        elif len(snap["hand"]) >= 9 and not self.column_view:
            self.column_view = True
            self.btn_layout.configure(text="切换平铺")

        if ok:
            self.verdict_var.set(f"✅ 第 {step_no} 步（{rec['action']}）· 你选了「{chosen_lbl}」，完全吻合 {mode} 最优解！")
            self.verdict_lbl.configure(fg=COLORS["gold"])
        else:
            self.verdict_var.set(f"❗ 第 {step_no} 步（{rec['action']}）· 你选了「{chosen_lbl}」，{mode} 目标建议「{best_lbl}」")
            self.verdict_lbl.configure(fg="#ff9b8f")

        # 情境匹配口诀
        proverb = pick_proverb(player, ps, kind, coach, chosen=chosen, mode=mode)
        self._current_proverb = proverb
        self.proverb_var.set(f"💡 【{proverb['tag']}】{proverb['motto']} —— {proverb['note']}")

        # 精简三行对比 + 大局骨架
        if kind == "discard":
            review_line = coach.review(chosen, mode)
            top_lines = _format_top_discard_lines(player, ps, coach, chosen, mode)
            compact = f"{review_line}\n{top_lines}"
        elif kind == "chi":
            review_line = coach.review(chosen, mode)
            top_lines = _format_top_chi_lines(coach, chosen, mode)
            compact = f"{review_line}\n{top_lines}"
        else:
            title, detail = coach.summary()
            compact = f"你选了「{chosen_lbl}」 · {title}\n{detail}"
        self._set_cmp_text(compact)
        self._current_full_text = coach.details(mode)

        # 收藏按钮状态
        if step_no in self._bookmarked_steps:
            self.btn_bookmark.configure(text="✓ 已收藏到错题本", bg=COLORS["panel_deep"], fg=COLORS["teal"])
        else:
            self.btn_bookmark.configure(text="📕 收藏到错题本", bg=COLORS["accent"], fg=COLORS["ink"])

        self._draw_board()

    # ================= 1:1 牌桌可视化还原 =================
    def _draw_board(self):
        c = self.canvas
        c.delete("all")
        W = c.winfo_width() if c.winfo_width() > 20 else 1100
        H = c.winfo_height() if c.winfo_height() > 20 else 360

        draw_rounded_rect(c, 8, 8, W - 8, H - 8, r=10, fill=COLORS["felt"], outline="#8c4752", width=1)
        c.create_text(W / 2, 56, text="牌面复盘", fill="#632832", font=(CARD_FONT, 38, "bold"))

        rec = self._current_record()
        if rec is None:
            msg = "等待决策记录" if not self.records else "本局表现出色，无失误分歧步"
            c.create_text(W / 2, H / 2, text=msg, fill=COLORS["muted"], font=("微软雅黑", 14, "bold"))
            return

        mode = self.mode_var.get()
        snap = rec["snapshot"]
        kind = snap["kind"]
        player = _reconstruct_player(snap)
        ps = _public_state_from_dict(snap)
        target = decode_card(snap["target_card"]) if "target_card" in snap else None
        coach = rec["coach"]
        chosen = rec["chosen"]
        step_no = rec.get("step", self.visible_indices[self.current_pos] + 1)

        dead_xi = player.calculate_dead_xi()
        kan_xi = player.calculate_hand_kan_xi()
        red_cnt = player.count_red_all()
        need_pair = " · [需留将]" if player.has_four_group() else ""
        info = (
            f"第 {step_no} 步 · {rec['action']}  |  手牌 {len(player.raw_cards)} 张 · "
            f"底牌剩 {ps.bottom_count} 张 · 明息 {dead_xi} · 暗坎 {kan_xi} · 红字 {red_cnt}{need_pair}"
        )
        if player.passed_chi:
            bans = "".join(Card(v, u).char for v, u in sorted(player.passed_chi))
            info += f" · 禁吃: {bans}"
        c.create_text(20, 22, text=info, anchor="w", fill=COLORS["gold"], font=("微软雅黑", 9, "bold"))

        # 左上：我的副露
        if player.public_cards:
            tile = 26
            gap = 4
            c.create_text(20, 44, text=f"当时副露 ({len(player.public_cards)}组)",
                          anchor="w", fill=COLORS["muted"], font=("微软雅黑", 8, "bold"))
            for g_i, group in enumerate(player.public_cards):
                gx = 20 + g_i * (tile + gap)
                short = {"吃牌": "吃", "比牌": "比", "碰牌": "碰", "招牌": "招", "隆牌": "隆"}.get(group[0], "")
                c.create_text(gx + tile / 2, 60, text=short, fill=COLORS["muted"], font=("微软雅黑", 7))
                for r_i, card in enumerate(group[1:]):
                    draw_mini_tile(c, gx, 68 + r_i * (tile + 2), tile, card)

        # 右上：场上已见其他牌
        others = extra_visible_cards_summary(player, ps, target)
        if others:
            c.create_text(W - 20, 44, text="当时场上已见牌（废牌/对手明牌）",
                          anchor="e", fill=COLORS["teal"], font=("微软雅黑", 8, "bold"))
            tile = 25
            oy = 60
            per_row = 5
            for idx, (card, seen_cnt, rem_cnt) in enumerate(others[:10]):
                col = idx % per_row
                row = idx // per_row
                tx = W - 20 - (col + 1) * (tile + 34) + 34
                ty = oy + row * (tile + 14)
                dead = (rem_cnt == 0)
                draw_mini_tile(c, tx, ty, tile, card,
                               outline=COLORS["danger"] if dead else COLORS["gold"],
                               outline_width=2 if dead else 1)
                c.create_text(tx + tile + 4, ty + 7, text=f"×{seen_cnt}", anchor="w",
                              fill=COLORS["text"], font=("微软雅黑", 8, "bold"))
                c.create_text(tx + tile + 4, ty + 19, text="绝张" if dead else f"剩{rem_cnt}",
                              anchor="w", fill="#ff8f85" if dead else COLORS["muted"],
                              font=("微软雅黑", 7))

        # 吃牌步：中上方展示来牌
        if kind == "chi" and target is not None:
            source = snap.get("source", "接炮")
            badge = "你摸到" if source == "自摸" else "上家亮出"
            draw_tall_active_card(c, W / 2 - 26, 44, 52, 102, target, badge=badge)

        # 计算手牌高亮集合
        best_faces = set()
        chosen_face = None
        if kind == "discard":
            best_faces = coach.recommended_faces(mode)
            chosen_face = face(chosen)
        elif kind == "chi":
            best_opt = coach.recommendation(mode)
            if best_opt.plan is not None:
                best_faces = {face(card) for grp in best_opt.plan for card in grp}

        hand = list(player.raw_cards)
        if not hand:
            return
        if self.column_view:
            self._draw_hand_in_columns(c, hand, W, H, kind, best_faces, chosen_face)
        else:
            self._draw_hand_flat(c, hand, W, H, kind, best_faces, chosen_face)

    def _tile_style(self, card, best_faces, chosen_face):
        f = face(card)
        if f in best_faces and f == chosen_face:
            return COLORS["gold"], 3, True, "★"
        if f in best_faces:
            return COLORS["teal"], 3, True, "★"
        if f == chosen_face:
            return COLORS["danger"], 3, False, "×"
        return COLORS["card_edge"], 1, False, ""

    def _draw_hand_in_columns(self, c, hand, W, H, kind, best_faces, chosen_face):
        cols = group_hand_columns(hand)
        num_cols = len(cols)
        max_w = W - 64
        gap = 5
        card_w = min(64, max(44, int((max_w - max(0, num_cols - 1) * gap) // max(1, num_cols))))
        max_stack = max(len(col) for col in cols)
        avail_h = max(150, H - (170 if kind == "chi" else 125))
        step_y = min(56, max(36, int((avail_h - 68) // max(1, max_stack - 1)))) if max_stack > 1 else 54
        bottom_h = min(74, max(54, int(card_w * 1.15)))

        total_w = num_cols * card_w + max(0, num_cols - 1) * gap
        start_x = (W - total_w) / 2
        baseline_y = H - 18

        for col_idx, col in enumerate(cols):
            cx = start_x + col_idx * (card_w + gap)
            n = len(col)
            col_top = baseline_y - bottom_h - (n - 1) * step_y
            for k, card in enumerate(col):
                is_bottom = (k == n - 1)
                h = bottom_h if is_bottom else step_y + 4
                y = col_top + k * step_y
                outline, ow, lifted, badge = self._tile_style(card, best_faces, chosen_face)
                if lifted:
                    y -= 6
                draw_hand_tile(c, cx, y, card_w, h, card,
                               outline=outline, outline_width=ow,
                               is_bottom=is_bottom, lifted=lifted)
                if badge:
                    badge_color = COLORS["gold"] if outline == COLORS["gold"] else (
                        COLORS["teal"] if badge == "★" else COLORS["danger"]
                    )
                    c.create_text(cx + card_w - 11, y + 10, text=badge,
                                  fill=badge_color, font=("微软雅黑", 10, "bold"))

    def _draw_hand_flat(self, c, hand, W, H, kind, best_faces, chosen_face):
        n = len(hand)
        max_w = W - 40
        gap = 4
        card_w = min(64, max(36, int((max_w - max(0, n - 1) * gap) // max(1, n))))
        card_h = min(84, max(58, int(card_w * 1.32)))
        total_w = n * card_w + max(0, n - 1) * gap
        start_x = (W - total_w) / 2
        y_base = H - card_h - 24

        for i, card in enumerate(hand):
            cx = start_x + i * (card_w + gap)
            cy = y_base
            outline, ow, lifted, badge = self._tile_style(card, best_faces, chosen_face)
            if lifted:
                cy -= 10
            draw_hand_tile(c, cx, cy, card_w, card_h, card,
                           outline=outline, outline_width=ow, is_bottom=True, lifted=lifted)
            if badge:
                if outline == COLORS["gold"]:
                    txt, col = "★一致", COLORS["gold"]
                elif badge == "★":
                    txt, col = "★最优", COLORS["teal"]
                else:
                    txt, col = "×你打", "#ff8f85"
                c.create_text(cx + card_w / 2, cy - 10, text=txt,
                              fill=col, font=("微软雅黑", 8, "bold"))

    # ================= 互动操作：全候选 / 重推演 / 收藏 =================
    def _show_full_details(self):
        if not self._current_full_text:
            return
        dlg = tk.Toplevel(self.win)
        dlg.title("全部候选牌理明细")
        dlg.configure(bg=COLORS["panel"])
        dlg.resizable(True, True)
        center_dialog(dlg, self.win, 780, 560)
        txt = tk.Text(dlg, bg=COLORS["panel_deep"], fg=COLORS["text"],
                      font=("微软雅黑", 10), wrap="word", bd=0, padx=14, pady=12)
        sb = tk.Scrollbar(dlg, command=txt.yview)
        sb.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)
        txt.configure(yscrollcommand=sb.set)
        txt.insert("1.0", self._current_full_text)
        txt.configure(state="disabled")
        tk.Button(dlg, text="关闭", command=dlg.destroy, bg=COLORS["accent"], fg=COLORS["ink"],
                  relief="flat", font=("微软雅黑", 10, "bold"), pady=6, cursor="hand2").pack(fill="x")
        dlg.grab_set()

    def _replay_current_step(self):
        rec = self._current_record()
        if rec is None:
            return
        puzzle = puzzle_from_review_record(rec, mode=self.mode_var.get())
        if callable(self.on_replay_step):
            self.on_replay_step(puzzle)
            return
        from ui_training import open_training_studio
        open_training_studio(
            self.win,
            mistake_book=self.mistake_book,
            initial_tab="puzzles",
            sound_enabled=self.sound_enabled,
            custom_puzzle=puzzle,
        )

    def _bookmark_current_step(self):
        rec = self._current_record()
        if rec is None:
            return
        mode = self.mode_var.get()
        step_no = rec.get("step", self.visible_indices[self.current_pos] + 1)
        chosen_lbl = _record_chosen_label(rec)
        best_lbl = _record_best_label(rec, mode)
        ok = _is_record_optimal(rec, mode)
        tag = "复盘好手" if ok else "复盘收藏"
        self.mistake_book.add_manual_snapshot(
            rec["snapshot"],
            mode=mode,
            chosen_label=chosen_lbl,
            best_label=best_lbl,
            reason=rec.get("review", ""),
            tag=tag,
        )
        self._bookmarked_steps.add(step_no)
        self.btn_bookmark.configure(text="✓ 已收藏到错题本", bg=COLORS["panel_deep"], fg=COLORS["teal"])
        play_sound("select", enabled=self.sound_enabled)


def open_review_studio(parent, records, mistake_book=None, initial_mode="平衡",
                       sound_enabled=True, on_replay_step=None, on_close=None):
    return ReviewStudio(
        parent,
        records=records,
        mistake_book=mistake_book,
        initial_mode=initial_mode,
        sound_enabled=sound_enabled,
        on_replay_step=on_replay_step,
        on_close=on_close,
    )
