# ==========================================
# 泸州大二 - 胡牌判定与活息计算核心算法
# ==========================================
# 规则要点(老八开打法):
#  1. 一般 21 张才胡; 两招牌 22 张, 三招牌 23 张
#  2. 无招牌无隆牌: 不需要对子(全部拆成 3 张面子)
#  3. 有招牌或隆牌: 需要一对将(对子)
#  4. 面子类型: 顺子(同大小写连续)、二七十、刻子(3张同)、大小搭(同数字大小写混搭)
#  5. 普通顺子/大小搭/对子: 0 息(只能凑胡牌); 123/2710/坎: 按 rules 计息(活息)
# ==========================================

from collections import Counter
from functools import lru_cache
import rules


def _sequence_xi(start_value, is_upper):
    """顺子息数: 只有一二三(1-2-3)特殊, 其他普通顺子 0 息"""
    if start_value == 1:
        return rules.SEQUENCE_SCORE["big_123"] if is_upper else rules.SEQUENCE_SCORE["small_123"]
    return 0


def _kan_xi(value, is_upper):
    """坎(3张同)的息数: SAME_CARDS_SCORE 列表的第 2 项"""
    is_red = value in [2, 7, 10]
    return rules.SAME_CARDS_SCORE[(is_upper, is_red)][1]


def _counts_of(cards):
    """把手牌转成 {(value, is_upper): count} 计数器"""
    cnt = Counter()
    for c in cards:
        cnt[(c.value, c.is_upper)] += 1
    return cnt


def _winning_triplet_face(hand_cards, counts, winning_card):
    """只有原手两张 + 胡牌张组成的三张才按碰计息。"""
    if winning_card is None or not any(card is winning_card for card in hand_cards):
        return None
    face = (winning_card.value, winning_card.is_upper)
    return face if counts[face] == 3 else None


def _triplet_xi(value, is_upper, winning_face):
    if (value, is_upper) == winning_face:
        return rules.SAME_CARDS_SCORE[(is_upper, value in (2, 7, 10))][0]
    return _kan_xi(value, is_upper)


def _iter_options(state, cnt, still_need_pair, winning_face):
    """枚举当前最小牌面参与的所有合法拆分方式，供胡牌和分组求解共用。"""
    (v, u), n = state[0]
    if still_need_pair and n >= 2:
        yield "将", ((v, u),) * 2, 0, False
    if n >= 3:
        kind = "碰牌" if (v, u) == winning_face else "坎"
        yield kind, ((v, u),) * 3, _triplet_xi(v, u, winning_face), still_need_pair
    if v <= 8 and (v + 1, u) in cnt and (v + 2, u) in cnt:
        yield "顺子", ((v, u), (v + 1, u), (v + 2, u)), _sequence_xi(v, u), still_need_pair
    if v == 2 and (7, u) in cnt and (10, u) in cnt:
        xi = rules.SEQUENCE_SCORE["big_2710"] if u else rules.SEQUENCE_SCORE["small_2710"]
        yield "二七十", ((2, u), (7, u), (10, u)), xi, still_need_pair
    opp_n = cnt.get((v, not u), 0)
    if opp_n:
        for use_cur, use_opp in ((2, 1), (1, 2)):
            if n >= use_cur and opp_n >= use_opp:
                yield "大小搭", ((v, u),) * use_cur + ((v, not u),) * use_opp, 0, still_need_pair


def _consume_faces(cnt, faces):
    remaining = cnt.copy()
    for face in faces:
        remaining[face] -= 1
        if remaining[face] == 0:
            del remaining[face]
    return tuple(sorted(remaining.items()))


def _extract_locked_kans(counts, winning_card_face):
    """手中原有 3 张同牌构成暗坎，胡牌拆牌时绝不可拆开。"""
    remaining = counts.copy()
    locked = []
    locked_xi = 0
    for face, n in sorted(counts.items()):
        pre_n = n - (1 if face == winning_card_face else 0)
        if pre_n == 3:
            remaining[face] -= 3
            if remaining[face] == 0:
                del remaining[face]
            xi = _kan_xi(face[0], face[1])
            locked.append((face, xi))
            locked_xi += xi
    return remaining, locked, locked_xi


def best_live_xi_split(hand_cards, need_pair, winning_card=None):
    """
    核心递归拆分: 把暗牌(手牌)拆成 面子(3张组) [+ 1对将]
    返回: (能否完整拆分, 最大活息)
      - 手中原有三张同牌(暗坎)锁定不可拆，按坎计息；原有对子 + winning_card 按碰计息
      - 普通顺子/大小搭/对子 计 0 息
    """
    counts = _counts_of(hand_cards)
    winning_face = _winning_triplet_face(hand_cards, counts, winning_card)
    winning_card_face = (
        (winning_card.value, winning_card.is_upper)
        if winning_card is not None and any(card is winning_card for card in hand_cards)
        else None
    )
    if len(hand_cards) % 3 != (2 if need_pair else 0):
        return False, 0

    rem_counts, _, locked_xi = _extract_locked_kans(counts, winning_card_face)

    @lru_cache(maxsize=None)
    def dfs(state, still_need_pair):
        if not state:
            return not still_need_pair, 0
        cnt = dict(state)
        best_ok, best_xi = False, 0
        for _, faces, group_xi, next_need_pair in _iter_options(state, cnt, still_need_pair, winning_face):
            ok, xi = dfs(_consume_faces(cnt, faces), next_need_pair)
            if ok and (not best_ok or xi + group_xi > best_xi):
                best_ok, best_xi = True, xi + group_xi
        return best_ok, best_xi

    ok, xi = dfs(tuple(sorted(rem_counts.items())), need_pair)
    return (True, xi + locked_xi) if ok else (False, 0)


