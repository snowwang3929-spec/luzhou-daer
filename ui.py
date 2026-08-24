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
#   - 事件驱动: GameCore 通过 self.ui 的 ask_* 方法询问玩家
# ==========================================

import tkinter as tk
from tkinter import messagebox
import threading
import queue


class GameUI:
    """tkinter 牌桌界面, 实现 GameCore 需要的交互接口"""

    def __init__(self, root, game):
        self.root = root
        self.game = game
        self.root.title("泸州大二 (老八开)")
        self.root.geometry("1100x780")
        self.root.configure(bg="#1a5c2a")  # 桌面绿

        # ---------- 等待队列: 交互方法通过它等待玩家点击 ----------
        self._result_queue = queue.Queue()

        # ---------- 状态 ----------
        self._waiting = False          # 是否在等待玩家操作
        self._selected_card_idx = None  # 理牌/打牌选中的牌索引
        self._discard_mode = False     # 当前是否处于"打牌选择"模式
        self._hand_cards = []          # 人类玩家当前手牌引用
        self._chi_frame = None         # 吃法选择按钮区域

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
        # 顶部: 玩家2 (上家)
        self.frame_p2 = tk.LabelFrame(left, text="玩家 2 (AI)", bg="#1a5c2a", fg="white",
                                      font=("微软雅黑", 11, "bold"))
        self.frame_p2.pack(fill="x", pady=4)

        # 中部: 底牌 + 玩家3 (对家)
        self.frame_p3 = tk.LabelFrame(left, text="玩家 3 (AI)", bg="#1a5c2a", fg="white",
                                      font=("微软雅黑", 11, "bold"))
        self.frame_p3.pack(fill="x", pady=4)

        self.frame_bottom = tk.LabelFrame(left, text="底牌", bg="#1a5c2a", fg="white",
                                          font=("微软雅黑", 11, "bold"))
        self.frame_bottom.pack(fill="x", pady=4)

        # 底部: 玩家1 (你) 的明牌区
        self.frame_p1_public = tk.LabelFrame(left, text="你的明牌区", bg="#1a5c2a", fg="yellow",
                                             font=("微软雅黑", 11, "bold"))
        self.frame_p1_public.pack(fill="x", pady=4)

        # 底部: 玩家1 (你) 的手牌区
        self.frame_p1 = tk.LabelFrame(left, text="你的手牌 (点击打牌, 连续点击两张交换理牌)", bg="#1a5c2a", fg="yellow",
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
        """刷新整个牌桌显示"""
        if message:
            self.append_log(message)
        self._refresh_players()
        self._refresh_bottom()
        self.root.update_idletasks()

    def _refresh_players(self):
        players = self.game.players
        # 玩家2 (上家)
        self._draw_player_area(self.frame_p2, players[1])
        # 玩家3 (对家)
        self._draw_player_area(self.frame_p3, players[2])
        # 玩家1 (你) 明牌区
        self._draw_public_area(self.frame_p1_public, players[0])
        # 玩家1 (你) 手牌区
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
        # 明牌
        if player.public_cards:
            pub_text = "   ".join(
                "[{}]".format(" ".join(str(c) for c in group[1:]))
                for group in player.public_cards)
            tk.Label(frame, text=pub_text, bg="#1a5c2a", fg="#ffd700",
                     font=("微软雅黑", 10)).pack(anchor="w", padx=6)
        else:
            tk.Label(frame, text="明牌: (无)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 9)).pack(anchor="w", padx=6)
        # 手牌背面(数量)
        tk.Label(frame, text=f"手牌 {len(player.raw_cards)} 张 🂠",
                 bg="#1a5c2a", fg="#bbb", font=("微软雅黑", 9)).pack(anchor="w", padx=6)

    def _draw_public_area(self, frame, player):
        """绘制人类玩家明牌区"""
        for w in frame.winfo_children():
            w.destroy()
        if player.public_cards:
            pub_text = "   ".join(
                "[{}]".format(" ".join(str(c) for c in group[1:]))
                for group in player.public_cards)
            tk.Label(frame, text=pub_text, bg="#1a5c2a", fg="#ffd700",
                     font=("微软雅黑", 10)).pack(anchor="w", padx=6)
        else:
            tk.Label(frame, text="(无明牌)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 9)).pack(anchor="w", padx=6)

    def _draw_hand_area(self, player):
        """绘制人类玩家手牌(每张牌一个矩形, 可点击)"""
        self._hand_cards = list(player.raw_cards)
        for w in self.frame_p1.winfo_children():
            w.destroy()

        if not self._hand_cards:
            tk.Label(self.frame_p1, text="(手牌为空)", bg="#1a5c2a", fg="#888",
                     font=("微软雅黑", 10)).pack(anchor="w", padx=6)
            return

        card_w, card_h = 48, 66
        canvas = tk.Canvas(self.frame_p1, bg="#1a5c2a", height=card_h + 26,
                           highlightthickness=0)
        canvas.pack(fill="x", padx=4, pady=4)

        selected = self._selected_card_idx
        for i, card in enumerate(self._hand_cards):
            x0 = 8 + i * (card_w + 4)
            x1 = x0 + card_w
            y0 = 14 + (12 if selected == i else 0)
            y1 = y0 + card_h

            color = "#e74c3c" if card.is_red else "#ecf0f1"
            text_color = "#c0392b" if card.is_red else "#2c3e50"

            # 牌面 (直接带 tag, 可点击)
            canvas.create_rectangle(x0, y0, x1, y1, fill=color, outline="#000",
                                    width=1, tags=f"card_{i}")
            canvas.create_text((x0 + x1) / 2, y0 + 18, text=str(card.value),
                               fill=text_color, font=("微软雅黑", 17, "bold"))
            canvas.create_text((x0 + x1) / 2, y0 + 38,
                               text="大写" if card.is_upper else "小写",
                               fill=text_color, font=("微软雅黑", 8))
            # 序号
            canvas.create_text(x0 + 4, y0 + 52, text=str(i + 1),
                               fill="#7f8c8d", font=("微软雅黑", 7), anchor="w")
            # 点击绑定
            canvas.tag_bind(f"card_{i}", "<Button-1>",
                            lambda e, idx=i: self._on_card_click(idx))

        self._hand_canvas = canvas

    def _refresh_bottom(self):
        """刷新底牌计数"""
        n = len(self.game.bottom_cards)
        for w in self.frame_bottom.winfo_children():
            w.destroy()
        tk.Label(self.frame_bottom, text=f"底牌剩余: {n} 张", bg="#1a5c2a", fg="white",
                 font=("微软雅黑", 11, "bold")).pack(anchor="w", padx=6)

    # ================= 手牌点击: 打牌 / 理牌 =================
    def _on_card_click(self, idx):
        """点击手牌: 打牌模式下=打出; 理牌模式下=选择交换"""
        if self._discard_mode:
            # 打牌模式: 点击即打出
            card = self._hand_cards[idx]
            self._finish_wait(("discard", card))
        else:
            # 理牌模式: 第一次点击选中, 第二次点击交换
            if self._selected_card_idx is None:
                self._selected_card_idx = idx
                self.append_log(f"已选中第 {idx + 1} 张牌, 再点一张交换位置(或点'自动理牌')")
                self._draw_hand_area(self.game.players[0])
            else:
                if self._selected_card_idx != idx:
                    self._swap_hand_cards(self._selected_card_idx, idx)
                    self.append_log(f"交换了第 {self._selected_card_idx + 1} 张和第 {idx + 1} 张")
                self._selected_card_idx = None
                self._draw_hand_area(self.game.players[0])

    def _swap_hand_cards(self, i, j):
        """交换手牌中两张牌的顺序(手动理牌)"""
        player = self.game.players[0]
        cards = player.raw_cards
        if 0 <= i < len(cards) and 0 <= j < len(cards):
            cards[i], cards[j] = cards[j], cards[i]
            player.sort_hand_matrix_only()
            self._draw_hand_area(player)

    def auto_sort_hand(self):
        """自动理牌: 按数字和大小写排序"""
        player = self.game.players[0]
        player.sort_hand()
        self._selected_card_idx = None
        self.append_log("已自动理牌")
        self._draw_hand_area(player)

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
        """等待玩家点击: 返回 ('动作', 参数)"""
        self._waiting = True
        self.set_status(prompt)
        self.append_log(f"▶ {prompt}")

        # 启用相关按钮
        self._enable_buttons(buttons or [])

        # 进入 tkinter 事件循环直到有结果
        while self._result_queue.empty():
            self.root.update()
            self.root.after(50)
        self._waiting = False
        result = self._result_queue.get()

        # 清空所有按钮
        self._enable_buttons([])
        return result

    def _enable_buttons(self, names):
        state = "normal" if "hu" in names else "disabled"
        self.btn_hu.configure(state=state)
        state = "normal" if "zhao" in names else "disabled"
        self.btn_zhao.configure(state=state)
        state = "normal" if "peng" in names else "disabled"
        self.btn_peng.configure(state=state)
        state = "normal" if "chi" in names else "disabled"
        self.btn_chi.configure(state=state)
        state = "normal" if "baopai" in names else "disabled"
        self.btn_baopai.configure(state=state)
        state = "normal" if "pass" in names else "disabled"
        self.btn_pass.configure(state=state)

    def _finish_wait(self, result):
        """按钮点击 → 放入结果队列"""
        if self._waiting:
            self._result_queue.put(result)

    # ---- GameCore 交互接口实现 ----

    def ask_baopai(self, player):
        """是否爆牌"""
        self.refresh()
        result = self._wait_for_result(
            f"玩家 {player.player_id} 听牌了! 是否爆牌? (档位+1, 但只能胡/招)",
            buttons=["baopai", "pass"])
        return result[0] == "baopai"

    def ask_hu_self(self, player):
        """自摸是否胡"""
        self.refresh()
        result = self._wait_for_result(
            f"玩家 {player.player_id} 自摸胡牌! 是否胡?", buttons=["hu", "pass"])
        return result[0] == "hu"

    def ask_hu_other(self, player, discarded):
        """接炮是否胡"""
        self.refresh(f"玩家 {player.player_id} 可以接炮胡 {discarded}!")
        result = self._wait_for_result(
            f"可以接炮胡 {discarded}! 是否胡?", buttons=["hu", "pass"])
        return result[0] == "hu"

    def ask_chi_plan(self, player, target, chi_plans, source="自摸"):
        """选择吃法: 右侧动态生成吃法按钮"""
        self.refresh(f"玩家 {player.player_id} 可以吃 {target} ({source})")

        # 动态创建吃法选择按钮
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
        # 清理吃法按钮
        self._chi_frame.destroy()
        self._chi_frame = None

        if result[0] == "chi":
            return result[1]
        return None

    def ask_discard(self, player):
        """选择打哪张牌: 点击手牌"""
        self.refresh()
        self._discard_mode = True
        self._selected_card_idx = None
        result = self._wait_for_result(
            f"玩家 {player.player_id} 请点击要打出的牌 (或点'自动理牌'后选)", buttons=[])
        self._discard_mode = False
        if result[0] == "discard":
            card = result[1]
            # 从手牌移除这张牌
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

    # 用 after 启动游戏(让 tkinter 主循环先跑起来)
    def start():
        try:
            game.run()
            # 显示最终结果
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
