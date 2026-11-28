"""牌局教官：使用玩家当时看到的牌分析吃牌和出牌。"""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from ai import AI, _meld_patterns, meld_shape_score
from card import Card
from rules import TIER_TO_POINTS, get_group_xi


MODES = ("平衡", "快胡", "多赢")
MODE_HELP = {
    "平衡": "听牌时兼顾未见张数与得分；未听牌时优先改善组合。",
    "快胡": "听牌时优先待牌的未见张数，再比较得分。",
    "多赢": "听牌时优先平均胡牌点数，可能要等更少的牌。",
}


def face(card):
    return card.value, card.is_upper


def rank(choice, mode):
    """不把内部用于稳定排序的牌值用于评判玩家优劣。"""
    copies = choice["winning_copies"]
    value = choice["hu_value"]
    shape = choice["shape_score"]
    if mode == "快胡":
        return bool(copies), copies, value, shape
    if mode == "多赢":
        return bool(copies), value / copies if copies else 0, value, shape
    return bool(copies), value, copies, shape


def ordered(choices, mode="平衡"):
    return sorted(choices, key=lambda choice: rank(choice, mode), reverse=True)


def wait_text(choice, detailed=False):
    if not choice["winning_copies"]:
        return "尚未听牌：这次出牌后，没有仍有未见张数的直接胡牌待牌。"
    if detailed:
        return "\n".join(
            f"  {Card(value, upper).char}：未见 {number} 张 · {xi} 息 · {tier} 档"
            f" · 每家付 {points} 点，胡牌共得 {points * 2} 点"
            for value, upper, number, xi, tier, points in choice["waiting_details"])
    waits = choice["waiting_cards"]
    labels = [f"{Card(value, upper).char}({number}张)" for value, upper, number, _ in waits[:5]]
    suffix = f"等 {len(waits)} 种" if len(waits) > 5 else ""
    points = [wait[3] * 2 for wait in waits]
    score = str(min(points)) if min(points) == max(points) else f"{min(points)}～{max(points)}"
    return f"待牌：{'、'.join(labels)}{suffix} · 胡牌可得 {score} 点"


