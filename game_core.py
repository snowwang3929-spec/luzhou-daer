# ==========================================
# 泸州大二(老八开) - 游戏核心引擎
# ==========================================
# 支持: 1人类玩家 + 2 AI
# 规则要点(按玩家确认的泸州本地打法):
#   - 一般 21 张胡牌; 两招牌 22 张, 三招牌 23 张
#   - 天胡: 庄家摸底牌第一张就胡 (档位+1)
#   - 爆牌: 听牌时可爆, 只能胡/招, 档位+1 (最高5档)
#   - 第一招必打一张, 第二招及以后不用打; 爆牌后招都不用打
#   - 隆牌: 摸牌时隆不用打; 第2隆补1张, 第3隆补2张
#   - 红字加成: 红字数 ∈ {1,3,4,5} 或 ≥10 加一档
#   - 结算: 两家各付档位点数, 胡牌者收两家; 胡牌者当庄
#   - 能碰/招必须碰/招 (强制, 不能选择不做)
#   - 摸到的牌不进手牌: 碰/招/吃用掉, 否则直接丢掉
# ==========================================

import random
import sys

from card import generate_deck
from player import Player
from ai import AI
import rules


def _is_windows_console():
    return sys.platform.startswith("win")


class GameCore:
    def __init__(self, human_id=1, total_rounds=1, ui=None):
        self.human_id = human_id
        self.total_rounds = total_rounds
        self.players = [Player(1, is_human=(human_id == 1)),
                        Player(2, is_human=(human_id == 2)),
                        Player(3, is_human=(human_id == 3))]
        self.dealer_index = 0  # 庄家下标
        self.round_no = 0
        self.deck = []
        self.bottom_cards = []
        self.round_log = []
        self._last_winner = None
        self.ui = ui  # GUI 界面对象(可选); None 表示 CLI 终端模式
        self._log_handler = None  # 日志回调(可选)

    # ================= 每局初始化 =================
    def start_new_round(self):
        self.round_no += 1
        self.deck = generate_deck()
        random.shuffle(self.deck)

        for p in self.players:
            p.reset_round()

        # 发牌: 每人20张
        self.players[0].receive_cards(self.deck[0:20])
        self.players[1].receive_cards(self.deck[20:40])
        self.players[2].receive_cards(self.deck[40:60])
        self.bottom_cards = self.deck[60:80]

        self.log(f"\n{'='*50}")
        self.log(f"   第 {self.round_no} 局 开始  (庄家: 玩家 {self.dealer_index + 1})")
        self.log(f"{'='*50}")

        for p in self.players:
            p.sort_hand()
            p.action_long()  # 开局天隆检测

        # 开局展示: 明牌 + 人类玩家手牌
        self._show_table("开局")

    # ================= 牌堆操作 =================
    def draw_card(self, player, silent=False):
        """摸一张底牌(不加入手牌), 返回牌; 底牌空则返回 None"""
        if len(self.bottom_cards) == 0:
            return None
        new_card = self.bottom_cards.pop(0)
        if not silent:
            self.log(f"-> 玩家 {player.player_id} 摸底牌: {new_card}")
        return new_card

    def take_from_bottom(self, count):
        """从底牌拿指定数量(隆牌补牌用)"""
        taken = []
        for _ in range(count):
            if not self.bottom_cards:
                break
            taken.append(self.bottom_cards.pop(0))
        return taken

    # ================= 回合主流程 =================
    def play_one_round(self):
        self.start_new_round()
        dealer = self.players[self.dealer_index]

        # ---------- 开局爆牌阶段(打出第一张牌之前) ----------
        # 规则: 爆牌只能在开局(任何人还没打牌时)进行, 之后不能再爆牌
        self._opening_baopai_phase()

        # ---------- 庄家摸底牌第一张(天胡机会) ----------
        self.log(f"\n[庄家] 玩家 {dealer.player_id} 摸底牌第一张...")

        first_card = self.draw_card(dealer)
        if first_card is None:
            self.log("底牌为空, 流局!")
            return None

        # 天胡检测 (手牌 + 摸的牌 = 21张能胡)
        ok, xi, live_xi, _ = dealer.check_hu(first_card)
        if ok:
            self._settle_win(dealer, first_card, tianhu=True)
            return dealer.player_id

        # 处理摸到的牌: 自隆/自碰/自吃/丢掉 (摸的牌不进手牌)
        result = self._handle_drawn_card(dealer, first_card, self.dealer_index)
        if result == "win":
            return self._last_winner
        if result is None:
            # 自隆后没打牌 → 轮到下家
            return self._continue_loop((self.dealer_index + 1) % 3)
        discarded, next_index = result
        if next_index is not None:
            return self._continue_loop(next_index)

        # 没有中断, 轮到下家
        return self._continue_loop((self.dealer_index + 1) % 3)

    def _opening_baopai_phase(self):
        """开局爆牌阶段: 发牌后、任何人打牌前, 听牌的玩家可以爆牌"""
        self.log("\n[开局爆牌检查]")
        for p in self.players:
            if p.is_ready() and not p.baopai:
                if p.is_human:
                    if self._ask_baopai(p):
                        p.baopai = True
                        self.log(f"  💣 玩家 {p.player_id} 爆牌! 之后只能胡或招, 档位+1!")
                else:
                    if AI.want_baopai(p):
                        p.baopai = True
                        self.log(f"  💣 AI 玩家 {p.player_id} 爆牌! 档位+1!")

    def _continue_loop(self, current_index):
        """主循环主体(从 current_index 开始)"""
        while len(self.bottom_cards) > 0:
            current_player = self.players[current_index]

            # 0. 轮到他之前停顿一下(让玩家看清上一位做了什么)
            self.pause(0.6)

            # 1. 摸牌(不加入手牌)
            card = self.draw_card(current_player)
            if card is None:
                self.log("底牌摸光, 流局!")
                break
            self.pause(0.5)

            # 2. 自摸胡检测 (手牌 + 摸的牌)
            ok, xi, live_xi, _ = current_player.check_hu(card)
            if ok:
                if current_player.is_human:
                    if self._ask_hu_self(current_player):
                        self._settle_win(current_player, card, tianhu=False)
                        return current_player.player_id
                    # 人类选择不胡, 继续
                else:
                    if AI.want_hu(current_player, card):
                        self._settle_win(current_player, card, tianhu=False)
                        return current_player.player_id

            # 3. 处理摸到的牌: 自隆/自碰/自吃/丢掉
            result = self._handle_drawn_card(current_player, card, current_index)
            if result == "win":
                return self._last_winner
            if result is None:
                # 自隆后没打牌 → 轮到下家
                current_index = (current_index + 1) % 3
                self.log("-" * 40)
                continue
            discarded, next_index = result
            if next_index is not None:
                current_index = next_index
                continue
            # 无人中断 → 轮到下家
            current_index = (current_index + 1) % 3
            self.log("-" * 40)

        self.log("\n========== 流局 ==========")
        return None

    # ================= 摸牌后处理 =================
    def _handle_drawn_card(self, player, drawn_card, current_index):
        """
        处理摸到的牌(摸的牌不进手牌, 不能收进手中):
          1. 自隆(强制): 手牌3张 + 摸的1张 = 4张, 扣下, 不用打牌
          2. 自碰(强制): 手牌2张 + 摸的1张 = 3张, 碰, 打一张
          3. 自吃(可选): 手牌2张 + 摸的1张 = 3张, 询问/AI决定; 不吃则丢掉摸的牌
          4. 都做不到: 丢掉摸的牌 (直接打出)
        返回:
          - "win": 有人胡牌
          - None: 自隆没打牌 (轮到下家)
          - (打出的牌, 下家下标或None): 打出了一张牌, 需要广播
        """
        # ---------- 1. 自隆(强制) ----------
        if player.check_self_long_with(drawn_card):
            long_count = player.count_long() + 1  # 本次隆后总数
            player.action_self_long_with(drawn_card)
            # 隆牌补牌: 第2隆补1张, 第3隆补2张
            if long_count >= 2:
                extra = long_count - 1
                taken = self.take_from_bottom(extra)
                for c in taken:
                    player.add_card(c)
                if taken:
                    self.log(f"  🎴 玩家 {player.player_id} 第{long_count}隆, 从底牌补 {extra} 张: {', '.join(str(c) for c in taken)}")
            # 隆后重新检测自摸胡
            ok, xi, live_xi, _ = player.check_hu()
            if ok:
                if player.is_human:
                    if self._ask_hu_self(player):
                        self.log(f"  🎉 玩家 {player.player_id} 隆后自摸胡牌!")
                        self._settle_win(player, None, tianhu=False)
                        self._last_winner = player.player_id
                        return "win"
                else:
                    self.log(f"  🎉 玩家 {player.player_id} 隆后自摸胡牌!")
                    self._settle_win(player, None, tianhu=False)
                    self._last_winner = player.player_id
                    return "win"
            return None  # 隆不用打牌

        # ---------- 2. 自碰(强制) ----------
        if player.check_peng(drawn_card):
            player.action_peng(drawn_card)  # 摸的牌 + 手牌2张 = 碰
            d = self._do_discard(player)  # 打牌(人类自选/AI自动)
            if d:
                self.log(f"<- 玩家 {player.player_id} 碰完打出: {d}")
                sub = self._broadcast_interrupt(d, current_index)
                if sub == "win":
                    return "win"
                return d, sub
            else:
                if self._check_full_ming_hu(player, "碰牌"):
                    return "win"
                return d, None

        # ---------- 3. 自吃(可选) ----------
        chi_plans = player.check_chi_all(drawn_card)
        if chi_plans:
            if player.is_human:
                chosen_plan = self._ask_chi_plan(player, drawn_card, chi_plans, source="自摸")
            else:
                if AI.want_chi(player):
                    chosen_plan = AI.choose_chi_plan(chi_plans)
                else:
                    chosen_plan = None

            if chosen_plan is not None:
                player.action_chi(drawn_card, chosen_plan)
                d = self._do_discard(player)
                if d:
                    self.log(f"<- 玩家 {player.player_id} 吃完打出: {d}")
                    sub = self._broadcast_interrupt(d, current_index)
                    if sub == "win":
                        return "win"
                    return d, sub
                else:
                    if self._check_full_ming_hu(player, "吃牌"):
                        return "win"
                    return d, None
            else:
                # 不吃 → 记录过牌, 丢掉摸的牌
                player.add_passed_chi(drawn_card)
                self.log(f"  🚫 玩家 {player.player_id} 过吃 {drawn_card}, 之后不能再吃!")
                self.log(f"<- 玩家 {player.player_id} 丢掉摸的牌: {drawn_card}")
                sub = self._broadcast_interrupt(drawn_card, current_index)
                if sub == "win":
                    return "win"
                return drawn_card, sub

        # ---------- 4. 都做不到: 丢掉摸的牌 ----------
        self.log(f"<- 玩家 {player.player_id} 丢掉摸的牌: {drawn_card}")
        sub = self._broadcast_interrupt(drawn_card, current_index)
        if sub == "win":
            return "win"
        return drawn_card, sub

    # ================= 打牌 =================
    def _do_discard(self, player):
        if player.is_human:
            return self._ask_discard(player)
        return player.discard_worst_card()

    def _check_full_ming_hu(self, player, action_name):
        """
        动作(碰/吃/招/隆)后手牌可能为空:
          此时所有牌都成了明牌面子, 如果牌型完整直接胡牌;
          否则视为安全锁(游戏结束)
        返回: True=已胡牌/结束, False=继续
        """
        if len(player.raw_cards) == 0:
            ok, xi, live_xi, _ = player.check_hu()
            if ok:
                self.log(f"  🎉 玩家 {player.player_id} 全明牌胡牌!!!")
                self._settle_win(player, None, tianhu=False)
                self._last_winner = player.player_id
            else:
                self.log(f"⚠️ 玩家 {player.player_id} {action_name}后手牌为空且无法胡牌, 安全锁!")
                self._last_winner = player.player_id
            return True
        return False

    # ================= 外部中断广播 =================
    def _broadcast_interrupt(self, discarded, current_index, depth=0):
        """
        别人打牌后的中断: 胡 > 招 > 碰 > 吃
        支持连锁: 中断者吃/碰/招后打出的牌, 继续广播给其他人
        返回:
          - "win": 有人胡牌
          - 整数: 下一个摸牌者的下标(中断者的下家)
          - None: 无人响应
        """
        if depth > 10:  # 防止无限连锁
            return None

        # 优先级0: 接炮胡 (可选)
        for i, other in enumerate(self.players):
            if other.player_id == self.players[current_index].player_id:
                continue
            if other.check_hu(discarded)[0]:
                if other.is_human:
                    if self._ask_hu_other(other, discarded):
                        self._settle_win(other, discarded, tianhu=False)
                        self._last_winner = other.player_id
                        return "win"
                    continue  # 人类不胡, 看下一个
                else:
                    if AI.want_hu(other, discarded):
                        self._settle_win(other, discarded, tianhu=False)
                        self._last_winner = other.player_id
                        return "win"
                    continue

        # 优先级1: 招牌 (强制! 能招必须招; 爆牌玩家也可以招)
        for i, other in enumerate(self.players):
            if other.player_id == self.players[current_index].player_id:
                continue
            if other.check_zhao(discarded):
                other.action_zhao(discarded)
                self.pause(0.5)
                if other.should_discard_after_zhao():
                    d = self._do_discard(other)  # 人类自选/AI自动
                    if d:
                        self.log(f"  <- 玩家 {other.player_id} 招牌后打出: {d}")
                        sub = self._broadcast_interrupt(d, i, depth + 1)
                        if sub == "win":
                            return "win"
                        if sub is not None:
                            return sub
                    else:
                        if self._check_full_ming_hu(other, "招牌"):
                            return "win"
                else:
                    self.log(f"  (玩家 {other.player_id} 第{other.count_zhao()}招, 不用打牌)")
                return (i + 1) % 3

        # 优先级2: 碰牌 (强制! 能碰必须碰; 爆牌玩家不能碰)
        for i, other in enumerate(self.players):
            if other.player_id == self.players[current_index].player_id:
                continue
            if other.baopai:
                continue  # 爆牌后不能碰
            if other.check_peng(discarded):
                other.action_peng(discarded)
                self.pause(0.5)
                d = self._do_discard(other)  # 人类自选/AI自动
                if d:
                    self.log(f"  <- 玩家 {other.player_id} 碰完打出: {d}")
                    sub = self._broadcast_interrupt(d, i, depth + 1)
                    if sub == "win":
                        return "win"
                    if sub is not None:
                        return sub
                else:
                    if self._check_full_ming_hu(other, "碰牌"):
                        return "win"
                return (i + 1) % 3

        # 优先级3: 下家吃牌 (可选; 爆牌玩家不能吃)
        next_index = (current_index + 1) % 3
        next_player = self.players[next_index]
        if next_player.baopai:
            return None  # 爆牌后不能吃
        chi_plans = next_player.check_chi_all(discarded)
        if chi_plans:
            if next_player.is_human:
                chosen_plan = self._ask_chi_plan(next_player, discarded, chi_plans, source="接炮")
            else:
                if AI.want_chi(next_player):
                    chosen_plan = AI.choose_chi_plan(chi_plans)
                else:
                    chosen_plan = None

            if chosen_plan is not None:
                next_player.action_chi(discarded, chosen_plan)
                self.pause(0.5)
                d = self._do_discard(next_player)  # 人类自选/AI自动
                if d:
                    self.log(f"  <- 玩家 {next_player.player_id} 吃完打出: {d}")
                    sub = self._broadcast_interrupt(d, next_index, depth + 1)
                    if sub == "win":
                        return "win"
                    if sub is not None:
                        return sub
                else:
                    if self._check_full_ming_hu(next_player, "吃牌"):
                        return "win"
                return (next_index + 1) % 3
            else:
                # 下家不吃 → 记录过牌
                next_player.add_passed_chi(discarded)
                self.log(f"  🚫 玩家 {next_player.player_id} 过吃 {discarded}, 之后不能再吃!")

        return None

    # ================= 结算 =================
    def _settle_win(self, winner, target_card, tianhu):
        """胡牌结算"""
        ok, xi, live_xi, _ = winner.check_hu(target_card)
        red_count = winner.count_red_all(target_card)
        tier = rules.get_final_tier(xi, red_count, baopai=winner.baopai, tianhu=tianhu)
        points = rules.TIER_TO_POINTS[tier]

        winner.total_score += points * 2
        for p in self.players:
            if p.player_id != winner.player_id:
                p.total_score -= points

        winner.win_count += 1

        hu_type = "天胡" if tianhu else ("自摸" if target_card is None else "接炮")
        self.log("\n" + "=" * 50)
        self.log(f"  🎉 玩家 {winner.player_id} {hu_type} 胡牌!!!")
        self.log(f"  - 总息数: {xi}  (死息 {xi - live_xi} + 活息 {live_xi})")
        self.log(f"  - 红字数: {red_count}" + ("  (红字加成+1档)" if rules.get_red_bonus(red_count) else ""))
        if winner.baopai:
            self.log(f"  - 💣 爆牌加成 +1档")
        if tianhu:
            self.log(f"  - 🌟 天胡加成 +1档")
        self.log(f"  - 最终档次: {tier} 档  →  每家付 {points} 点")
        self.log("=" * 50)

        self.round_log.append({
            "round": self.round_no,
            "winner": winner.player_id,
            "hu_type": hu_type,
            "xi": xi,
            "tier": tier,
            "points": points,
        })

        # 胡牌者当庄
        self.dealer_index = winner.player_id - 1

    # ================= 人类交互 =================
    def log(self, msg=""):
        """日志输出: UI 模式走回调, CLI 模式直接打印"""
        if self._log_handler is not None:
            self._log_handler(msg)
        else:
            print(msg)

    def pause(self, seconds):
        """放慢游戏节奏: GUI 模式下每次动作后停顿, 让玩家看清其他玩家的操作"""
        if self._log_handler is not None and self.ui is not None:
            self.ui.pause(seconds)

    def _input(self, prompt):
        try:
            return input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            self.log("\n[退出游戏]")
            sys.exit(0)

    def _show_table(self, title=""):
        """显示桌面状态(明牌 + 人类玩家手牌)"""
        if title:
            self.log(f"\n--- {title} ---")
        for p in self.players:
            public_str = []
            for group in p.public_cards:
                public_str.append("[" + ", ".join(str(c) for c in group[1:]) + "]")
            pub = " ".join(public_str) if public_str else "(无)"
            tag = " [你]" if p.is_human else ""
            bp = " [爆牌]" if p.baopai else ""
            self.log(f"玩家{p.player_id}{tag}{bp}: 明牌 {pub}")
            if p.is_human and p.raw_cards:
                self._show_hand(p)

    def _show_hand(self, player):
        self.log(f"\n你的手牌 ({len(player.raw_cards)}张):")
        self.log(player.hand_display())

    def _ask_baopai(self, player):
        """爆牌询问: UI 优先, 否则 CLI"""
        if self.ui is not None:
            return self.ui.ask_baopai(player)
        self._show_hand(player)
        ans = self._input(f"玩家 {player.player_id} 听牌了! 是否爆牌? (爆牌后只能胡/招, 档位+1) [y/n]: ")
        return ans.lower() in ("y", "yes", "是", "爆", "1")

    def _ask_hu_self(self, player):
        """自摸胡询问: UI 优先, 否则 CLI"""
        if self.ui is not None:
            return self.ui.ask_hu_self(player)
        self._show_hand(player)
        ans = self._input(f"玩家 {player.player_id} 自摸胡牌! 是否胡? [y/n]: ")
        return ans.lower() in ("y", "yes", "是", "胡", "1")

    def _ask_hu_other(self, player, discarded):
        """接炮胡询问: UI 优先, 否则 CLI"""
        if self.ui is not None:
            return self.ui.ask_hu_other(player, discarded)
        self.log(f"玩家 {player.player_id} 可以接炮胡 {discarded}! (手牌 {len(player.raw_cards)}张)")
        self._show_hand(player)
        ans = self._input(f"是否胡牌? [y/n]: ")
        return ans.lower() in ("y", "yes", "是", "胡", "1")

    def _ask_chi_plan(self, player, target, chi_plans, source="自摸"):
        """
        多种吃法选择: 显示所有合法吃法, 让玩家选择怎么吃
        返回: 选中的方案(列表) 或 None(不吃/过吃)
        """
        if self.ui is not None:
            return self.ui.ask_chi_plan(player, target, chi_plans, source)
        self.log(f"\n玩家 {player.player_id} 可以吃 {target} ({source}), 有以下吃法:")
        for i, plan in enumerate(chi_plans):
            pair_str = ", ".join(str(c) for c in plan[0])
            desc = f"  [{i+1}] 用 {pair_str} 吃 {target}"
            if len(plan) > 1:
                bi_str = ", ".join(str(c) for c in plan[1])
                desc += f"  (⚠️ 触发比牌: {bi_str})"
            else:
                desc += "  (无比牌)"
            self.log(desc)
        self.log("  [0] 不吃 (过吃, 之后这张牌不能再吃)")

        while True:
            ans = self._input("请选择吃法 (输入编号): ")
            try:
                idx = int(ans)
                if idx == 0:
                    return None
                if 1 <= idx <= len(chi_plans):
                    return chi_plans[idx - 1]
                self.log("  编号无效, 请重试!")
            except ValueError:
                self.log("  请输入数字编号!")

    def _ask_discard(self, player):
        """人类玩家选择打哪张牌"""
        if self.ui is not None:
            return self.ui.ask_discard(player)
        while True:
            self._show_hand(player)
            self.log("选择要打出的牌 (输入组编号, 如 0/1/2...):")
            ans = self._input("> ")
            try:
                idx = int(ans)
                card = player.pick_card_by_index(idx)
                if card is None:
                    self.log("  编号无效, 请重试!")
                    continue
                return player.discard_by_index(idx)
            except ValueError:
                self.log("  请输入数字编号!")

    # ================= 多局运行 =================
    def run(self):
        self.log("\n" + "=" * 50)
        self.log("        泸州大二 (老八开)")
        self.log("=" * 50)
        self.log(f"共 {self.total_rounds} 局, 你是玩家 {self.human_id}")

        for _ in range(self.total_rounds):
            result = self.play_one_round()
            if result is None:
                # 流局: 轮庄
                self.dealer_index = (self.dealer_index + 1) % 3
            self._print_scores()

        self._print_final_result()

    def _print_scores(self):
        self.log("\n--- 当前积分 ---")
        for p in self.players:
            self.log(f"玩家 {p.player_id}: {p.total_score} 点")

    def _print_final_result(self):
        self.log("\n" + "=" * 50)
        self.log("        最终结果")
        self.log("=" * 50)
        for p in self.players:
            self.log(f"玩家 {p.player_id}: {p.total_score} 点  (胡 {p.win_count} 次)")
        ranked = sorted(self.players, key=lambda p: p.total_score, reverse=True)
        self.log(f"\n🏆 总冠军: 玩家 {ranked[0].player_id} ({ranked[0].total_score} 点)")
        self.log("=" * 50)


# --- 测试代码 ---
if __name__ == "__main__":
    # 修复 Windows 控制台编码
    if _is_windows_console():
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    game = GameCore(human_id=1, total_rounds=1)
    game.run()
