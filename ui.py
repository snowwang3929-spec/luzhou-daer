# ==========================================
# 泸州大二 - tkinter 图形界面
# ==========================================
# 牌桌布局:
#   顶部: 玩家2 (上家)
#   中部: 玩家3 (对家) + 底牌计数
#   底部: 玩家1 (你) 的手牌(可点击) + 明牌区
#   右侧: 操作按钮(胡/吃/碰/招/爆牌) + 事件日志
#
# 交互方式:
#   - 鼠标点击手牌 = 打牌 / 理牌(先选一张再选另一张交换)
#   - 按钮 = 吃/碰/招/胡/爆牌等决策
#   - 自动叠牌: 把顺子/坎叠成一摞只露字, 点击摞可展开
#   - 事件驱动: GameCore 通过 self.ui 的 ask_* 方法询问玩家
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
        self.root.geometry("1200x820")
        self.root.configure(bg="#1a5c2a")  # 桌面绿

        # ---------- 等待队列: 交互方法通过它等待玩家点击 ----------
        self._result_queue = queue.Queue()

        # ---------- 状态 ----------
        self._waiting = False          # 是否在等待玩家操作
        self._selected_card_idx = None  # 理牌/打牌选中的牌索引
        self._discard_mode = False     # 当前是否处于"打牌选择"模式
        self._hand_cards = []          # 人类玩家当前手牌引用
        self._chi_frame = None         # 吃法选择按钮区域
        self._stack_groups = []        # 叠牌分组: 每个元素是一组手牌索引的列表

        # ---------- 布局 ----------
        self._build_layout()

        # ---------- 连接 GameCore ----------
        self.game.ui = self
        self.game._log_handler = self.append_log

    # ================= 布局构建 =================
    def _build_layout(self):
        # 主框架: 左侧牌桌 + 右侧控制栏
        main = tk.Frame(self.root, bg="#1a5c2a")
        main.pack(fill="both", expand=True, padx=8, pady=8)

        left = tk.Frame(main, bg="#1a5c2a")
        left.pack(side="left", fill="both", expand=True)

        right = tk.Frame(main, bg="#2d2d2d", width=300)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        self.right = right

        # ---- 左侧牌桌 ----
        self.frame_p2 = tk.LabelFrame(left, text="玩家 2 (AI)", bg="#1a5c2a", fg="white",
                                      font=("微软雅黑", 11, "bold"))
        self.frame_p2.pack(fill="x", pady=4)

        self.frame_p3 = tk.LabelFrame(left, text="玩家 3 (AI)", bg="#1a5c2a", fg="white",
                                      font=("微软雅黑", 11, "bold"))
        self.frame_p3.pack(fill="x", pady=4)

        self.frame_bottom = tk.LabelFrame(left, text="底牌", bg="#1a5c2a", fg="white",
                                          font=("微软雅黑", 11, "bold"))
        self.frame_bottom.pack(fill="x", pady=4)

        self.frame_p1_public = tk.LabelFrame(left, text="你的明牌区", bg="#1a5c2a", fg="yellow",
                                             font=("微软雅黑", 11, "bold"))
        self.frame_p1_public.pack(fill="x", pady=4)

        self.frame_p1 = tk.LabelFrame(left, text="你的手牌 (点击打牌; 叠牌后点击摞展开)", bg="#1a5c2a", fg="yellow",
                                      font=("微软雅黑", 11, "bold"))
        self.frame_p1.pack(fill="both", expand=True, pady=4)

        # ---- 右侧控制栏 ----
        tk.Label(right, text="操作", bg="#2d2d2d", fg="white",
                 font=("微软雅黑", 13, "bold")).pack(pady=8)

        self.btn_hu = tk.Button(right, text="胡牌", font=("微软雅黑", 12, "bold"),
                                bg="#c0392b", fg="white", state="disabled",
                                command=lambda: self._finish_wait(("hu", None)))
        self.btn_hu.pack(fill="x", padx=10, pady=3)

        self.btn_zhao = tk.Button(right, text="招牌", font=("微软雅黑", 12, "bold"),
                                  bg="#8e44ad", fg="white", state="disabled",
                                  command=lambda: self._finish_wait(("zhao", None)))
        self.btn_zhao.pack(fill="x", padx=10, pady=3)

        self.btn_peng = tk.Button(right, text="碰牌", font=("微软雅黑", 12, "bold"),
                                  bg="#2980b9", fg="white", state="disabled",
                                  command=lambda: self._finish_wait(("peng", None)))
        self.btn_peng.pack(fill="x", padx=10, pady=3)

        self.btn_chi = tk.Button(right, text="吃牌", font=("微软雅黑", 12, "bold"),
                                 bg="#27ae60", fg="white", state="disabled",
                                 command=lambda: self._finish_wait(("chi", None)))
        self.btn_chi.pack(fill="x", padx=10, pady=3)

        self.btn_baopai = tk.Button(right, text="爆牌", font=("微软雅黑", 12, "bold"),
                                    bg="#f39c12", fg="white", state="disabled",
                                    command=lambda: self._finish_wait(("baopai", None)))
        self.btn_baopai.pack(fill="x", padx=10, pady=3)

        self.btn_pass = tk.Button(right, text="过(不吃)", font=("微软雅黑", 12, "bold"),
                                  bg="#7f8c8d", fg="white", state="disabled",
                                  command=lambda: self._finish_wait(("pass", None)))
        self.btn_pass.pack(fill="x", padx=10, pady=3)

        self.btn_sort = tk.Button(right, text="自动理牌", font=("微软雅黑", 11),
                                  bg="#34495e", fg="white",
                                  command=self.auto_sort_hand)
        self.btn_sort.pack(fill="x", padx=10, pady=3)

        self.btn_stack = tk.Button(right, text="自动叠牌(顺子/坎)", font=("微软雅黑", 11),
                                   bg="#16a085", fg="white",
                                   command=self.auto_stack_hand)
        self.btn_stack.pack(fill="x", padx=10, pady=3)

        self.btn_unstack = tk.Button(right, text="展开叠牌", font=("微软雅黑", 11),
                                     bg="#8e44ad", fg="white",
                                     command=self.unstack_hand)
        self.btn_unstack.pack(fill="x", padx=10, pady=3)

        self.btn_quit = tk.Button(right, text="退出", font=("微软雅黑", 11),
                                  bg="#c0392b", fg="white", command=self.root.destroy)
        self.btn_quit.pack(fill="x", padx=10, pady=3)

        # 日志区
        tk.Label(right, text="事件日志", bg="#2d2d2d", fg="white",
                 font=("微软雅黑", 12, "bold")).pack(pady=(12, 4))
        self.log_text = tk.Text(right, height=12, bg="#1e1e1e", fg="#e8e8e8",
                                font=("Consolas", 9), state="disabled")
        self.log_text.pack(fill="both", expand=True, padx=8, pady=4)

        # 状态栏
        self.status_var = tk.StringVar(value="准备开始...")
        tk.Label(self.root, textvariable=self.status_var, bg="#1a5c2a", fg="white",
                 font=("微软雅黑", 10)).pack(side="bottom", fill="x")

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
        """绘制 AI 玩家区域(明牌 + 手牌背面)"""
        for w in frame.winfo_children():
            w.destroy()
        info = f"玩家 {player.player_id}  得分:{player.total_score}"
        if player.baopai:
            info += " [爆牌]"
        tk.Label(frame, text=info, bg="#1a5c2a", fg="white",
                 font=("微软雅黑", 10)).pack(anchor="w", padx=6)
        # 明牌: 用长条牌显示
        if player.public_cards:
            canvas = tk.Canvas(frame, bg="#1a5c2a", height=90,
                               highlightthickness=0)
            canvas.pack(fill="x", padx=6, pady=2)
            x = 4
            for g in player.public_cards:
                for c in g[1:]:
                    self._draw_card_shape(canvas, x, 6, 34, 74, c)
                    x += 38
                x += 8
        else:
            tk.Label(frame, text="明牌: (无)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 9)).pack(anchor="w", padx=6)
        tk.Label(frame, text=f"手牌 {len(player.raw_cards)} 张",
                 bg="#1a5c2a", fg="#bbb", font=("微软雅黑", 9)).pack(anchor="w", padx=6)

    def _draw_public_area(self, frame, player):
        """绘制人类玩家明牌区(长条形牌)"""
        for w in frame.winfo_children():
            w.destroy()
        if player.public_cards:
            canvas = tk.Canvas(frame, bg="#1a5c2a", height=100,
                               highlightthickness=0)
            canvas.pack(fill="x", padx=4, pady=4)
            x = 8
            for g in player.public_cards:
                for c in g[1:]:
                    self._draw_card_shape(canvas, x, 8, 40, 84, c)
                    x += 44
                x += 10
        else:
            tk.Label(frame, text="(无明牌)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 9)).pack(anchor="w", padx=6)

    def _draw_card_shape(self, canvas, x, y, w, h, card, tag=None, partial=False):
        """绘制一张长条形字牌(白底黑边, 居中大字, 红黑区分)
        partial=True 时只画顶部露出的一小条(叠牌用)"""
        canvas.create_rectangle(x, y, x + w, y + h, fill="white",
                                outline="#444", width=2, tags=tag)
        if partial:
            # 叠牌只露头部: 显示字的小条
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

    def _draw_hand_area(self, player):
        """绘制人类玩家手牌(长条形牌, 支持叠牌)"""
        self._hand_cards = list(player.raw_cards)
        for w in self.frame_p1.winfo_children():
            w.destroy()

        if not self._hand_cards:
            tk.Label(self.frame_p1, text="(手牌为空)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 10)).pack(anchor="w", padx=6)
            return

        card_w, card_h = 42, 92
        gap = 3

        # 计算总宽度, 判断是否需要两行
        n = len(self._hand_cards)
        # 叠牌时组数更少
        groups = self._stack_groups if self._stack_groups else [[i] for i in range(n)]
        group_count = len(groups)

        # 简单起见: 所有牌(含叠组)横排, 叠组占一个牌位宽
        per_row = 18  # 一行最多18张
        rows = (group_count + per_row - 1) // per_row if group_count > 0 else 1
        canvas_h = rows * (card_h + 26) + 10
        canvas = tk.Canvas(self.frame_p1, bg="#1a5c2a", height=canvas_h,
                           highlightthickness=0)
        canvas.pack(fill="x", padx=4, pady=4)

        selected = self._selected_card_idx
        gi = 0  # 组序号
        for g in groups:
            row = gi // per_row
            col = gi % per_row
            x0 = 8 + col * (card_w + gap)
            y_base = 12 + row * (card_h + 26)

            if len(g) == 1:
                # 单张牌
                idx = g[0]
                card = self._hand_cards[idx]
                y0 = y_base + (10 if selected == idx else 0)
                tag = f"card_{idx}"
                self._draw_card_shape(canvas, x0, y0, card_w, card_h, card, tag=tag)
                canvas.create_text(x0 + card_w / 2, y0 + card_h - 7,
                                   text=str(idx + 1), fill="#999", font=("微软雅黑", 6))
                canvas.tag_bind(tag, "<Button-1>",
                                lambda e, i=idx: self._on_card_click(i))
            else:
                # 叠牌组: 第一张完整, 其余只露头部18px
                head = 18
                total_h = card_h + (len(g) - 1) * head
                tag = f"stack_{gi}"
                # 画一张底牌外框占位
                for k, idx in enumerate(g):
                    card = self._hand_cards[idx]
                    cy = y_base + k * head
                    if k == 0:
                        self._draw_card_shape(canvas, x0, cy, card_w, card_h, card, tag=tag)
                    else:
                        # 只露头部
                        self._draw_card_shape(canvas, x0, cy, card_w, head + 6, card,
                                              tag=tag, partial=True)
                # 点击叠牌组: 展开该组
                canvas.tag_bind(tag, "<Button-1>",
                                lambda e, gg=g: self._expand_stack(gg))
            gi += 1

        self._hand_canvas = canvas

    def _refresh_bottom(self):
        n = len(self.game.bottom_cards)
        for w in self.frame_bottom.winfo_children():
            w.destroy()
        tk.Label(self.frame_bottom, text=f"底牌剩余: {n} 张", bg="#1a5c2a", fg="white",
                 font=("微软雅黑", 11, "bold")).pack(anchor="w", padx=6)

    # ================= 手牌点击: 打牌 / 理牌 =================
    def _on_card_click(self, idx):
        """点击手牌: 打牌模式下=打出; 理牌模式下=选择交换"""
        if self._discard_mode:
            card = self._hand_cards[idx]
            self._finish_wait(("discard", card))
        else:
            if self._selected_card_idx is None:
                self._selected_card_idx = idx
                self.append_log(f"已选中第 {idx + 1} 张牌, 再点一张交换位置")
                self._draw_hand_area(self.game.players[0])
            else:
                if self._selected_card_idx != idx:
                    self._swap_hand_cards(self._selected_card_idx, idx)
                    self.append_log(f"交换了第 {self._selected_card_idx + 1} 张和第 {idx + 1} 张")
                self._selected_card_idx = None
                self._draw_hand_area(self.game.players[0])

    def _swap_hand_cards(self, i, j):
        player = self.game.players[0]
        cards = player.raw_cards
        if 0 <= i < len(cards) and 0 <= j < len(cards):
            cards[i], cards[j] = cards[j], cards[i]
            player.sort_hand_matrix_only()
            self._draw_hand_area(player)

    def auto_sort_hand(self):
        player = self.game.players[0]
        player.sort_hand()
        self._selected_card_idx = None
        self._stack_groups = []
        self.append_log("已自动理牌")
        self._draw_hand_area(player)

    # ================= 叠牌功能 =================
    def auto_stack_hand(self):
        """自动叠牌: 扫描手牌, 把顺子(同大小写连续3张)和坎(3张同)叠成一摞"""
        player = self.game.players[0]
        cards = player.raw_cards
        n = len(cards)
        used = [False] * n
        groups = []

        # 1. 先找坎(3张完全相同的牌)
        from collections import defaultdict
        by_key = defaultdict(list)
        for i, c in enumerate(cards):
            by_key[(c.value, c.is_upper)].append(i)

        for key, idxs in by_key.items():
            if len(idxs) >= 3:
                groups.append(idxs[:3])
                for j in idxs[:3]:
                    used[j] = True

        # 2. 再找顺子(同大小写连续3张)
        for i, c in enumerate(cards):
            if used[i]:
                continue
            # 尝试以 i 为起点找 v, v+1, v+2
            seq = [i]
            cur_val = c.value
            u = c.is_upper
            for nv in (cur_val + 1, cur_val + 2):
                if nv > 10:
                    break
                found = None
                for j in range(n):
                    if not used[j] and j not in seq:
                        cc = cards[j]
                        if cc.value == nv and cc.is_upper == u:
                            found = j
                            break
                if found is None:
                    break
                seq.append(found)
            if len(seq) == 3:
                groups.append(seq)
                for j in seq:
                    used[j] = True

        # 3. 剩余单张
        for i in range(n):
            if not used[i]:
                groups.append([i])

        self._stack_groups = groups
        self._selected_card_idx = None
        stacked_count = sum(1 for g in groups if len(g) > 1)
        self.append_log(f"已自动叠牌: {stacked_count} 组顺子/坎叠在一起")
        self._draw_hand_area(player)

    def unstack_hand(self):
        """展开所有叠牌"""
        self._stack_groups = []
        self._selected_card_idx = None
        self.append_log("已展开所有叠牌")
        self._draw_hand_area(self.game.players[0])

    def _expand_stack(self, group):
        """点击叠牌组: 展开该组(该组拆成单张, 其他保持)"""
        new_groups = []
        for g in self._stack_groups:
            if g == group:
                for idx in g:
                    new_groups.append([idx])
            else:
                new_groups.append(g)
        self._stack_groups = new_groups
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

    # ================= 交互接口 (GameCore 调用) =================
    def _wait_for_result(self, prompt, buttons=None):
        self._waiting = True
        self.set_status(prompt)
        self.append_log(f"▶ {prompt}")

        self._enable_buttons(buttons or [])

        while self._result_queue.empty():
            self.root.update()
            self.root.after(50)
        self._waiting = False
        result = self._result_queue.get()

        self._enable_buttons([])
        return result

    def _enable_buttons(self, names):
        self.btn_hu.configure(state="normal" if "hu" in names else "disabled")
        self.btn_zhao.configure(state="normal" if "zhao" in names else "disabled")
        self.btn_peng.configure(state="normal" if "peng" in names else "disabled")
        self.btn_chi.configure(state="normal" if "chi" in names else "disabled")
        self.btn_baopai.configure(state="normal" if "baopai" in names else "disabled")
        self.btn_pass.configure(state="normal" if "pass" in names else "disabled")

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
        self.refresh(f"玩家 {player.player_id} 可以吃 {target} ({source})")

        self._chi_frame = tk.Frame(self.right, bg="#2d2d2d")
        self._chi_frame.pack(fill="x", padx=10, pady=4)
        tk.Label(self._chi_frame, text=f"吃 {target} 的方式:", bg="#2d2d2d",
                 fg="yellow", font=("微软雅黑", 11, "bold")).pack()

        for i, plan in enumerate(chi_plans):
            pair_str = ", ".join(str(c) for c in plan[0])
            desc = f"用 {pair_str} 吃"
            if len(plan) > 1:
                bi_str = ", ".join(str(c) for c in plan[1])
                desc += f" (比牌:{bi_str})"
            b = tk.Button(self._chi_frame, text=desc, font=("微软雅黑", 9),
                          bg="#27ae60", fg="white",
                          command=lambda p=plan: self._finish_wait(("chi", p)))
            b.pack(fill="x", pady=1)

        b_pass = tk.Button(self._chi_frame, text="不吃 (过吃)",
                           font=("微软雅黑", 9), bg="#7f8c8d", fg="white",
                           command=lambda: self._finish_wait(("pass", None)))
        b_pass.pack(fill="x", pady=1)

        result = self._wait_for_result(
            f"请选择吃 {target} 的方式", buttons=[])
        self._chi_frame.destroy()
        self._chi_frame = None

        if result[0] == "chi":
            return result[1]
        return None

    def ask_discard(self, player):
        self.refresh()
        self._discard_mode = True
        self._selected_card_idx = None
        self._stack_groups = []
        result = self._wait_for_result(
            f"玩家 {player.player_id} 请点击要打出的牌", buttons=[])
        self._discard_mode = False
        if result[0] == "discard":
            card = result[1]
            player.raw_cards.remove(card)
            player.sort_hand()
            self.refresh()
            return card
        return None


def run_gui(human_id=1, total_rounds=1):
    """启动 GUI 游戏"""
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