def best_live_xi_split_with_plan(hand_cards, need_pair, require_all_xi=False, winning_card=None):
    """返回最大活息及实际分组；锁定暗坎不可拆；全胡子模式仅豁免招/隆所需的一对将。"""
    counts = _counts_of(hand_cards)
    winning_face = _winning_triplet_face(hand_cards, counts, winning_card)
    winning_card_face = (
        (winning_card.value, winning_card.is_upper)
        if winning_card is not None and any(card is winning_card for card in hand_cards)
        else None
    )
    if len(hand_cards) % 3 != (2 if need_pair else 0):
        return False, 0, []

    rem_counts, locked_kans, locked_xi = _extract_locked_kans(counts, winning_card_face)

    @lru_cache(maxsize=None)
    def dfs(state, still_need_pair):
        if not state:
            return not still_need_pair, 0, ()
        cnt = dict(state)
        best = (False, 0, ())
        for kind, faces, group_xi, next_need_pair in _iter_options(state, cnt, still_need_pair, winning_face):
            if require_all_xi and group_xi == 0 and kind != "将":
                continue
            ok, xi, groups = dfs(_consume_faces(cnt, faces), next_need_pair)
            if ok and (not best[0] or xi + group_xi > best[1]):
                best = (True, xi + group_xi, ((kind, faces, group_xi),) + groups)
        return best

    ok, xi, face_groups = dfs(tuple(sorted(rem_counts.items())), need_pair)
    if not ok:
        return False, 0, []
    available = {}
    for card in hand_cards:
        available.setdefault((card.value, card.is_upper), []).append(card)
    locked_groups = [{"kind": "坎", "cards": [available[face].pop() for _ in range(3)], "xi": group_xi}
                     for face, group_xi in locked_kans]
    groups = locked_groups + [{"kind": kind, "cards": [available[face].pop() for face in faces], "xi": group_xi}
                              for kind, faces, group_xi in face_groups]
    return True, xi + locked_xi, groups


def need_pair_of(public_groups):
    """
    是否需要一对将: 明牌中有"招牌"或"隆牌" → 需要
    (泸州大二规则: 不招牌不隆牌不需要对子, 招牌/隆牌后需要对子)
    """
    for group in public_groups:
        if group[0] in ("招牌", "隆牌"):
            return True
    return False


def is_ready(hand_cards, public_groups):
    """
    听牌检测: 当前手牌差一张就能达到起胡底线(MIN_HU_XI)并完整拆牌?
    同时支持普通听牌(含对子+待牌按碰计息)和手中成坎+第4张招牌胡，
    并排除自己手牌与明牌中已经占满 4 张的死牌。
    """
    dead_xi = sum(rules.get_group_xi(group[0], group[1:]) for group in public_groups)
    need_pair = need_pair_of(public_groups)
    hand_counts = _counts_of(hand_cards)
    known_counts = hand_counts.copy()
    for group in public_groups:
        for card in group[1:]:
            known_counts[(card.value, card.is_upper)] += 1

    for v in range(1, 11):
        for u in (False, True):
            if known_counts[(v, u)] >= 4:
                continue
            stub = CardStub(v, u)
            # 1) 手中有坎(3张)，第4张只能凑成招牌胡（不可拆坎或当单张吃顺）
            if hand_counts[(v, u)] == 3:
                removed = 0
                remaining = []
                for c in hand_cards:
                    if removed < 3 and c.value == v and c.is_upper == u:
                        removed += 1
                    else:
                        remaining.append(c)
                ok, live_xi = best_live_xi_split(remaining, True)
                if ok:
                    zhao_xi = rules.SAME_CARDS_SCORE[(u, v in (2, 7, 10))][2]
                    if dead_xi + zhao_xi + live_xi >= rules.MIN_HU_XI:
                        return True
                continue
            # 2) 待牌直接加入手牌拆分（原有对子 + 待牌按碰计息）
            ok, live_xi = best_live_xi_split(hand_cards + [stub], need_pair, winning_card=stub)
            if ok and dead_xi + live_xi >= rules.MIN_HU_XI:
                return True
    return False


class CardStub:
    """听牌检测用的临时牌(只需 value/is_upper 属性)"""
    __slots__ = ("value", "is_upper")

    def __init__(self, value, is_upper):
        self.value = value
        self.is_upper = is_upper


# --- 测试代码 ---
if __name__ == "__main__":
    from card import Card, generate_deck
    import random

    def test_hand(vals):
        cards = [Card(v, u) for v, u in vals]
        ok, xi = best_live_xi_split(cards, need_pair=False)
        print(f"无将拆分 {vals} -> 可拆={ok}, 活息={xi}")
        ok2, xi2 = best_live_xi_split(cards, need_pair=True)
        print(f"有将拆分 {vals} -> 可拆={ok2}, 活息={xi2}")
        print()

    # 1,2,3 + 4,5,6 + 7,8,9 + 1,2,3 + 7,7,7 + 4,5,6 + 9,10,1?? 构造21张
    test_hand([(1, False), (2, False), (3, False)] * 7)  # 7组123 → 应可拆
    test_hand([(1, False), (1, False), (1, False), (2, False), (2, False), (2, False)])
    test_hand([(1, False), (1, False), (2, False), (3, False), (3, False)])  # 有将?
    test_hand([(1, False), (2, False), (3, False), (1, False), (1, False)])  # 顺子+对子
    # 大小搭: 壹(1大) 一(1小) 一(1小) = 大小搭
    test_hand([(1, True), (1, False), (1, False), (2, False), (3, False)])
