# ==========================================
# 泸州大二 - 计分与档次规则配置表
# ==========================================

# 1. 起胡底线
MIN_HU_XI = 10

# 2. 顺子规则（小字一二三 / 二七十）
SEQUENCE_SCORE = {
    "small_123": 3,
    "big_123": 6,
    "small_2710": 6,
    "big_2710": 9,
    "normal_seq": 0
}

# 3. 相同牌型的计分矩阵
# 结构：(是否大写, 是否红字) 作为 Key，Value 是一个列表 [碰, 坎, 招, 隆] 的息数
SAME_CARDS_SCORE = {
    (False, False): [1, 6, 9, 12],   # 小写黑字
    (True, False):  [3, 9, 12, 15],  # 大写黑字
    (False, True):  [6, 9, 12, 15],  # 小写红字
    (True, True):   [9, 12, 15, 18], # 大写红字
}

# 4. 息数 -> 初始档次 映射
def get_base_tier(xi):
    if xi == 10:
        return 2
    elif 11 <= xi < 20:
        return 1
    elif 20 <= xi <= 26:
        return 2
    elif 27 <= xi <= 30:
        return 3
    elif 31 <= xi <= 32:
        return 4
    elif xi >= 33:
        return 5
    else:
        return 0

# 5. 红字加成触发条件 (拥有以下数量红字，加 1 档)
# 大于等于10的逻辑，我们会在后面的计算函数里用 >= 10 来判断
BONUS_RED_COUNTS = [1, 3, 4, 5]

# ================= 新增 =================
# 6. 最终档次 -> 结算点数(筹码) 映射
TIER_TO_POINTS = {
    1: 4,
    2: 5,
    3: 8,
    4: 14,
    5: 26
}

# 7. 最高档次(爆牌加档/天胡加档都不能超过它)
MAX_TIER = 5

# ================= 新增: 档次计算函数 =================

def count_red_cards(all_cards):
    """统计一组牌中红字(2/7/10)的数量"""
    return sum(1 for c in all_cards if c.value in [2, 7, 10])


def get_red_bonus(red_count):
    """
    红字加成: 红字个数为 1、3、4、5、10 以及 10 以上时加一档
    注意: 这是泸州当地玩法(老八开)的特殊规则
    """
    if red_count in [1, 3, 4, 5] or red_count >= 10:
        return 1
    return 0


def get_group_xi(kind, cards):
    """单个牌组的息数，供明牌计息和全组有胡子判定共用。"""
    if not cards:
        return 0
    sample = cards[0]
    if kind in ("吃牌", "比牌", "顺子", "二七十"):
        if not all(c.is_upper == sample.is_upper for c in cards):
            return 0
        values = sorted(c.value for c in cards)
        if values == [1, 2, 3]:
            return SEQUENCE_SCORE["big_123"] if sample.is_upper else SEQUENCE_SCORE["small_123"]
        if values == [2, 7, 10]:
            return SEQUENCE_SCORE["big_2710"] if sample.is_upper else SEQUENCE_SCORE["small_2710"]
        return 0
    indices = {"碰牌": 0, "坎": 1, "招牌": 2, "隆牌": 3}
    if kind in indices:
        return SAME_CARDS_SCORE[(sample.is_upper, sample.value in (2, 7, 10))][indices[kind]]
    return 0


def get_final_tier(xi, red_count=0, baopai=False, tianhu=False,
                   no_kan_zhao_long=False, all_have_xi=False):
    """
    计算最终档次:
      1. 基础档次: get_base_tier(总息数)
      2. 红字加成: 红字数达标 +1 档
      3. 爆牌加成: 爆牌胡 +1 档
      4. 天胡加成: 天胡 +1 档
      5. 无坎/招/隆 +1 档
      6. 每组都有胡子 +1 档（招/隆所需的将牌例外）
      最终档次封顶 MAX_TIER(5档)
    """
    tier = get_base_tier(xi)
    tier += get_red_bonus(red_count)
    if baopai:
        tier += 1
    if tianhu:
        tier += 1
    if no_kan_zhao_long:
        tier += 1
    if all_have_xi:
        tier += 1
    return min(tier, MAX_TIER)
