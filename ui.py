# ==========================================
# 泸州大贰 - 沉浸式全牌桌 tkinter 图形界面
# ==========================================
# 设计特点:
#   - 一体化酒红牌桌 + 暖金木框 + 楷体象牙字牌
#   - 底部居中「底对齐竖列叠牌」，叠 4 张也完整露字、永不滚轮
#   - 向上拖出牌桌即可出牌（同时支持单击选中 + 再点/回车防误触出牌）
#   - 上家/下家副露与我的副露采用紧凑竖列小牌，废牌分置顶部托盘与右下角
#   - 对局过程静默记录全部牌面，局后可一键打开「可视化复盘仪」按步回看与重推演
# ==========================================

from collections import Counter
from pathlib import Path
import queue
import tkinter as tk
from tkinter import messagebox

from card import Card
from coach import BaopaiCoach, ChiCoach, DiscardCoach, MODES, face
import rules
from training import MistakeBook, _snapshot_from_player
from ui_dialogs import (
    CARD_FONT,
    COLORS,
    draw_deck_center,
    draw_hand_tile,
    draw_mini_tile,
    draw_rounded_rect,
    draw_tall_active_card,
    play_sound,
    show_match_finished_dialog,
    show_round_summary_dialog,
    show_setup_dialog,
)
from ui_counter import CardCounterWindow, compute_card_counter_state
from ui_review import open_review_studio
from ui_training import open_training_studio


class GameClosed(Exception):
    """关闭窗口时中止同步游戏循环，让 GUI 入口正常返回。"""