def hand_plan(cards, public_state, passed_chi):
    """给出不重复使用牌的整理示例，保留已经成坎的牌。"""
    counts = [0] * 20
    for card in cards:
        counts[(card.value - 1) * 2 + int(card.is_upper)] += 1
    held = []
    for index, number in enumerate(counts):
        if number >= 3:
            held.append(("坎", (index,) * 3))
            counts[index] -= 3
    patterns = [(kind, faces, xi, tuple(Counter(faces).items()))
                for kind, faces, xi in _meld_patterns() if kind != "坎"]

    @lru_cache(maxsize=None)
    def pack(left):
        first = next((i for i, n in enumerate(left) if n), None)
        if first is None:
            return (0, 0), (), ()
        rest = list(left)
        rest[first] -= 1
        score, groups, singles = pack(tuple(rest))
        best = score, groups, (first,) + singles
        for kind, faces, xi, needs in patterns:
            if first not in faces or not all(left[i] >= n for i, n in needs):
                continue
            rest = list(left)
            for i, n in needs:
                rest[i] -= n
            score, groups, singles = pack(tuple(rest))
            candidate = (score[0] + 1, score[1] + xi), ((kind, faces),) + groups, singles
            if candidate[0] > best[0]:
                best = candidate
        return best

    _, groups, singles = pack(tuple(counts))
    name = lambda index: Card(index // 2 + 1, bool(index % 2)).char
    lines = [f"{kind}：{''.join(name(i) for i in faces)}" for kind, faces in held + list(groups)]
    remaining = Counter(singles)
    for index in sorted(remaining):
        if remaining[index] >= 2:
            lines.append(f"对子：{name(index)}{name(index)}（可等碰/胡，有招或隆时还要留将）")
            remaining[index] -= 2
    # 把余下的牌配成不重叠的搭子，展示实际还有未见张数的补牌。
    partial = {}
    for _, faces, _, _ in patterns:
        for missing in set(faces):
            used = list(faces)
            used.remove(missing)
            used = tuple(sorted(used))
            number = public_state.unseen(missing // 2 + 1, bool(missing % 2))
            if number:
                partial.setdefault(used, {})[missing] = number
    while True:
        available = [(sum(completions.values()), used, completions)
                     for used, completions in partial.items()
                     if all(remaining[i] >= n for i, n in Counter(used).items())]
        if not available:
            break
        _, used, completions = max(available, key=lambda item: item[0])
        supplements = []
        for index, number in sorted(completions.items()):
            blocked = (index // 2 + 1, bool(index % 2)) in passed_chi
            supplements.append(f"{name(index)}：未见 {number} 张" + ("，已禁吃" if blocked else ""))
        lines.append(f"搭子：{''.join(name(i) for i in used)} → 补 " + " / ".join(supplements))
        for index in used:
            remaining[index] -= 1
    loose = ''.join(name(i) * number for i, number in sorted(remaining.items()) if number)
    if loose:
        lines.append("尚待组合：" + loose)
    return "\n".join(lines) or "手牌已空。"


class DiscardCoach:
    def __init__(self, player, public_state):
        self.choices = AI.evaluate_discards(player, public_state)
        self.hand = tuple(player.raw_cards)
        self.public_state = public_state
        self.passed_chi = frozenset(player.passed_chi)
        self.bottom_count = public_state.bottom_count
        self._detail_cache = {}

    def recommendation(self, mode="平衡"):
        choices = ordered(self.choices, mode)
        return choices[0] if choices else None

    def recommended_faces(self, mode="平衡"):
        """返回与最佳建议并列的所有牌面，方便手牌区同时高亮。"""
        best = self.recommendation(mode)
        if best is None:
            return set()
        best_rank = rank(best, mode)
        return {face(c["card"]) for c in self.choices if rank(c, mode) == best_rank}

    def summary(self, mode="平衡"):
        best = self.recommendation(mode)
        if best is None:
            return "当前没有需要分析的出牌。", ""
        tied = [c["card"].char for c in self.choices if rank(c, mode) == rank(best, mode)]
        title = f"建议打 {best['card'].char}"
        if len(tied) > 1:
            title += "（" + "、".join(tied[:3]) + ("等" if len(tied) > 3 else "") + "均可）"
        detail = wait_text(best) if best["winning_copies"] else "暂无有效待牌：优先保留成组牌、对子和可补搭子；点击分析查看整理示例。"
        return title, detail

    def review(self, card, mode="平衡"):
        best = self.recommendation(mode)
        chosen = next((c for c in self.choices if face(c["card"]) == face(card)), None)
        if best is None or chosen is None:
            return "这次出牌没有可用分析。"
        prefix = f"你打 {card.char} · {mode}："
        if rank(chosen, mode) == rank(best, mode):
            return prefix + "符合建议。" + wait_text(chosen)
        if best["winning_copies"] and not chosen["winning_copies"]:
            return prefix + f"这次没有听牌；打 {best['card'].char} 可听牌，待牌未见共 {best['winning_copies']} 张。"
        if chosen["winning_copies"]:
            return (prefix + f"另一种取舍。待牌未见 {chosen['winning_copies']} 张，"
                    f"平均可得 {2 * chosen['hu_value'] / chosen['winning_copies']:.1f} 点；"
                    f"建议打 {best['card'].char}：{best['winning_copies']} 张、"
                    f"平均 {2 * best['hu_value'] / best['winning_copies']:.1f} 点。")
        return prefix + f"尚未听牌。打 {best['card'].char} 的组合评分更高，可在分析里对比整理示例。"

    def details(self, mode="平衡"):
        if mode in self._detail_cache:
            return self._detail_cache[mode]
        best = self.recommendation(mode)
        if best is None:
            return "当前没有出牌建议。"
        lines = [f"出牌目标：{mode}", MODE_HELP[mode],
                 f"底牌还有 {self.bottom_count} 张。未见牌可能在底牌或对手手中。",
                 "档位和点数按当前明牌及假设胡牌计算，未包含以后吃、招、爆牌等变化。",
                 "这是数牌与组合策略的建议；尚未听牌时，三种目标都按组合潜力比较。", ""]
        for choice in ordered(self.choices, mode):
            card = choice["card"]
            marker = "（建议）" if rank(choice, mode) == rank(best, mode) else ""
            lines.extend([f"打 {card.char}{marker}", wait_text(choice, detailed=True)])
            if choice["winning_copies"]:
                lines.append(f"  待牌未见共 {choice['winning_copies']} 张；按未见张数加权，平均胡牌得 "
                             f"{2 * choice['hu_value'] / choice['winning_copies']:.1f} 点（不是实际胜率）。")
            else:
                remaining = list(self.hand)
                remaining.remove(card)
                lines.extend(["  一种整理示例（并非唯一胡牌路线）：",
                              hand_plan(remaining, self.public_state, self.passed_chi | {face(card)}),
                              "  补齐搭子仅表示成组，不保证息数已足够胡牌；禁吃的牌能胡仍可胡。"])
            lines.append("  打出此牌后，同字同大小的牌本局不能再吃；能胡仍可胡。\n")
        self._detail_cache[mode] = "\n".join(lines)
        return self._detail_cache[mode]


@dataclass
class ChiOption:
    title: str
    plan: Optional[list]
    description: str
    positions: list
    added_xi: int = 0
    hu_now: Optional[dict] = None

    def position(self, mode):
        return max(self.positions, key=lambda choice: rank(choice, mode), default=None)

    def rating(self, mode):
        if self.hu_now is not None:
            return 2, self.hu_now["tier"], self.hu_now["xi"]
        position = self.position(mode)
        if position is None:
            return (0,)  # 吃完手牌为空，且无法全明牌胡
        return (1, *rank(position, mode))

    def summary(self, mode):
        if self.hu_now is not None:
            return f"吃完直接全明牌胡 · {self.hu_now['xi']} 息 · {self.hu_now['tier']} 档"
        position = self.position(mode)
        if position is None:
            return "吃完手牌为空，不能全明牌胡"
        step = f"建议打 {position['card'].char}" if self.plan is not None else "保留手牌"
        if not position["winning_copies"]:
            return f"{step} · 暂无有效待牌"
        waits = position["waiting_details"]
        names = "、".join(Card(value, upper).char for value, upper, *_ in waits[:3])
        if len(waits) > 3:
            names += f"等{len(waits)}种"
        tiers = [wait[4] for wait in waits]
        low, high = min(tiers), max(tiers)
        tier = str(low) if low == high else f"{low}～{high}"
        return f"{step} · 听 {names}\n未见共 {position['winning_copies']} 张 · {tier} 档"


class ChiCoach:
    def __init__(self, player, target, plans, public_state):
        self.target = target
        evaluated = AI.evaluate_chi_options(player, target, plans, public_state)
        self.options = [ChiOption("不吃", None, f"本局不可再吃{target.char}，仍可胡",
                                  evaluated[0]["positions"])]
        for number, (plan, item) in enumerate(zip(plans, evaluated[1:]), start=1):
            used = "、".join(card.char for card in plan[0])
            description = f"用{used}吃{target.char}"
            if len(plan) > 1:
                description += " · 比" + "、".join(card.char for card in plan[1])
            self.options.append(ChiOption(f"吃法 {number}", plan, description,
                                          item["positions"], item["added_xi"], item["hu_now"]))

    def recommendation(self, mode):
        # 同分时优先保留不吃选项，避免为了没有明显收益的吃牌拆组。
        return max(self.options, key=lambda option: option.rating(mode))

    def review(self, chosen, mode):
        best = self.recommendation(mode)
        prefix = f"你选{chosen.title} · {mode}"
        if chosen.rating(mode) == best.rating(mode):
            return f"{prefix} · 符合建议"
        if chosen.hu_now is not None:
            return f"{prefix} · 可直接胡，{best.title}的结算更高"
        if best.hu_now is not None:
            return f"{prefix} · {best.title}可以直接全明牌胡"
        position = chosen.position(mode)
        if position is None:
            return f"{prefix} · 吃完手牌为空，建议{best.title}"
        best_position = best.position(mode)
        if not position["winning_copies"] and best_position["winning_copies"]:
            return f"{prefix} · 暂无有效待牌，{best.title}可以听牌"
        if position["winning_copies"]:
            chosen_count = position["winning_copies"]
            best_count = best_position["winning_copies"]
            chosen_points = 2 * position["hu_value"] / chosen_count
            best_points = 2 * best_position["hu_value"] / best_count
            return (f"{prefix} · 未见 {chosen_count} 张、平均 {chosen_points:.1f} 点。"
                    f"{best.title}未见 {best_count} 张、平均 {best_points:.1f} 点。")
        return f"{prefix} · 暂无有效待牌，{best.title}的组合潜力更好"

    def details(self, mode):
        best = self.recommendation(mode)
        lines = [f"吃 {self.target.char} · 目标 {mode}", MODE_HELP[mode],
                 "未见牌可能在底牌或对手手中。吃牌方案按建议出牌后的牌型估算。",
                 "点评中的平均胡牌点数按各待牌的未见张数加权。", ""]
        for option in self.options:
            marker = "（建议）" if option is best else ""
            lines.extend([f"{option.title}{marker} · {option.description}", option.summary(mode)])
            position = option.position(mode)
            if option.plan is not None:
                lines.append(f"  吃牌和比牌新增明牌息数 {option.added_xi} 息")
            if option.hu_now is not None:
                points = TIER_TO_POINTS[option.hu_now["tier"]]
                lines.append(f"  每家付 {points} 点，胡牌共得 {points * 2} 点")
            if position is not None and position["winning_copies"]:
                lines.append(wait_text(position, detailed=True))
            lines.append("")
        return "\n".join(lines)


class BaopaiCoach:
    """开局听牌时评估是否爆牌：比较当前档位与爆牌加档后的待牌和收益。"""

    def __init__(self, player, public_state):
        self.bottom_count = public_state.bottom_count
        self.normal_waits = player.get_waiting_details(public_state)
        simulated = player.copy_for_analysis()
        simulated.baopai = True
        self.baopai_waits = simulated.get_waiting_details(public_state)
        self.total_copies = sum(w[2] for w in self.normal_waits)
        self.normal_avg = (2 * sum(w[2] * w[5] for w in self.normal_waits) / self.total_copies
                           if self.total_copies else 0.0)
        self.baopai_avg = (2 * sum(w[2] * w[5] for w in self.baopai_waits) / self.total_copies
                           if self.total_copies else 0.0)

    def recommend_baopai(self):
        return self.total_copies > 0 and self.baopai_avg > self.normal_avg

    def summary(self):
        if not self.total_copies:
            return "不建议爆牌（待牌已无未见张）", "当前听牌的牌面已全部可见，爆牌会锁死吃碰且难以胡牌。"
        names = "、".join(f"{Card(v, u).char}({n}张)" for v, u, n, *_ in self.normal_waits[:4])
        if len(self.normal_waits) > 4:
            names += f"等{len(self.normal_waits)}种"
        if self.baopai_avg > self.normal_avg:
            title = f"建议爆牌（平均得点 {self.normal_avg:.1f} → {self.baopai_avg:.1f}）"
        else:
            title = "可不爆牌（当前待牌已达 5 档封顶）"
        detail = f"开局已听：{names}，未见共 {self.total_copies} 张；爆牌后只能胡/招。"
        return title, detail

    def details(self, mode="平衡"):
        title, detail = self.summary()
        lines = [f"开局爆牌分析 · {title}", detail,
                 f"底牌还有 {self.bottom_count} 张。爆牌后本局不能吃、碰或改听，但胡牌档位 +1（封顶 5 档）。", ""]
        for normal, bao in zip(self.normal_waits, self.baopai_waits):
            v, u, n, xi, t0, p0 = normal
            _, _, _, _, t1, p1 = bao
            lines.append(
                f"  待牌 {Card(v, u).char}：未见 {n} 张 · {xi} 息 · "
                f"不爆 {t0} 档（共得 {p0 * 2} 点）→ 爆牌 {t1} 档（共得 {p1 * 2} 点）"
            )
        if not self.normal_waits:
            lines.append("  当前没有仍有未见张数的待牌。")
        return "\n".join(lines)
