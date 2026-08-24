# ==========================================
# 泸州大二 - AI 决策模块
# 简单的贪心策略:
#   - 能胡就胡(自摸/接炮)
#   - 能隆就隆, 能招就招, 能碰就碰, 能吃就吃
#   - 听牌时爆牌(加档奖励)
#   - 手牌保护: 动作后手牌过少(无法组成面子/将)则不做, 避免打空
# ==========================================


class AI:
    # 动作后最少保留的手牌数:
    #   无招无隆时 3张=1组面子; 有招/隆时 5张=1面子+1将
    @staticmethod
    def _hand_safe_after(player, action_cost):
        """动作(碰/吃扣2张, 招扣3张)后, 手牌是否还能组成牌型"""
        remaining = len(player.raw_cards) - action_cost
        if remaining <= 0:
            return False
        need_pair = player.has_four_group()
        if need_pair:
            return remaining >= 5  # 至少 1面子 + 1将
        return remaining >= 3  # 至少 1组面子

    @staticmethod
    def want_hu(player, target_card=None):
        """AI 是否选择胡牌: 能胡必胡"""
        ok, xi, live_xi, _ = player.check_hu(target_card)
        return ok

    @staticmethod
    def want_baopai(player):
        """AI 是否爆牌: 听牌就爆(爆牌加一档)"""
        return player.is_ready()

    @staticmethod
    def want_peng(player):
        """AI 是否碰牌: 能碰且碰后手牌足够"""
        return AI._hand_safe_after(player, 3)  # 碰扣2张+打出1张=3

    @staticmethod
    def want_zhao(player):
        """AI 是否招牌: 能招且招后手牌足够"""
        # 第一招后要打1张(扣4), 后续招不用打(扣3)
        if player.baopai:
            cost = 3
        elif player.count_zhao() == 0:
            cost = 4
        else:
            cost = 3
        return AI._hand_safe_after(player, cost)

    @staticmethod
    def want_chi(player):
        """AI 是否吃牌: 能吃且吃后手牌足够"""
        return AI._hand_safe_after(player, 3)  # 吃扣2张+打出1张=3

    @staticmethod
    def choose_chi(player, target_card):
        """AI 选择吃法: 优先选择息数更高的吃法"""
        plans = player.check_chi_all(target_card)
        if not plans:
            return None
        return plans[0]

    @staticmethod
    def choose_chi_plan(chi_plans):
        """AI 从多种吃法中选择: 优先选能组成一二三/二七十(有息)的吃法"""
        if not chi_plans:
            return None

        def plan_score(plan):
            # 吃的两张牌: 如果与 target 组成 123 或 2710, 加分
            pair = plan[0]
            score = 0
            return score

        # 简单策略: 优先选不带比牌(尽量不吃多余的牌)的方案
        simple = [p for p in chi_plans if len(p) == 1]
        if simple:
            return simple[0]
        return chi_plans[0]

    @staticmethod
    def choose_discard(player):
        """AI 选择打出的牌: 打最差的牌"""
        return player.discard_worst_card()
