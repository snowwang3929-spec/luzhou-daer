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


def best_live_xi_split(hand_cards, need_pair):
    """
    核心递归拆分: 把暗牌(手牌)拆成 面子(3张组) [+ 1对将]
    返回: (能否完整拆分, 最大活息)
      - 活息 = 拆分方案中 123/2710/坎 的息数之和(取最大)
      - 普通顺子/大小搭/对子 计 0 息
    """
    counts = _counts_of(hand_cards)
    total = len(hand_cards)

    # 快速排除: 无将且总张数不是3的倍数 → 不可能拆完
    if not need_pair and total % 3 != 0:
        return False, 0
    # 需要将: 总张数必须 = 3n + 2
    if need_pair and total % 3 != 2:
        return False, 0

    memo = {}

    def dfs(cnt, still_need_pair):
        key = (tuple(sorted(cnt.items())), still_need_pair)
        if key in memo:
            return memo[key]

        if not cnt:
            # 拆完了: 如果还需要将但没了 → 失败
            memo[key] = (not still_need_pair, 0)
            return memo[key]

        # 取第一张有牌的
        items = sorted(cnt.items())
        (v, u), n = items[0]

        best_ok = False
        best_xi = 0

        # ---------- 尝试: 对子(将) ----------
        if still_need_pair and n >= 2:
            nc = cnt.copy()
            nc[(v, u)] -= 2
            if nc[(v, u)] == 0:
                del nc[(v, u)]
            ok, xi = dfs(nc, False)
            if ok and (not best_ok or xi > best_xi):
                best_ok, best_xi = True, xi

        # ---------- 尝试: 刻子(坎) ----------
        if n >= 3:
            nc = cnt.copy()
            nc[(v, u)] -= 3
            if nc[(v, u)] == 0:
                del nc[(v, u)]
            ok, xi = dfs(nc, still_need_pair)
            if ok:
                xi += _kan_xi(v, u)
                if not best_ok or xi > best_xi:
                    best_ok, best_xi = True, xi

        # ---------- 尝试: 顺子 v, v+1, v+2 (同大小写) ----------
        if v <= 8 and (v + 1, u) in cnt and (v + 2, u) in cnt:
            nc = cnt.copy()
            for vv in (v, v + 1, v + 2):
                nc[(vv, u)] -= 1
                if nc[(vv, u)] == 0:
                    del nc[(vv, u)]
            ok, xi = dfs(nc, still_need_pair)
            if ok:
                xi += _sequence_xi(v, u)
                if not best_ok or xi > best_xi:
                    best_ok, best_xi = True, xi

        # ---------- 尝试: 二七十 (2,7,10 同大小写) ----------
        if v in (2, 7, 10) and all((vv, u) in cnt for vv in (2, 7, 10)):
            nc = cnt.copy()
            for vv in (2, 7, 10):
                nc[(vv, u)] -= 1
                if nc[(vv, u)] == 0:
                    del nc[(vv, u)]
            xi_add = rules.SEQUENCE_SCORE["big_2710"] if u else rules.SEQUENCE_SCORE["small_2710"]
            ok, xi = dfs(nc, still_need_pair)
            if ok:
                xi += xi_add
                if not best_ok or xi > best_xi:
                    best_ok, best_xi = True, xi

        # ---------- 尝试: 大小搭 (同数字, 大小写混搭 3 张) ----------
        opp_u = not u
        if (v, opp_u) in cnt:
            for use_cur, use_opp in ((2, 1), (1, 2)):
                if n >= use_cur and cnt[(v, opp_u)] >= use_opp:
                    nc = cnt.copy()
                    nc[(v, u)] -= use_cur
                    if nc[(v, u)] == 0:
                        del nc[(v, u)]
                    nc[(v, opp_u)] -= use_opp
                    if nc[(v, opp_u)] == 0:
                        del nc[(v, opp_u)]
                    ok, xi = dfs(nc, still_need_pair)
                    if ok and (not best_ok or xi > best_xi):
                        best_ok, best_xi = True, xi

        memo[key] = (best_ok, best_xi)
        return memo[key]

    return dfs(counts, need_pair)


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
    听牌检测: 当前手牌差一张就能胡?
    枚举所有可能的牌(1-10 大小写)加入手牌, 若能胡则返回 True
    """
    need_pair = need_pair_of(public_groups)
    for v in range(1, 11):
        for u in (False, True):
            ok, _ = best_live_xi_split(hand_cards + [CardStub(v, u)], need_pair)
            if ok:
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
