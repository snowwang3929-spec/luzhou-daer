# ==========================================
# 泸州大二 - AI 决策模块
# 数牌与出牌评分策略:
#   - 能胡就胡(自摸/接炮)
#   - 能隆就隆, 能招就招, 能碰就碰, 能吃就吃
#   - 听牌时爆牌(加档奖励)
#   - 手牌保护: 动作后手牌过少(无法组成面子/将)则不做, 避免打空
# ==========================================

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from card import Card
import rules


def _face_index(card):
    return (card.value - 1) * 2 + int(card.is_upper)


@dataclass(frozen=True)
class PublicState:
    """只包含可见牌数量与公开的底牌张数，未见牌可能在对手手中。"""
    visible_counts: tuple
    bottom_count: int

    @classmethod
    def from_cards(cls, visible_cards, bottom_count=20):
        counts = [0] * 20
        seen = set()
        for card in visible_cards:
            if id(card) not in seen:
                seen.add(id(card))
                counts[_face_index(card)] += 1
        return cls(tuple(counts), bottom_count)

    def unseen(self, value, is_upper):
        return max(0, 4 - self.visible_counts[(value - 1) * 2 + int(is_upper)])


@lru_cache(maxsize=1)
def _meld_patterns():
    patterns = []
    for value in range(1, 11):
        for upper in (False, True):
            index = (value - 1) * 2 + int(upper)
            patterns.append(("坎", (index,) * 3,
                             rules.SAME_CARDS_SCORE[(upper, value in (2, 7, 10))][1]))
        lower, upper = (value - 1) * 2, (value - 1) * 2 + 1
        patterns.extend((("大小搭", (lower, lower, upper), 0),
                         ("大小搭", (lower, upper, upper), 0)))
    for upper in (False, True):
        for start in range(1, 9):
            faces = tuple((value - 1) * 2 + int(upper) for value in range(start, start + 3))
            xi = rules.SEQUENCE_SCORE["big_123" if upper else "small_123"] if start == 1 else 0
            patterns.append(("顺子", faces, xi))
        faces = tuple((value - 1) * 2 + int(upper) for value in (2, 7, 10))
        patterns.append(("二七十", faces, rules.SEQUENCE_SCORE["big_2710" if upper else "small_2710"]))
    return tuple(patterns)


@dataclass(frozen=True)
class AIPersonality:
    """离线多性格 AI 权重配置：通过调整听牌目标、息数/红字偏好、吃牌倾向与爆牌门槛形成鲜明牌风。"""
    key: str
    name: str
    badge: str
    description: str
    wait_mode: str = "balanced"         # "balanced" | "fast" | "big"
    xi_weight: float = 0.7              # 面子/暗坎息数权重
    held_kan_bonus: float = 30.0        # 手持暗坎基础保留分
    partial_weight: float = 1.6         # 活搭子进张权重
    pair_bonus: float = 0.0             # 额外留对/隐蔽偏好
    red_bonus_weight: float = 0.0       # 红字卡点 {1,3,4,5,>=10} 偏好
    chi_bias: float = 0.0               # 吃牌倾向（正数爱吃，负数爱闷牌）
    zero_xi_chi_penalty: float = 0.0    # 0息普通顺子明吃惩罚
    all_xi_break_penalty: float = 0.0   # 破坏「全组有胡子」时的额外惩罚
    added_xi_chi_bonus: float = 0.0     # 有息明吃（123/2710）额外奖励系数
    baopai_min_copies: int = 1          # 触发开局爆牌所需的最低未见待牌数


AI_PERSONALITIES = {
    "balanced": AIPersonality(
        key="balanced",
        name="均衡国手",
        badge="均衡",
        description="兼顾听牌活张与胡牌点数，进退均衡",
        wait_mode="balanced",
    ),
    "fast": AIPersonality(
        key="fast",
        name="闪电快胡",
        badge="快胡",
        description="专抢多面活张听牌，积极吃牌提速截胡",
        wait_mode="fast",
        xi_weight=0.45,
        held_kan_bonus=27.0,
        partial_weight=1.9,
        chi_bias=3.5,
        baopai_min_copies=2,
    ),
    "big": AIPersonality(
        key="big",
        name="大牌赌红",
        badge="大牌",
        description="死守二七十、暗坎与红字卡点，冲高档大番",
        wait_mode="big",
        xi_weight=1.55,
        held_kan_bonus=36.0,
        partial_weight=1.35,
        red_bonus_weight=3.2,
        chi_bias=-2.0,
        zero_xi_chi_penalty=7.5,
        all_xi_break_penalty=8.0,
        added_xi_chi_bonus=0.65,
        baopai_min_copies=1,
    ),
    "stealth": AIPersonality(
        key="stealth",
        name="沉稳闷牌",
        badge="闷牌",
        description="少吃牌少露底，重暗坎与对子，伺机憋大听",
        wait_mode="balanced",
        xi_weight=1.0,
        held_kan_bonus=36.0,
        partial_weight=1.45,
        pair_bonus=2.5,
        chi_bias=-6.5,
        zero_xi_chi_penalty=7.5,
        all_xi_break_penalty=4.0,
        added_xi_chi_bonus=0.2,
        baopai_min_copies=3,
    ),
}