class GameUI:
    """tkinter 沉浸式牌桌界面，实现 GameCore 需要的全部交互接口。"""

    def __init__(self, root, game, coach_enabled=False, sound_enabled=True):
        self.root = root
        self.game = game
        self.root.title("泸州大贰 (老八开)")
        self.root.geometry("1360x820")
        self.root.minsize(1024, 680)
        self.root.configure(bg=COLORS["panel_deep"])

        self._result_queue = queue.Queue()
        self._closed = False
        self._wait_var = tk.BooleanVar(master=self.root, value=False)
        self._pause_var = tk.BooleanVar(master=self.root, value=False)
        self._pause_after_id = None
        self._current_buttons = []
        self.root.protocol("WM_DELETE_WINDOW", self._close_game)

        # 动态座位映射（支持玩家坐 1 / 2 / 3 号位）
        self._human_index = 0
        self._right_index = 1
        self._left_index = 2
        self._update_seat_indices()

        # 牌局与交互状态
        self._waiting = False
        self._discard_mode = False
        self._selected_card_idx = None
        self._hand_cards = []
        self._columns = []             # 竖列叠牌结构: [[Card, ...], ...]，每列自上而下排列
        self._columns_initialized = False
        self._drag_from = None         # (idx, start_x_root, start_y_root)
        self._drag_started = False
        self._drag_anchor = (0, 0)
        self._ghost_items = []
        self._highlight_col = None
        self._throw_hint_items = []
        self._card_bounds = []         # [(idx, col_idx, x1, y1, x2, y2), ...]
        self._col_bounds = []          # [(col_idx, x1, y1, x2, y2), ...]
        self._hand_top_y = 400
        self._hand_rect = (300, 400, 1000, 720)
        self._action_hitboxes = []     # [(x1, y1, x2, y2, callback), ...]
        self._chi_overlay = None
        self._showdown_report = None   # 局末扫尾亮牌数据（非 None 时在牌桌摊开所有人手牌与余底牌）
        self._showdown_overlay = None
        self._showdown_var = tk.BooleanVar(master=self.root, value=False)

        # 牌桌即时动态
        self._active_player_id = None
        self._last_action = None       # (action, player_id, card)
        self._last_drawn_card = None   # 记录最近摸出的底牌，区分“自动丢出”与“手动出牌”
        self._seat_active_card = {}    # {player_id: (action, card)}
        self._stamp = None             # (text, color, side)  side: left/right/bottom/center
        self._prompt_text = ""

        # 局后可视化复盘、错题训练室与日志窗口
        self._chi_coach = None
        self._baopai_coach = None
        self._chi_option_widgets = []
        self._coach = None
        self._coach_active = False
        self._coach_faces = set()
        self._coach_reviews = []
        self._review_studio = None
        self._counter_window = None
        self._log_window = None
        self._log_lines = []
        self._round_dialog = None
        self._mistake_book = MistakeBook()
        self._training_studio = None
        self._coach_enabled = bool(coach_enabled)
        self._sound_enabled = bool(sound_enabled)
        self.coach_mode = tk.StringVar(value="平衡")
        self.event_delay = tk.DoubleVar(value=1.0)

        # 状态文本变量
        self.hand_stats_var = tk.StringVar(value="死息 0 · 暗坎 0 · 红字 0")
        self.ready_var = tk.StringVar(value="")
        self.passed_chi_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="准备开始...")

        self._build_layout()
        self._bind_shortcuts()

        self.game.ui = self
        self.game._log_handler = self.append_log

    # ================= 座位映射 =================
    def _update_seat_indices(self):
        self._human_index = next((i for i, p in enumerate(self.game.players) if p.is_human), 0)
        self._right_index = (self._human_index + 1) % 3
        self._left_index = (self._human_index + 2) % 3

    @property
    def _human_player(self):
        return self.game.players[self._human_index]

    @property
    def _right_player(self):
        return self.game.players[self._right_index]

    @property
    def _left_player(self):
        return self.game.players[self._left_index]

    def rebind_game(self, game, coach_enabled=None, sound_enabled=None):
        """在同一窗口内重新绑定新一轮比赛（用于再来一局 / 修改设置）。"""
        self.game = game
        self._update_seat_indices()
        if coach_enabled is not None:
            self._coach_enabled = bool(coach_enabled)
            self._update_toggle_buttons()
        if sound_enabled is not None:
            self._sound_enabled = bool(sound_enabled)
            self._update_toggle_buttons()
        self.game.ui = self
        self.game._log_handler = self.append_log
        self._reset_coach()
        self._columns = []
        self._columns_initialized = False
        self._seat_active_card.clear()
        self._active_player_id = None
        self._last_action = None
        self._last_drawn_card = None
        self._showdown_report = None
        self._destroy_showdown_overlay()
        self._stamp = None
        self._prompt_text = ""
        self._log_lines.clear()
        self._sync_log_window()
        self.refresh()

    # ================= 整体布局（全屏一体化牌桌 + 纤细底部栏） =================
    def _build_layout(self):
        # 主牌桌画布：占据绝大部分视野，无多余嵌套方框
        self.table_canvas = tk.Canvas(
            self.root, bg=COLORS["felt"], highlightthickness=0, bd=0
        )
        self.table_canvas.pack(fill="both", expand=True)
        self.table_canvas.bind("<Configure>", lambda e: self._redraw_table())
        self.table_canvas.bind("<ButtonPress-1>", self._on_canvas_press)
        self.table_canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.table_canvas.bind("<ButtonRelease-1>", self._on_canvas_release)
        self.table_canvas.bind("<Double-Button-1>", self._on_canvas_double_click)
        self.table_canvas.bind("<Button-3>", self._on_canvas_right_click)

        # 纤细底部信息与工具栏（仿参考图底栏风格）
        bar = tk.Frame(self.root, bg=COLORS["panel_deep"], height=44)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)

        left = tk.Frame(bar, bg=COLORS["panel_deep"])
        left.pack(side="left", fill="y", padx=12)

        self.player_badge_var = tk.StringVar(value=f"你 · 玩家 {self._human_player.player_id}")
        tk.Label(left, textvariable=self.player_badge_var, bg=COLORS["panel"],
                 fg=COLORS["gold"], font=("微软雅黑", 10, "bold"),
                 padx=10, pady=3).pack(side="left", pady=6)

        self.score_var = tk.StringVar(value="0 点")
        tk.Label(left, textvariable=self.score_var, bg=COLORS["panel_deep"],
                 fg=COLORS["text"], font=("微软雅黑", 10, "bold")).pack(side="left", padx=(10, 12))

        tk.Label(left, textvariable=self.hand_stats_var, bg=COLORS["panel_deep"],
                 fg=COLORS["muted"], font=("微软雅黑", 9)).pack(side="left")
        tk.Label(left, textvariable=self.ready_var, bg=COLORS["panel_deep"],
                 fg=COLORS["gold"], font=("微软雅黑", 9, "bold")).pack(side="left", padx=(10, 0))
        tk.Label(left, textvariable=self.passed_chi_var, bg=COLORS["panel_deep"],
                 fg="#e8a86b", font=("微软雅黑", 9)).pack(side="left", padx=(10, 0))

        right = tk.Frame(bar, bg=COLORS["panel_deep"])
        right.pack(side="right", fill="y", padx=10)

        def pill(text, cmd, fg=COLORS["text"], bg=COLORS["panel"]):
            btn = tk.Button(right, text=text, command=cmd, bg=bg, fg=fg,
                            activebackground=COLORS["felt_light"], activeforeground=COLORS["text"],
                            relief="flat", padx=10, pady=3, font=("微软雅黑", 9, "bold"),
                            cursor="hand2")
            btn.pack(side="left", padx=3, pady=7)
            return btn

        pill("智能理牌", self.auto_sort_hand)
        pill("全展开", self.unstack_hand)
        self.btn_training = pill("残局/错题", self._open_training_studio, fg=COLORS["gold"])
        self.btn_review = pill("本局复盘", self._show_coach_details, fg=COLORS["teal"])
        self.btn_counter_toggle = pill("记牌器", self._toggle_card_counter, fg=COLORS["muted"])
        self.btn_log_toggle = pill("日志", self._toggle_log_window, fg=COLORS["muted"])
        self.btn_sound_toggle = pill("音效：开", self._toggle_sound)

        tk.Label(right, text="节奏", bg=COLORS["panel_deep"], fg=COLORS["muted"],
                 font=("微软雅黑", 8)).pack(side="left", padx=(6, 0))
        tk.Scale(right, variable=self.event_delay, from_=0.4, to=2.6, resolution=0.2,
                 orient="horizontal", length=82, showvalue=False,
                 bg=COLORS["panel_deep"], troughcolor=COLORS["panel"],
                 highlightthickness=0, bd=0).pack(side="left", padx=(2, 6))

        pill("退出", self._quit_game, fg="white", bg=COLORS["danger"])

        # 牌局日志小窗（默认收起不占主界面）
        self._build_log_window()
        self._update_toggle_buttons()

    def _bind_shortcuts(self):
        self.root.bind("<Return>", self._on_key_confirm)
        self.root.bind("<space>", self._on_key_confirm)
        self.root.bind("<Escape>", self._on_key_escape)

    def _on_key_confirm(self, event):
        if not self._waiting or self._round_dialog is not None:
            return
        if self._discard_mode and self._selected_card_idx is not None:
            if 0 <= self._selected_card_idx < len(self._hand_cards):
                self._confirm_discard_card(self._hand_cards[self._selected_card_idx])
            return
        for primary in ("hu", "baopai"):
            if primary in self._current_buttons:
                self._finish_wait((primary, None))
                return

    def _on_key_escape(self, event):
        if not self._waiting or self._round_dialog is not None:
            return
        if self._discard_mode and self._selected_card_idx is not None:
            self._selected_card_idx = None
            self._redraw_table()
            return
        if "pass" in self._current_buttons:
            self._finish_wait(("pass", None))
            return
        if self._chi_coach is not None and self._chi_coach.options:
            self._finish_wait(self._chi_coach.options[0])

    # ================= 局后复盘、训练室与日志窗口 =================
    def _log_window_visible(self):
        return (self._log_window is not None
                and self._log_window.winfo_exists()
                and self._log_window.state() == "normal")

    def _card_counter_visible(self):
        return self._counter_window is not None and self._counter_window.is_visible()

    def _update_toggle_buttons(self):
        total_steps = len(self._coach_reviews)
        err_steps = sum(1 for r in self._coach_reviews if not r.get("correct", True))
        if err_steps:
            self.btn_review.configure(text=f"本局复盘(❗{err_steps})", fg="#ff9b8f")
        elif total_steps:
            self.btn_review.configure(text=f"本局复盘({total_steps})", fg=COLORS["teal"])
        else:
            self.btn_review.configure(text="本局复盘", fg=COLORS["teal"])

        pending = self._mistake_book.pending_count()
        self.btn_training.configure(
            text=f"残局/错题({pending})" if pending else "残局/错题",
            fg=COLORS["gold"] if pending else COLORS["text"],
        )
        counter_on = self._card_counter_visible()
        self.btn_counter_toggle.configure(
            text="记牌器(开)" if counter_on else "记牌器",
            fg=COLORS["gold"] if counter_on else COLORS["muted"],
        )
        self.btn_log_toggle.configure(
            text="日志(开)" if self._log_window_visible() else "日志",
            fg=COLORS["text"] if self._log_window_visible() else COLORS["muted"],
        )
        self.btn_sound_toggle.configure(
            text="音效:开" if self._sound_enabled else "音效:关",
            fg=COLORS["text"] if self._sound_enabled else COLORS["muted"],
        )

    def _toggle_card_counter(self):
        if self._counter_window is None or not self._counter_window.win.winfo_exists():
            self._counter_window = CardCounterWindow(
                self.root, on_visibility_change=self._update_toggle_buttons
            )
        if self._counter_window.is_visible():
            self._counter_window.hide()
        else:
            self._sync_card_counter(force=True)
            self._counter_window.show()
        self._update_toggle_buttons()

    def _sync_card_counter(self, force=False):
        if self._counter_window is None or not self._counter_window.win.winfo_exists():
            return
        if not force and not self._counter_window.is_visible():
            return
        active_card = None
        if self._last_action and self._last_action[0] in ("draw", "discard"):
            active_card = self._last_action[2]
        state = compute_card_counter_state(self.game, self._human_player, active_card=active_card)
        self._counter_window.update_state(state)

    def _open_training_studio(self, initial_tab=None, custom_puzzle=None):
        if self._training_studio is not None and self._training_studio.win.winfo_exists():
            if custom_puzzle is not None:
                self._training_studio.load_custom_puzzle(custom_puzzle)
            else:
                self._training_studio.win.deiconify()
                self._training_studio.win.lift()
            return
        tab = initial_tab or ("mistakes" if self._mistake_book.pending_count() else "puzzles")

        def on_close():
            self._training_studio = None
            if not self._closed:
                self._mistake_book.load()
                self._update_toggle_buttons()

        self._training_studio = open_training_studio(
            self.root,
            mistake_book=self._mistake_book,
            initial_tab=tab,
            sound_enabled=self._sound_enabled,
            on_close=on_close,
            custom_puzzle=custom_puzzle,
        )

    def _toggle_coach(self):
        """开关实战中的牌面推荐边框提示（不影响局后自动复盘记录）。"""
        self._coach_enabled = not self._coach_enabled
        self._update_toggle_buttons()
        self._redraw_table()
        if self._chi_coach is not None:
            self._update_chi_comparison()

    def _toggle_log_window(self):
        if self._log_window is None or not self._log_window.winfo_exists():
            self._build_log_window()
        if self._log_window_visible():
            self._log_window.withdraw()
        else:
            self._log_window.deiconify()
            self._log_window.lift()
            self._sync_log_window()
        self._update_toggle_buttons()

    def _toggle_sound(self):
        self._sound_enabled = not self._sound_enabled
        self._update_toggle_buttons()

    def _build_log_window(self):
        win = tk.Toplevel(self.root)
        self._log_window = win
        win.title("牌局记录")
        win.configure(bg=COLORS["panel_deep"])
        win.geometry("460x360+48+290")
        win.withdraw()
        win.protocol("WM_DELETE_WINDOW", lambda: (win.withdraw(), self._update_toggle_buttons()))
        self.log_text = tk.Text(win, bg=COLORS["panel_deep"], fg=COLORS["text"],
                                font=("微软雅黑", 9), state="disabled", bd=0,
                                padx=10, pady=8, wrap="word")
        scroll = tk.Scrollbar(win, command=self.log_text.yview)
        scroll.pack(side="right", fill="y")
        self.log_text.pack(fill="both", expand=True)
        self.log_text.configure(yscrollcommand=scroll.set)

    def _sync_log_window(self):
        if self._log_window is None or not self._log_window.winfo_exists():
            return
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        if self._log_lines:
            self.log_text.insert("end", "\n".join(self._log_lines[-300:]) + "\n")
            self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _change_coach_mode(self):
        if self._chi_coach is not None:
            self._update_chi_comparison()
        elif self._coach_active and self._coach is not None:
            mode = self.coach_mode.get()
            self._coach_faces = self._coach.recommended_faces(mode)
            self._redraw_table()

    def _show_coach_details(self):
        """打开可视化局后复盘仪（可放大/全屏，按时间轴还原牌面、对比Top-3、配大贰口诀与重推演）。"""
        if self._review_studio is not None and self._review_studio.win.winfo_exists():
            self._review_studio.close()

        # 若结算弹窗正处于 grab 状态，先临时释放让复盘窗口自由交互，关闭复盘后再恢复
        had_round_grab = False
        if self._round_dialog is not None and self._round_dialog.winfo_exists():
            try:
                self._round_dialog.grab_release()
                had_round_grab = True
            except tk.TclError:
                pass

        def on_close():
            self._review_studio = None
            if not self._closed:
                self._mistake_book.load()
                self._update_toggle_buttons()
                if had_round_grab and self._round_dialog is not None and self._round_dialog.winfo_exists():
                    try:
                        self._round_dialog.grab_set()
                        self._round_dialog.lift()
                    except tk.TclError:
                        pass

        self._review_studio = open_review_studio(
            self.root,
            records=self._coach_reviews,
            mistake_book=self._mistake_book,
            initial_mode=self.coach_mode.get(),
            sound_enabled=self._sound_enabled,
            on_replay_step=lambda puzzle: self._open_training_studio(initial_tab="puzzles", custom_puzzle=puzzle),
            on_close=on_close,
        )
        return self._review_studio

    def _reset_coach(self):
        if self._review_studio is not None and self._review_studio.win.winfo_exists():
            self._review_studio.close()
        self._review_studio = None
        self._coach = None
        self._baopai_coach = None
        self._coach_active = False
        self._coach_faces = set()
        self._coach_reviews.clear()
        self._update_toggle_buttons()

    # ================= 智能理牌（仿参考图底对齐竖列） =================
    def _build_default_columns(self, cards):
        """把手牌自动理成类似实战的 8~11 竖列（坎/对子/二七十/一二三/同数叠放）。"""
        pool = list(cards)
        by_face = {}
        for card in pool:
            by_face.setdefault((card.value, card.is_upper), []).append(card)

        cols = []
        used_ids = set()

        def take_group(group):
            cols.append(group)
            used_ids.update(id(c) for c in group)

        # 1. 坎（3张同牌）和 4张
        for key in sorted(by_face, key=lambda k: (k[0], k[1])):
            group = [c for c in by_face[key] if id(c) not in used_ids]
            if len(group) >= 3:
                take_group(group[:4])

        # 2. 对子（2张同牌）
        for key in sorted(by_face, key=lambda k: (k[0], k[1])):
            group = [c for c in by_face[key] if id(c) not in used_ids]
            if len(group) == 2:
                take_group(group)

        # 3. 余牌中的自然二七十、一二三
        def find_single(v, u):
            return next((c for c in pool if id(c) not in used_ids and c.value == v and c.is_upper == u), None)

        for u in (False, True):
            for triad in ((2, 7, 10), (1, 2, 3)):
                found = [find_single(v, u) for v in triad]
                if all(found):
                    take_group(found)

        # 4. 余下同数字的大小写合列
        rem_by_val = {}
        for card in pool:
            if id(card) not in used_ids:
                rem_by_val.setdefault(card.value, []).append(card)
        for v in sorted(rem_by_val):
            g = sorted(rem_by_val[v], key=lambda c: c.is_upper)
            if len(g) >= 2:
                take_group(g[:3])

        # 5. 剩余单张按同大小写连续牌或两两合列，保证总列数整洁居中
        leftovers = sorted(
            [c for c in pool if id(c) not in used_ids],
            key=lambda c: (c.is_upper, c.value),
        )
        i = 0
        while i < len(leftovers):
            if (i + 2 < len(leftovers)
                    and leftovers[i].is_upper == leftovers[i + 1].is_upper == leftovers[i + 2].is_upper
                    and leftovers[i + 1].value == leftovers[i].value + 1
                    and leftovers[i + 2].value == leftovers[i].value + 2):
                take_group(leftovers[i:i + 3])
                i += 3
            elif (i + 1 < len(leftovers)
                    and leftovers[i].is_upper == leftovers[i + 1].is_upper
                    and leftovers[i + 1].value - leftovers[i].value <= 2):
                take_group(leftovers[i:i + 2])
                i += 2
            else:
                take_group([leftovers[i]])
                i += 1

        # 如果列数仍然偏多（> 11），把相邻单张温和合并成 2 张列，避免牌面太窄
        while len(cols) > 11:
            singles = [idx for idx, g in enumerate(cols) if len(g) == 1]
            if len(singles) < 2:
                break
            a, b = singles[0], singles[1]
            cols[a].extend(cols[b])
            del cols[b]

        return cols

    def _sync_columns(self):
        """保持玩家手动整理好的竖列，自动移除已打出/吃碰掉的牌，新补牌自动并入。"""
        hand = list(self._human_player.raw_cards)
        self._hand_cards = hand
        if not hand:
            self._columns = []
            self._columns_initialized = False
            return
        if not self._columns_initialized or not self._columns:
            self._columns = self._build_default_columns(hand)
            self._columns_initialized = True
            return

        hand_ids = {id(c) for c in hand}
        cleaned = []
        present_ids = set()
        for col in self._columns:
            valid = [c for c in col if id(c) in hand_ids]
            if valid:
                cleaned.append(valid)
                present_ids.update(id(c) for c in valid)

        # 新加入的牌（如开局多隆补牌）：优先并入同面列，否则新开一列
        for card in hand:
            if id(card) not in present_ids:
                placed = False
                for col in cleaned:
                    if len(col) < 4 and col[0].value == card.value and col[0].is_upper == card.is_upper:
                        col.insert(0, card)
                        placed = True
                        break
                if not placed:
                    cleaned.append([card])
                present_ids.add(id(card))
        self._columns = cleaned

    def auto_sort_hand(self):
        player = self._human_player
        player.sort_hand()
        self._selected_card_idx = None
        self._columns = self._build_default_columns(player.raw_cards)
        self._columns_initialized = True
        self.append_log("已智能理牌")
        self._redraw_table()

    def unstack_hand(self):
        self._selected_card_idx = None
        self._columns = [[c] for c in self._human_player.raw_cards]
        self._columns_initialized = True
        self.append_log("已展开所有牌摞")
        self._redraw_table()

    # ================= 核心绘制：一体化全牌桌 =================
    def _redraw_table(self):
        if self._closed or not self.table_canvas.winfo_exists():
            return
        # 拖拽进行中不重绘整个牌桌（防止销毁浮空牌）
        if self._drag_from is not None and self._drag_started:
            return

        c = self.table_canvas
        W = c.winfo_width() if c.winfo_width() > 20 else 1360
        H = c.winfo_height() if c.winfo_height() > 20 else 776
        c.delete("all")
        self._card_bounds = []
        self._col_bounds = []
        self._action_hitboxes = []

        # 1. 背景房间 + 顶部左右废牌托盘区
        top_bar_h = 56
        c.create_rectangle(0, 0, W, top_bar_h + 18, fill=COLORS["room"], outline="")
        c.create_rectangle(0, 0, W, 6, fill=COLORS["room_dark"], outline="")

        # 顶部左右废牌托盘（分别放上家与下家废牌）
        tray_w = min(240, int(W * 0.21))
        self._draw_top_discard_tray(c, W * 0.5 - tray_w - 18, 6, tray_w, 44,
                                    self._left_player, "上家废牌")
        self._draw_top_discard_tray(c, W * 0.5 + 18, 6, tray_w, 44,
                                    self._right_player, "下家废牌")

        # 2. 暖金木质桌框 + 酒红绒布桌面
        pad_x = 18
        table_top = top_bar_h
        # 外木框
        draw_rounded_rect(c, pad_x - 10, table_top, W - pad_x + 10, H + 12, r=24,
                          fill=COLORS["rail_dark"], outline=COLORS["rail_hi"], width=2)
        draw_rounded_rect(c, pad_x - 4, table_top + 6, W - pad_x + 4, H + 10, r=20,
                          fill=COLORS["rail"], outline=COLORS["rail_hi"], width=1)
        # 酒红桌面
        draw_rounded_rect(c, pad_x + 12, table_top + 18, W - pad_x - 12, H + 6, r=14,
                          fill=COLORS["felt"], outline=COLORS["felt_dark"], width=3)
        # 柔和内框线
        draw_rounded_rect(c, pad_x + 22, table_top + 28, W - pad_x - 22, H - 10, r=10,
                          fill="", outline="#823b46", width=1)

        # 桌面正中「大贰」淡水印
        c.create_text(W / 2, table_top + 135, text="大贰",
                      fill="#622731", font=(CARD_FONT, 72, "bold"))

        # 3. 顶部中央底牌堆 + 局数/底牌数胶囊
        top_card = None
        if self._last_action and self._last_action[0] == "draw":
            top_card = self._last_action[2]
        draw_deck_center(c, W / 2, table_top + 62, len(self.game.bottom_cards), top_card=top_card)

        dealer = self.game.players[self.game.dealer_index]
        pill_text = (f"第 {max(1, self.game.round_no)}/{self.game.total_rounds} 局   ·   "
                     f"底牌: {len(self.game.bottom_cards)}   ·   庄: 玩家{dealer.player_id}")
        pw = 280
        draw_rounded_rect(c, W / 2 - pw / 2, table_top + 124, W / 2 + pw / 2, table_top + 152,
                          r=12, fill="#55222b", outline="#8c4752", width=1)
        c.create_text(W / 2, table_top + 138, text=pill_text,
                      fill=COLORS["gold"], font=("微软雅黑", 9, "bold"))

        # 顶部轻提示条（展示当前轮次动作或操作说明）
        if self._prompt_text:
            hint_w = min(560, max(240, len(self._prompt_text) * 12 + 40))
            draw_rounded_rect(c, W / 2 - hint_w / 2, table_top + 162,
                              W / 2 + hint_w / 2, table_top + 190,
                              r=12, fill="#491d25", outline="#7f3b47", width=1)
            c.create_text(W / 2, table_top + 176, text=self._prompt_text,
                          fill=COLORS["text"], font=("微软雅黑", 9))

        # 4. 上家（左）与下家（右）玩家名牌 + 息数 + 竖列副露
        self._draw_ai_seat(c, self._left_player, side="left", W=W, table_top=table_top)
        self._draw_ai_seat(c, self._right_player, side="right", W=W, table_top=table_top)

        # 5. 当前摸出/打出的大字亮牌（贴在对应玩家旁边）
        self._draw_active_table_card(c, W, H, table_top)

        # 6. 我的副露（左下）与我的废牌（右下）
        self._draw_human_public_melds(c, W, H)
        self._draw_human_discards(c, W, H)

        # 7. 我的手牌（底部居中底对齐竖列叠牌）
        self._sync_columns()
        self._draw_hand_columns(c, W, H, table_top)

        # 8. 吃/碰/招/隆/胡/爆 书法印章特效
        if self._stamp is not None:
            self._draw_action_stamp(c, W, H, table_top)

        # 9. 牌桌右侧悬浮操作按钮（胡/爆/过/出牌）
        self._draw_felt_action_buttons(c, W, H)

        # 10. 若吃牌浮条或局末扫尾条打开，随手牌高度动态贴合，避免遮挡
        if self._chi_overlay is not None and self._chi_overlay.winfo_exists():
            self._position_chi_overlay()
        if self._showdown_report is not None:
            self._draw_showdown_bottom_cards(c, W, table_top)
            if self._showdown_overlay is not None and self._showdown_overlay.winfo_exists():
                self._position_showdown_overlay()

    def _draw_top_discard_tray(self, c, x, y, w, h, player, title):
        draw_rounded_rect(c, x, y, x + w, y + h, r=8,
                          fill="#1c3237", outline="#3c5e66", width=1)
        pile = self.game.discard_piles.get(player.player_id, [])
        if not pile:
            c.create_text(x + w / 2, y + h / 2, text=f"{title} · 0",
                          fill="#7d9aa1", font=("微软雅黑", 8))
            return
        size = 24
        gap = 3
        max_show = max(1, int((w - 14) // (size + gap)))
        visible = pile[-max_show:]
        cx = x + 8
        cy = y + (h - size) / 2
        for idx, card in enumerate(visible):
            is_last = (idx == len(visible) - 1)
            draw_mini_tile(c, cx, cy, size, card,
                           outline=COLORS["gold"] if is_last else "#b8a68a",
                           outline_width=2 if is_last else 1)
            cx += size + gap

    def _draw_ai_seat(self, c, player, side, W, table_top):
        is_left = (side == "left")
        box_w, box_h = 114, 96
        x = 34 if is_left else W - 34 - box_w
        y = table_top + 28
        active = (player.player_id == self._active_player_id)
        is_dealer = (self.game.players[self.game.dealer_index].player_id == player.player_id)

        # 玩家头像信息框
        draw_rounded_rect(c, x, y, x + box_w, y + box_h, r=10,
                          fill=COLORS["panel"],
                          outline=COLORS["gold"] if active else "#8f515b",
                          width=3 if active else 1)
        # 头像圆徽章
        ax = x + box_w / 2
        ay = y + 22
        c.create_oval(ax - 15, ay - 15, ax + 15, ay + 15,
                      fill="#914452" if active else "#5c2731",
                      outline=COLORS["gold"] if active else "#a8707a", width=2)
        c.create_text(ax, ay, text=f"P{player.player_id}",
                      fill=COLORS["text"], font=("微软雅黑", 10, "bold"))

        role = "上家" if is_left else "下家"
        c.create_text(ax, y + 46, text=f"{role} · 玩家{player.player_id}",
                      fill=COLORS["text"], font=("微软雅黑", 8, "bold"))

        # 离线性格徽章（展示该 AI 的实时牌风）
        persona = self.game.get_ai_personality(player.player_id)
        p_colors = {
            "fast": COLORS["teal"],
            "big": COLORS["gold"],
            "stealth": "#d8a8f5",
            "balanced": COLORS["muted"],
        }
        p_color = p_colors.get(persona.key, COLORS["muted"])
        c.create_text(ax, y + 63, text=f"「{persona.name}」",
                      fill=p_color, font=("微软雅黑", 8, "bold"))

        c.create_text(ax, y + 81, text=f"{player.total_score:+d}点 · {len(player.raw_cards)}张",
                      fill=COLORS["gold"] if player.total_score > 0 else COLORS["muted"],
                      font=("微软雅黑", 8))

        # 庄家金标
        if is_dealer:
            bx = x + box_w - 6 if is_left else x + 6
            c.create_oval(bx - 11, y - 8, bx + 11, y + 14,
                          fill=COLORS["accent"], outline="#fff2c6", width=1)
            c.create_text(bx, y + 3, text="庄", fill=COLORS["ink"], font=("微软雅黑", 8, "bold"))

        # 爆牌红标
        if player.baopai:
            bx = x + 6 if is_left else x + box_w - 6
            c.create_oval(bx - 11, y - 8, bx + 11, y + 14,
                          fill=COLORS["danger"], outline="#ffd0cc", width=1)
            c.create_text(bx, y + 3, text="爆", fill="white", font=("微软雅黑", 8, "bold"))

        # 金色明息数（局末亮牌时顺带展示本局得分变动）
        dead_xi = player.calculate_dead_xi()
        xi_y = y + box_h + 18
        xi_text = f"{dead_xi} 息"
        if self._showdown_report is not None:
            score_info = next((s for s in self._showdown_report.get("scores", [])
                               if s["player_id"] == player.player_id), None)
            if score_info is not None:
                delta = score_info["round_score"]
                delta_str = f" {delta:+d}" if delta else " ±0"
                xi_text += delta_str
        c.create_text(ax, xi_y, text=xi_text,
                      fill=COLORS["gold"], font=("微软雅黑", 11, "bold"))

        # 竖列紧凑副露（每组一竖列，从外向内排列）
        tile = 28
        col_gap = 4
        row_gap = 2
        start_y = xi_y + 20
        pub_count = len(player.public_cards)
        if player.public_cards:
            for g_idx, group in enumerate(player.public_cards):
                kind = group[0]
                cards = group[1:]
                col_x = (42 + g_idx * (tile + col_gap)) if is_left else (W - 42 - tile - g_idx * (tile + col_gap))
                short = {"吃牌": "吃", "比牌": "比", "碰牌": "碰", "招牌": "招", "隆牌": "隆"}.get(kind, "")
                c.create_text(col_x + tile / 2, start_y - 7, text=short,
                              fill=COLORS["muted"], font=("微软雅黑", 7))
                for r_idx, card in enumerate(cards):
                    claimed = (kind in ("吃牌", "碰牌", "招牌") and r_idx == len(cards) - 1)
                    draw_mini_tile(c, col_x, start_y + r_idx * (tile + row_gap),
                                   tile, card, claimed=claimed)

        # 局末全员亮牌：把对手暗牌按竖列完整摊开在副露内侧（仿参考图第5张结算摊牌）
        if self._showdown_report is not None:
            self._draw_ai_showdown_hand(c, player, is_left, W, start_y, pub_count, tile, col_gap, row_gap)

    def _draw_ai_showdown_hand(self, c, player, is_left, W, start_y, pub_count, tile, col_gap, row_gap):
        """局末扫尾环节：在左右 AI 副露旁整洁摊开其全部剩余手牌（胡牌者标出胡牌张）。"""
        settlement = self._showdown_report.get("settlement")
        is_winner = (settlement is not None and settlement.get("winner") == player.player_id)
        winning_card = settlement.get("winning_card") if is_winner else None

        # 优先把胡牌张并入展示，确保能核对全部 21/22/23 张牌
        cards = list(player.raw_cards)
        if winning_card is not None and not any(x is winning_card for x in cards):
            # 若胡牌张已算进招牌组则不用重复，否则并入手牌显示
            in_public = any(x is winning_card for g in player.public_cards for x in g[1:])
            if not in_public:
                cards.append(winning_card)
        if not cards:
            return

        # 竖列排布：胡牌者按实际胡牌暗牌分组，未胡牌者每列 3~4 张按牌面排序
        cols = []
        if is_winner and settlement.get("groups"):
            pub_card_ids = {id(x) for g in player.public_cards for x in g[1:]}
            for grp in settlement["groups"]:
                g_cards = [x for x in grp["cards"] if id(x) not in pub_card_ids]
                if g_cards:
                    cols.append(g_cards)
        if not cols:
            ordered = sorted(cards, key=lambda x: (x.value, x.is_upper))
            for i in range(0, len(ordered), 3):
                cols.append(ordered[i:i + 3])

        offset_cols = pub_count + (1 if pub_count else 0)
        base_x = (42 + offset_cols * (tile + col_gap)) if is_left else (W - 42 - tile - offset_cols * (tile + col_gap))
        title = f"{'胡牌暗牌' if is_winner else '亮牌'}({len(cards)}张)"
        title_x = base_x if is_left else (base_x + tile)
        c.create_text(title_x, start_y - 18, text=title,
                      anchor="w" if is_left else "e",
                      fill=COLORS["gold"] if is_winner else COLORS["teal"],
                      font=("微软雅黑", 8, "bold"))

        for col_i, col in enumerate(cols):
            col_x = (base_x + col_i * (tile + col_gap)) if is_left else (base_x - col_i * (tile + col_gap))
            # 防止宽手牌越过中线
            if is_left and col_x + tile > W * 0.47:
                break
            if not is_left and col_x < W * 0.53:
                break
            for r_i, card in enumerate(col):
                is_win_card = (winning_card is not None and card is winning_card)
                draw_mini_tile(c, col_x, start_y + r_i * (tile + row_gap), tile, card,
                               outline=COLORS["gold"] if is_win_card else "#b8a68a",
                               outline_width=2 if is_win_card else 1)

    def _draw_showdown_bottom_cards(self, c, W, table_top):
        """局末扫尾环节：在桌面中上方展示剩余未摸的底牌，方便核对整副牌。"""
        rem = self._showdown_report.get("remaining_bottom") or []
        y_title = table_top + 206
        if not rem:
            c.create_text(W / 2, y_title, text="底牌已全部摸完（0 张）",
                          fill=COLORS["muted"], font=("微软雅黑", 9))
            return
        c.create_text(W / 2, y_title, text=f"剩余底牌摊开（{len(rem)} 张）",
                      fill=COLORS["gold"], font=("微软雅黑", 9, "bold"))
        tile = 26
        gap = 3
        max_per_row = min(10, max(5, int((W * 0.36) // (tile + gap))))
        rows = [rem[i:i + max_per_row] for i in range(0, len(rem), max_per_row)]
        for r_idx, row in enumerate(rows[:3]):
            row_w = len(row) * tile + max(0, len(row) - 1) * gap
            rx = W / 2 - row_w / 2
            ry = y_title + 12 + r_idx * (tile + gap)
            for idx, card in enumerate(row):
                draw_mini_tile(c, rx + idx * (tile + gap), ry, tile, card)

    def _draw_active_table_card(self, c, W, H, table_top):
        if self._showdown_report is not None:
            return
        if not self._last_action:
            return
        action, pid, card = self._last_action
        if card is None or action not in ("draw", "discard"):
            return
        is_draw = (action == "draw")
        is_auto_drop = (action == "discard" and card is self._last_drawn_card)
        badge = "摸到" if is_draw else ("丢出" if is_auto_drop else "打出")
        outline = COLORS["gold"] if is_draw else "#e89454"
        cw, ch = (56, 122) if is_draw else (50, 110)
        y_shift = 0 if is_draw else 18
        if pid == self._left_player.player_id:
            draw_tall_active_card(c, 168, table_top + 46 + y_shift, cw, ch, card,
                                  badge=badge, outline=outline)
        elif pid == self._right_player.player_id:
            draw_tall_active_card(c, W - 168 - cw, table_top + 46 + y_shift, cw, ch, card,
                                  badge=badge, outline=outline)
        else:
            # 人类摸牌与上方提示条留出净空；吃牌浮条出现且竖向空间紧张时自动偏左避让
            card_y = table_top + 216 + y_shift
            card_x = W / 2 - cw / 2
            if self._chi_overlay is not None and self._chi_overlay.winfo_exists():
                overlay_h = max(106, self._chi_overlay.winfo_reqheight())
                overlay_top = self._hand_top_y - 16 - overlay_h
                if card_y + ch + 12 > overlay_top:
                    overlay_w = max(320, self._chi_overlay.winfo_reqwidth())
                    card_x = max(180, W / 2 - overlay_w / 2 - cw - 24)
            draw_tall_active_card(c, card_x, card_y, cw, ch, card,
                                  badge=f"你 · {badge}", outline=outline)

    def _draw_human_public_melds(self, c, W, H):
        human = self._human_player
        dead_xi = human.calculate_dead_xi()
        kan_xi = human.calculate_hand_kan_xi()
        base_y = H - 22
        start_x = 46

        if not human.public_cards:
            c.create_text(start_x, base_y - 24, text=f"明息 {dead_xi} · 暗坎 {kan_xi}",
                          anchor="w", fill="#c99ca4", font=("微软雅黑", 9, "bold"))
            return

        tile = 30
        col_gap = 4
        row_gap = 2
        max_rows = max(len(g) - 1 for g in human.public_cards)
        top_y = base_y - max_rows * (tile + row_gap)
        c.create_text(start_x, top_y - 18, text=f"{dead_xi} 息" + (f" (+暗坎{kan_xi})" if kan_xi else ""),
                      anchor="w", fill=COLORS["gold"], font=("微软雅黑", 11, "bold"))

        for g_idx, group in enumerate(human.public_cards):
            kind = group[0]
            cards = group[1:]
            col_x = start_x + g_idx * (tile + col_gap)
            col_top = base_y - len(cards) * (tile + row_gap)
            short = {"吃牌": "吃", "比牌": "比", "碰牌": "碰", "招牌": "招", "隆牌": "隆"}.get(kind, "")
            c.create_text(col_x + tile / 2, col_top - 7, text=short,
                          fill=COLORS["muted"], font=("微软雅黑", 7))
            for r_idx, card in enumerate(cards):
                claimed = (kind in ("吃牌", "碰牌", "招牌") and r_idx == len(cards) - 1)
                draw_mini_tile(c, col_x, col_top + r_idx * (tile + row_gap),
                               tile, card, claimed=claimed)

    def _draw_human_discards(self, c, W, H):
        pile = self.game.discard_piles.get(self._human_player.player_id, [])
        if not pile:
            return
        tile = 28
        gap = 3
        max_rows = 5
        right_x = W - 46 - tile
        base_y = H - 22 - tile
        for idx, card in enumerate(pile[-15:]):
            col = idx // max_rows
            row = idx % max_rows
            x = right_x - col * (tile + gap)
            y = base_y - row * (tile + gap)
            is_last = (idx == len(pile[-15:]) - 1)
            draw_mini_tile(c, x, y, tile, card,
                           outline=COLORS["gold"] if is_last else "#b8a68a",
                           outline_width=2 if is_last else 1)

    def _draw_hand_columns(self, c, W, H, table_top):
        if not self._columns:
            c.create_text(W / 2, H - 80, text="手牌为空",
                          fill=COLORS["muted"], font=("微软雅黑", 11))
            return

        # 给左右副露和废牌留出优雅余量
        num_cols = len(self._columns)
        max_hand_w = max(460, W - 440)
        gap = 4
        card_w = min(62, max(44, int((max_hand_w - max(0, num_cols - 1) * gap) // max(1, num_cols))))
        step_y = max(48, min(60, int(card_w * 0.96)))
        bottom_h = max(60, min(74, int(card_w * 1.18)))

        total_w = num_cols * card_w + max(0, num_cols - 1) * gap
        start_x = (W - total_w) / 2
        baseline_y = H - 22

        max_col_cards = max(len(col) for col in self._columns)
        max_col_h = bottom_h + max(0, max_col_cards - 1) * step_y
        self._hand_top_y = baseline_y - max_col_h
        self._hand_rect = (start_x, self._hand_top_y, start_x + total_w, baseline_y)

        # 出牌提示：在手牌右侧柔光显示「↑ 向上拖出即可出牌」（仿参考图）
        if self._discard_mode and not self._chi_overlay:
            cue_x = min(W - 140, start_x + total_w + 92)
            cue_y = baseline_y - 110
            c.create_text(cue_x, cue_y, text="↑ 上拖即可出牌\n或再点一次打出",
                          fill="#d9a8b0", font=("微软雅黑", 10, "bold"), justify="center")

        for col_idx, col in enumerate(self._columns):
            cx = start_x + col_idx * (card_w + gap)
            n = len(col)
            col_top = baseline_y - bottom_h - (n - 1) * step_y
            self._col_bounds.append((col_idx, cx, col_top, cx + card_w, baseline_y))

            # 自上而下绘制：col[0] 在最上方，col[-1] 在最底端（整列底对齐）
            for k, card in enumerate(col):
                idx = self._hand_cards.index(card)
                is_bottom = (k == n - 1)
                h = bottom_h if is_bottom else step_y + 4
                y = col_top + k * step_y
                lifted = (idx == self._selected_card_idx)
                if lifted:
                    y -= 10

                outline = COLORS["card_edge"]
                ow = 1
                if self._coach_enabled and self._coach_active and face(card) in self._coach_faces:
                    outline, ow = COLORS["teal"], 3
                if lifted:
                    outline, ow = COLORS["gold"], 3
                if self._highlight_col == col_idx:
                    outline, ow = COLORS["accent"], 3

                draw_hand_tile(c, cx, y, card_w, h, card,
                               tag=f"card_{idx}", outline=outline, outline_width=ow,
                               is_bottom=is_bottom, lifted=lifted)
                self._card_bounds.append((idx, col_idx, cx, y, cx + card_w, y + (bottom_h if is_bottom else step_y)))

    def _draw_action_stamp(self, c, W, H, table_top):
        text, color, side = self._stamp
        if side == "left":
            sx, sy = 250, table_top + 155
        elif side == "right":
            sx, sy = W - 250, table_top + 155
        elif side == "bottom":
            sx, sy = W / 2, self._hand_top_y - 46
        else:
            sx, sy = W / 2, table_top + 225
        # 立体描边书法字
        for dx, dy in ((-2, 2), (2, 2), (0, 3)):
            c.create_text(sx + dx, sy + dy, text=text,
                          fill="#2c0e13", font=(CARD_FONT, 46, "bold"))
        c.create_text(sx, sy, text=text, fill=color, font=(CARD_FONT, 46, "bold"))

    def _draw_felt_action_buttons(self, c, W, H):
        """把胡/爆/过/出牌按钮做成圆润书法按钮直接浮在手牌右侧（仿参考图吃/过按钮）。"""
        specs = []
        if self._discard_mode and self._selected_card_idx is not None and 0 <= self._selected_card_idx < len(self._hand_cards):
            card = self._hand_cards[self._selected_card_idx]
            specs.append(("出", COLORS["accent"], COLORS["ink"],
                          lambda target=card: self._confirm_discard_card(target), f"打出{card.char}"))
        else:
            btn_styles = {
                "hu": ("胡", COLORS["danger"], "#fff5dc", "胡牌"),
                "baopai": ("爆", COLORS["accent"], COLORS["ink"], "爆牌+1档"),
                "pass": ("过", "#2c2225", "#e8dedf", "跳过"),
            }
            for name in self._current_buttons:
                if name in btn_styles:
                    glyph, bg, fg, sub = btn_styles[name]
                    specs.append((glyph, bg, fg, lambda n=name: self._finish_wait((n, None)), sub))

        if not specs:
            return

        r = 34
        gap = 18
        hand_right = self._hand_rect[2]
        start_x = min(W - 110 - (len(specs) - 1) * (r * 2 + gap), hand_right + 64)
        cy = H - 110

        for i, (glyph, bg, fg, cb, sub) in enumerate(specs):
            cx = start_x + i * (r * 2 + gap)
            c.create_oval(cx - r + 2, cy - r + 4, cx + r + 2, cy + r + 4, fill="#3b151c", outline="")
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=bg, outline=COLORS["gold"], width=2)
            c.create_text(cx, cy - 2, text=glyph, fill=fg, font=(CARD_FONT, 26, "bold"))
            c.create_text(cx, cy + r + 13, text=sub, fill=COLORS["gold"], font=("微软雅黑", 8, "bold"))
            self._action_hitboxes.append((cx - r, cy - r, cx + r, cy + r, cb))

    # ================= 拖拽叠牌 / 上滑出牌 / 点击选牌 =================
    def _find_card_at(self, cx, cy, exclude_idx=None):
        for idx, col_idx, x1, y1, x2, y2 in reversed(self._card_bounds):
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                return (idx, col_idx) if idx != exclude_idx else None
        return None

    def _find_col_at(self, cx, cy):
        for col_idx, x1, y1, x2, y2 in self._col_bounds:
            if x1 - 6 <= cx <= x2 + 6 and y1 - 30 <= cy <= y2 + 12:
                return col_idx
        return None

    def _on_canvas_press(self, event):
        # 1. 先检查牌桌上的悬浮动作按钮（胡/爆/过/出牌）
        for x1, y1, x2, y2, cb in self._action_hitboxes:
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                cb()
                return

        # 2. 命中手牌
        hit = self._find_card_at(event.x, event.y)
        if hit is None:
            if self._selected_card_idx is not None:
                self._selected_card_idx = None
                self._redraw_table()
            return
        idx, _ = hit
        self._drag_from = (idx, event.x_root, event.y_root)
        self._drag_started = False
        bounds = next(b for b in self._card_bounds if b[0] == idx)
        self._drag_anchor = (event.x - bounds[2], event.y - bounds[3])

    def _on_canvas_drag(self, event):
        if self._drag_from is None:
            return
        idx, sx, sy = self._drag_from
        if not self._drag_started and abs(event.x_root - sx) < 6 and abs(event.y_root - sy) < 6:
            return
        self._drag_started = True
        self.table_canvas.configure(cursor="fleur")
        self._update_drag_ghost(idx, event.x, event.y)

    def _update_drag_ghost(self, idx, cx, cy):
        c = self.table_canvas
        self._clear_drag_visuals()
        card = self._hand_cards[idx]
        w, h = 60, 72
        gx = cx - self._drag_anchor[0]
        gy = cy - self._drag_anchor[1]

        # 判断是否拖到上方“出牌区”
        throw_y = self._hand_top_y - 36
        in_throw_zone = self._discard_mode and cy < throw_y

        if self._discard_mode:
            W = c.winfo_width()
            line_color = COLORS["gold"] if in_throw_zone else "#9b5661"
            self._throw_hint_items.append(
                c.create_line(140, throw_y, W - 140, throw_y,
                              fill=line_color, width=2 if in_throw_zone else 1, dash=(6, 4))
            )
            label = f"松手打出「{card.char}」" if in_throw_zone else "拖到虚线上方即可出牌"
            self._throw_hint_items.append(
                c.create_text(W / 2, throw_y - 14, text=label,
                              fill=COLORS["gold"] if in_throw_zone else COLORS["muted"],
                              font=("微软雅黑", 10, "bold"))
            )

        # 高亮目标列（用于叠牌）
        if not in_throw_zone:
            target_col = self._find_col_at(cx, cy)
            if target_col is not None:
                _, x1, y1, x2, y2 = self._col_bounds[target_col]
                self._throw_hint_items.append(
                    c.create_rectangle(x1 - 2, y1 - 2, x2 + 2, y2 + 2,
                                       outline=COLORS["gold"], width=2, dash=(4, 2))
                )

        # 浮空牌
        rect = draw_hand_tile(c, gx, gy, w, h, card, tag="drag_ghost",
                              outline=COLORS["gold"] if in_throw_zone else COLORS["accent"],
                              outline_width=3, is_bottom=True, lifted=True)
        self._ghost_items = list(c.find_withtag("drag_ghost"))
        for item in self._ghost_items:
            c.tag_raise(item)

    def _clear_drag_visuals(self):
        c = self.table_canvas
        for item in self._ghost_items + self._throw_hint_items:
            try:
                c.delete(item)
            except Exception:
                pass
        self._ghost_items = []
        self._throw_hint_items = []

    def _on_canvas_release(self, event):
        if self._drag_from is None:
            return
        idx, sx, sy = self._drag_from
        dragged = self._drag_started or abs(event.x_root - sx) >= 6 or abs(event.y_root - sy) >= 6
        self._drag_from = None
        self._drag_started = False
        self.table_canvas.configure(cursor="")
        self._clear_drag_visuals()

        if idx >= len(self._hand_cards):
            self._redraw_table()
            return
        card = self._hand_cards[idx]

        # ---- 1. 拖动处理 ----
        if dragged:
            # 出牌模式下拖到牌桌上方直接打出（"滑动即可出牌"）
            if self._discard_mode and event.y < self._hand_top_y - 36:
                self._confirm_discard_card(card)
                return

            target_col = self._find_col_at(event.x, event.y)
            self._move_card_in_columns(card, target_col, event.x)
            self._redraw_table()
            return

        # ---- 2. 单击处理 ----
        if self._discard_mode:
            if self._selected_card_idx == idx:
                self._confirm_discard_card(card)
            else:
                self._selected_card_idx = idx
                play_sound("select", enabled=self._sound_enabled)
                self._prompt_text = f"已选中「{card.char}」· 再点一次、按回车或向上拖出即可打出"
                self._redraw_table()
        else:
            self._selected_card_idx = None if self._selected_card_idx == idx else idx
            if self._selected_card_idx is not None:
                play_sound("select", enabled=self._sound_enabled)
            self._redraw_table()

    def _on_canvas_double_click(self, event):
        hit = self._find_card_at(event.x, event.y)
        if hit is None:
            return
        idx, col_idx = hit
        if self._discard_mode:
            self._drag_from = None
            self._drag_started = False
            self._clear_drag_visuals()
            self._confirm_discard_card(self._hand_cards[idx])
            return "break"
        self._expand_column(col_idx)
        return "break"

    def _on_canvas_right_click(self, event):
        if self._discard_mode:
            return
        hit = self._find_card_at(event.x, event.y)
        if hit is not None:
            self._expand_column(hit[1])
            return "break"

    def _move_card_in_columns(self, card, target_col, drop_x):
        """将 card 移入目标列（最多 4 张），或拖到空白处独立成列。"""
        src_col_idx = next((i for i, col in enumerate(self._columns) if card in col), None)
        if src_col_idx is None:
            return

        # 拖到某列上：尝试叠过去
        if target_col is not None and 0 <= target_col < len(self._columns):
            if target_col == src_col_idx:
                return
            dest = self._columns[target_col]
            if len(dest) >= 4:
                self.append_log("⚠️ 一列最多叠 4 张牌")
                return
            self._columns[src_col_idx].remove(card)
            dest.insert(0, card)
            if not self._columns[src_col_idx]:
                del self._columns[src_col_idx]
            return

        # 拖到空白区：拆出单独成列，并根据松手横坐标插在最左或最右
        if len(self._columns[src_col_idx]) == 1:
            # 本身就是单列：拖到最左/最右调整列顺序
            col = self._columns.pop(src_col_idx)
            if drop_x < self._hand_rect[0]:
                self._columns.insert(0, col)
            else:
                self._columns.append(col)
            return

        self._columns[src_col_idx].remove(card)
        if drop_x < self._hand_rect[0]:
            self._columns.insert(0, [card])
        else:
            self._columns.append([card])

    def _expand_column(self, col_idx):
        if 0 <= col_idx < len(self._columns) and len(self._columns[col_idx]) > 1:
            cards = self._columns.pop(col_idx)
            for offset, card in enumerate(cards):
                self._columns.insert(col_idx + offset, [card])
            self._selected_card_idx = None
            self._redraw_table()

    def _confirm_discard_card(self, card):
        self._clear_drag_visuals()
        self._finish_wait(("discard", card))

    # ================= 牌局事件与刷新 =================
    def _player_side(self, player_id):
        if player_id == self._left_player.player_id:
            return "left"
        if player_id == self._right_player.player_id:
            return "right"
        return "bottom"

    def show_game_event(self, action, player=None, card=None):
        if action == "discard_done":
            self._redraw_table()
            self.root.update_idletasks()
            return

        if action == "new_round":
            self._reset_coach()
            self._columns = []
            self._columns_initialized = False
            self._active_player_id = None
            self._last_action = None
            self._last_drawn_card = None
            self._showdown_report = None
            self._destroy_showdown_overlay()
            self._seat_active_card.clear()
            self._stamp = None
            self._selected_card_idx = None
            self._prompt_text = "新一局开始 · 正在发牌"
            self.refresh()
            return

        play_sound(action, enabled=self._sound_enabled)
        names = {"draw": "摸到", "discard": "打出", "chi": "吃牌", "peng": "碰牌",
                 "zhao": "招牌", "long": "隆牌", "pass": "不吃", "hu": "胡牌", "baopai": "爆牌"}
        stamps = {
            "chi": ("吃", COLORS["jade"]),
            "peng": ("碰", COLORS["gold"]),
            "zhao": ("招", "#f7a436"),
            "long": ("隆", "#ff9f43"),
            "baopai": ("爆", COLORS["accent"]),
            "hu": ("胡", "#ff5e4d"),
        }
        is_auto_drop = (action == "discard" and card is self._last_drawn_card)
        if action == "draw":
            self._last_drawn_card = card
        self._active_player_id = player.player_id
        self._last_action = (action, player.player_id, card)
        if action in stamps:
            text, color = stamps[action]
            self._stamp = (text, color, self._player_side(player.player_id))
        else:
            self._stamp = None
        who = "你" if player.is_human else f"AI 玩家 {player.player_id}"
        if is_auto_drop:
            detail = f"无可操作，自动丢出「{card.char}」"
        elif card is not None:
            detail = f"{names[action]}「{card.char}」"
        else:
            detail = names[action]
        self._prompt_text = f"{who} · {detail}"
        self.set_status(self._prompt_text)

        self.refresh()
        if player is not None:
            delay = self.event_delay.get()
            if not player.is_human:
                wait_sec = delay
            elif action == "draw":
                # 自己摸到牌时留出充足展示时间，先看清摸了什么牌再进入后续动作/自动丢出
                wait_sec = max(1.0, delay)
            elif is_auto_drop:
                # 无可操作自动丢出时留出过渡停顿，避免瞬间跳过
                wait_sec = max(0.7, delay * 0.7)
            elif action == "discard":
                wait_sec = 0.45
            else:
                wait_sec = 0.55
            self.pause(wait_sec)

    def refresh(self, message=""):
        if message:
            self.append_log(message)
        human = self._human_player
        self.player_badge_var.set(f"你 · 玩家 {human.player_id}" + (" [爆]" if human.baopai else ""))
        self.score_var.set(f"{human.total_score:+d} 点" if human.total_score else "0 点")
        self._refresh_hand_stats()
        self._redraw_table()
        self._sync_card_counter()
        self.root.update_idletasks()

    def _refresh_hand_stats(self):
        human = self._human_player
        dead_xi = human.calculate_dead_xi()
        kan_xi = human.calculate_hand_kan_xi()
        red_count = human.count_red_all()
        self.hand_stats_var.set(f"死息 {dead_xi} · 暗坎 {kan_xi} · 红字 {red_count}")

        if not self._discard_mode and human.raw_cards:
            waits = human.get_waiting_details(self.game._ai_public_state(human))
            if waits:
                labels = [f"{Card(v, u).char}({n})" for v, u, n, *_ in waits[:5]]
                suffix = f"等{len(waits)}种" if len(waits) > 5 else ""
                self.ready_var.set(f"听: {'、'.join(labels)}{suffix}")
            else:
                self.ready_var.set("")
        else:
            self.ready_var.set("")

        if human.passed_chi:
            ordered_faces = sorted(human.passed_chi, key=lambda item: (item[0], item[1]))
            names = "".join(Card(v, u).char for v, u in ordered_faces)
            self.passed_chi_var.set(f"禁吃:{names}")
        else:
            self.passed_chi_var.set("")

    # ================= 节奏控制与事件驱动等待 =================
    def pause(self, seconds):
        if self._closed:
            raise GameClosed()
        self.root.update_idletasks()
        if seconds <= 0:
            return
        self._pause_var.set(False)
        ms = max(1, int(seconds * 1000))
        self._pause_after_id = self.root.after(ms, lambda: self._pause_var.set(True))
        try:
            self.root.wait_variable(self._pause_var)
        except tk.TclError:
            self._closed = True
            raise GameClosed()
        self._pause_after_id = None
        if self._closed:
            raise GameClosed()

    def append_log(self, msg=""):
        if not msg or self._closed:
            return
        self._log_lines.append(msg)
        if len(self._log_lines) > 400:
            self._log_lines = self._log_lines[-300:]
        if self._log_window_visible():
            self.log_text.configure(state="normal")
            self.log_text.insert("end", msg + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

    def set_status(self, msg):
        self.status_var.set(msg)

    def _wait_for_result(self, prompt, buttons=None):
        if self._closed:
            raise GameClosed()
        self._waiting = True
        self._current_buttons = list(buttons or [])
        self._prompt_text = prompt
        self.set_status(prompt)
        self.append_log(f"▶ {prompt}")
        self._redraw_table()

        self._wait_var.set(False)
        while self._result_queue.empty():
            try:
                self.root.wait_variable(self._wait_var)
            except tk.TclError:
                self._closed = True
                self._waiting = False
                raise GameClosed()
            if self._closed:
                self._waiting = False
                raise GameClosed()
            if self._result_queue.empty():
                self._wait_var.set(False)

        self._waiting = False
        self._current_buttons = []
        result = self._result_queue.get()
        self._redraw_table()
        return result

    def _finish_wait(self, result):
        if self._waiting and self._result_queue.empty():
            self._result_queue.put(result)
            self._wait_var.set(True)

    # ================= GameCore 交互接口 =================
    def _destroy_showdown_overlay(self):
        if self._showdown_overlay is not None:
            try:
                if self._showdown_overlay.winfo_exists():
                    self._showdown_overlay.destroy()
            except Exception:
                pass
            self._showdown_overlay = None

    def _position_showdown_overlay(self):
        if self._showdown_overlay is None or not self._showdown_overlay.winfo_exists():
            return
        target_bottom = max(430, int(self._hand_top_y - 18))
        self._showdown_overlay.place(relx=0.5, y=target_bottom, anchor="s")

    def show_round_summary(self, report):
        """局末扫尾亮牌环节：先在主牌桌摊开所有人手牌与剩余底牌供核对，可随时点开结算/复盘或进入下一局。"""
        self._showdown_report = report
        settlement = report.get("settlement")
        if settlement is not None:
            hu_type = settlement.get("hu_type", "胡牌")
            self._prompt_text = (
                f"第 {report['round']} 局结束 · 玩家 {settlement['winner']} {hu_type} · "
                f"{settlement['tier']}档 {settlement['xi']}息 · 每家付 {settlement['points']} 点（已全员亮牌）"
            )
        else:
            self._prompt_text = f"第 {report['round']} 局流局 · 得分不变（已全员亮牌供核对）"
        self.set_status(self._prompt_text)

        self._destroy_showdown_overlay()
        bar = tk.Frame(self.table_canvas, bg=COLORS["panel_deep"],
                       highlightthickness=2, highlightbackground=COLORS["gold"],
                       padx=12, pady=8)
        self._showdown_overlay = bar
        self._showdown_var.set(False)

        def open_details():
            res = show_round_summary_dialog(self, report)
            if self._closed or res == "next":
                self._showdown_var.set(True)

        def proceed_next():
            self._showdown_var.set(True)

        err_cnt = sum(1 for r in self._coach_reviews if not r.get("correct", True))
        review_label = (
            f"本局可视化复盘（{len(self._coach_reviews)}步 · ❗{err_cnt}分歧）"
            if err_cnt else f"本局可视化复盘（{len(self._coach_reviews)}步）"
        )
        tk.Button(bar, text=review_label,
                  command=self._show_coach_details, bg=COLORS["panel"], fg=COLORS["teal"],
                  activebackground=COLORS["felt_light"], activeforeground=COLORS["gold"],
                  relief="flat", padx=14, pady=6,
                  font=("微软雅黑", 10, "bold"), cursor="hand2").pack(side="left", padx=(0, 8))
        tk.Button(bar, text="结算明细",
                  command=open_details, bg=COLORS["accent"], fg=COLORS["ink"],
                  activebackground=COLORS["gold"], relief="flat", padx=14, pady=6,
                  font=("微软雅黑", 10, "bold"), cursor="hand2").pack(side="left", padx=(0, 8))
        next_label = "查看总成绩 (Enter)" if report["is_final"] else "开始下一局 (Enter)"
        tk.Button(bar, text=next_label, command=proceed_next,
                  bg=COLORS["jade"], fg="white", activebackground="#35cc9f",
                  relief="flat", padx=20, pady=6,
                  font=("微软雅黑", 10, "bold"), cursor="hand2").pack(side="left")

        self.refresh()
        self._position_showdown_overlay()

        # 支持回车直接进入下一局
        old_enter = self.root.bind("<Return>")
        self.root.bind("<Return>", lambda event: proceed_next() if self._round_dialog is None else None)
        try:
            self.root.wait_variable(self._showdown_var)
        except tk.TclError:
            self._closed = True
            raise GameClosed()
        finally:
            if not self._closed:
                self.root.bind("<Return>", self._on_key_confirm)
                self._destroy_showdown_overlay()
            self._showdown_report = None
        if self._closed:
            raise GameClosed()

    def ask_baopai(self, player):
        public_state = self.game._ai_public_state(player)
        snapshot = _snapshot_from_player(player, public_state, kind="baopai")
        coach = self._baopai_coach = BaopaiCoach(player, public_state)
        self.refresh()
        try:
            result = self._wait_for_result(
                "开局已听牌！是否爆牌？（爆牌档位 +1，之后只能胡/招）",
                buttons=["baopai", "pass"],
            )
        finally:
            self._baopai_coach = None
        chose_baopai = (result[0] == "baopai")
        rec = coach.recommend_baopai()
        review = ("你选爆牌 · " if chose_baopai else "你选不爆牌 · ") + (
            "符合建议。" if chose_baopai == rec else ("建议爆牌可提高档位。" if rec else "不爆牌更稳妥。")
        )
        self._coach_reviews.append({
            "step": len(self._coach_reviews) + 1,
            "action": "开局爆牌",
            "kind": "baopai",
            "label": "爆牌" if chose_baopai else "不爆牌",
            "chosen": chose_baopai,
            "correct": (chose_baopai == rec),
            "review": review,
            "coach": coach,
            "mode": self.coach_mode.get(),
            "snapshot": snapshot,
        })
        self._update_toggle_buttons()
        return chose_baopai

    def ask_hu_self(self, player):
        self.refresh()
        result = self._wait_for_result("自摸胡牌！是否胡牌？", buttons=["hu", "pass"])
        return result[0] == "hu"

    def ask_hu_other(self, player, discarded):
        self._last_action = ("discard", self._active_player_id or player.player_id, discarded)
        self.refresh(f"玩家 {player.player_id} 可以接炮胡 {discarded}!")
        result = self._wait_for_result(f"可以接炮胡「{discarded.char}」！是否胡牌？", buttons=["hu", "pass"])
        return result[0] == "hu"

    def _build_chi_overlay(self):
        """在牌桌中央上方浮出轻量半透明吃牌选择条，绝不挤压或移动手牌。"""
        overlay = tk.Frame(self.table_canvas, bg=COLORS["panel_deep"],
                           highlightthickness=2, highlightbackground=COLORS["gold"],
                           padx=8, pady=6)
        self._chi_overlay = overlay
        strip = tk.Frame(overlay, bg=COLORS["panel_deep"])
        strip.pack(fill="x")

        for option in self._chi_coach.options:
            tile = tk.Frame(strip, bg=COLORS["panel"], padx=8, pady=5)
            tile.pack(side="left", padx=4, fill="y")
            btn = tk.Button(tile, anchor="center", font=("微软雅黑", 9, "bold"),
                            relief="flat", padx=10, pady=3, cursor="hand2",
                            command=lambda choice=option: self._finish_wait(choice))
            btn.pack(fill="x")
            desc = option.description
            if option.plan is not None and option.added_xi > 0:
                desc += f" · +{option.added_xi}息"
            tk.Label(tile, text=desc, bg=COLORS["panel"], fg=COLORS["text"],
                     font=("微软雅黑", 9)).pack(pady=(3, 0))
            preview = tk.Label(tile, bg=COLORS["panel"], fg=COLORS["muted"],
                               font=("微软雅黑", 8), justify="center")
            preview.pack()
            self._chi_option_widgets.append((option, btn, preview))

        self._position_chi_overlay()

    def _position_chi_overlay(self):
        """把吃牌选择条贴放在手牌正上方（居中），绝不遮挡顶部亮出的摸牌/提示条。"""
        if self._chi_overlay is None or not self._chi_overlay.winfo_exists():
            return
        target_bottom = max(410, int(self._hand_top_y - 16))
        self._chi_overlay.place(relx=0.5, y=target_bottom, anchor="s")

    def _update_chi_comparison(self):
        mode = self.coach_mode.get()
        best = self._chi_coach.recommendation(mode)
        for option, btn, preview in self._chi_option_widgets:
            recommended = self._coach_enabled and (option is best)
            bg = COLORS["gold"] if recommended else (COLORS["jade"] if option.plan is not None else "#4c3b3e")
            fg = COLORS["ink"] if recommended else "white"
            btn.configure(text=f"{option.title}" + (" · 推荐" if recommended else ""),
                          bg=bg, fg=fg, activebackground=bg, activeforeground=fg)
            preview.configure(text=option.summary(mode).replace("\n", " · ") if self._coach_enabled else "")

    def ask_chi_plan(self, player, target, chi_plans, source="自摸"):
        self._last_action = ("draw" if source == "自摸" else "discard",
                             player.player_id if source == "自摸" else self._left_player.player_id,
                             target)
        self.refresh(f"玩家 {player.player_id} 可以吃 {target} ({source})")
        public_state = self.game._ai_public_state(player, visible_card=target)
        snapshot = _snapshot_from_player(
            player, public_state, kind="chi", target_card=target, source=source
        )
        coach = self._chi_coach = ChiCoach(player, target, chi_plans, public_state)
        try:
            self._build_chi_overlay()
            self._update_chi_comparison()
            origin = "你摸到" if source == "自摸" else "上家亮出"
            chosen = self._wait_for_result(f"{origin}「{target.char}」，请选择吃法或过牌 (Esc 不吃)", buttons=[])
        finally:
            self._chi_coach = None
            self._chi_option_widgets.clear()
            if self._chi_overlay is not None and not self._closed:
                self._chi_overlay.destroy()
            self._chi_overlay = None

        mode = self.coach_mode.get()
        review = coach.review(chosen, mode)
        best = coach.recommendation(mode)
        self._coach_reviews.append({
            "step": len(self._coach_reviews) + 1,
            "action": "吃牌",
            "kind": "chi",
            "label": chosen.title,
            "chosen": chosen,
            "correct": (chosen.rating(mode) == best.rating(mode)),
            "review": review,
            "coach": coach,
            "mode": mode,
            "snapshot": snapshot,
        })
        recorded = self._mistake_book.record_chi_mistake(
            player, target, chi_plans, public_state, coach, chosen, mode=mode, source=source
        )
        if recorded is not None:
            self.append_log(f"📕 已收录至实战错题本：{recorded['title']}")
        self._update_toggle_buttons()
        return chosen.plan

    def ask_discard(self, player):
        self._discard_mode = True
        self._selected_card_idx = None
        discard_public_state = self.game._ai_public_state(player)
        snapshot = _snapshot_from_player(player, discard_public_state, kind="discard")
        self._coach = DiscardCoach(player, discard_public_state)
        self._coach_active = True
        self._change_coach_mode()
        self.refresh()
        result = self._wait_for_result(
            "轮到你出牌：向上拖出牌面，或点击两次打出",
            buttons=[],
        )
        self._discard_mode = False
        self._coach_active = False
        self._coach_faces = set()
        self._selected_card_idx = None
        if result[0] == "discard":
            card = result[1]
            mode = self.coach_mode.get()
            review = self._coach.review(card, mode)
            is_correct = face(card) in self._coach.recommended_faces(mode)
            self._coach_reviews.append({
                "step": len(self._coach_reviews) + 1,
                "action": "出牌",
                "kind": "discard",
                "label": f"打 {card.char}",
                "chosen": card,
                "correct": is_correct,
                "review": review,
                "coach": self._coach,
                "mode": mode,
                "snapshot": snapshot,
            })
            recorded = self._mistake_book.record_discard_mistake(
                player, discard_public_state, self._coach, card, mode=mode
            )
            if recorded is not None:
                self.append_log(f"📕 已收录至实战错题本：{recorded['title']}")
            self._update_toggle_buttons()
            player.discard_card(card)
            self.refresh()
            return card
        return None

    # ================= 退出清理 =================
    def _quit_game(self):
        if messagebox.askyesno("退出", "确定要退出游戏吗?"):
            self._close_game()

    def _close_game(self):
        if not self._closed:
            self._closed = True
            if self._pause_after_id is not None:
                try:
                    self.root.after_cancel(self._pause_after_id)
                except Exception:
                    pass
                self._pause_after_id = None
            extra_wins = [self._log_window]
            if self._counter_window is not None:
                extra_wins.append(self._counter_window.win)
            if self._review_studio is not None:
                extra_wins.append(self._review_studio.win)
            if self._training_studio is not None:
                extra_wins.append(self._training_studio.win)
            for win in extra_wins:
                if win is not None and win.winfo_exists():
                    try:
                        win.destroy()
                    except Exception:
                        pass
            try:
                self._wait_var.set(True)
                self._pause_var.set(True)
                self._showdown_var.set(True)
            except Exception:
                pass
            try:
                self.root.destroy()
            except Exception:
                pass


def _build_game_from_config(cfg):
    import random
    from ai import AI_PERSONALITIES
    from game_core import GameCore

    strategy = cfg["ai_strategy"]
    ai_seats = [seat for seat in (1, 2, 3) if seat != cfg["human_id"]]
    ai_strategies = {seat: strategy for seat in ai_seats}

    persona_choice = cfg.get("ai_personality", "random")
    if persona_choice == "random":
        pool = list(AI_PERSONALITIES.keys())
        picked = random.sample(pool, k=min(len(ai_seats), len(pool)))
        ai_personalities = dict(zip(ai_seats, picked))
    else:
        ai_personalities = {seat: persona_choice for seat in ai_seats}

    return GameCore(
        human_id=cfg["human_id"],
        total_rounds=cfg["total_rounds"],
        ui=None,
        ai_strategies=ai_strategies,
        ai_personalities=ai_personalities,
    )


def run_gui(human_id=1, total_rounds=3, show_setup=False):
    cfg = {
        "total_rounds": total_rounds,
        "human_id": human_id,
        "ai_strategy": "counting",
        "ai_personality": "random",
        "coach_enabled": False,
        "sound_enabled": True,
    }
    root = tk.Tk()
    icon_file = Path(__file__).resolve().parent / "daer_icon.ico"
    if icon_file.is_file():
        try:
            root.iconbitmap(default=str(icon_file))
        except Exception:
            pass
    if show_setup:
        root.withdraw()
        picked = show_setup_dialog(root, cfg)
        if picked is None:
            root.destroy()
            return
        cfg.update(picked)
        root.deiconify()

    game = _build_game_from_config(cfg)
    ui = GameUI(
        root,
        game,
        coach_enabled=cfg["coach_enabled"],
        sound_enabled=cfg["sound_enabled"],
    )

    def start_loop():
        nonlocal game
        try:
            while True:
                game.run()
                action = show_match_finished_dialog(ui, game)
                if action == "quit" or ui._closed:
                    ui._close_game()
                    return
                if action == "setup":
                    picked = show_setup_dialog(root, {
                        **cfg,
                        "coach_enabled": ui._coach_enabled,
                        "sound_enabled": ui._sound_enabled,
                    })
                    if picked is None:
                        ui._close_game()
                        return
                    cfg.update(picked)
                else:
                    cfg["coach_enabled"] = ui._coach_enabled
                    cfg["sound_enabled"] = ui._sound_enabled
                game = _build_game_from_config(cfg)
                ui.rebind_game(game, coach_enabled=cfg["coach_enabled"], sound_enabled=cfg["sound_enabled"])
        except GameClosed:
            return
        except Exception as e:
            import traceback
            traceback.print_exc()
            if not ui._closed:
                messagebox.showerror("错误", str(e))

    root.after(150, start_loop)
    root.mainloop()


if __name__ == "__main__":
    run_gui(show_setup=True)
