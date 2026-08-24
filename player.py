import rules
import hu_check


class Player:
    def __init__(self, player_id, is_human=False):
        self.player_id = player_id
        self.is_human = is_human
        self.raw_cards = []
        self.hand_matrix = []
        self.public_cards = []  # 明牌: ["碰牌"/"吃牌"/"招牌"/"隆牌"/"比牌", ...]
        self.baopai = False      # 是否爆牌
        self.total_score = 0     # 多局累计积分
        self.win_count = 0       # 累计胡牌次数
        self.passed_chi = set()  # 过吃的牌: (value, is_upper) 集合, 之后不能再吃

    # ================= 基础牌操作 =================
    def receive_cards(self, cards):
        self.raw_cards = cards

    def sort_hand(self):
        card_groups = {}
        for card in self.raw_cards:
            card_key = f"{card.is_upper}_{card.value}"
            if card_key not in card_groups:
                card_groups[card_key] = []
            card_groups[card_key].append(card)
        self.hand_matrix = list(card_groups.values())
        self.hand_matrix.sort(key=lambda col: (col[0].value, col[0].is_upper))
        # 同步重排 raw_cards, 使顺序与 hand_matrix 一致 (UI 按 raw_cards 显示)
        sorted_cards = []
        for col in self.hand_matrix:
            sorted_cards.extend(col)
        self.raw_cards = sorted_cards

    def sort_hand_matrix_only(self):
        """只重排 hand_matrix(手动理牌后同步), 不改变 raw_cards 顺序"""
        card_groups = {}
        for card in self.raw_cards:
            card_key = f"{card.is_upper}_{card.value}"
            if card_key not in card_groups:
                card_groups[card_key] = []
            card_groups[card_key].append(card)
        self.hand_matrix = list(card_groups.values())
        self.hand_matrix.sort(key=lambda col: (col[0].value, col[0].is_upper))

    def add_card(self, new_card):
        self.raw_cards.append(new_card)
        self.sort_hand()

    def discard_worst_card(self):
        """打出废牌(增加防崩溃的空指针安全锁)"""
        if not self.hand_matrix:
            return None

        # 1. 优先打"孤立单张": 与任何搭子都不相关
        single_cards = [col[0] for col in self.hand_matrix if len(col) == 1]
        if single_cards:
            worst = min(single_cards, key=lambda c: self._card_value(c))
            self.raw_cards.remove(worst)
            self.sort_hand()
            return worst

        # 2. 有对子: 看对子是否值得保留(能作将/等碰)
        pair_cols = [col for col in self.hand_matrix if len(col) == 2]
        if pair_cols:
            # 如果已经有4张组(需要将), 保留一对作将
            if self.has_four_group():
                # 找搭子价值最低的对子拆一张
                worst_pair = min(pair_cols, key=lambda col: self._card_value(col[0]))
                card = worst_pair[0]
                self.raw_cards.remove(card)
                self.sort_hand()
                return card
            else:
                # 无4张组: 对子可以作将也可以碰, 先拆搭子价值最低的
                worst_pair = min(pair_cols, key=lambda col: self._card_value(col[0]))
                card = worst_pair[0]
                self.raw_cards.remove(card)
                self.sort_hand()
                return card

        # 3. 有坎(3张): 优先保留(可以做招), 打其他牌
        for column in self.hand_matrix:
            if len(column) == 3:
                # 从其他列找单张或对子打
                for other in self.hand_matrix:
                    if other is not column and len(other) < 3:
                        card = other[0]
                        self.raw_cards.remove(card)
                        self.sort_hand()
                        return card
                # 全是坎: 打搭子价值最低的坎
                worst_col = min(self.hand_matrix, key=lambda col: self._card_value(col[0]))
                card = worst_col[0]
                self.raw_cards.remove(card)
                self.sort_hand()
                return card

        # 4. 兜底
        worst_card = self.hand_matrix[0][0]
        self.raw_cards.remove(worst_card)
        self.sort_hand()
        return worst_card

    def _card_value(self, card):
        """
        评估一张牌的"搭子价值"(越高越值得保留):
          - 能否与手中其他牌组成顺子/二七十/大小搭
          - 红字牌价值更高(红字加成)
          - 孤张价值低(应打出)
        """
        v = card.value
        u = card.is_upper
        value = 0

        # 检查顺子搭子: 手中有相邻牌?
        for dv in (-1, 1, 2):
            nv = v + dv
            if 1 <= nv <= 10:
                if any(c.value == nv and c.is_upper == u for c in self.raw_cards):
                    value += 2
        # 二七十搭子
        if v in (2, 7, 10):
            others = [x for x in (2, 7, 10) if x != v]
            if any(any(c.value == o and c.is_upper == u for c in self.raw_cards) for o in others):
                value += 2
        # 大小搭: 手中有反大小写的同值牌
        if any(c.value == v and c.is_upper != u for c in self.raw_cards):
            value += 1
        # 红字加成价值
        if v in (2, 7, 10):
            value += 1
        # 越中间的牌搭子越多, 价值略高
        if 4 <= v <= 7:
            value += 1
        # 孤张(完全没有搭子)价值最低
        return value

    def remove_card(self, card):
        """按对象移除一张牌"""
        self.raw_cards.remove(card)
        self.sort_hand()

    # ================= 招/隆计数 =================
    def count_zhao(self):
        """明牌中招牌(4张组)的数量"""
        return sum(1 for g in self.public_cards if g[0] == "招牌")

    def count_long(self):
        """明牌中隆牌(4张组)的数量"""
        return sum(1 for g in self.public_cards if g[0] == "隆牌")

    def has_four_group(self):
        """是否有招或隆(4张组) —— 决定胡牌是否需要将"""
        return self.count_zhao() > 0 or self.count_long() > 0

    # ================= 胡牌判定 =================
    def check_hu(self, target_card=None):
        """
        胡牌判定:
          target_card=None -> 自摸/天胡(当前手牌直接拆)
          target_card=牌  -> 接炮(打出的牌可以:
                              a. 与手牌3张凑成新招牌(4张组, 需要对子)
                              b. 直接加入手牌一起拆(碰/吃的情况)
                              )
        返回: (能否胡, 总息数, 活息, 拆牌方案)
        """
        if target_card is None:
            # 自摸胡: 手里4张同的牌必须作为隆牌(虚拟扣下), 剩余牌再拆
            cards = list(self.raw_cards)
            from collections import Counter
            cnt = Counter((c.value, c.is_upper) for c in cards)

            # 虚拟隆牌: 找出所有4张组
            virtual_dead_xi = 0
            remaining = []
            long_keys = set()
            for (v, u), n in cnt.items():
                if n == 4:
                    long_keys.add((v, u))
                    is_red = v in [2, 7, 10]
                    virtual_dead_xi += rules.SAME_CARDS_SCORE[(u, is_red)][3]  # 隆的息
            for c in cards:
                if (c.value, c.is_upper) in long_keys:
                    continue
                remaining.append(c)

            need_pair = self.has_four_group() or bool(long_keys)
            ok, live_xi = hu_check.best_live_xi_split(remaining, need_pair)
            if not ok:
                return False, 0, 0, None
            dead_xi = self.calculate_dead_xi() + virtual_dead_xi
            total_xi = dead_xi + live_xi
            return total_xi >= rules.MIN_HU_XI, total_xi, live_xi, None

        # ---- 接炮胡 ----
        # 尝试方案A: 打出牌与手牌3张凑成新招牌(4张组)
        if self.check_zhao(target_card):
            temp_cards = list(self.raw_cards)
            # 移除3张与target相同的牌(作为新招牌)
            removed = 0
            remaining = []
            for c in temp_cards:
                if removed < 3 and c.value == target_card.value and c.is_upper == target_card.is_upper:
                    removed += 1
                else:
                    remaining.append(c)
            need_pair = self.has_four_group() or True  # 有招牌/隆牌就需要将
            ok, live_xi = hu_check.best_live_xi_split(remaining, need_pair)
            if ok:
                dead_xi = self.calculate_dead_xi()
                # 新招牌的息数
                sample = target_card
                dead_xi += rules.SAME_CARDS_SCORE[(sample.is_upper, sample.value in [2, 7, 10])][2]
                total_xi = dead_xi + live_xi
                if total_xi >= rules.MIN_HU_XI:
                    return True, total_xi, live_xi, None

        # 尝试方案B: 打出牌直接加入手牌一起拆
        cards = list(self.raw_cards)
        cards.append(target_card)
        need_pair = self.has_four_group()
        ok, live_xi = hu_check.best_live_xi_split(cards, need_pair)
        if not ok:
            return False, 0, 0, None
        dead_xi = self.calculate_dead_xi()
        total_xi = dead_xi + live_xi
        return total_xi >= rules.MIN_HU_XI, total_xi, live_xi, None

    def is_ready(self):
        """听牌检测: 差一张就能胡"""
        return hu_check.is_ready(self.raw_cards, self.public_cards)

    # ================= 息数计算 =================
    def calculate_dead_xi(self):
        """死息 = 明牌(吃/碰/招/隆/比牌)的息数之和(不含手牌)"""
        total_xi = 0
        for group in self.public_cards:
            action_type = group[0]
            cards = group[1:]
            sample_c = cards[0]
            is_upper = sample_c.is_upper
            is_red = sample_c.value in [2, 7, 10]

            if action_type in ["吃牌", "比牌"]:
                vals = sorted([c.value for c in cards])
                all_same_case = all(c.is_upper == is_upper for c in cards)
                if all_same_case:
                    if vals == [1, 2, 3]:
                        total_xi += rules.SEQUENCE_SCORE["big_123"] if is_upper else rules.SEQUENCE_SCORE["small_123"]
                    elif set(vals) == {2, 7, 10}:
                        total_xi += rules.SEQUENCE_SCORE["big_2710"] if is_upper else rules.SEQUENCE_SCORE["small_2710"]
            elif action_type in ["碰牌", "招牌", "隆牌"]:
                idx_map = {"碰牌": 0, "招牌": 2, "隆牌": 3}
                idx = idx_map[action_type]
                total_xi += rules.SAME_CARDS_SCORE[(is_upper, is_red)][idx]
        return total_xi

    def calculate_current_xi(self):
        """当前总息 = 死息(明牌) + 手牌中坎的息(保守估算)"""
        total_xi = self.calculate_dead_xi()
        for column in self.hand_matrix:
            if len(column) == 3:
                sample_c = column[0]
                is_upper = sample_c.is_upper
                is_red = sample_c.value in [2, 7, 10]
                total_xi += rules.SAME_CARDS_SCORE[(is_upper, is_red)][1]
        return total_xi

    # ================= 红字统计 =================
    def count_red_all(self, target_card=None):
        """胡牌时全部牌(明牌+手牌[+接炮牌])中的红字数"""
        all_cards = list(self.raw_cards)
        if target_card is not None:
            all_cards.append(target_card)
        for group in self.public_cards:
            all_cards.extend(group[1:])
        return rules.count_red_cards(all_cards)

    # ================= 碰牌 =================
    def check_peng(self, target_card):
        target_key = f"{target_card.is_upper}_{target_card.value}"
        for column in self.hand_matrix:
            if len(column) >= 2:
                col_key = f"{column[0].is_upper}_{column[0].value}"
                if col_key == target_key:
                    return True
        return False

    def action_peng(self, target_card):
        """
        执行碰牌:
          - 接炮碰: 手牌中拿2张 + 别人打出的1张
          - 自碰:   手牌中摸的1张 + 原有2张 (target 也在手牌中, 共3张)
        """
        same = [c for c in self.raw_cards
                if c.value == target_card.value and c.is_upper == target_card.is_upper]
        if len(same) >= 3:
            # 自碰: 手牌中已经有3张(含摸的target), 直接全拿
            used = same[:3]
        else:
            # 接炮碰: 手牌拿2张 + target
            used = same[:2] + [target_card]
        for c in used:
            if c in self.raw_cards:
                self.raw_cards.remove(c)
        self.public_cards.append(["碰牌"] + used)
        self.sort_hand()
        group_str = [str(c) for c in used]
        print(f"    ✨ 动作完成: 玩家 {self.player_id} 将 [{', '.join(group_str)}] 摆在了桌面上!")

    # ================= 隆牌(开局/摸牌凑4张) =================
    def action_long(self):
        """开局动作: 扫描手牌, 4张一样直接扣下作为隆牌"""
        long_found = False
        for column in list(self.hand_matrix):
            if len(column) == 4:
                extracted_cards = [column.pop(0) for _ in range(4)]
                for c in extracted_cards:
                    self.raw_cards.remove(c)
                self.public_cards.append(["隆牌"] + extracted_cards)
                long_found = True
                group_str = [str(c) for c in extracted_cards]
                print(f"    🀄 [上电自检] 玩家 {self.player_id} 开局天降隆牌, 暗扣了: [{', '.join(group_str)}]")
        if long_found:
            self.sort_hand()

    def check_self_long(self):
        """检测能否自隆(手里已有4张一样的)"""
        for column in self.hand_matrix:
            if len(column) == 4:
                return True
        return False

    def check_self_long_with(self, new_card):
        """摸牌后自隆检测: 手牌里已有3张与摸到的牌一样的(凑成4张)"""
        return self.check_zhao(new_card)

    def action_self_long_with(self, new_card):
        """
        摸牌后自隆: 摸到的牌(不进手牌) + 手牌3张 = 4张扣下
        注意: new_card 不在手牌中, 只有手牌里的3张被移除
        """
        same = [c for c in self.raw_cards
                if c.value == new_card.value and c.is_upper == new_card.is_upper]
        used = same[:3] + [new_card]
        for c in same[:3]:
            if c in self.raw_cards:
                self.raw_cards.remove(c)
        self.public_cards.append(["隆牌"] + used)
        self.sort_hand()
        group_str = [str(c) for c in used]
        print(f"    🀄 玩家 {self.player_id} 摸到第4张, 自隆! [{', '.join(group_str)}] 暗扣")

    def action_self_long(self):
        """自隆: 摸到第4张, 4张一起扣下(不用打牌)"""
        for column in list(self.hand_matrix):
            if len(column) == 4:
                extracted_cards = [column.pop(0) for _ in range(4)]
                for c in extracted_cards:
                    self.raw_cards.remove(c)
                self.public_cards.append(["隆牌"] + extracted_cards)
                group_str = [str(c) for c in extracted_cards]
                print(f"    🀄 玩家 {self.player_id} 摸到第4张, 自隆! [{', '.join(group_str)}] 暗扣")
                self.sort_hand()
                return True
        return False

    # ================= 招牌(招) =================
    def check_zhao(self, target_card):
        """能否招: 手里刚好有3张与目标牌完全一样的牌"""
        target_key = f"{target_card.is_upper}_{target_card.value}"
        for column in self.hand_matrix:
            if len(column) == 3:
                col_key = f"{column[0].is_upper}_{column[0].value}"
                if col_key == target_key:
                    return True
        return False

    def action_zhao(self, target_card):
        """
        执行招牌: 手牌中3张(坎) + 打出的第4张 = 4张明牌
        注: 招牌只发生在"接别人打出的第4张"时, target 不在手牌中
        """
        same = [c for c in self.raw_cards
                if c.value == target_card.value and c.is_upper == target_card.is_upper]
        used = same[:3] + [target_card]
        for c in same[:3]:
            if c in self.raw_cards:
                self.raw_cards.remove(c)
        self.public_cards.append(["招牌"] + used)
        self.sort_hand()
        group_str = [str(c) for c in used]
        print(f"    🌪️ 玩家 {self.player_id} 霸气招牌: 将 [{', '.join(group_str)}] 收入囊中!")

    def should_discard_after_zhao(self):
        """
        招牌后是否需要打一张牌:
          - 第一招必打一张
          - 第二招及以后不用打
          - 爆牌后: 连第一招都不用打
        """
        if self.baopai:
            return False
        return self.count_zhao() == 1  # 刚招完(第1个招)要打牌

    # ================= 吃牌 =================
    def add_passed_chi(self, target_card):
        """记录过吃的牌: 玩家曾经可以吃但没吃, 之后这张牌不能再吃"""
        self.passed_chi.add((target_card.value, target_card.is_upper))

    def is_chi_passed(self, target_card):
        """这张牌是否已经'过吃'过了 (不能再吃, 但可以胡)"""
        return (target_card.value, target_card.is_upper) in self.passed_chi

    def check_chi_all(self, target_card):
        """返回所有合法的吃牌方案(含比牌), 每个方案 = [吃的两张, (比牌三张)?]
        注意: 过吃的牌不能再吃 (除非胡)
        规则: 一坎(3张完全相同的牌)不能拆开去组成吃牌"""
        # 过牌检查: 这张牌已经过吃过了 → 不能再吃
        if self.is_chi_passed(target_card):
            return []

        flat_hand = [card for column in self.hand_matrix for card in column]

        # 找出所有"坎"(3张完全相同)的牌, 这些牌不能拆开用于吃
        kan_cards = []
        for column in self.hand_matrix:
            if len(column) == 3:
                kan_cards.extend(column)

        def get_chi_pairs(hand_list, t_card, banned_ids):
            pairs = []
            v = t_card.value
            u = t_card.is_upper

            def find_c(val, is_up):
                # 排除被禁用的成坎牌
                return [c for c in hand_list
                        if c.value == val and c.is_upper == is_up and id(c) not in banned_ids]

            # 模式 1: 顺子
            patterns = [(v + 1, v + 2), (v - 1, v + 1), (v - 1, v - 2)]
            for p1, p2 in patterns:
                c1 = find_c(p1, u)
                c2 = find_c(p2, u)
                if c1 and c2:
                    pairs.append([c1[0], c2[0]])

            # 模式 2: 二七十
            if v in [2, 7, 10]:
                needed = [2, 7, 10]
                needed.remove(v)
                c1 = find_c(needed[0], u)
                c2 = find_c(needed[1], u)
                if c1 and c2:
                    pairs.append([c1[0], c2[0]])

            # 模式 3: 大小搭
            opp_u = not u
            opp_cards = find_c(v, opp_u)
            same_cards = find_c(v, u)
            if len(opp_cards) >= 2:
                pairs.append([opp_cards[0], opp_cards[1]])
            if len(same_cards) >= 1 and len(opp_cards) >= 1:
                pairs.append([same_cards[0], opp_cards[0]])
            return pairs

        # 成坎牌的 id 集合(禁用于吃)
        kan_ids = set(id(c) for c in kan_cards)

        possible_chi_pairs = get_chi_pairs(flat_hand, target_card, kan_ids)
        valid_plans = []

        for pair in possible_chi_pairs:
            temp_hand = flat_hand.copy()
            temp_hand.remove(pair[0])
            temp_hand.remove(pair[1])

            leftovers = [c for c in temp_hand if c.value == target_card.value and c.is_upper == target_card.is_upper]

            if not leftovers:
                valid_plans.append([pair])
            else:
                t_hand = leftovers[0]
                temp_hand_for_bi = temp_hand.copy()
                temp_hand_for_bi.remove(t_hand)

                bi_pairs = get_chi_pairs(temp_hand_for_bi, t_hand, kan_ids)
                if bi_pairs:
                    bi_pair = bi_pairs[0]
                    valid_plans.append([pair, [t_hand, bi_pair[0], bi_pair[1]]])

        return valid_plans

    def check_chi(self, target_card):
        """吃牌检测: 返回第一种合法吃法(或 None)"""
        plans = self.check_chi_all(target_card)
        return plans[0] if plans else None

    def action_chi(self, target_card, grouped_used_cards):
        """执行吃牌与联动比牌"""
        chi_cards = grouped_used_cards[0]
        for c in chi_cards:
            self.raw_cards.remove(c)
        chi_group = chi_cards + [target_card]
        self.public_cards.append(["吃牌"] + chi_group)

        group_str = [str(c) for c in chi_group]
        print(f"    🥢 [吃牌操作] 玩家 {self.player_id} 吃掉了 [{', '.join(group_str)}]")

        if len(grouped_used_cards) > 1:
            bi_cards = grouped_used_cards[1]
            for c in bi_cards:
                self.raw_cards.remove(c)
            self.public_cards.append(["比牌"] + bi_cards)

            bi_str = [str(c) for c in bi_cards]
            print(f"    ⚖️ [强制比牌] 玩家 {self.player_id} 触发连带法则, 强制亮出比牌 [{', '.join(bi_str)}]")

        self.sort_hand()

    # ================= 显示辅助 =================
    def hand_display(self):
        """按矩阵显示手牌(带编号)"""
        lines = []
        for i, column in enumerate(self.hand_matrix):
            col_str = [str(c) for c in column]
            lines.append(f"  [{i}]{' '.join(col_str)}")
        return "\n".join(lines)

    def hand_size(self):
        return len(self.raw_cards)

    def pick_card_by_index(self, group_index, card_index=0):
        """按矩阵索引取牌(用于人类玩家选牌)"""
        if 0 <= group_index < len(self.hand_matrix):
            col = self.hand_matrix[group_index]
            if 0 <= card_index < len(col):
                return col[card_index]
        return None

    def discard_by_index(self, group_index, card_index=0):
        """人类玩家: 按索引打出牌"""
        card = self.pick_card_by_index(group_index, card_index)
        if card is None:
            return None
        self.raw_cards.remove(card)
        self.sort_hand()
        return card

    def reset_round(self):
        """每局开始前重置"""
        self.raw_cards = []
        self.hand_matrix = []
        self.public_cards = []
        self.baopai = False
        self.passed_chi = set()


# --- 测试代码 ---
if __name__ == "__main__":
    from card import generate_deck
    import random

    deck = generate_deck()
    random.shuffle(deck)
    test_cards = deck[0:20]

    p1 = Player(player_id=1, is_human=True)
    p1.receive_cards(test_cards)
    p1.sort_hand()
    print("玩家1 整理后的手牌:")
    print(p1.hand_display())
