# ==========================================
# 泸州大二 - tkinter 图形界面
# ==========================================
# 牌桌布局(模拟真实牌桌):
#   ┌──────────────────────────────────────────┐
#   │  上方操作区: 吃/碰/招/胡/爆牌按钮 + 提示    │
#   ├────────────────┬────────────┬─────────────┤
#   │  玩家2 (AI)     │  中央牌桌    │  玩家3 (AI)  │
#   │  明牌/手牌数    │  底牌/事件   │  明牌/手牌数  │
#   ├────────────────┴────────────┴─────────────┤
#   │  你的明牌区                                 │
#   │  你的手牌 (点击打牌; 拖到另一张上叠牌)        │
#   └──────────────────────────────────────────┘
# ==========================================

import tkinter as tk
from tkinter import messagebox
import queue
import time


class GameUI:
    """tkinter 牌桌界面, 实现 GameCore 需要的交互接口"""

    def __init__(self, root, game):
        self.root = root
        self.game = game
        self.root.title("泸州大二 (老八开)")
        self.root.geometry("1200x860")
        self.root.configure(bg="#1a5c2a")

        self._result_queue = queue.Queue()

        # 状态
        self._waiting = False
        self._selected_card_idx = None
        self._discard_mode = False
        self._hand_cards = []
        self._chi_frame = None
        self._stack_groups = []      # 叠牌分组: [[Card,...], ...]
        self._drag_from = None       # 拖拽起点: (idx, x, y)
        self._hand_canvas = None
        self._ghost_items = None     # 浮空牌的 canvas item ids
        self._ghost_card = None      # 当前浮空的牌
        self._highlight_item = None  # 拖拽时高亮的目标牌 item

        self._build_layout()

        self.game.ui = self
        self.game._log_handler = self.append_log

    # ================= 布局 =================
    def _build_layout(self):
        main = tk.Frame(self.root, bg="#1a5c2a")
        main.pack(fill="both", expand=True, padx=8, pady=6)

        # ---- 上方操作区 ----
        self.frame_action = tk.LabelFrame(main, text="操作区", bg="#145a32",
                                          fg="#7fffd4", font=("微软雅黑", 12, "bold"))
        self.frame_action.pack(fill="x", pady=4)

        # 操作区顶部: 左侧标题提示, 右侧退出按钮
        action_top = tk.Frame(self.frame_action, bg="#145a32")
        action_top.pack(fill="x")
        self.action_var = tk.StringVar(value="等待开始...")
        tk.Label(action_top, textvariable=self.action_var, bg="#145a32",
                 fg="white", font=("微软雅黑", 12), wraplength=850,
                 justify="left").pack(side="left", anchor="w", padx=8, pady=4)
        self.btn_quit = tk.Button(action_top, text="退出游戏", font=("微软雅黑", 11, "bold"),
                                  bg="#c0392b", fg="white", command=self._quit_game)
        self.btn_quit.pack(side="right", padx=8, pady=4)

        self.action_buttons = tk.Frame(self.frame_action, bg="#145a32")
        self.action_buttons.pack(fill="x", padx=6, pady=4)
        self._action_btn_widgets = {}

        # ---- 中间牌桌区: 左(玩家2) 中(中央) 右(玩家3) ----
        mid = tk.Frame(main, bg="#1a5c2a")
        mid.pack(fill="both", expand=True, pady=4)

        self.frame_p2 = tk.LabelFrame(mid, text="玩家 2 (AI)", bg="#1a5c2a", fg="white",
                                      font=("微软雅黑", 11, "bold"), width=290)
        self.frame_p2.pack(side="left", fill="y", padx=2)
        self.frame_p2.pack_propagate(False)

        center = tk.Frame(mid, bg="#145a32", highlightthickness=2,
                          highlightbackground="#27ae60")
        center.pack(side="left", fill="both", expand=True, padx=2)
        self._build_center(center)

        self.frame_p3 = tk.LabelFrame(mid, text="玩家 3 (AI)", bg="#1a5c2a", fg="white",
                                      font=("微软雅黑", 11, "bold"), width=290)
        self.frame_p3.pack(side="left", fill="y", padx=2)
        self.frame_p3.pack_propagate(False)

        # ---- 下方: 你的明牌 + 手牌 ----
        self.frame_p1_public = tk.LabelFrame(main, text="你的明牌区", bg="#1a5c2a", fg="yellow",
                                             font=("微软雅黑", 11, "bold"))
        self.frame_p1_public.pack(fill="x", pady=3)

        self.frame_p1 = tk.LabelFrame(main, text="你的手牌 (点击打牌; 拖到另一张上叠牌; 点击摞展开)",
                                      bg="#1a5c2a", fg="yellow",
                                      font=("微软雅黑", 11, "bold"))
        self.frame_p1.pack(fill="both", expand=True, pady=3)

        # ---- 右侧日志栏 ----
        self.log_text = tk.Text(main, height=7, bg="#1e1e1e", fg="#e8e8e8",
                                font=("Consolas", 9), state="disabled")
        self.log_text.pack(fill="x", padx=2, pady=3)

        # 底部: 辅助按钮 + 状态
        bottom_bar = tk.Frame(main, bg="#1a5c2a")
        bottom_bar.pack(fill="x")
        self.btn_sort = tk.Button(bottom_bar, text="自动理牌", font=("微软雅黑", 10),
                                  bg="#34495e", fg="white", command=self.auto_sort_hand)
        self.btn_sort.pack(side="left", padx=4, pady=2)
        self.btn_unstack = tk.Button(bottom_bar, text="全部展开", font=("微软雅黑", 10),
                                     bg="#8e44ad", fg="white", command=self.unstack_hand)
        self.btn_unstack.pack(side="left", padx=4, pady=2)
        self.btn_quit = tk.Button(bottom_bar, text="退出", font=("微软雅黑", 10),
                                  bg="#c0392b", fg="white", command=self.root.destroy)
        self.btn_quit.pack(side="right", padx=4, pady=2)
        self.status_var = tk.StringVar(value="准备开始...")
        tk.Label(bottom_bar, textvariable=self.status_var, bg="#1a5c2a", fg="white",
                 font=("微软雅黑", 10)).pack(side="left", padx=10)

    def _build_center(self, center):
        """中央牌桌区: 底牌 + 事件提示"""
        self.center_bottom_var = tk.StringVar(value="底牌: 20 张")
        tk.Label(center, textvariable=self.center_bottom_var, bg="#145a32",
                 fg="#7fffd4", font=("微软雅黑", 14, "bold")).pack(pady=20)
        self.center_event_var = tk.StringVar(value="")
        tk.Label(center, textvariable=self.center_event_var, bg="#145a32",
                 fg="white", font=("微软雅黑", 12), wraplength=500,
                 justify="center").pack(pady=10)
        # 桌中央图形: 一个"牌堆"
        self.center_canvas = tk.Canvas(center, bg="#145a32", width=200, height=140,
                                       highlightthickness=0)
        self.center_canvas.pack(pady=10)
        self._draw_center_stack()

    def _draw_center_stack(self):
        """中央画一个牌堆(背面)"""
        c = self.center_canvas
        c.delete("all")
        for i in range(4):
            c.create_rectangle(70 + i * 4, 30 + i * 4, 130 + i * 4, 110 + i * 4,
                               fill="#2d9c5c", outline="#1a5c2a", width=2)
        c.create_text(100, 70, text="底牌", fill="white", font=("微软雅黑", 12, "bold"))

    # ================= 中央操作区 =================
    def _set_action_message(self, msg):
        self.action_var.set(msg)

    def _clear_action_buttons(self):
        for w in self.action_buttons.winfo_children():
            w.destroy()
        self._action_btn_widgets = {}

    def _show_action_buttons(self, specs):
        self._clear_action_buttons()
        for name, text, color, cb in specs:
            b = tk.Button(self.action_buttons, text=text, font=("微软雅黑", 13, "bold"),
                          bg=color, fg="white", command=cb)
            b.pack(side="left", padx=8, pady=3)
            self._action_btn_widgets[name] = b

    # ================= 刷新 =================
    def refresh(self, message=""):
        if message:
            self.append_log(message)
        self._refresh_players()
        self._refresh_bottom()
        self.root.update_idletasks()

    def _refresh_players(self):
        players = self.game.players
        self._draw_player_area(self.frame_p2, players[1])
        self._draw_player_area(self.frame_p3, players[2])
        self._draw_public_area(self.frame_p1_public, players[0])
        self._draw_hand_area(players[0])

    def _draw_player_area(self, frame, player):
        for w in frame.winfo_children():
            w.destroy()
        info = f"玩家 {player.player_id}  得分:{player.total_score}"
        if player.baopai:
            info += " [爆牌]"
        tk.Label(frame, text=info, bg="#1a5c2a", fg="white",
                 font=("微软雅黑", 10)).pack(anchor="w", padx=6, pady=2)
        tk.Label(frame, text=f"手牌 {len(player.raw_cards)} 张",
                 bg="#1a5c2a", fg="#bbb", font=("微软雅黑", 10)).pack(anchor="w", padx=6)
        # 明牌竖排显示(牌面朝上, 窄一点)
        if player.public_cards:
            canvas = tk.Canvas(frame, bg="#1a5c2a", height=min(len(player.public_cards) * 90, 400),
                               highlightthickness=0)
            canvas.pack(fill="x", padx=4, pady=2)
            y = 6
            for g in player.public_cards:
                x = 6
                for c in g[1:]:
                    self._draw_card_shape(canvas, x, y, 30, 64, c, small=True)
                    x += 34
                y += 76
        else:
            tk.Label(frame, text="明牌: (无)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 9)).pack(anchor="w", padx=6)

    def _draw_public_area(self, frame, player):
        for w in frame.winfo_children():
            w.destroy()
        if player.public_cards:
            canvas = tk.Canvas(frame, bg="#1a5c2a", height=96,
                               highlightthickness=0)
            canvas.pack(fill="x", padx=4, pady=4)
            x = 8
            for g in player.public_cards:
                for c in g[1:]:
                    self._draw_card_shape(canvas, x, 8, 40, 80, c)
                    x += 44
                x += 10
        else:
            tk.Label(frame, text="(无明牌)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 9)).pack(anchor="w", padx=6)

    def _draw_card_shape(self, canvas, x, y, w, h, card, tag=None, partial=False, small=False):
        """绘制一张长条形字牌. 字在上部, 底部留白. 叠牌时通过 offset 露出下方牌的字"""
        canvas.create_rectangle(x, y, x + w, y + h, fill="white",
                                outline="#444", width=2, tags=tag)
        big_color = "#c0392b" if card.is_red else "#1a1a1a"
        font_size = 16 if small else 26
        # 字偏上放(顶部约 20%)
        text_y = y + h * 0.2
        canvas.create_text(x + w / 2, text_y, text=card.char,
                           fill=big_color, font=("微软雅黑", font_size, "bold"))
        # 底部小数字(叠牌时会被上方牌盖住, 单张时可见)
        canvas.create_text(x + w / 2, y + h - 8, text=str(card.value),
                           fill="#aaa", font=("微软雅黑", 6 if small else 7))

    # ================= 手牌绘制 =================
    def _sync_stack_groups(self):
        hand = set(id(c) for c in self.game.players[0].raw_cards)
        new_groups = []
        for g in self._stack_groups:
            valid = [c for c in g if id(c) in hand]
            if valid:
                new_groups.append(valid)
        self._stack_groups = new_groups

    def _draw_hand_area(self, player):
        self._hand_cards = list(player.raw_cards)
        self._sync_stack_groups()
        for w in self.frame_p1.winfo_children():
            w.destroy()

        if not self._hand_cards:
            tk.Label(self.frame_p1, text="(手牌为空)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 10)).pack(anchor="w", padx=6)
            return

        card_w, card_h = 44, 94
        gap = 3
        offset = 34  # 叠牌时每张牌往下错开量, 恰好露出下面牌的字

        groups = self._stack_groups if self._stack_groups else [[c] for c in self._hand_cards]
        # 若已有叠牌组, 需把所有未叠的单张牌也加进去显示
        if self._stack_groups:
            stacked = set()
            for g in self._stack_groups:
                stacked.update(id(c) for c in g)
            unstacked = [c for c in self._hand_cards if id(c) not in stacked]
            groups = self._stack_groups + [[c] for c in unstacked]

        # 计算每组的高度(用最大组决定行高)
        def group_height(g):
            return card_h + (len(g) - 1) * offset if len(g) > 1 else card_h

        per_row = 16
        group_count = len(groups)
        rows = (group_count + per_row - 1) // per_row if group_count > 0 else 1

        # 每行的行高 = 该行最大组高 + 边距
        row_heights = []
        for r in range(rows):
            row_groups = groups[r * per_row: (r + 1) * per_row]
            if row_groups:
                row_heights.append(max(group_height(g) for g in row_groups) + 26)
        canvas_h = sum(row_heights) + 10

        canvas = tk.Canvas(self.frame_p1, bg="#1a5c2a", height=canvas_h,
                           highlightthickness=0)
        canvas.pack(fill="x", padx=4, pady=4)

        selected = self._selected_card_idx
        gi = 0
        for g in groups:
            row = gi // per_row
            col = gi % per_row
            x0 = 8 + col * (card_w + gap)
            y_base = 12 + sum(row_heights[:row])

            if len(g) == 1:
                card = g[0]
                idx = self._hand_cards.index(card)
                y0 = y_base + (10 if selected == idx else 0)
                tag = f"card_{idx}"
                self._draw_card_shape(canvas, x0, y0, card_w, card_h, card, tag=tag)
                canvas.create_text(x0 + card_w / 2, y0 + card_h - 7,
                                   text=str(idx + 1), fill="#999", font=("微软雅黑", 6))
                # 拖拽绑定
                canvas.tag_bind(tag, "<ButtonPress-1>",
                                lambda e, i=idx: self._on_card_press(e, i))
                canvas.tag_bind(tag, "<B1-Motion>",
                                lambda e, i=idx: self._on_card_drag(e, i))
                canvas.tag_bind(tag, "<ButtonRelease-1>",
                                lambda e, i=idx: self._on_card_release(e, i))
            else:
                # 叠牌组: 下面牌(最先叠的)在底层, 上面牌(后叠的)在上层且往下错开
                # 这样从下往上每张牌都能露出自己顶部的字
                tag = f"stack_{gi}"
                # 先画最下面的牌(最后叠的), 再往上画, 让每张牌露出顶部字
                # 注意: 后画的在上层, 所以按 k 从 0 到 len-1 画, 最上面的牌最后画在最上层
                for k in range(0, len(g)):
                    card = g[k]
                    cy = y_base + k * offset
                    self._draw_card_shape(canvas, x0, cy, card_w, card_h, card, tag=tag)
                # 点击叠牌组: 展开
                canvas.tag_bind(tag, "<Button-1>",
                                lambda e, gg=g: self._expand_stack(gg))
            gi += 1

        self._hand_canvas = canvas

    def _refresh_bottom(self):
        n = len(self.game.bottom_cards)
        self.center_bottom_var.set(f"底牌: {n} 张")

    # ================= 拖拽/点击: 浮空跟随 + 靠近吸附 =================
    def _on_card_press(self, event, idx):
        """按住: 记录起点, 并让牌'浮空'(高亮跟随)"""
        self._drag_from = (idx, event.x_root, event.y_root)
        if not self._discard_mode:
            # 理牌模式: 创建浮空效果(画一个跟手的牌)
            self._create_ghost(idx)

    def _create_ghost(self, idx):
        """创建浮空牌(画在手牌 canvas 上, 跟随鼠标)"""
        canvas = self._hand_canvas
        if canvas is None:
            return
        # 清掉旧的
        self._clear_ghost()
        card = self._hand_cards[idx]
        self._ghost_card = card
        # 定位牌在 canvas 上的当前位置
        card_w, card_h = 44, 94
        # 浮空牌画成半透明高亮
        items = []
        r = canvas.create_rectangle(0, 0, card_w, card_h,
                                    fill="#ffe9a8", outline="#e67e22", width=3,
                                    dash=(4, 2))
        items.append(r)
        big_color = "#c0392b" if card.is_red else "#1a1a1a"
        t = canvas.create_text(card_w / 2, card_h * 0.32, text=card.char,
                               fill=big_color, font=("微软雅黑", 26, "bold"))
        items.append(t)
        t2 = canvas.create_text(card_w / 2, card_h - 8, text=str(card.value),
                                fill="#aaa", font=("微软雅黑", 7))
        items.append(t2)
        self._ghost_items = items
        # 初始隐藏
        canvas.itemconfigure(r, state="hidden")
        canvas.itemconfigure(t, state="hidden")
        canvas.itemconfigure(t2, state="hidden")

    def _clear_ghost(self):
        if self._ghost_items and self._hand_canvas:
            for item in self._ghost_items:
                try:
                    self._hand_canvas.delete(item)
                except Exception:
                    pass
        self._ghost_items = None
        self._ghost_card = None

    def _clear_highlight(self):
        """清除拖拽时的目标高亮"""
        if self._highlight_item is not None and self._hand_canvas is not None:
            try:
                self._hand_canvas.itemconfigure(self._highlight_item, outline="#444", width=2)
            except Exception:
                pass
        self._highlight_item = None

    def _move_ghost(self, event):
        """让浮空牌跟随鼠标移动, 并高亮目标牌"""
        if not self._ghost_items or self._hand_canvas is None:
            return
        canvas = self._hand_canvas
        cx = canvas.winfo_rootx()
        cy = canvas.winfo_rooty()
        local_x = event.x_root - cx
        local_y = event.y_root - cy
        card_w, card_h = 44, 94
        # 显示并移动到鼠标位置(字在上部, 与 _draw_card_shape 一致)
        canvas.coords(self._ghost_items[0], local_x, local_y, local_x + card_w, local_y + card_h)
        canvas.coords(self._ghost_items[1], local_x + card_w / 2, local_y + card_h * 0.2)
        canvas.coords(self._ghost_items[2], local_x + card_w / 2, local_y + card_h - 8)
        for item in self._ghost_items:
            canvas.itemconfigure(item, state="normal")
        canvas.tag_raise(self._ghost_items[0])

        # 高亮鼠标下的目标牌
        self._highlight_target(event)

    def _highlight_target(self, event):
        """拖拽时高亮鼠标下的目标牌边框(橙色)"""
        canvas = self._hand_canvas
        if canvas is None:
            return
        # 清除旧高亮
        if self._highlight_item is not None:
            try:
                canvas.itemconfigure(self._highlight_item, outline="#444", width=2)
            except Exception:
                pass
            self._highlight_item = None

        if self._drag_from is None:
            return
        start_idx = self._drag_from[0]
        target = self._find_card_at(event.x_root, event.y_root, start_idx)
        if target is None or target == start_idx:
            return
        # 高亮目标单张牌(用 card_{target} tag 的矩形)
        for item in canvas.find_all():
            if canvas.type(item) == 'rectangle' and f"card_{target}" in canvas.gettags(item):
                canvas.itemconfigure(item, outline="#f39c12", width=3)
                self._highlight_item = item
                break

    def _on_card_drag(self, event, idx):
        """拖动: 浮空牌跟随鼠标, 并检查是否靠近目标"""
        if self._drag_from is None:
            return
        if self._discard_mode:
            return
        self._move_ghost(event)

    def _on_card_release(self, event, idx):
        if self._drag_from is None:
            return
        start_idx, sx, sy = self._drag_from
        self._drag_from = None

        dx = event.x_root - sx
        dy = event.y_root - sy

        if self._discard_mode:
            self._clear_ghost()
            self._clear_highlight()
            card = self._hand_cards[idx]
            self._finish_wait(("discard", card))
            return

        if abs(dx) < 8 and abs(dy) < 8:
            # 点击: 选择/交换
            self._clear_ghost()
            self._clear_highlight()
            if self._selected_card_idx is None or self._selected_card_idx == idx:
                self._selected_card_idx = idx
                self.append_log(f"已选中第 {idx + 1} 张牌, 可再点一张交换或拖到牌上叠牌")
                self._draw_hand_area(self.game.players[0])
            else:
                self._swap_hand_cards(self._selected_card_idx, idx)
                self._selected_card_idx = None
        else:
            # 拖拽: 找目标牌, 靠近则吸附叠过去
            target = self._find_card_at(event.x_root, event.y_root, start_idx)
            self._clear_ghost()
            self._clear_highlight()
            if target is not None and target != start_idx:
                self._stack_card_on(start_idx, target)
            else:
                # 拖到空白: 视为选中
                self._selected_card_idx = start_idx
                self.append_log(f"已选中第 {start_idx + 1} 张牌(未叠到牌上)")
                self._draw_hand_area(self.game.players[0])

    def _find_card_at(self, root_x, root_y, exclude_idx):
        """按牌的绘制位置精确查找鼠标下的牌, 排除被拖拽的牌"""
        canvas = self._hand_canvas
        if canvas is None:
            return None
        cx = canvas.winfo_rootx()
        cy = canvas.winfo_rooty()
        local_x = root_x - cx
        local_y = root_y - cy

        card_w, card_h = 44, 94
        gap = 3
        offset = 34  # 叠牌错开量
        per_row = 16

        # 当前分组与绘制位置保持一致(也要把未叠的单张加进来)
        groups = self._stack_groups if self._stack_groups else [[c] for c in self._hand_cards]
        if self._stack_groups:
            stacked = set()
            for g in self._stack_groups:
                stacked.update(id(c) for c in g)
            unstacked = [c for c in self._hand_cards if id(c) not in stacked]
            groups = self._stack_groups + [[c] for c in unstacked]
        hand = self._hand_cards

        # 计算行高
        def group_height(g):
            return card_h + (len(g) - 1) * offset if len(g) > 1 else card_h

        row_heights = []
        for r in range((len(groups) + per_row - 1) // per_row):
            rgs = groups[r * per_row: (r + 1) * per_row]
            if rgs:
                row_heights.append(max(group_height(g) for g in rgs) + 26)

        for gi, g in enumerate(groups):
            row = gi // per_row
            col = gi % per_row
            x0 = 8 + col * (card_w + gap)
            y_base = 12 + sum(row_heights[:row])
            # 该组占的 x 范围
            if x0 <= local_x <= x0 + card_w:
                # 命中该组
                if len(g) == 1:
                    idx = hand.index(g[0])
                    if idx != exclude_idx:
                        return idx
                else:
                    # 叠牌组: 找到最上面被点击的那张
                    # 从上往下找当前 y 命中哪张
                    for k in range(len(g) - 1, -1, -1):
                        card_y = y_base + k * offset
                        if card_y <= local_y <= card_y + card_h:
                            idx = hand.index(g[k])
                            if idx != exclude_idx:
                                return idx
                            break
        return None

    def _stack_card_on(self, src_idx, dst_idx):
        player = self.game.players[0]
        src_card = self._hand_cards[src_idx]
        dst_card = self._hand_cards[dst_idx]

        # 找到目标组
        target_group = None
        for g in self._stack_groups:
            if dst_card in g:
                target_group = g
                break

        # 最多叠 4 张
        max_stack = 4
        if target_group is not None and len(target_group) >= max_stack:
            self.append_log(f"⚠️ 这摞牌已满 {max_stack} 张, 不能再叠")
            self._draw_hand_area(player)
            return

        # 从原组移除 src(如果它在某个组里)
        new_groups = []
        for g in self._stack_groups:
            if src_card in g:
                remaining = [c for c in g if c != src_card]
                if remaining:
                    new_groups.append(remaining)
            else:
                new_groups.append(g)
        self._stack_groups = new_groups

        # 叠到目标组(或新建组)
        if target_group is not None:
            target_group = None
            for g in self._stack_groups:
                if dst_card in g:
                    target_group = g
                    break
            if target_group is not None:
                target_group.append(src_card)
            else:
                self._stack_groups.append([dst_card, src_card])
        else:
            self._stack_groups.append([dst_card, src_card])

        self._sync_stack_groups()
        self.append_log(f"叠牌: {src_card.char} 叠到 {dst_card.char} 上")
        self._draw_hand_area(player)

    def _quit_game(self):
        """退出游戏: 确认后直接结束进程"""
        if messagebox.askyesno("退出", "确定要退出游戏吗?"):
            try:
                self.root.destroy()
            except Exception:
                pass
            import os
            os._exit(0)

    def _swap_hand_cards(self, i, j):
        player = self.game.players[0]
        cards = player.raw_cards
        if 0 <= i < len(cards) and 0 <= j < len(cards):
            cards[i], cards[j] = cards[j], cards[i]
            player.sort_hand_matrix_only()
            self._draw_hand_area(player)

    def _expand_stack(self, group):
        new_groups = []
        for g in self._stack_groups:
            if g == group:
                for c in g:
                    new_groups.append([c])
            else:
                new_groups.append(g)
        self._stack_groups = new_groups
        self._draw_hand_area(self.game.players[0])

    def auto_sort_hand(self):
        player = self.game.players[0]
        player.sort_hand()
        self._selected_card_idx = None
        self._stack_groups = []
        self.append_log("已自动理牌")
        self._draw_hand_area(player)

    def unstack_hand(self):
        self._stack_groups = []
        self._selected_card_idx = None
        self.append_log("已展开所有叠牌")
        self._draw_hand_area(self.game.players[0])

    # ================= 节奏控制 =================
    def pause(self, seconds):
        """停顿: 刷新界面并等待, 让玩家看清操作"""
        self.root.update()
        self.root.update_idletasks()
        if seconds > 0:
            # 用事件循环等待, 保持界面响应
            end = time.time() + seconds
            while time.time() < end:
                self.root.update()
                time.sleep(0.03)

    # ================= 日志 =================
    def append_log(self, msg=""):
        if not msg:
            return
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")
        # 非等待时刷新, 保证日志可见
        if not self._waiting:
            self.root.update_idletasks()

    def set_status(self, msg):
        self.status_var.set(msg)

    # ================= 交互接口 =================
    def _wait_for_result(self, prompt, buttons=None):
        self._waiting = True
        self.set_status(prompt)
        self.append_log(f"▶ {prompt}")
        self._set_action_message(prompt)

        btn_map = {
            "hu": ("胡牌", "#c0392b"),
            "zhao": ("招牌", "#8e44ad"),
            "peng": ("碰牌", "#2980b9"),
            "chi": ("吃牌", "#27ae60"),
            "baopai": ("爆牌", "#f39c12"),
            "pass": ("过(不吃)", "#7f8c8d"),
        }
        specs = []
        for name in (buttons or []):
            if name in btn_map:
                text, color = btn_map[name]
                specs.append((name, text, color,
                              lambda n=name: self._finish_wait((n, None))))
        self._show_action_buttons(specs)

        while self._result_queue.empty():
            self.root.update()
            self.root.after(50)
        self._waiting = False
        result = self._result_queue.get()

        self._clear_action_buttons()
        return result

    def _finish_wait(self, result):
        if self._waiting:
            self._result_queue.put(result)

    # ---- GameCore 交互接口 ----
    def ask_baopai(self, player):
        self.refresh()
        result = self._wait_for_result(
            f"玩家 {player.player_id} 听牌了! 是否爆牌? (档位+1, 但只能胡/招)",
            buttons=["baopai", "pass"])
        return result[0] == "baopai"

    def ask_hu_self(self, player):
        self.refresh()
        result = self._wait_for_result(
            f"玩家 {player.player_id} 自摸胡牌! 是否胡?", buttons=["hu", "pass"])
        return result[0] == "hu"

    def ask_hu_other(self, player, discarded):
        self.refresh(f"玩家 {player.player_id} 可以接炮胡 {discarded}!")
        result = self._wait_for_result(
            f"可以接炮胡 {discarded}! 是否胡?", buttons=["hu", "pass"])
        return result[0] == "hu"

    def ask_chi_plan(self, player, target, chi_plans, source="自摸"):
        self.refresh(f"玩家 {player.player_id} 可以吃 {target} ({source})")
        self._set_action_message(f"吃 {target} 的方式:")

        self._chi_frame = tk.Frame(self.frame_action, bg="#145a32")
        self._chi_frame.pack(fill="x", padx=6, pady=4)
        for i, plan in enumerate(chi_plans):
            pair_str = ", ".join(str(c) for c in plan[0])
            desc = f"用 {pair_str} 吃"
            if len(plan) > 1:
                bi_str = ", ".join(str(c) for c in plan[1])
                desc += f" (比牌:{bi_str})"
            b = tk.Button(self._chi_frame, text=desc, font=("微软雅黑", 10),
                          bg="#27ae60", fg="white",
                          command=lambda p=plan: self._finish_wait(("chi", p)))
            b.pack(side="left", padx=4, pady=2)
        b_pass = tk.Button(self._chi_frame, text="不吃 (过吃)",
                           font=("微软雅黑", 10), bg="#7f8c8d", fg="white",
                           command=lambda: self._finish_wait(("pass", None)))
        b_pass.pack(side="left", padx=4, pady=2)

        result = self._wait_for_result(
            f"请选择吃 {target} 的方式", buttons=[])
        self._chi_frame.destroy()
        self._chi_frame = None
        self._set_action_message("等待操作...")

        if result[0] == "chi":
            return result[1]
        return None

    def ask_discard(self, player):
        self.refresh()
        self._discard_mode = True
        self._selected_card_idx = None
        self._stack_groups = []
        self._set_action_message("请点击要打出的牌")
        result = self._wait_for_result(
            f"玩家 {player.player_id} 请点击要打出的牌", buttons=[])
        self._discard_mode = False
        if result[0] == "discard":
            card = result[1]
            player.raw_cards.remove(card)
            player.sort_hand()
            self._stack_groups = []
            self.refresh()
            return card
        return None


def run_gui(human_id=1, total_rounds=1):
    from game_core import GameCore
    root = tk.Tk()
    game = GameCore(human_id=human_id, total_rounds=total_rounds, ui=None)
    ui = GameUI(root, game)

    def start():
        try:
            game.run()
            ranked = sorted(game.players, key=lambda p: p.total_score, reverse=True)
            msg = "所有局数已结束!\n\n"
            for p in game.players:
                msg += f"玩家 {p.player_id}: {p.total_score} 点 (胡 {p.win_count} 次)\n"
            msg += f"\n🏆 总冠军: 玩家 {ranked[0].player_id} ({ranked[0].total_score} 点)"
            root.after(100, lambda: messagebox.showinfo("游戏结束", msg))
        except Exception as e:
            import traceback
            traceback.print_exc()
            messagebox.showerror("错误", str(e))

    root.after(200, start)
    root.mainloop()


if __name__ == "__main__":
    run_gui()
