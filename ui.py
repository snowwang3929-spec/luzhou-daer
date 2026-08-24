# ==========================================
# 泸州大二 - tkinter 图形界面
# ==========================================
# 牌桌布局:
#   顶部: 玩家2 (上家)
#   中部: 玩家3 (对家) + 中央操作区 + 底牌
#   底部: 玩家1 (你) 的手牌(可点击/拖拽) + 明牌区
#   右侧: 事件日志 + 辅助按钮
#
# 交互方式:
#   - 点击手牌 = 打牌
#   - 拖拽手牌到另一张上 = 叠牌(自由堆叠)
#   - 点击叠牌摞 = 展开
#   - 吃/碰/招/胡等选择显示在中央操作区
# ==========================================

import tkinter as tk
from tkinter import messagebox
import queue


class GameUI:
    """tkinter 牌桌界面, 实现 GameCore 需要的交互接口"""

    def __init__(self, root, game):
        self.root = root
        self.game = game
        self.root.title("泸州大二 (老八开)")
        self.root.geometry("1200x850")
        self.root.configure(bg="#1a5c2a")  # 桌面绿

        # ---------- 等待队列 ----------
        self._result_queue = queue.Queue()

        # ---------- 状态 ----------
        self._waiting = False
        self._selected_card_idx = None
        self._discard_mode = False
        self._hand_cards = []          # 当前手牌 Card 对象列表(最新)
        self._chi_frame = None         # 中央吃法选择区域
        self._stack_groups = []        # 叠牌分组: 每个元素是 [Card, Card, ...] 列表
        self._drag_info = None         # 拖拽状态: (原始索引, 当前x, 当前y)

        # ---------- 布局 ----------
        self._build_layout()

        # ---------- 连接 GameCore ----------
        self.game.ui = self
        self.game._log_handler = self.append_log

    # ================= 布局构建 =================
    def _build_layout(self):
        main = tk.Frame(self.root, bg="#1a5c2a")
        main.pack(fill="both", expand=True, padx=8, pady=8)

        left = tk.Frame(main, bg="#1a5c2a")
        left.pack(side="left", fill="both", expand=True)

        right = tk.Frame(main, bg="#2d2d2d", width=280)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        self.right = right

        # ---- 左侧牌桌 ----
        self.frame_p2 = tk.LabelFrame(left, text="玩家 2 (AI)", bg="#1a5c2a", fg="white",
                                      font=("微软雅黑", 11, "bold"))
        self.frame_p2.pack(fill="x", pady=3)

        self.frame_p3 = tk.LabelFrame(left, text="玩家 3 (AI)", bg="#1a5c2a", fg="white",
                                      font=("微软雅黑", 11, "bold"))
        self.frame_p3.pack(fill="x", pady=3)

        # ---- 中央操作区: 吃/碰/招/胡的选择都显示在这里 ----
        self.frame_action = tk.LabelFrame(left, text="操作区", bg="#145a32",
                                          fg="#7fffd4", font=("微软雅黑", 11, "bold"))
        self.frame_action.pack(fill="x", pady=3)
        self.action_var = tk.StringVar(value="等待操作...")
        tk.Label(self.frame_action, textvariable=self.action_var, bg="#145a32",
                 fg="white", font=("微软雅黑", 11), wraplength=700,
                 justify="left").pack(anchor="w", padx=8, pady=2)
        self.action_buttons = tk.Frame(self.frame_action, bg="#145a32")
        self.action_buttons.pack(fill="x", padx=6, pady=4)
        self._action_btn_widgets = {}  # name -> Button

        self.frame_bottom = tk.LabelFrame(left, text="底牌", bg="#1a5c2a", fg="white",
                                          font=("微软雅黑", 11, "bold"))
        self.frame_bottom.pack(fill="x", pady=3)

        self.frame_p1_public = tk.LabelFrame(left, text="你的明牌区", bg="#1a5c2a", fg="yellow",
                                             font=("微软雅黑", 11, "bold"))
        self.frame_p1_public.pack(fill="x", pady=3)

        self.frame_p1 = tk.LabelFrame(left, text="你的手牌 (点击打牌; 拖拽到另一张上叠牌; 点击摞展开)",
                                      bg="#1a5c2a", fg="yellow",
                                      font=("微软雅黑", 11, "bold"))
        self.frame_p1.pack(fill="both", expand=True, pady=3)

        # ---- 右侧: 日志 + 辅助按钮 ----
        self.btn_sort = tk.Button(right, text="自动理牌", font=("微软雅黑", 11),
                                  bg="#34495e", fg="white", command=self.auto_sort_hand)
        self.btn_sort.pack(fill="x", padx=10, pady=3)

        self.btn_unstack = tk.Button(right, text="全部展开", font=("微软雅黑", 11),
                                     bg="#8e44ad", fg="white", command=self.unstack_hand)
        self.btn_unstack.pack(fill="x", padx=10, pady=3)

        self.btn_quit = tk.Button(right, text="退出", font=("微软雅黑", 11),
                                  bg="#c0392b", fg="white", command=self.root.destroy)
        self.btn_quit.pack(fill="x", padx=10, pady=3)

        tk.Label(right, text="事件日志", bg="#2d2d2d", fg="white",
                 font=("微软雅黑", 12, "bold")).pack(pady=(12, 4))
        self.log_text = tk.Text(right, height=16, bg="#1e1e1e", fg="#e8e8e8",
                                font=("Consolas", 9), state="disabled")
        self.log_text.pack(fill="both", expand=True, padx=8, pady=4)

        # 状态栏
        self.status_var = tk.StringVar(value="准备开始...")
        tk.Label(self.root, textvariable=self.status_var, bg="#1a5c2a", fg="white",
                 font=("微软雅黑", 10)).pack(side="bottom", fill="x")

    # ================= 中央操作区 =================
    def _set_action_message(self, msg):
        """在中央操作区显示提示文字"""
        self.action_var.set(msg)

    def _clear_action_buttons(self):
        for w in self.action_buttons.winfo_children():
            w.destroy()
        self._action_btn_widgets = {}

    def _show_action_buttons(self, specs):
        """在中央操作区显示按钮. specs = [(名字, 文本, 颜色, 回调), ...]"""
        self._clear_action_buttons()
        for name, text, color, cb in specs:
            b = tk.Button(self.action_buttons, text=text, font=("微软雅黑", 12, "bold"),
                          bg=color, fg="white", command=cb)
            b.pack(side="left", padx=4, pady=2)
            self._action_btn_widgets[name] = b

    # ================= 界面刷新 =================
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
                 font=("微软雅黑", 10)).pack(anchor="w", padx=6)
        if player.public_cards:
            canvas = tk.Canvas(frame, bg="#1a5c2a", height=84,
                               highlightthickness=0)
            canvas.pack(fill="x", padx=6, pady=2)
            x = 4
            for g in player.public_cards:
                for c in g[1:]:
                    self._draw_card_shape(canvas, x, 6, 32, 68, c)
                    x += 36
                x += 8
        else:
            tk.Label(frame, text="明牌: (无)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 9)).pack(anchor="w", padx=6)
        tk.Label(frame, text=f"手牌 {len(player.raw_cards)} 张",
                 bg="#1a5c2a", fg="#bbb", font=("微软雅黑", 9)).pack(anchor="w", padx=6)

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
                    self._draw_card_shape(canvas, x, 8, 38, 80, c)
                    x += 42
                x += 10
        else:
            tk.Label(frame, text="(无明牌)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 9)).pack(anchor="w", padx=6)

    def _draw_card_shape(self, canvas, x, y, w, h, card, tag=None, partial=False):
        canvas.create_rectangle(x, y, x + w, y + h, fill="white",
                                outline="#444", width=2, tags=tag)
        if partial:
            big_color = "#c0392b" if card.is_red else "#1a1a1a"
            canvas.create_text(x + w / 2, y + h / 2, text=card.char,
                               fill=big_color, font=("微软雅黑", 12, "bold"))
        else:
            mark = "大" if card.is_upper else "小"
            mark_color = "#c0392b" if card.is_red else "#555"
            canvas.create_text(x + w - 6, y + 5, text=mark, anchor="ne",
                               fill=mark_color, font=("微软雅黑", 8))
            big_color = "#c0392b" if card.is_red else "#1a1a1a"
            canvas.create_text(x + w / 2, y + h / 2 + 2, text=card.char,
                               fill=big_color, font=("微软雅黑", 28, "bold"))
            canvas.create_text(x + w / 2, y + h - 8, text=str(card.value),
                               fill="#999", font=("微软雅黑", 7))

    # ================= 手牌绘制(含叠牌与拖拽) =================
    def _sync_stack_groups(self):
        """把叠牌分组与当前手牌同步: 去掉已不在手牌中的牌, 空组删除"""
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

        card_w, card_h = 42, 92
        gap = 3

        # 生成组列表: 每张牌属于哪个组
        hand_ids = [id(c) for c in self._hand_cards]
        group_of = {}
        for gi, g in enumerate(self._stack_groups):
            for c in g:
                group_of[id(c)] = gi

        groups = self._stack_groups if self._stack_groups else [[c] for c in self._hand_cards]

        per_row = 17
        group_count = len(groups)
        rows = (group_count + per_row - 1) // per_row if group_count > 0 else 1
        canvas_h = rows * (card_h + 26) + 10
        canvas = tk.Canvas(self.frame_p1, bg="#1a5c2a", height=canvas_h,
                           highlightthickness=0)
        canvas.pack(fill="x", padx=4, pady=4)

        selected = self._selected_card_idx
        gi = 0
        for g in groups:
            row = gi // per_row
            col = gi % per_row
            x0 = 8 + col * (card_w + gap)
            y_base = 12 + row * (card_h + 26)

            if len(g) == 1:
                card = g[0]
                idx = self._hand_cards.index(card)
                y0 = y_base + (10 if selected == idx else 0)
                tag = f"card_{idx}"
                self._draw_card_shape(canvas, x0, y0, card_w, card_h, card, tag=tag)
                canvas.create_text(x0 + card_w / 2, y0 + card_h - 7,
                                   text=str(idx + 1), fill="#999", font=("微软雅黑", 6))
                # 点击 + 拖拽
                canvas.tag_bind(tag, "<Button-1>", lambda e, i=idx: self._on_card_press(e, i))
                canvas.tag_bind(tag, "<B1-Motion>", lambda e, i=idx: self._on_card_drag(e, i))
                canvas.tag_bind(tag, "<ButtonRelease-1>", lambda e, i=idx: self._on_card_release(e, i))
            else:
                # 叠牌组
                head = 18
                tag = f"stack_{gi}"
                for k, card in enumerate(g):
                    cy = y_base + k * head
                    if k == 0:
                        self._draw_card_shape(canvas, x0, cy, card_w, card_h, card, tag=tag)
                    else:
                        self._draw_card_shape(canvas, x0, cy, card_w, head + 6, card,
                                              tag=tag, partial=True)
                # 点击叠牌组 = 展开
                canvas.tag_bind(tag, "<Button-1>", lambda e, gg=g: self._expand_stack(gg))
            gi += 1

        self._hand_canvas = canvas

    def _refresh_bottom(self):
        n = len(self.game.bottom_cards)
        for w in self.frame_bottom.winfo_children():
            w.destroy()
        tk.Label(self.frame_bottom, text=f"底牌剩余: {n} 张", bg="#1a5c2a", fg="white",
                 font=("微软雅黑", 11, "bold")).pack(anchor="w", padx=6)

    # ================= 手牌拖拽: 自由叠牌 =================
    def _on_card_press(self, event, idx):
        """按住一张牌: 打牌模式=准备打; 理牌模式=准备拖拽"""
        if self._discard_mode:
            # 打牌模式: 松开即打出, 这里先记录
            self._drag_info = ("discard", idx, event.x_root, event.y_root)
        else:
            # 理牌模式: 开始拖拽
            self._drag_info = ("drag", idx, event.x_root, event.y_root)
            self._selected_card_idx = idx
            self._draw_hand_area(self.game.players[0])

    def _on_card_drag(self, event, idx):
        if self._drag_info is None:
            return
        self._drag_info = (self._drag_info[0], idx, event.x_root, event.y_root)

    def _on_card_release(self, event, idx):
        if self._drag_info is None:
            return
        mode, start_idx, sx, sy = self._drag_info
        self._drag_info = None

        if mode == "discard":
            # 打牌模式: 无论拖没拖, 点击即打出
            card = self._hand_cards[idx]
            self._finish_wait(("discard", card))
            return

        # 理牌模式: 判断是点击(选择/交换)还是拖拽叠牌
        dx = event.x_root - sx
        dy = event.y_root - sy
        if abs(dx) < 5 and abs(dy) < 5:
            # 视为点击: 第一次选中, 第二次交换
            if self._selected_card_idx is None or self._selected_card_idx == idx:
                self._selected_card_idx = idx
                self.append_log(f"已选中第 {idx + 1} 张牌, 可再点一张交换位置或拖到牌上叠牌")
                self._draw_hand_area(self.game.players[0])
            else:
                self._swap_hand_cards(self._selected_card_idx, idx)
                self._selected_card_idx = None
        else:
            # 拖拽: 找出拖拽目标(鼠标下的牌)
            target = self._find_card_at(event.x_root, event.y_root)
            if target is not None and target != idx:
                self._stack_card_on(idx, target)
            else:
                # 没拖到牌上: 视为移动到该位置(交换)
                pass
            self._selected_card_idx = None

    def _find_card_at(self, root_x, root_y):
        """根据屏幕坐标找到鼠标下的手牌索引(不含拖拽中的牌)"""
        # 转 canvas 坐标
        canvas = self._hand_canvas
        if canvas is None:
            return None
        cx = canvas.winfo_rootx()
        cy = canvas.winfo_rooty()
        local_x = root_x - cx
        local_y = root_y - cy

        card_w, card_h = 42, 92
        gap = 3
        hand = self._hand_cards
        # 按绘制位置反推: 用 canvas.find_overlapping 更可靠
        items = canvas.find_overlapping(local_x - 5, local_y - 5, local_x + 5, local_y + 5)
        for item in items:
            tags = canvas.gettags(item)
            for t in tags:
                if t.startswith("card_"):
                    return int(t.split("_")[1])
        return None

    def _stack_card_on(self, src_idx, dst_idx):
        """把 src_idx 的牌叠到 dst_idx 的牌上(自由叠牌)"""
        player = self.game.players[0]
        src_card = self._hand_cards[src_idx]
        dst_card = self._hand_cards[dst_idx]

        # 找到 dst 所在组, 把 src 加进去
        for g in self._stack_groups:
            if dst_card in g:
                if src_card not in g:
                    g.append(src_card)
                self._sync_stack_groups()
                self.append_log(f"叠牌: {src_card.char} 叠到 {dst_card.char} 上")
                self._draw_hand_area(player)
                return
        # dst 是单张(不在任何组): 新建组
        self._stack_groups.append([dst_card, src_card])
        self._sync_stack_groups()
        self.append_log(f"叠牌: {src_card.char} 叠到 {dst_card.char} 上")
        self._draw_hand_area(player)

    def _swap_hand_cards(self, i, j):
        player = self.game.players[0]
        cards = player.raw_cards
        if 0 <= i < len(cards) and 0 <= j < len(cards):
            cards[i], cards[j] = cards[j], cards[i]
            player.sort_hand_matrix_only()
            self._draw_hand_area(player)

    def _expand_stack(self, group):
        """展开一个叠牌组"""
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

    # ================= 日志 =================
    def append_log(self, msg=""):
        if not msg:
            return
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def set_status(self, msg):
        self.status_var.set(msg)

    # ================= 交互接口 =================
    def _wait_for_result(self, prompt, buttons=None):
        self._waiting = True
        self.set_status(prompt)
        self.append_log(f"▶ {prompt}")
        self._set_action_message(prompt)

        # 在中央操作区显示按钮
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

    # ---- GameCore 交互接口实现 ----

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
        """选择吃法: 在中央操作区显示吃法按钮"""
        self.refresh(f"玩家 {player.player_id} 可以吃 {target} ({source})")
        self._set_action_message(f"吃 {target} 的方式:")

        # 中央区动态生成吃法按钮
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