DEFAULT_PERSONALITY = AI_PERSONALITIES["balanced"]


def resolve_personality(personality) -> AIPersonality:
    if personality is None:
        return DEFAULT_PERSONALITY
    if isinstance(personality, AIPersonality):
        return personality
    if personality in AI_PERSONALITIES:
        return AI_PERSONALITIES[personality]
    raise ValueError(f"未知 AI 性格: {personality}")


def meld_shape_score(xi, xi_weight=0.7):
    return 24.0 + xi * xi_weight


def _shape_evaluator(state, passed_chi, personality=None):
    """不重叠地组合面子与搭子，用未见张数与性格权重给牌型评分。"""
    p = resolve_personality(personality)
    unseen = tuple(max(0, 4 - count) for count in state.visible_counts)
    full = [[] for _ in range(20)]
    partial = {}
    for kind, faces, xi in _meld_patterns():
        required = tuple(sorted(Counter(faces).items()))
        for first in set(faces):
            full[first].append((required, xi))
        for missing in set(faces):
            used = list(faces)
            used.remove(missing)
            used = tuple(sorted(used))
            completions = partial.setdefault(used, {})
            # 原对子补第三张按碰计息；过吃只降低吃牌搭子的价值，不影响胡/碰。
            completion_xi = (rules.SAME_CARDS_SCORE[(bool(missing % 2), missing // 2 + 1 in (2, 7, 10))][0]
                             if kind == "坎" else xi)
            can_chi = (missing // 2 + 1, bool(missing % 2)) not in passed_chi
            value = unseen[missing] * (1.0 + completion_xi * 0.08 * (p.xi_weight / 0.7))
            if kind != "坎" and not can_chi:
                value *= 0.2
            completions[missing] = max(completions.get(missing, 0), value)
    pairs = [[] for _ in range(20)]
    for used, completions in partial.items():
        potential = sum(completions.values())
        if potential:
            required = tuple(sorted(Counter(used).items()))
            is_same_pair = (len(used) == 2 and used[0] == used[1])
            bonus = p.pair_bonus if is_same_pair else 0.0
            for first in set(used):
                pairs[first].append((required, 6.0 + bonus + min(potential, 8.0) * p.partial_weight))

    @lru_cache(maxsize=None)
    def pack(counts, need_pair):
        first = next((i for i, n in enumerate(counts) if n), None)
        if first is None:
            return -10.0 if need_pair else 0.0
        left = list(counts)
        left[first] -= 1
        best = pack(tuple(left), need_pair)
        if need_pair and counts[first] >= 2:
            left = list(counts)
            left[first] -= 2
            best = max(best, 16.0 + p.pair_bonus + pack(tuple(left), False))
        for required, xi in full[first]:
            if all(counts[index] >= number for index, number in required):
                left = list(counts)
                for index, number in required:
                    left[index] -= number
                best = max(best, meld_shape_score(xi, p.xi_weight) + pack(tuple(left), need_pair))
        for required, score in pairs[first]:
            if all(counts[index] >= number for index, number in required):
                left = list(counts)
                for index, number in required:
                    left[index] -= number
                best = max(best, score + pack(tuple(left), need_pair))
        return best

    def evaluate(cards, need_pair):
        counts = [0] * 20
        for card in cards:
            counts[_face_index(card)] += 1
        held_score = 0.0
        # 成坎优先保留；真正能直接听胡的选择由精确胡牌判断优先决定。
        for index, number in enumerate(counts):
            if number >= 3:
                value, upper = index // 2 + 1, bool(index % 2)
                xi = rules.SAME_CARDS_SCORE[(upper, value in (2, 7, 10))][1]
                held_score += p.held_kan_bonus + xi * p.xi_weight + unseen[index] * 0.4
                counts[index] -= 3
        return held_score + pack(tuple(counts), need_pair)
    return evaluate


def _position_rank_key(outcome, personality: AIPersonality):
    """按 AI 性格决定听牌/未听时的核心排序维度。"""
    copies = outcome["winning_copies"]
    hu_value = outcome["hu_value"]
    shape = outcome["shape_score"]
    if personality.wait_mode == "fast":
        return (bool(copies), copies, hu_value, shape)
    if personality.wait_mode == "big":
        avg = (hu_value / copies) if copies else 0.0
        return (bool(copies), avg, hu_value, copies, shape)
    return (bool(copies), hu_value, copies, shape)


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
    def want_baopai(player, public_state=None, personality=None):
        """AI 是否爆牌: 结合性格的活张门槛与爆牌前后真实档位增益判断。"""
        p = resolve_personality(personality)
        if public_state is None:
            return player.is_ready()
        normal_waits = player.get_waiting_details(public_state)
        total_copies = sum(w[2] for w in normal_waits)
        if total_copies < p.baopai_min_copies:
            return False
        # 仅当爆牌确实能提高平均得点（未全员 5 档封顶）时才爆牌
        sim = player.copy_for_analysis()
        sim.baopai = True
        bao_waits = sim.get_waiting_details(public_state)
        normal_val = sum(w[2] * w[5] for w in normal_waits)
        bao_val = sum(w[2] * w[5] for w in bao_waits)
        return bao_val > normal_val

    @staticmethod
    def want_peng(player):
        """AI 是否碰牌: 能碰且碰后手牌足够"""
        return not player.baopai and AI._hand_safe_after(player, 3)  # 碰扣2张+打出1张=3

    @staticmethod
    def want_zhao(player):
        """AI 是否招牌: 能招且招后手牌足够"""
        # 第一组四张(第一招且无隆)后要打1张(扣4), 后续招不用打(扣3)
        if player.baopai:
            cost = 3
        elif player.count_zhao() + player.count_long() == 0:
            cost = 4
        else:
            cost = 3
        return AI._hand_safe_after(player, cost)

    @staticmethod
    def want_chi(player):
        """AI 是否吃牌(legacy 兼容): 能吃且吃后手牌足够"""
        return not player.baopai and AI._hand_safe_after(player, 3)  # 吃扣2张+打出1张=3

    @staticmethod
    def choose_chi(player, target_card):
        """AI 选择吃法: 优先选择息数更高的吃法"""
        plans = player.check_chi_all(target_card)
        if not plans:
            return None
        return AI.choose_chi_plan(plans, target_card)

    @staticmethod
    def choose_chi_plan(chi_plans, target_card=None):
        """AI 从多种吃法中选择(无全局数牌状态时): 优先选有息吃法(123/2710)与少比牌方案"""
        if not chi_plans:
            return None

        def plan_score(plan):
            chi_cards = list(plan[0]) + ([target_card] if target_card is not None else [])
            xi = rules.get_group_xi("吃牌", chi_cards) if len(chi_cards) == 3 else 0
            if len(plan) > 1:
                xi += rules.get_group_xi("比牌", plan[1])
            return (xi, -len(plan))

        return max(chi_plans, key=plan_score)

    @staticmethod
    def evaluate_chi_options(player, target_card, chi_plans, public_state, personality=None):
        """评估“不吃”与每种合法吃法(含吃完后的最优出牌)，供数牌 AI 和教官共用。"""
        p = resolve_personality(personality)
        passed = player.copy_for_analysis()
        passed.add_passed_chi(target_card)
        pass_position = AI.evaluate_position(passed, public_state, personality=p)
        options = [{
            "plan": None,
            "positions": [pass_position],
            "added_xi": 0,
            "hu_now": None,
        }]
        all_pub_xi = bool(player.public_cards) and all(
            rules.get_group_xi(g[0], g[1:]) > 0 for g in player.public_cards
        )
        for plan in chi_plans:
            simulated = player.copy_for_analysis()
            simulated.action_chi(target_card, plan, announce=False)
            new_groups = simulated.public_cards[len(player.public_cards):]
            group_xi = [rules.get_group_xi(kind, cards) for kind, *cards in new_groups]
            positions = AI.evaluate_discards(simulated, public_state, personality=p)
            # 新增副露与手里的成组牌同样计入组合潜力，才能跨吃法和过吃比较。
            fixed_shape = sum(meld_shape_score(xi, p.xi_weight) for xi in group_xi)
            # 性格化的吃牌偏好调整（快胡更愿吃，大牌忌0息破满胡，闷牌厌恶轻易露底）
            chi_adj = p.chi_bias + sum(group_xi) * p.added_xi_chi_bonus
            zero_xi_groups = sum(1 for xi in group_xi if xi == 0)
            if zero_xi_groups:
                chi_adj -= p.zero_xi_chi_penalty * zero_xi_groups
                if all_pub_xi:
                    chi_adj -= p.all_xi_break_penalty
            for choice in positions:
                choice["shape_score"] += fixed_shape + chi_adj
            hu_now = None
            if not simulated.raw_cards and simulated.check_hu()[0]:
                hu_now = simulated.get_hu_scoring()
            options.append({
                "plan": plan,
                "positions": positions,
                "added_xi": sum(group_xi),
                "hu_now": hu_now,
            })
        return options

    @staticmethod
    def choose_chi_with_state(player, target_card, chi_plans, public_state, personality=None):
        """数牌 AI 吃牌决策: 统一比较不吃与所有合法吃法，按性格权衡速度、大番与隐蔽性。"""
        if player.baopai or not chi_plans:
            return None
        p = resolve_personality(personality)
        options = AI.evaluate_chi_options(player, target_card, chi_plans, public_state, personality=p)

        def option_rating(option):
            if option["hu_now"] is not None:
                return (2, option["hu_now"]["tier"], option["hu_now"]["xi"])
            best_pos = max(
                option["positions"],
                key=lambda c: _position_rank_key(c, p),
                default=None,
            )
            if best_pos is None:
                return (0,)
            # 同分时略偏向“不吃”(plan is None)，避免零收益暴露牌型
            return (1, *_position_rank_key(best_pos, p), option["plan"] is None)

        best = max(options, key=option_rating)
        return best["plan"]

    @staticmethod
    def evaluate_position(player, public_state, personality=None):
        """评估当前手牌的有效待牌和组合潜力，不执行出牌。"""
        p = resolve_personality(personality)
        waits = []
        wait_details = []
        copies, hu_value = 0, 0
        for value in range(1, 11):
            for upper in (False, True):
                remaining = public_state.unseen(value, upper)
                if not remaining:
                    continue
                target = Card(value, upper)
                if not player.check_hu(target)[0]:
                    continue
                scoring = player.get_hu_scoring(target)
                points = rules.TIER_TO_POINTS[scoring["tier"]]
                waits.append((value, upper, remaining, points))
                wait_details.append((value, upper, remaining, scoring["xi"], scoring["tier"], points))
                copies += remaining
                hu_value += remaining * points
        shape = _shape_evaluator(public_state, player.passed_chi, personality=p)
        shape_score = shape(player.raw_cards, player.has_four_group())
        if p.red_bonus_weight > 0.0:
            red_total = player.count_red_all()
            if rules.get_red_bonus(red_total) > 0:
                shape_score += p.red_bonus_weight
            elif red_total == 2:
                shape_score -= p.red_bonus_weight * 0.6
        return {"waiting_cards": tuple(waits), "waiting_details": tuple(wait_details),
                "winning_copies": copies, "hu_value": hu_value,
                "shape_score": shape_score}

    @staticmethod
    def evaluate_discards(player, public_state=None, personality=None):
        """模拟每种出牌，不修改真实手牌；返回胡牌机会和组合评分。"""
        if player.baopai or not player.raw_cards:
            return []
        p = resolve_personality(personality)
        if public_state is None:
            visible = player.raw_cards + [c for group in player.public_cards for c in group[1:]]
            public_state = PublicState.from_cards(visible)
        candidates = []
        visited = set()
        for card in player.raw_cards:
            face = (card.value, card.is_upper)
            if face in visited:
                continue
            visited.add(face)
            simulated = player.copy_for_analysis()
            simulated.discard_card(card)
            # 模拟出牌也产生过吃；对应搭子不再按能自由吃牌估值。
            outcome = AI.evaluate_position(simulated, public_state, personality=p)
            outcome["card"] = card
            outcome["rank"] = (*_position_rank_key(outcome, p), -player._card_value(card))
            candidates.append(outcome)
        return candidates

    @staticmethod
    def select_discard(player, public_state=None, personality=None):
        """只选择，不执行出牌。"""
        candidates = AI.evaluate_discards(player, public_state, personality=personality)
        return max(candidates, key=lambda choice: choice["rank"])["card"] if candidates else None

    @staticmethod
    def choose_discard(player, public_state=None, personality=None):
        """选择并打出，仍通过公共出牌方法记录过吃。"""
        card = AI.select_discard(player, public_state, personality=personality)
        return player.discard_card(card) if card is not None else None
