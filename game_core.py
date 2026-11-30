# ==========================================
# 泸州大二(老八开) - 游戏核心引擎
# ==========================================
# 支持: 1人类玩家 + 2 AI
# 规则要点(按玩家确认的泸州本地打法):
#   - 一般 21 张胡牌; 两招牌 22 张, 三招牌 23 张
#   - 天胡: 庄家摸底牌第一张就胡 (档位+1)
#   - 爆牌: 听牌时可爆, 只能胡/招, 档位+1 (最高5档)
#   - 第一招必打一张, 第二招及以后不用打(开局已有隆时招也不用打); 爆牌后招都不用打
#   - 隆牌: 仅开局起手四张暗扣为隆; 第2隆补1张, 第3隆补2张; 局中手牌成坎摸到或接打第4张均为招
#   - 红字加成: 红字数 ∈ {1,3,4,5} 或 ≥10 加一档
#   - 结算: 两家各付档位点数, 胡牌者收两家; 胡牌者当庄
#   - 能碰/招必须碰/招 (强制, 不能选择不做)
#   - 摸到的牌不进手牌: 碰/招/吃用掉, 否则直接丢掉
# ==========================================

import random
import sys

from card import generate_deck
from player import Player
from ai import AI, AI_PERSONALITIES, PublicState, resolve_personality
import rules


def _is_windows_console():
    return sys.platform.startswith("win")


