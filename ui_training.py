"""交互式「大局观 / 残局挑战 & 实战错题本」训练室窗口。"""

import tkinter as tk
from tkinter import messagebox

from card import Card
from coach import MODES, face
from training import (
    MistakeBook,
    Puzzle,
    advance_puzzle_step,
    build_puzzle_context,
    evaluate_puzzle_answer,
    extra_visible_cards_summary,
    generate_random_puzzle,
    get_curated_puzzles,
    group_hand_columns,
    puzzle_from_mistake,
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

CATEGORIES = ("全部", "大局观", "吃牌抉择", "何切取舍", "记牌避死听", "红字卡点", "爆牌判断")


class TrainingStudio:
    """独立可放大/全屏的大局观残局挑战与实战错题重练窗口。"""

    def __init__(self, parent, mistake_book: MistakeBook = None,
                 initial_tab="puzzles", sound_enabled=True, on_close=None,
                 custom_puzzle: Puzzle = None):
        self.parent = parent
        self.mistake_book = mistake_book or MistakeBook()
        self.sound_enabled = bool(sound_enabled)
        self.on_close = on_close

        self.win = tk.Toplevel(parent)
        self.win.title("泸州大贰 · 大局观残局挑战 & 实战错题本")
        self.win.configure(bg=COLORS["panel_deep"])
        self.win.minsize(1040, 700)
        # 不设 transient，保留 Windows 原生最小化/最大化按钮并支持自由拉伸放大
        self.win.resizable(True, True)
        center_dialog(self.win, parent, 1280, 820)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        self.tab = initial_tab  # "puzzles" | "mistakes"
        self.category = "全部"
        self.only_pending = tk.BooleanVar(master=self.win, value=True)
        self.mode_var = tk.StringVar(master=self.win, value="平衡")
        self.column_view = True  # True: 仿牌桌底对齐竖列叠牌；False: 全展开平铺

        self.curated_puzzles = get_curated_puzzles()
        self.solved_ids = set()
        self.session_correct = 0
        self.session_total = 0

        self.current_puzzle: Puzzle = None
        self.current_context = None  # (player, ps, coach, target)
        self.answered = False
        self.last_result = None
        self.last_answer = None
        self.chosen_face = None
        self.best_faces = set()
        self.show_tip = False
        self._card_hitboxes = []

        self._build_ui()
        self._switch_tab(self.tab)
        if custom_puzzle is not None:
            self.load_custom_puzzle(custom_puzzle)

        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def load_custom_puzzle(self, puzzle: Puzzle):
        """加载来自局后复盘或外部构造的指定局面进行互动重推演。"""
        self._load_puzzle(puzzle)
        if self.win.winfo_exists():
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
        root_box = tk.Frame(self.win, bg=COLORS["panel_deep"])
        root_box.pack(fill="both", expand=True)

        # ---- 左侧目录栏 ----
        sidebar = tk.Frame(root_box, bg=COLORS["panel"], width=320)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        tabs = tk.Frame(sidebar, bg=COLORS["panel_deep"], padx=6, pady=6)
        tabs.pack(fill="x")
        self.btn_tab_puzzles = tk.Button(
            tabs, text="大局观 / 残局", command=lambda: self._switch_tab("puzzles"),
            font=("微软雅黑", 10, "bold"), relief="flat", pady=6, cursor="hand2"
        )
        self.btn_tab_puzzles.pack(side="left", fill="x", expand=True, padx=(0, 3))
        self.btn_tab_mistakes = tk.Button(
            tabs, text="实战错题本", command=lambda: self._switch_tab("mistakes"),
            font=("微软雅黑", 10, "bold"), relief="flat", pady=6, cursor="hand2"
        )
        self.btn_tab_mistakes.pack(side="left", fill="x", expand=True, padx=(3, 0))

        self.filter_bar = tk.Frame(sidebar, bg=COLORS["panel"], padx=8, pady=6)
        self.filter_bar.pack(fill="x")

        list_wrap = tk.Frame(sidebar, bg=COLORS["panel_deep"], padx=4, pady=4)
        list_wrap.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self.listbox = tk.Listbox(
            list_wrap, bg=COLORS["panel_deep"], fg=COLORS["text"],
            selectbackground=COLORS["felt_light"], selectforeground=COLORS["gold"],
            font=("微软雅黑", 9), bd=0, highlightthickness=0, activestyle="none"
        )
        sb = tk.Scrollbar(list_wrap, command=self.listbox.yview)
        sb.pack(side="right", fill="y")
        self.listbox.pack(side="left", fill="both", expand=True)
        self.listbox.configure(yscrollcommand=sb.set)
        self.listbox.bind("<<ListboxSelect>>", self._on_list_select)

        self.sidebar_footer = tk.Frame(sidebar, bg=COLORS["panel"], padx=8, pady=8)
        self.sidebar_footer.pack(fill="x")

        # ---- 右侧交互题台 ----
        stage = tk.Frame(root_box, bg=COLORS["felt_dark"], padx=14, pady=10)
        self._stage = stage
        stage.pack(side="left", fill="both", expand=True)

        # 顶栏：标题 + 最大化按钮 + 成绩统计
        head = tk.Frame(stage, bg=COLORS["felt_dark"])
        head.pack(fill="x")
        self.title_var = tk.StringVar(value="请从左侧选择一道大局观残局或错题")
        tk.Label(head, textvariable=self.title_var, bg=COLORS["felt_dark"], fg=COLORS["gold"],
                 font=("微软雅黑", 14, "bold"), anchor="w").pack(side="left", fill="x", expand=True)

        self.btn_max = tk.Button(
            head, text="⛶ 最大化", command=self._toggle_maximize,
            bg=COLORS["panel"], fg=COLORS["text"], relief="flat", padx=10, pady=3,
            font=("微软雅黑", 9), cursor="hand2"
        )
        self.btn_max.pack(side="right", padx=(6, 0))

        self.stats_var = tk.StringVar(value="本轮 0/0")
        tk.Label(head, textvariable=self.stats_var, bg=COLORS["panel"], fg=COLORS["teal"],
                 font=("微软雅黑", 9, "bold"), padx=10, pady=3).pack(side="right")

        mode_bar = tk.Frame(stage, bg=COLORS["felt_dark"])
        mode_bar.pack(fill="x", pady=(4, 6))
        tk.Label(mode_bar, text="判题目标：", bg=COLORS["felt_dark"], fg=COLORS["muted"],
                 font=("微软雅黑", 9)).pack(side="left")
        for m in MODES:
            tk.Radiobutton(
                mode_bar, text=m, value=m, variable=self.mode_var,
                command=self._on_mode_change, bg=COLORS["felt_dark"], fg=COLORS["text"],
                selectcolor=COLORS["panel_deep"], activebackground=COLORS["felt_dark"],
                activeforeground=COLORS["gold"], font=("微软雅黑", 9)
            ).pack(side="left", padx=3)

        self.btn_tip = tk.Button(
            mode_bar, text="💡 思路提示", command=self._toggle_tip,
            bg=COLORS["panel"], fg=COLORS["gold"], relief="flat", padx=10, pady=2,
            font=("微软雅黑", 9), cursor="hand2"
        )
        self.btn_tip.pack(side="right")
        self.btn_layout = tk.Button(
            mode_bar, text="切换平铺", command=self._toggle_hand_layout,
            bg=COLORS["panel"], fg=COLORS["text"], relief="flat", padx=10, pady=2,
            font=("微软雅黑", 9), cursor="hand2"
        )
        self.btn_layout.pack(side="right", padx=(0, 6))

        # 题面描述 + 可折叠提示
        prompt_box = tk.Frame(stage, bg=COLORS["panel"], padx=12, pady=7)
        prompt_box.pack(fill="x", pady=(0, 8))
        self.prompt_var = tk.StringVar(value="")
        self.prompt_lbl = tk.Label(prompt_box, textvariable=self.prompt_var, bg=COLORS["panel"],
                                   fg=COLORS["text"], font=("微软雅黑", 10),
                                   wraplength=880, justify="left", anchor="w")
        self.prompt_lbl.pack(fill="x")
        self.tip_var = tk.StringVar(value="")
        self.tip_label = tk.Label(prompt_box, textvariable=self.tip_var, bg=COLORS["panel"],
                                  fg=COLORS["gold"], font=("微软雅黑", 9),
                                  wraplength=880, justify="left", anchor="w")
        stage.bind("<Configure>", self._on_stage_resize)

        # 中央酒红模拟牌桌画布（可随窗口放大自由扩展）
        self.canvas = tk.Canvas(stage, bg=COLORS["felt"], height=370,
                                highlightthickness=2, highlightbackground=COLORS["rail"])
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._draw_board())
        self.canvas.bind("<ButtonPress-1>", self._on_canvas_click)

        # 操作按钮条（吃牌/爆牌选项或出牌说明）
        self.action_bar = tk.Frame(stage, bg=COLORS["felt_dark"], pady=6)
        self.action_bar.pack(fill="x")

        # 判题反馈与 Top-3 大局对比区
        self.feedback_box = tk.Frame(stage, bg=COLORS["panel"], padx=12, pady=8)
        self.feedback_box.pack(fill="x")
        self.fb_head_var = tk.StringVar(value="请选择你的应对方式（出牌题直接点击手牌作答）")
        self.fb_head_lbl = tk.Label(self.feedback_box, textvariable=self.fb_head_var,
                                    bg=COLORS["panel"], fg=COLORS["muted"],
                                    font=("微软雅黑", 10, "bold"), anchor="w")
        self.fb_head_lbl.pack(fill="x")

        self.proverb_var = tk.StringVar(value="")
        self.proverb_lbl = tk.Label(self.feedback_box, textvariable=self.proverb_var,
                                    bg="#4f291c", fg=COLORS["gold"],
                                    font=("微软雅黑", 9, "bold"), anchor="w",
                                    justify="left", padx=8, pady=4, wraplength=860)

        fb_text_wrap = tk.Frame(self.feedback_box, bg=COLORS["panel_deep"])
        fb_text_wrap.pack(fill="x", pady=(4, 6))
        self.fb_text = tk.Text(
            fb_text_wrap, height=5, bg=COLORS["panel_deep"], fg=COLORS["text"],
            font=("微软雅黑", 9), wrap="word", bd=0, padx=8, pady=5, state="disabled"
        )
        fb_sb = tk.Scrollbar(fb_text_wrap, command=self.fb_text.yview)
        fb_sb.pack(side="right", fill="y")
        self.fb_text.pack(side="left", fill="both", expand=True)
        self.fb_text.configure(yscrollcommand=fb_sb.set)
        self._set_fb_text("作答后会立即展示「Top 3 候选大局对比」以及最优拆牌骨架（坎/顺子/大小搭/二七十），还可继续推演下一手！")

        fb_btns = tk.Frame(self.feedback_box, bg=COLORS["panel"])
        fb_btns.pack(fill="x")
        self.btn_detail = tk.Button(
            fb_btns, text="完整牌理分析", command=self._show_full_analysis,
            bg=COLORS["panel_deep"], fg=COLORS["teal"], relief="flat", padx=12, pady=4,
            font=("微软雅黑", 9, "bold"), cursor="hand2", state="disabled"
        )
        self.btn_detail.pack(side="left")
        self.btn_continue = tk.Button(
            fb_btns, text="▶ 接着推演下一手", command=self._continue_next_step,
            bg=COLORS["jade"], fg="white", activebackground="#35cc9f",
            relief="flat", padx=14, pady=4, font=("微软雅黑", 9, "bold"),
            cursor="hand2", state="disabled"
        )
        self.btn_continue.pack(side="left", padx=8)
        self.btn_retry = tk.Button(
            fb_btns, text="重做本题", command=self._retry_current,
            bg=COLORS["panel_deep"], fg=COLORS["text"], relief="flat", padx=12, pady=4,
            font=("微软雅黑", 9), cursor="hand2"
        )
        self.btn_retry.pack(side="left")
        self.btn_next = tk.Button(
            fb_btns, text="下一题 →", command=self._next_item,
            bg=COLORS["accent"], fg=COLORS["ink"], activebackground=COLORS["gold"],
            relief="flat", padx=18, pady=4, font=("微软雅黑", 9, "bold"), cursor="hand2"
        )
        self.btn_next.pack(side="right")

    def _on_stage_resize(self, event):
        wrap = max(460, event.width - 48)
        self.prompt_lbl.configure(wraplength=wrap)
        self.tip_label.configure(wraplength=wrap)
        self.proverb_lbl.configure(wraplength=wrap)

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

    def _set_fb_text(self, content):
        self.fb_text.configure(state="normal")
        self.fb_text.delete("1.0", "end")
        self.fb_text.insert("1.0", content)
        self.fb_text.configure(state="disabled")

    # ================= 左侧标签与列表管理 =================
    def _switch_tab(self, tab_name):
        self.tab = tab_name
        p_active = (tab_name == "puzzles")
        self.btn_tab_puzzles.configure(
            bg=COLORS["accent"] if p_active else COLORS["panel"],
            fg=COLORS["ink"] if p_active else COLORS["text"],
        )
        pending = self.mistake_book.pending_count()
        self.btn_tab_mistakes.configure(
            text=f"错题本 ({pending})" if pending else "实战错题本",
            bg=COLORS["accent"] if not p_active else COLORS["panel"],
            fg=COLORS["ink"] if not p_active else COLORS["text"],
        )
        self._rebuild_sidebar_controls()
        self._refresh_list(select_first=True)

    def _rebuild_sidebar_controls(self):
        for w in self.filter_bar.winfo_children():
            w.destroy()
        for w in self.sidebar_footer.winfo_children():
            w.destroy()

        if self.tab == "puzzles":
            row1 = tk.Frame(self.filter_bar, bg=COLORS["panel"])
            row1.pack(fill="x")
            row2 = tk.Frame(self.filter_bar, bg=COLORS["panel"])
            row2.pack(fill="x", pady=(4, 0))
            for idx, cat in enumerate(CATEGORIES):
                parent_row = row1 if idx < 4 else row2
                selected = (self.category == cat)
                tk.Button(
                    parent_row, text=cat, command=lambda c=cat: self._select_category(c),
                    bg=COLORS["gold"] if selected else COLORS["panel_deep"],
                    fg=COLORS["ink"] if selected else COLORS["muted"],
                    relief="flat", padx=4, pady=2, font=("微软雅黑", 8, "bold"), cursor="hand2"
                ).pack(side="left", padx=2, fill="x", expand=True)

            tk.Button(
                self.sidebar_footer, text="🎲 随机抽：大局观 (11~20张)",
                command=lambda: self._load_random_puzzle("macro"),
                bg=COLORS["jade"], fg="white", activebackground="#35cc9f",
                relief="flat", pady=6, font=("微软雅黑", 9, "bold"), cursor="hand2"
            ).pack(fill="x", pady=(0, 5))

            sub = tk.Frame(self.sidebar_footer, bg=COLORS["panel"])
            sub.pack(fill="x")
            tk.Button(
                sub, text="🎲 抽复杂吃牌",
                command=lambda: self._load_random_puzzle("chi"),
                bg=COLORS["panel_deep"], fg=COLORS["gold"], relief="flat", pady=5,
                font=("微软雅黑", 8, "bold"), cursor="hand2"
            ).pack(side="left", fill="x", expand=True, padx=(0, 3))
            tk.Button(
                sub, text="🎲 抽精准收官",
                command=lambda: self._load_random_puzzle("endgame"),
                bg=COLORS["panel_deep"], fg=COLORS["text"], relief="flat", pady=5,
                font=("微软雅黑", 8, "bold"), cursor="hand2"
            ).pack(side="left", fill="x", expand=True, padx=(3, 0))
        else:
            tk.Checkbutton(
                self.filter_bar, text="仅显示待重练错题", variable=self.only_pending,
                command=lambda: self._refresh_list(select_first=True),
                bg=COLORS["panel"], fg=COLORS["text"], selectcolor=COLORS["panel_deep"],
                activebackground=COLORS["panel"], activeforeground=COLORS["gold"],
                font=("微软雅黑", 9)
            ).pack(anchor="w")

            tk.Button(
                self.sidebar_footer, text="清空已掌握错题", command=self._clear_mastered,
                bg=COLORS["panel_deep"], fg=COLORS["muted"], relief="flat", pady=5,
                font=("微软雅黑", 9), cursor="hand2"
            ).pack(side="left", fill="x", expand=True, padx=(0, 4))
            tk.Button(
                self.sidebar_footer, text="删除本题", command=self._delete_current_mistake,
                bg=COLORS["danger"], fg="white", relief="flat", pady=5,
                font=("微软雅黑", 9), cursor="hand2"
            ).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def _select_category(self, cat):
        self.category = cat
        self._rebuild_sidebar_controls()
        self._refresh_list(select_first=True)

    def _visible_entries(self):
        if self.tab == "puzzles":
            if self.category == "全部":
                return list(self.curated_puzzles)
            return [p for p in self.curated_puzzles if p.category == self.category]
        self.mistake_book.load()
        items = self.mistake_book.items
        if self.only_pending.get():
            items = [it for it in items if not it.get("mastered")]
        return items

    def _refresh_list(self, select_first=False):
        entries = self._visible_entries()
        self._entries = entries
        self.listbox.delete(0, "end")
        if self.tab == "puzzles":
            for p in entries:
                mark = "✅ " if p.puzzle_id in self.solved_ids else "○ "
                n = len(p.snapshot["hand"])
                self.listbox.insert("end", f"{mark}[{n}张] {p.title}")
        else:
            for it in entries:
                mark = "✅ " if it.get("mastered") else "❗ "
                self.listbox.insert("end", f"{mark}[{it.get('tag', '失误')}] {it['title']}")

        pending = self.mistake_book.pending_count()
        self.btn_tab_mistakes.configure(text=f"错题本 ({pending})" if pending else "实战错题本")

        if entries and select_first:
            self.listbox.selection_set(0)
            self._load_entry(entries[0])
        elif not entries:
            self._show_empty_state()

    def _show_empty_state(self):
        self.current_puzzle = None
        self.current_context = None
        self.title_var.set("实战错题本暂时为空")
        self.prompt_var.set("平时正常对战时，系统会自动收录你漏听、拆牌大亏、吃牌失误的关键瞬间；也可以先去「大局观 / 残局」刷题！")
        self.tip_label.pack_forget()
        self.canvas.delete("all")
        for w in self.action_bar.winfo_children():
            w.destroy()
        self.fb_head_var.set("暂无待重练错题")
        self.proverb_lbl.pack_forget()
        self._set_fb_text("打几局对战后，系统会自动把值得复盘的失误保存到这里。")
        self.btn_detail.configure(state="disabled")
        self.btn_continue.configure(state="disabled")

    def _on_list_select(self, event):
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self._entries):
            self._load_entry(self._entries[idx])

    def _load_entry(self, entry):
        puzzle = entry if isinstance(entry, Puzzle) else puzzle_from_mistake(entry)
        self._load_puzzle(puzzle)

    def _load_random_puzzle(self, stage="macro"):
        self.title_var.set("正在从真实实战牌局中筛选高难度局面...")
        self.win.update_idletasks()
        puzzle = generate_random_puzzle(stage=stage)
        self._load_puzzle(puzzle)

    def _load_puzzle(self, puzzle: Puzzle):
        self.current_puzzle = puzzle
        self.current_context = build_puzzle_context(puzzle)
        self.mode_var.set(puzzle.default_mode)
        self.answered = False
        self.last_result = None
        self.last_answer = None
        self.chosen_face = None
        self.best_faces = set()
        self.show_tip = False
        self.tip_label.pack_forget()
        # 手牌 >= 9 张默认竖列叠牌，更贴合大局观浏览；少牌默认平铺
        self.column_view = len(puzzle.snapshot["hand"]) >= 9
        self.btn_layout.configure(text="切换平铺" if self.column_view else "切换竖列")

        n = len(puzzle.snapshot["hand"])
        self.title_var.set(f"{puzzle.title}  ·  [{puzzle.difficulty} · {n}张手牌]")
        self.prompt_var.set(puzzle.prompt)
        self.tip_var.set(puzzle.tip)
        self.fb_head_var.set("请先通盘观察顺子、大小搭、暗坎与红字，再做出决定")
        self.fb_head_lbl.configure(fg=COLORS["muted"])
        self.proverb_var.set("")
        self.proverb_lbl.pack_forget()
        self._set_fb_text("提示：出牌题直接点击手牌作答；吃牌/爆牌题点击下方按钮。作答后可点击「接着推演下一手」连续演练！")
        self.btn_detail.configure(state="disabled")
        self.btn_continue.configure(state="disabled")

        self._rebuild_action_bar()
        self._draw_board()

    def _toggle_tip(self):
        if self.current_puzzle is None:
            return
        self.show_tip = not self.show_tip
        if self.show_tip:
            self.tip_label.pack(fill="x", pady=(4, 0))
        else:
            self.tip_label.pack_forget()

    def _on_mode_change(self):
        if self.current_puzzle is not None and self.answered:
            self._retry_current()

    def _retry_current(self):
        if self.current_puzzle is not None:
            self._load_puzzle(self.current_puzzle)

    def _continue_next_step(self):
        """执行本步并推进到同一副手牌的下一手决策点（多步连续大局观推演）。"""
        if self.current_puzzle is None or not self.answered or self.last_answer is None:
            return
        mode = self.mode_var.get()
        # 按玩家本手选择继续推演（若答错也可直观看到自己路线的后续演化）
        next_puzzle = advance_puzzle_step(self.current_puzzle, self.last_answer, mode=mode)
        if next_puzzle is None:
            messagebox.showinfo("推演结束", "这副牌已进入收官或暂无下一步吃/碰决策点，可以进入下一题！",
                                parent=self.win)
            self.btn_continue.configure(state="disabled")
            return
        self._load_puzzle(next_puzzle)

    def _next_item(self):
        if self.tab == "puzzles" and self.current_puzzle and self.current_puzzle.puzzle_id.startswith("rand_"):
            self._load_random_puzzle("macro")
            return
        if not self._entries:
            return
        sel = self.listbox.curselection()
        cur = sel[0] if sel else -1
        nxt = (cur + 1) % len(self._entries)
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(nxt)
        self.listbox.see(nxt)
        self._load_entry(self._entries[nxt])

    def _clear_mastered(self):
        removed = self.mistake_book.clear_mastered()
        self._refresh_list(select_first=True)
        if removed:
            messagebox.showinfo("错题本", f"已清理 {removed} 道已掌握的错题。", parent=self.win)

    def _delete_current_mistake(self):
        if self.current_puzzle is None or not self.current_puzzle.source_mistake_id:
            return
        self.mistake_book.delete(self.current_puzzle.source_mistake_id)
        self._refresh_list(select_first=True)

    # ================= 模拟牌桌渲染（支持大局观竖列叠牌） =================
    def _draw_board(self):
        c = self.canvas
        c.delete("all")
        self._card_hitboxes = []
        if self.current_puzzle is None or self.current_context is None:
            return

        player, ps, coach, target = self.current_context
        kind = self.current_puzzle.snapshot["kind"]
        W = c.winfo_width() if c.winfo_width() > 20 else 900
        H = c.winfo_height() if c.winfo_height() > 20 else 380

        draw_rounded_rect(c, 8, 8, W - 8, H - 8, r=10, fill=COLORS["felt"], outline="#8c4752", width=1)
        c.create_text(W / 2, 54, text="大局推演", fill="#632832", font=(CARD_FONT, 38, "bold"))

        dead_xi = player.calculate_dead_xi()
        kan_xi = player.calculate_hand_kan_xi()
        red_cnt = player.count_red_all()
        need_pair_tag = " · [需留将]" if player.has_four_group() else ""
        info = f"底牌剩 {ps.bottom_count} 张  ·  明息 {dead_xi}  ·  暗坎 {kan_xi}  ·  红字 {red_cnt}{need_pair_tag}"
        if player.passed_chi:
            bans = "".join(Card(v, u).char for v, u in sorted(player.passed_chi))
            info += f"  ·  禁吃: {bans}"
        c.create_text(20, 22, text=info, anchor="w", fill=COLORS["gold"], font=("微软雅黑", 9, "bold"))

        # 左上：我的副露
        if player.public_cards:
            tile = 26
            gap = 4
            c.create_text(20, 44, text=f"我的副露 ({len(player.public_cards)}组)",
                          anchor="w", fill=COLORS["muted"], font=("微软雅黑", 8, "bold"))
            for g_i, group in enumerate(player.public_cards):
                gx = 20 + g_i * (tile + gap)
                short = {"吃牌": "吃", "比牌": "比", "碰牌": "碰", "招牌": "招", "隆牌": "隆"}.get(group[0], "")
                c.create_text(gx + tile / 2, 60, text=short, fill=COLORS["muted"], font=("微软雅黑", 7))
                for r_i, card in enumerate(group[1:]):
                    draw_mini_tile(c, gx, 68 + r_i * (tile + 2), tile, card)

        # 右上：场上其他已见牌
        others = extra_visible_cards_summary(player, ps, target)
        if others:
            c.create_text(W - 20, 44, text="场上已见其他牌（废牌/对手明牌）",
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

        # 吃牌题：上方展示来牌
        if kind == "chi" and target is not None:
            source = self.current_puzzle.snapshot.get("source", "接炮")
            badge = "你摸到" if source == "自摸" else "上家亮出"
            draw_tall_active_card(c, W / 2 - 26, 44, 52, 102, target, badge=badge)

        # 下方手牌：大局观采用底对齐竖列叠牌（18张也能大字清晰），也可一键切平铺
        hand = list(player.raw_cards)
        if not hand:
            return
        if self.column_view:
            self._draw_hand_in_columns(c, hand, W, H, kind)
        else:
            self._draw_hand_flat(c, hand, W, H, kind)

    def _draw_hand_in_columns(self, c, hand, W, H, kind):
        cols = group_hand_columns(hand)
        num_cols = len(cols)
        max_w = W - 64
        gap = 5
        card_w = min(62, max(44, int((max_w - max(0, num_cols - 1) * gap) // max(1, num_cols))))
        max_stack = max(len(col) for col in cols)
        avail_h = max(160, H - (170 if kind == "chi" else 130))
        step_y = min(56, max(36, int((avail_h - 68) // max(1, max_stack - 1)))) if max_stack > 1 else 54
        bottom_h = min(72, max(54, int(card_w * 1.15)))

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
                outline, ow, lifted = self._tile_style(card)
                if lifted:
                    y -= 6
                draw_hand_tile(c, cx, y, card_w, h, card,
                               outline=outline, outline_width=ow,
                               is_bottom=is_bottom, lifted=lifted)
                if self.answered:
                    f = face(card)
                    if f in self.best_faces:
                        c.create_text(cx + card_w - 11, y + 10, text="★",
                                      fill=COLORS["teal"], font=("微软雅黑", 10, "bold"))
                    elif f == self.chosen_face:
                        c.create_text(cx + card_w - 11, y + 10, text="×",
                                      fill=COLORS["danger"], font=("微软雅黑", 10, "bold"))
                hit_h = bottom_h if is_bottom else step_y
                self._card_hitboxes.append((card, cx, y, cx + card_w, y + hit_h))

    def _draw_hand_flat(self, c, hand, W, H, kind):
        n = len(hand)
        max_w = W - 40
        gap = 4
        card_w = min(62, max(36, int((max_w - max(0, n - 1) * gap) // max(1, n))))
        card_h = min(84, max(58, int(card_w * 1.32)))
        total_w = n * card_w + max(0, n - 1) * gap
        start_x = (W - total_w) / 2
        y_base = H - card_h - 24

        for i, card in enumerate(hand):
            cx = start_x + i * (card_w + gap)
            cy = y_base
            outline, ow, lifted = self._tile_style(card)
            if lifted:
                cy -= 10
            draw_hand_tile(c, cx, cy, card_w, card_h, card,
                           outline=outline, outline_width=ow, is_bottom=True, lifted=lifted)
            if self.answered:
                f = face(card)
                if f in self.best_faces:
                    c.create_text(cx + card_w / 2, cy - 10, text="最优",
                                  fill=COLORS["teal"], font=("微软雅黑", 8, "bold"))
                elif f == self.chosen_face:
                    c.create_text(cx + card_w / 2, cy - 10, text="你选",
                                  fill="#ff8f85", font=("微软雅黑", 8, "bold"))
            self._card_hitboxes.append((card, cx, cy, cx + card_w, cy + card_h))

    def _tile_style(self, card):
        outline, ow, lifted = COLORS["card_edge"], 1, False
        if self.answered:
            f = face(card)
            if f in self.best_faces:
                outline, ow, lifted = COLORS["teal"], 3, True
            elif f == self.chosen_face:
                outline, ow = COLORS["danger"], 3
        return outline, ow, lifted

    def _rebuild_action_bar(self):
        for w in self.action_bar.winfo_children():
            w.destroy()
        if self.current_puzzle is None or self.current_context is None:
            return
        _, _, coach, _ = self.current_context
        kind = self.current_puzzle.snapshot["kind"]

        if kind == "discard":
            tk.Label(
                self.action_bar,
                text="请直接点击上方手牌中的一张作答（可在右上角切换竖列/平铺视图）",
                bg=COLORS["felt_dark"], fg=COLORS["gold"], font=("微软雅黑", 10, "bold")
            ).pack()
        elif kind == "chi":
            for opt in coach.options:
                label = opt.title
                if opt.plan is not None:
                    label += f" · {opt.description}"
                    if opt.added_xi > 0:
                        label += f" (+{opt.added_xi}息)"
                else:
                    label += "（过吃）"
                bg = COLORS["jade"] if opt.plan is not None else "#4d3a3e"
                tk.Button(
                    self.action_bar, text=label,
                    command=lambda o=opt: self._submit_answer(o),
                    bg=bg, fg="white", relief="flat", padx=12, pady=6,
                    font=("微软雅黑", 9, "bold"), cursor="hand2"
                ).pack(side="left", padx=4)
        elif kind == "baopai":
            tk.Button(
                self.action_bar, text="爆牌（档位 +1，锁手只能胡/招）",
                command=lambda: self._submit_answer(True),
                bg=COLORS["accent"], fg=COLORS["ink"], relief="flat", padx=16, pady=6,
                font=("微软雅黑", 10, "bold"), cursor="hand2"
            ).pack(side="left", padx=6)
            tk.Button(
                self.action_bar, text="不爆牌（保持灵活）",
                command=lambda: self._submit_answer(False),
                bg="#4d3a3e", fg="white", relief="flat", padx=16, pady=6,
                font=("微软雅黑", 10, "bold"), cursor="hand2"
            ).pack(side="left", padx=6)

    def _on_canvas_click(self, event):
        if self.current_puzzle is None or self.answered:
            return
        if self.current_puzzle.snapshot["kind"] != "discard":
            return
        for card, x1, y1, x2, y2 in reversed(self._card_hitboxes):
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                self._submit_answer(card)
                return

    def _submit_answer(self, answer):
        if self.current_puzzle is None or self.answered:
            return
        mode = self.mode_var.get()
        res = evaluate_puzzle_answer(self.current_puzzle, answer, mode=mode)
        self.answered = True
        self.last_result = res
        self.last_answer = answer
        self.session_total += 1
        if res["correct"]:
            self.session_correct += 1
            self.solved_ids.add(self.current_puzzle.puzzle_id)
            play_sound("hu", enabled=self.sound_enabled)
        else:
            play_sound("pass", enabled=self.sound_enabled)

        if self.current_puzzle.snapshot["kind"] == "discard":
            self.chosen_face = face(answer)
            _, _, coach, _ = self.current_context
            self.best_faces = coach.recommended_faces(mode)

        if self.current_puzzle.source_mistake_id:
            self.mistake_book.mark_attempt(self.current_puzzle.source_mistake_id, res["correct"])

        self.stats_var.set(f"本轮答对 {self.session_correct}/{self.session_total}")
        self.fb_head_var.set(res["headline"])
        self.fb_head_lbl.configure(fg=COLORS["gold"] if res["correct"] else "#ff998f")
        proverb = res.get("proverb")
        if proverb:
            self.proverb_var.set(f"💡 【{proverb['tag']}】{proverb['motto']} —— {proverb['note']}")
            self.proverb_lbl.pack(fill="x", pady=(4, 0), after=self.fb_head_lbl)
        else:
            self.proverb_lbl.pack_forget()
        self._set_fb_text(res["explanation"])
        self.btn_detail.configure(state="normal")
        can_continue = self.current_puzzle.snapshot["kind"] in ("discard", "chi")
        self.btn_continue.configure(state="normal" if can_continue else "disabled")
        self._draw_board()

        sel = self.listbox.curselection()
        cur_idx = sel[0] if sel else None
        self._refresh_list(select_first=False)
        if cur_idx is not None and cur_idx < self.listbox.size():
            self.listbox.selection_set(cur_idx)

    def _show_full_analysis(self):
        if not self.last_result:
            return
        dlg = tk.Toplevel(self.win)
        dlg.title("完整牌理分析")
        dlg.configure(bg=COLORS["panel"])
        dlg.resizable(True, True)
        center_dialog(dlg, self.win, 780, 560)
        txt = tk.Text(dlg, bg=COLORS["panel_deep"], fg=COLORS["text"],
                      font=("微软雅黑", 10), wrap="word", bd=0, padx=14, pady=12)
        sb = tk.Scrollbar(dlg, command=txt.yview)
        sb.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)
        txt.configure(yscrollcommand=sb.set)
        txt.insert("1.0", self.last_result["full_analysis"])
        txt.configure(state="disabled")
        tk.Button(dlg, text="关闭", command=dlg.destroy, bg=COLORS["accent"], fg=COLORS["ink"],
                  relief="flat", font=("微软雅黑", 10, "bold"), pady=6, cursor="hand2").pack(fill="x")
        dlg.grab_set()


def open_training_studio(parent, mistake_book=None, initial_tab="puzzles",
                         sound_enabled=True, on_close=None, custom_puzzle=None):
    return TrainingStudio(
        parent,
        mistake_book=mistake_book,
        initial_tab=initial_tab,
        sound_enabled=sound_enabled,
        on_close=on_close,
        custom_puzzle=custom_puzzle,
    )