class GameCore:
    def __init__(self, human_id=1, total_rounds=1, ui=None, ai_strategies=None, ai_personalities=None):
        self.human_id = human_id
        self.total_rounds = total_rounds
        self.players = [Player(1, is_human=(human_id == 1)),
                        Player(2, is_human=(human_id == 2)),
                        Player(3, is_human=(human_id == 3))]
        self.dealer_index = 0  # 庄家下标
        self.round_no = 0
        self.deck = []
        self.bottom_cards = []
        self.discard_piles = {p.player_id: [] for p in self.players}
        self.round_log = []
        self._last_winner = None
        self.ui = ui  # GUI 界面对象(可选); None 表示 CLI 终端模式
        self._log_handler = None  # 日志回调(可选)
        self.ai_strategies = dict(ai_strategies or {})  # 各座位 counting/legacy，用于自动对战比较
        if any(strategy not in ("counting", "legacy") for strategy in self.ai_strategies.values()):
            raise ValueError("未知 AI 策略")
        self.ai_personalities = {}
        for seat, profile in (ai_personalities or {}).items():
            self.ai_personalities[seat] = resolve_personality(profile).key

    def get_ai_personality(self, player_id):
        """返回指定座位的离线 AI 性格配置（默认均衡国手）。"""
        return resolve_personality(self.ai_personalities.get(player_id, "balanced"))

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
        self.discard_piles = {p.player_id: [] for p in self.players}
        self._present_action("new_round")

        self.log(f"\n{'='*50}")
        self.log(f"   第 {self.round_no} 局 开始  (庄家: 玩家 {self.dealer_index + 1})")
        ai_tags = [
            f"玩家{p.player_id}[{self.get_ai_personality(p.player_id).name}]"
            for p in self.players if not p.is_human
        ]
        if ai_tags:
            self.log("   对手牌风: " + " · ".join(ai_tags))
        self.log(f"{'='*50}")

        for p in self.players:
            p.sort_hand()
            p.action_long()  # 开局天隆检测
            # 开局多隆补牌: 第2隆补1张, 第3隆补2张 (补牌后若再凑成4张继续扣隆补牌)
            supplemented = 0
            while True:
                need = max(0, p.count_long() - 1) - supplemented
                if need <= 0:
                    break
                taken = self.take_from_bottom(need)
                if not taken:
                    break
                for c in taken:
                    p.add_card(c)
                supplemented += len(taken)
                self.log(f"  🎴 玩家 {p.player_id} 开局 {p.count_long()} 隆, 从底牌补 {len(taken)} 张: {', '.join(str(c) for c in taken)}")
                if not p.action_long():
                    break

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
            self._present_action("draw", player, new_card)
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

        # 第一张底牌也使用完整优先级；庄家先享有天胡机会。
        result = self._handle_drawn_card(dealer, first_card, self.dealer_index, tianhu=True)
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
                        self._present_action("baopai", p)
                else:
                    if AI.want_baopai(p, self._ai_public_state(p),
                                      personality=self.get_ai_personality(p.player_id)):
                        p.baopai = True
                        self.log(f"  💣 AI 玩家 {p.player_id} 爆牌! 档位+1!")
                        self._present_action("baopai", p)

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

            # 2. 统一处理：自己胡 → 别人胡 → 碰/招 → 自己吃 → 下家吃。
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
    def _handle_drawn_card(self, player, drawn_card, current_index, tianhu=False):
        """
        处理摸到的牌(摸的牌不进手牌, 不能收进手中):
          1. 摸牌者胡牌（庄家第一张可天胡）
          2. 其他玩家胡牌 / 招 / 碰
          3. 摸牌者自己招牌（手里有坎摸到第4张是招不是隆；第一招必打一张，二招及以后或爆牌不用打）或自碰
          4. 摸牌者吃牌
          5. 摸牌者放过后，只允许其下家吃牌
        爆牌玩家只参与胡/招，不能吃或碰。
        返回:
          - "win": 有人胡牌
          - None: 二招及以后/爆牌自招不用打牌，轮到下家
          - (牌或None, 下家下标或None): 本次处理结果，外部中断已处理
        """
        # ---------- 1. 摸牌者先胡 ----------
        if player.check_hu(drawn_card)[0]:
            accepted = tianhu or (self._ask_hu_self(player) if player.is_human else AI.want_hu(player, drawn_card))
            if accepted:
                self._settle_win(player, drawn_card, tianhu=tianhu)
                self._last_winner = player.player_id
                return "win"

        # ---------- 2/3. 别人胡、招、碰，必须在自己吃牌之前判断 ----------
        priority_result = self._check_priority_interrupt(drawn_card, current_index)
        if priority_result == "win":
            return "win"
        if priority_result is not None:
            return None, priority_result

        # ---------- 3. 摸牌者自己招牌(强制! 手里有坎摸到第4张是招不是隆; 爆牌玩家也可以招) ----------
        if player.check_zhao(drawn_card):
            player.action_zhao(drawn_card)
            self._present_action("zhao", player, drawn_card)
            if player.should_discard_after_zhao():
                d = self._do_discard(player)  # 第一招必打一张(人类自选/AI自动)
                if d:
                    self.log(f"<- 玩家 {player.player_id} 招牌后打出: {d}")
                    sub = self._broadcast_interrupt(d, current_index)
                    if sub == "win":
                        return "win"
                    return d, sub
                if self._check_full_ming_hu(player, "招牌"):
                    return "win"
                return d, None
            else:
                if not player.baopai:
                    self.log(f"  (玩家 {player.player_id} 已有{player.count_zhao() + player.count_long()}组四张, 本次招牌不用打牌)")
                if self._check_full_ming_hu(player, "招牌"):
                    return "win"
                return None

        if not player.baopai and player.check_peng(drawn_card):
            player.action_peng(drawn_card)  # 摸的牌 + 手牌2张 = 碰
            self._present_action("peng", player, drawn_card)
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

        # ---------- 4. 自吃(可选，爆牌后不进入吃牌检测) ----------
        chi_plans = [] if player.baopai else player.check_chi_all(drawn_card)
        if chi_plans:
            if player.is_human:
                chosen_plan = self._ask_chi_plan(player, drawn_card, chi_plans, source="自摸")
            else:
                chosen_plan = self._choose_ai_chi(player, drawn_card, chi_plans)

            if chosen_plan is not None:
                player.action_chi(drawn_card, chosen_plan)
                self._present_action("chi", player, drawn_card)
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
                self._present_action("pass", player, drawn_card)
                self.log(f"<- 玩家 {player.player_id} 丢掉摸的牌: {drawn_card}")
                sub = self._broadcast_interrupt(drawn_card, current_index, check_priority=False)
                if sub == "win":
                    return "win"
                return drawn_card, sub

        # ---------- 5. 胡/招/碰已检查过，只检查下家吃，避免重复询问同一张牌 ----------
        self.log(f"<- 玩家 {player.player_id} 丢掉摸的牌: {drawn_card}")
        sub = self._broadcast_interrupt(drawn_card, current_index, check_priority=False)
        if sub == "win":
            return "win"
        return drawn_card, sub

    # ================= 打牌 =================
    def _choose_ai_chi(self, player, target_card, chi_plans):
        """AI 吃牌决策: counting 策略使用数牌与性格评估，legacy 沿用原策略。"""
        if self.ai_strategies.get(player.player_id, "counting") == "legacy":
            if AI.want_chi(player):
                return AI.choose_chi_plan(chi_plans, target_card)
            return None
        return AI.choose_chi_with_state(
            player,
            target_card,
            chi_plans,
            self._ai_public_state(player, visible_card=target_card),
            personality=self.get_ai_personality(player.player_id),
        )

    def _do_discard(self, player):
        if not player.raw_cards:
            return None  # 由调用方按全明牌情形处理，手牌为空时不能等待点击
        if player.is_human:
            return self._ask_discard(player)
        if self.ai_strategies.get(player.player_id, "counting") == "legacy":
            return player.discard_worst_card()
        return AI.choose_discard(
            player,
            self._ai_public_state(player),
            personality=self.get_ai_personality(player.player_id),
        )

    def _ai_public_state(self, player, *, visible_card=None):
        """只汇总自己的手牌和已公开的牌，不读取对手手牌或底牌顺序。"""
        visible = list(player.raw_cards)
        visible.extend(card for current in self.players for group in current.public_cards for card in group[1:])
        visible.extend(card for pile in self.discard_piles.values() for card in pile)
        if visible_card is not None:
            visible.append(visible_card)
        return PublicState.from_cards(visible, bottom_count=len(self.bottom_cards))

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
                self.log(f"⚠️ 玩家 {player.player_id} {action_name}后手牌为空且无法胡牌, 本局按流局终止!")
                self._last_winner = None
            return True
        return False

    # ================= 外部中断广播 =================
    def _check_priority_interrupt(self, discarded, current_index, depth=0):
        """检查其他玩家的胡/招/碰，供底牌与实际出牌共用；不检查吃牌。"""
        if depth > 10:  # 防止无限连锁
            return None

        # 优先级0: 接炮胡 (可选，按座次下家优先)
        for offset in (1, 2):
            i = (current_index + offset) % 3
            other = self.players[i]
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

        # 优先级1: 招牌 (强制! 能招必须招; 爆牌玩家也可以招; 按座次下家优先)
        for offset in (1, 2):
            i = (current_index + offset) % 3
            other = self.players[i]
            if other.check_zhao(discarded):
                other.action_zhao(discarded)
                self._present_action("zhao", other, discarded)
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

        # 优先级2: 碰牌 (强制! 能碰必须碰; 爆牌玩家不能碰; 按座次下家优先)
        for offset in (1, 2):
            i = (current_index + offset) % 3
            other = self.players[i]
            if other.baopai:
                continue  # 爆牌后不能碰
            if other.check_peng(discarded):
                other.action_peng(discarded)
                self._present_action("peng", other, discarded)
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

        return None

    def _broadcast_interrupt(self, discarded, current_index, depth=0, check_priority=True):
        """实际出牌后的胡 > 招 > 碰 > 下家吃；底牌已检查高优先级时不重复询问。"""
        # 包含从手牌打出、未吃而直接丢掉的底牌；即使随后被别人收走也记过吃。
        self.players[current_index].add_passed_chi(discarded)
        if depth > 10:
            self._record_discard(discarded, self.players[current_index])
            return None
        self._present_action("discard", self.players[current_index], discarded)
        if check_priority:
            result = self._check_priority_interrupt(discarded, current_index, depth)
            if result is not None:
                return result

        # 下家吃牌 (可选; 爆牌玩家不能吃)
        next_index = (current_index + 1) % 3
        next_player = self.players[next_index]
        if next_player.baopai:
            self._record_discard(discarded, self.players[current_index])
            return None  # 爆牌后不能吃
        chi_plans = next_player.check_chi_all(discarded)
        if chi_plans:
            if next_player.is_human:
                chosen_plan = self._ask_chi_plan(next_player, discarded, chi_plans, source="接炮")
            else:
                chosen_plan = self._choose_ai_chi(next_player, discarded, chi_plans)

            if chosen_plan is not None:
                next_player.action_chi(discarded, chosen_plan)
                self._present_action("chi", next_player, discarded)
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
                self._present_action("pass", next_player, discarded)
                self.log(f"  🚫 玩家 {next_player.player_id} 过吃 {discarded}, 之后不能再吃!")

        # 高优先级动作没有收走这张牌，且下家没有吃：无合法吃法也算过吃。
        next_player.add_passed_chi(discarded)
        self._record_discard(discarded, self.players[current_index])
        return None

    def _record_discard(self, card, player):
        """所有响应结束后才入废牌区；被吃/碰/招/胡的牌不计入。"""
        if card is None or any(card is existing for pile in self.discard_piles.values() for existing in pile):
            return
        self.discard_piles[player.player_id].append(card)
        self._present_action("discard_done", player, card)

    # ================= 结算 =================
    def _settle_win(self, winner, target_card, tianhu):
        """胡牌结算"""
        scoring = winner.get_hu_scoring(target_card, tianhu=tianhu)
        xi, live_xi = scoring["xi"], scoring["live_xi"]
        red_count = winner.count_red_all(target_card)
        tier = scoring["tier"]
        points = rules.TIER_TO_POINTS[tier]
        bonuses = []
        if rules.get_red_bonus(red_count):
            bonuses.append("红字 +1档")
        if winner.baopai:
            bonuses.append("爆牌 +1档")
        if tianhu:
            bonuses.append("天胡 +1档")
        if scoring["no_kan_zhao_long"]:
            bonuses.append("无坎、招、隆 +1档")
        if scoring["all_have_xi"]:
            bonuses.append("每组有胡子 +1档")

        winner.total_score += points * 2
        for p in self.players:
            if p.player_id != winner.player_id:
                p.total_score -= points

        winner.win_count += 1
        self._present_action("hu", winner, target_card)

        hu_type = "天胡" if tianhu else ("自摸" if target_card is None else "接炮")
        self.log("\n" + "=" * 50)
        self.log(f"  🎉 玩家 {winner.player_id} {hu_type} 胡牌!!!")
        self.log(f"  - 总息数: {xi}  (死息 {xi - live_xi} + 活息 {live_xi})")
        self.log(f"  - 红字数: {red_count}" + ("  (红字加成+1档)" if rules.get_red_bonus(red_count) else ""))
        if winner.baopai:
            self.log(f"  - 💣 爆牌加成 +1档")
        if tianhu:
            self.log(f"  - 🌟 天胡加成 +1档")
        if scoring["no_kan_zhao_long"]:
            self.log("  - 无坎、招、隆加成 +1档")
        if scoring["all_have_xi"]:
            self.log("  - 每组有胡子加成 +1档（招/隆所需对子例外）")
        self.log(f"  - 最终档次: {tier} 档  →  每家付 {points} 点")
        self.log("=" * 50)

        self.round_log.append({
            "round": self.round_no,
            "winner": winner.player_id,
            "hu_type": hu_type,
            "xi": xi,
            "dead_xi": xi - live_xi,
            "live_xi": live_xi,
            "red_count": red_count,
            "tier": tier,
            "points": points,
            "bonuses": bonuses,
            "winning_card": target_card,
            "groups": [{"kind": g["kind"], "xi": g["xi"], "cards": list(g["cards"])}
                       for g in scoring["groups"]],
        })

        # 胡牌者当庄
        self.dealer_index = winner.player_id - 1

    # ================= 人类交互 =================
    def _present_action(self, action, player=None, card=None):
        """通知图形界面展示动作；不参与规则判断或 AI 决策。"""
        if self.ui is not None:
            handler = getattr(self.ui, "show_game_event", None)
            if handler is not None:
                handler(action, player, card)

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
            previous_scores = {p.player_id: p.total_score for p in self.players}
            result = self.play_one_round()
            if result is None:
                # 流局: 轮庄
                self.dealer_index = (self.dealer_index + 1) % 3
            self._log_showdown()
            self._print_scores()
            if self.ui is not None:
                show_summary = getattr(self.ui, "show_round_summary", None)
                if show_summary is not None:
                    settlement = self.round_log[-1] if self.round_log and self.round_log[-1]["round"] == self.round_no else None
                    show_summary({
                        "round": self.round_no,
                        "total_rounds": self.total_rounds,
                        "winner": result,
                        "settlement": dict(settlement) if settlement is not None else None,
                        "next_dealer": self.dealer_index + 1,
                        "is_final": self.round_no >= self.total_rounds,
                        "remaining_bottom": list(self.bottom_cards),
                        "hands": {p.player_id: list(p.raw_cards) for p in self.players},
                        "publics": {p.player_id: [list(g) for g in p.public_cards] for p in self.players},
                        "scores": [{"player_id": p.player_id, "is_human": p.is_human,
                                    "personality_badge": "" if p.is_human else self.get_ai_personality(p.player_id).badge,
                                    "round_score": p.total_score - previous_scores[p.player_id],
                                    "total_score": p.total_score, "win_count": p.win_count}
                                   for p in self.players],
                    })

        self._print_final_result()

    def _log_showdown(self):
        """每局结束亮出所有玩家手牌与剩余底牌，便于核对牌局。"""
        self.log("\n--- 局末全员亮牌 ---")
        for p in self.players:
            pub = " ".join(f"{g[0]}[{''.join(c.char for c in g[1:])}]" for g in p.public_cards) or "无"
            hand = " ".join(c.char for c in p.raw_cards) or "(空)"
            self.log(f"玩家 {p.player_id} | 明牌: {pub} | 暗牌({len(p.raw_cards)}张): {hand}")
        rem = " ".join(c.char for c in self.bottom_cards) or "(空)"
        self.log(f"剩余底牌({len(self.bottom_cards)}张): {rem}")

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
