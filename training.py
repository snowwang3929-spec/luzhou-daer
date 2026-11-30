"""实战错题本与大局观/残局挑战核心引擎：持久化错题、分难度专题题库、按阶段随机抽题、Top-3 对比与连续多步推演。"""

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import random
from typing import Optional

from ai import AI, PublicState
from card import Card
from coach import BaopaiCoach, ChiCoach, DiscardCoach, face, hand_plan, ordered, rank
from player import Player
import rules

DEFAULT_BOOK_PATH = Path(__file__).resolve().parent / "mistake_book.json"


# ================= 序列化与牌列整理辅助 =================
def encode_card(card):
    return [int(card.value), bool(card.is_upper)]


def decode_card(item):
    return Card(int(item[0]), bool(item[1]))


def encode_public_cards(public_cards):
    return [[group[0], [encode_card(c) for c in group[1:]]] for group in public_cards]


def decode_public_cards(data):
    return [[group[0]] + [decode_card(c) for c in group[1]] for group in data]


def _public_state_from_dict(data):
    counts = tuple(int(x) for x in data["visible_counts"])
    return PublicState(counts, int(data.get("bottom_count", 15)))


def _reconstruct_player(snapshot):
    p = Player(1, is_human=True)
    p.receive_cards([decode_card(c) for c in snapshot["hand"]])
    p.public_cards = decode_public_cards(snapshot.get("public_cards", []))
    p.baopai = bool(snapshot.get("baopai", False))
    p.passed_chi = {(int(v), bool(u)) for v, u in snapshot.get("passed_chi", [])}
    p.sort_hand()
    return p


def _snapshot_from_player(player, public_state, *, kind, target_card=None, source="接炮"):
    snap = {
        "kind": kind,  # "discard" | "chi" | "baopai"
        "hand": [encode_card(c) for c in player.raw_cards],
        "public_cards": encode_public_cards(player.public_cards),
        "baopai": bool(player.baopai),
        "passed_chi": [[int(v), bool(u)] for v, u in sorted(player.passed_chi)],
        "visible_counts": list(public_state.visible_counts),
        "bottom_count": int(public_state.bottom_count),
    }
    if target_card is not None:
        snap["target_card"] = encode_card(target_card)
        snap["source"] = source
    return snap


def group_hand_columns(cards):
    """把手牌自动理成 8~11 竖列（坎/对子/二七十/一二三/同数大小搭/顺子），适合 11~20 张大局观阅读。"""
    pool = list(cards)
    by_face = {}
    for card in pool:
        by_face.setdefault((card.value, card.is_upper), []).append(card)

    cols = []
    used_ids = set()

    def take_group(group):
        cols.append(group)
        used_ids.update(id(c) for c in group)

    for key in sorted(by_face, key=lambda k: (k[0], k[1])):
        group = [c for c in by_face[key] if id(c) not in used_ids]
        if len(group) >= 3:
            take_group(group[:4])

    for key in sorted(by_face, key=lambda k: (k[0], k[1])):
        group = [c for c in by_face[key] if id(c) not in used_ids]
        if len(group) == 2:
            take_group(group)

    def find_single(v, u):
        return next((c for c in pool if id(c) not in used_ids and c.value == v and c.is_upper == u), None)

    for u in (False, True):
        for triad in ((2, 7, 10), (1, 2, 3)):
            found = [find_single(v, u) for v in triad]
            if all(found):
                take_group(found)

    rem_by_val = {}
    for card in pool:
        if id(card) not in used_ids:
            rem_by_val.setdefault(card.value, []).append(card)
    for v in sorted(rem_by_val):
        g = sorted(rem_by_val[v], key=lambda c: c.is_upper)
        if len(g) >= 2:
            take_group(g[:3])

    leftovers = sorted(
        [c for c in pool if id(c) not in used_ids],
        key=lambda c: (c.is_upper, c.value),
    )
    i = 0
    while i < len(leftovers):
        if (i + 2 < len(leftovers)
                and leftovers[i].is_upper == leftovers[i + 1].is_upper == leftovers[i + 2].is_upper
                and leftovers[i + 1].value == leftovers[i].value + 1
                and leftovers[i + 2].value == leftovers[i].value + 2):
            take_group(leftovers[i:i + 3])
            i += 3
        elif (i + 1 < len(leftovers)
              and leftovers[i].is_upper == leftovers[i + 1].is_upper
              and leftovers[i + 1].value - leftovers[i].value <= 2):
            take_group(leftovers[i:i + 2])
            i += 2
        else:
            take_group([leftovers[i]])
            i += 1

    while len(cols) > 11:
        singles = [idx for idx, g in enumerate(cols) if len(g) == 1]
        if len(singles) < 2:
            break
        a, b = singles[0], singles[1]
        cols[a].extend(cols[b])
        del cols[b]
    return cols


def extra_visible_cards_summary(player, public_state, target_card=None):
    """提取除自己手牌和自己明牌之外、场上其他可见牌（废牌+对手明牌）的统计，供题面展示。"""
    own = [0] * 20
    for c in player.raw_cards:
        own[(c.value - 1) * 2 + int(c.is_upper)] += 1
    for g in player.public_cards:
        for c in g[1:]:
            own[(c.value - 1) * 2 + int(c.is_upper)] += 1
    if target_card is not None:
        own[(target_card.value - 1) * 2 + int(target_card.is_upper)] += 1

    others = []
    for idx, total in enumerate(public_state.visible_counts):
        extra = max(0, total - own[idx])
        if extra > 0:
            v, u = idx // 2 + 1, bool(idx % 2)
            others.append((Card(v, u), extra, max(0, 4 - total)))
    return others


# ================= 错题本数据结构与持久化 =================
class MistakeBook:
    """自动记录实战中偏离最优解较大的出牌/吃牌失误，支持重练与标记已掌握。"""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path is not None else DEFAULT_BOOK_PATH
        self.items = []
        self.load()

    def load(self):
        if not self.path.is_file():
            self.items = []
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = raw if isinstance(raw, list) else []
        except Exception:
            self.items = []

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.items, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _signature(self, snapshot, mode):
        return (
            snapshot["kind"],
            tuple(tuple(c) for c in sorted(snapshot["hand"])),
            tuple((g[0], tuple(tuple(c) for c in g[1])) for g in snapshot.get("public_cards", [])),
            tuple(snapshot["visible_counts"]),
            tuple(snapshot.get("target_card", ())),
            mode,
        )

    def _add_item(self, item):
        sig = self._signature(item["snapshot"], item["mode"])
        for existing in self.items:
            if self._signature(existing["snapshot"], existing["mode"]) == sig:
                existing["mastered"] = False
                existing["chosen_label"] = item["chosen_label"]
                existing["reason"] = item["reason"]
                existing["timestamp"] = item["timestamp"]
                self.save()
                return existing
        self.items.insert(0, item)
        if len(self.items) > 120:
            self.items = self.items[:120]
        self.save()
        return item

    def record_discard_mistake(self, player, public_state, coach: DiscardCoach, chosen_card, mode="平衡"):
        best = coach.recommendation(mode)
        chosen = next((c for c in coach.choices if face(c["card"]) == face(chosen_card)), None)
        if best is None or chosen is None:
            return None
        if rank(chosen, mode) == rank(best, mode):
            return None

        tag = None
        if best["winning_copies"] > 0 and chosen["winning_copies"] == 0:
            tag = "漏听"
        elif best["winning_copies"] > 0 and chosen["winning_copies"] > 0:
            if mode == "快胡" and best["winning_copies"] - chosen["winning_copies"] >= 2:
                tag = "少听活张"
            elif mode == "多赢":
                best_avg = 2 * best["hu_value"] / best["winning_copies"]
                chosen_avg = 2 * chosen["hu_value"] / chosen["winning_copies"]
                if best_avg - chosen_avg >= 3.0:
                    tag = "弃高档选低档"
            elif best["hu_value"] - chosen["hu_value"] >= 6:
                tag = "听牌大亏"
        else:
            if best["shape_score"] - chosen["shape_score"] >= 6.0:
                tag = "拆牌大亏"

        if tag is None:
            return None

        snapshot = _snapshot_from_player(player, public_state, kind="discard")
        now = datetime.now().strftime("%m-%d %H:%M")
        item = {
            "id": f"m_{int(datetime.now().timestamp() * 1000)}_{len(self.items)}",
            "timestamp": now,
            "tag": tag,
            "category": "实战错题 · 出牌",
            "title": f"实战{tag}（{len(player.raw_cards)}张，曾打 {chosen_card.char}）",
            "mode": mode,
            "chosen_label": f"打 {chosen_card.char}",
            "best_label": f"打 {best['card'].char}",
            "reason": coach.review(chosen_card, mode),
            "snapshot": snapshot,
            "mastered": False,
            "attempts": 0,
        }
        return self._add_item(item)

    def record_chi_mistake(self, player, target_card, plans, public_state,
                           coach: ChiCoach, chosen_option, mode="平衡", source="接炮"):
        best = coach.recommendation(mode)
        if chosen_option.rating(mode) == best.rating(mode):
            return None

        tag = None
        best_pos = best.position(mode)
        chosen_pos = chosen_option.position(mode)
        if best.hu_now is not None and chosen_option.hu_now is None:
            tag = "吃牌漏胡"
        elif chosen_pos is None and best_pos is not None:
            tag = "吃完空手无胡"
        elif best_pos and chosen_pos:
            if best_pos["winning_copies"] > 0 and chosen_pos["winning_copies"] == 0:
                tag = "吃牌漏听" if chosen_option.plan is None else "吃牌拆听"
            elif best_pos["winning_copies"] > 0 and chosen_pos["winning_copies"] > 0:
                if best_pos["hu_value"] - chosen_pos["hu_value"] >= 6:
                    tag = "吃牌丢档"
            elif best_pos["shape_score"] - chosen_pos["shape_score"] >= 6.0:
                tag = "吃牌负收益"

        if tag is None:
            return None

        snapshot = _snapshot_from_player(
            player, public_state, kind="chi", target_card=target_card, source=source
        )
        now = datetime.now().strftime("%m-%d %H:%M")
        item = {
            "id": f"c_{int(datetime.now().timestamp() * 1000)}_{len(self.items)}",
            "timestamp": now,
            "tag": tag,
            "category": "实战错题 · 吃牌",
            "title": f"实战{tag}（{target_card.char}，曾选{chosen_option.title}）",
            "mode": mode,
            "chosen_label": chosen_option.title,
            "best_label": best.title,
            "reason": coach.review(chosen_option, mode),
            "snapshot": snapshot,
            "mastered": False,
            "attempts": 0,
        }
        return self._add_item(item)

    def add_manual_snapshot(self, snapshot, mode, chosen_label, best_label, reason, tag="复盘收藏"):
        """从局后复盘手动收藏任意一手局面到错题本。"""
        kind = snapshot["kind"]
        now = datetime.now().strftime("%m-%d %H:%M")
        hand_n = len(snapshot.get("hand", []))
        if kind == "chi":
            t = decode_card(snapshot["target_card"])
            category = "实战错题 · 吃牌"
            title = f"{tag}（{t.char}，曾选{chosen_label}）"
        elif kind == "baopai":
            category = "实战错题 · 爆牌"
            title = f"{tag}（开局爆牌，曾选{chosen_label}）"
        else:
            category = "实战错题 · 出牌"
            title = f"{tag}（{hand_n}张，曾{chosen_label}）"
        item = {
            "id": f"fav_{int(datetime.now().timestamp() * 1000)}_{len(self.items)}",
            "timestamp": now,
            "tag": tag,
            "category": category,
            "title": title,
            "mode": mode,
            "chosen_label": chosen_label,
            "best_label": best_label,
            "reason": reason,
            "snapshot": snapshot,
            "mastered": False,
            "attempts": 0,
        }
        return self._add_item(item)

    def pending_count(self):
        return sum(1 for item in self.items if not item.get("mastered"))

    def mark_attempt(self, item_id, correct):
        for item in self.items:
            if item["id"] == item_id:
                item["attempts"] = int(item.get("attempts", 0)) + 1
                if correct:
                    item["mastered"] = True
                self.save()
                return True
        return False

    def delete(self, item_id):
        before = len(self.items)
        self.items = [it for it in self.items if it["id"] != item_id]
        if len(self.items) != before:
            self.save()
            return True
        return False

    def clear_mastered(self):
        before = len(self.items)
        self.items = [it for it in self.items if not it.get("mastered")]
        if len(self.items) != before:
            self.save()
        return before - len(self.items)


# ================= 残局 & 大局观题目库 =================
@dataclass
class Puzzle:
    puzzle_id: str
    category: str
    title: str
    prompt: str
    tip: str
    snapshot: dict
    difficulty: str = "进阶"  # "大局观" | "进阶" | "基础"
    default_mode: str = "平衡"
    source_mistake_id: Optional[str] = None
    previous_wrong: Optional[str] = None
    step_no: int = 1


def _make_snapshot(hand_specs, public_specs=(), extra_visible_specs=(),
                   passed_chi=(), baopai=False, bottom_count=12,
                   kind="discard", target_spec=None, source="接炮"):
    hand = [Card(v, u) for v, u in hand_specs]
    public_cards = [[g_kind] + [Card(v, u) for v, u in g_cards] for g_kind, g_cards in public_specs]
    target = Card(target_spec[0], target_spec[1]) if target_spec is not None else None
    extra = [Card(v, u) for v, u in extra_visible_specs]

    player = Player(1, is_human=True)
    player.receive_cards(hand)
    player.public_cards = public_cards
    player.baopai = baopai
    player.passed_chi = set(passed_chi)
    player.sort_hand()

    visible = list(hand) + [c for g in public_cards for c in g[1:]] + extra
    if target is not None:
        visible.append(target)
    ps = PublicState.from_cards(visible, bottom_count=bottom_count)
    return _snapshot_from_player(player, ps, kind=kind, target_card=target, source=source)


def get_curated_puzzles():
    """16 道精选专题题：重点强化 11~18 张手牌的「中盘大局观」（顺子/大小搭/二七十/保将/红字综合权衡）。"""
    base_public = [
        ("吃牌", [(1, True), (2, True), (3, True)]),     # 6息
        ("碰牌", [(4, False), (4, False), (4, False)]),  # 1息
        ("碰牌", [(5, False), (5, False), (5, False)]),  # 1息
        ("碰牌", [(6, False), (6, False), (6, False)]),  # 1息
        ("碰牌", [(8, True), (8, True), (8, True)]),     # 3息
        ("碰牌", [(9, True), (9, True), (9, True)]),     # 3息
    ]

    puzzles = [
        # ============ 一、大局观（12~18 张大牌面，多路线交错） ============
        Puzzle(
            puzzle_id="macro_18_size_vs_seq",
            category="大局观",
            difficulty="大局观",
            title="大局观 1 · 18张满手：顺子与大小搭交错怎么拆？",
            prompt="仅 1 组明碰，手握 18 张牌！里面同时交织了「一二三」「二七十」、暗坎和「大小搭（五伍/六陆）」，打哪张能立刻最优进听？",
            tip="提示：先锁定高息骨架（暗坎、二七十、一二三），再看顺子与大小搭谁占用了公共牌，切忌盲目拆核心进张！",
            snapshot=_make_snapshot(
                hand_specs=[
                    (1, False), (2, False), (3, False),         # 小123 (3息)
                    (2, True), (7, True), (10, True),           # 大2710 (9息)
                    (4, True), (4, True), (4, True),            # 暗坎 肆 (9息)
                    (5, False), (5, True), (6, False), (6, True),  # 5/6 大小搭与顺子交错
                    (7, False), (8, False), (9, False),         # 小789 顺子
                    (8, True), (10, False),                     # 残张
                ],
                public_specs=[("碰牌", [(1, True), (1, True), (1, True)])],
                extra_visible_specs=[(5, False), (5, True), (8, True), (8, True)],
                bottom_count=15,
            ),
        ),
        Puzzle(
            puzzle_id="macro_18_kan_2710_fork",
            category="大局观",
            difficulty="大局观",
            title="大局观 2 · 18张中盘：拆孤张还是拆重复搭子？",
            prompt="18 张手牌包含两坎暗牌、多组顺子搭与大小搭，场上已有不少废牌。整体统筹全手牌，打哪张进张面最宽？",
            tip="提示：注意大小搭（同数字不同大小）和顺子搭的重叠关系，还要结合右上角废牌看看哪些搭子已经变薄。",
            snapshot=_make_snapshot(
                hand_specs=[
                    (2, False), (2, False), (2, False),         # 暗坎 小二 (9息)
                    (9, True), (9, True), (9, True),            # 暗坎 大玖 (9息)
                    (1, True), (2, True), (3, True),            # 大123 (6息)
                    (4, False), (5, False), (6, False),         # 小456
                    (5, True), (6, True), (7, True),            # 大567
                    (3, False), (3, False), (8, False),         # 对小三 + 孤张八
                ],
                public_specs=[("碰牌", [(10, True), (10, True), (10, True)])],
                extra_visible_specs=[(7, False), (9, False), (3, False)],
                bottom_count=14,
            ),
        ),
        Puzzle(
            puzzle_id="macro_16_keep_pair_after_zhao",
            category="大局观",
            difficulty="大局观",
            title="大局观 3 · 招牌后 17 张：留将与拆大小搭",
            prompt="你已经招了一组「肆」（胡牌必须留一对将！），手里 17 张牌里顺子、二七十、对子、大小搭混在一起，打哪张既保将牌又听最多好牌？",
            tip="提示：有招/隆后绝对不能拆掉唯一将牌；对比留不同对子作将时，剩余面子能组成的活张数与息数！",
            snapshot=_make_snapshot(
                hand_specs=[
                    (1, False), (2, False), (3, False),
                    (2, True), (7, True), (10, True),
                    (5, False), (6, False), (7, False),
                    (8, False), (8, False),                     # 将牌候选1
                    (9, True), (9, True),                       # 将牌候选2
                    (6, True), (6, True), (6, False),           # 大小搭/顺子交叉
                    (3, True),                                  # 孤张
                ],
                public_specs=[("招牌", [(4, True), (4, True), (4, True), (4, True)])],
                extra_visible_specs=[(9, True), (9, True), (6, True), (1, True)],
                bottom_count=13,
            ),
        ),
        Puzzle(
            puzzle_id="macro_15_red_and_mixed",
            category="大局观",
            difficulty="大局观",
            title="大局观 4 · 15张统筹：大小搭 + 二七十 + 红字卡点",
            prompt="2 组明牌 + 15 张手牌，手里红字较多，且「二/七/十」与「大小搭」多路纠缠。这一手打错一步就会少 1~2 档！",
            tip="提示：数清楚全手+明牌的红字数（记住 1/3/4/5/≥10 加档，2/6/7/8/9 不加档），同时兼顾听牌活张！",
            snapshot=_make_snapshot(
                hand_specs=[
                    (1, True), (2, True), (3, True),
                    (2, False), (7, False), (10, False),
                    (5, True), (5, True), (5, False),           # 大小搭 伍伍五
                    (6, False), (7, True), (8, False),
                    (8, True), (9, True), (10, True),
                ],
                public_specs=[
                    ("碰牌", [(4, False), (4, False), (4, False)]),
                    ("吃牌", [(1, False), (2, False), (3, False)]),
                ],
                extra_visible_specs=[(7, False), (6, True), (9, False)],
                bottom_count=12,
            ),
        ),
        Puzzle(
            puzzle_id="macro_15_multi_wait_route",
            category="大局观",
            difficulty="大局观",
            title="大局观 5 · 15张复合牌型：多面听牌路线抉择",
            prompt="手牌 15 张连成一片（四五六七八 + 大小搭 + 暗坎），至少有 4 种不同的拆牌听牌路线，哪种打法综合期望最高？",
            tip="提示：把 15 张手牌拆成 5 组看——有些牌能同时兼容顺子和大小搭，打出边缘废张往往能开出 3~4 面大听口！",
            snapshot=_make_snapshot(
                hand_specs=[
                    (1, True), (1, True), (1, True),            # 暗坎 壹 (9息)
                    (4, False), (5, False), (6, False),
                    (5, False), (6, False), (7, False),
                    (6, True), (7, True), (8, True),
                    (8, False), (9, False), (9, True),
                ],
                public_specs=[
                    ("碰牌", [(2, True), (2, True), (2, True)]),
                    ("碰牌", [(3, False), (3, False), (3, False)]),
                ],
                extra_visible_specs=[(4, False), (4, False), (7, False), (10, False)],
                bottom_count=11,
            ),
        ),
        Puzzle(
            puzzle_id="macro_12_passed_chi_trap",
            category="大局观",
            difficulty="大局观",
            title="大局观 6 · 12张中盘：带「过吃禁吃」限制的路线规划",
            prompt="12 张手牌正处于一向听关键期，但你本局已经「禁吃」了小三和肆！哪些搭子其实已经被锁死，该优先拆掉？",
            tip="提示：被禁吃的牌不能吃进成顺子（但仍可胡），所以单靠禁吃牌补齐的搭子价值大跌，应转向活搭！",
            snapshot=_make_snapshot(
                hand_specs=[
                    (1, False), (2, False),                     # 缺三（已禁吃！）
                    (3, True), (5, True),                       # 缺肆（已禁吃！）
                    (2, True), (7, True), (10, True),           # 大2710
                    (6, False), (7, False), (8, False),         # 小678
                    (8, True), (9, True),                       # 活两面搭 缺柒/拾
                ],
                public_specs=[
                    ("碰牌", [(4, False), (4, False), (4, False)]),
                    ("碰牌", [(5, False), (5, False), (5, False)]),
                    ("碰牌", [(1, True), (1, True), (1, True)]),
                ],
                passed_chi=[(3, False), (4, True)],
                extra_visible_specs=[(3, False), (4, True), (7, True)],
                bottom_count=13,
            ),
        ),

        # ============ 二、复杂吃牌大局观（多方案 / 连带比牌 / 11~15张） ============
        Puzzle(
            puzzle_id="macro_chi_14_multi_plan",
            category="吃牌抉择",
            difficulty="大局观",
            title="复杂吃牌 1 · 14张多吃法（顺子/大小搭/比牌/不吃）",
            prompt="手里 14 张牌，上家打出「六」，你同时可以用顺子吃、大小搭吃，还可能触发比牌！哪种吃法（或不吃）大局最好？",
            tip="提示：比较每种吃法吃完打出一张后的整体手牌结构——警惕把原本成型的顺子或高息搭子吃散！",
            snapshot=_make_snapshot(
                hand_specs=[
                    (1, False), (2, False), (3, False),
                    (2, True), (7, True), (10, True),
                    (4, False), (5, False), (7, False), (8, False),
                    (6, True), (6, True),
                    (9, False), (9, True),
                ],
                public_specs=[
                    ("碰牌", [(1, True), (1, True), (1, True)]),
                    ("碰牌", [(4, True), (4, True), (4, True)]),
                ],
                kind="chi",
                target_spec=(6, False),
                source="接炮",
                extra_visible_specs=[(3, False), (9, False), (9, True)],
                bottom_count=12,
            ),
        ),
        Puzzle(
            puzzle_id="macro_chi_14_bi_tradeoff",
            category="吃牌抉择",
            difficulty="大局观",
            title="复杂吃牌 2 · 14张手里已有「二」，吃「二」必触发比牌！",
            prompt="上家打出小「二」，你手里本身还有一张小「二」，吃牌就会触发「强制比牌」一口气亮出 6 张牌！值不值得吃？",
            tip="提示：手里有「一二三」+「二七十」双重机会时，触发比牌反而可能一次把 3 息 + 6 息全部落袋为安！",
            snapshot=_make_snapshot(
                hand_specs=[
                    (1, False), (2, False), (3, False),         # 可与目标二组成一二三 + 比二七十
                    (7, False), (10, False),
                    (4, True), (5, True), (6, True),
                    (8, False), (9, False),
                    (8, True), (8, True),
                    (5, False), (9, True),
                ],
                public_specs=[
                    ("碰牌", [(1, True), (1, True), (1, True)]),
                    ("碰牌", [(3, True), (3, True), (3, True)]),
                ],
                kind="chi",
                target_spec=(2, False),
                source="接炮",
                extra_visible_specs=[(7, False), (10, False)],
                bottom_count=13,
            ),
        ),
        Puzzle(
            puzzle_id="curated_chi_decline_keep_xi",
            category="吃牌抉择",
            difficulty="进阶",
            title="吃牌抉择 3 · 诱人的顺子吃不吃？",
            prompt="上家打出「四」，你可以用「二、三」吃成二三四，但手里已有「一、二、三、七、十」正在听小二！",
            tip="提示：吃掉「四」会拆掉 1-2-3 的 3 息，还因为多出一组 0 息明吃而丢掉「每组有胡子 +1 档」。",
            snapshot=_make_snapshot(
                hand_specs=[(1, False), (2, False), (3, False), (7, False), (10, False)],
                public_specs=base_public[:-1],
                kind="chi",
                target_spec=(4, False),
                source="接炮",
                bottom_count=9,
            ),
        ),
        Puzzle(
            puzzle_id="curated_chi_accept_tenpai",
            category="吃牌抉择",
            difficulty="进阶",
            title="吃牌抉择 4 · 关键一吃立刻进听",
            prompt="上家打出「三」，手牌「一、二、五、六、玖」，现在还没听牌，吃还是不吃？",
            tip="提示：吃成一二三不仅白捡 3 息，还能甩掉孤张「玖」立刻两面听「四 / 七」！",
            snapshot=_make_snapshot(
                hand_specs=[(1, False), (2, False), (5, False), (6, False), (9, True)],
                public_specs=base_public[:-1],
                kind="chi",
                target_spec=(3, False),
                source="接炮",
                bottom_count=12,
            ),
        ),

        # ============ 三、经典专题（何切 / 红字 / 记牌 / 爆牌） ============
        Puzzle(
            puzzle_id="curated_heqie_all_xi",
            category="何切取舍",
            difficulty="基础",
            title="收官何切 1 · 护「全组有胡子」冲高档",
            prompt="明牌 6 组全有胡子（15 息），手牌「一、二、四」，打哪张能同时拿到高息与「每组有胡子」加档？",
            tip="提示：留意 1-2-3 有 3 息，而 2-3-4 为 0 息；每组都有胡子能额外 +1 档！",
            snapshot=_make_snapshot(
                hand_specs=[(1, False), (2, False), (4, False)],
                public_specs=base_public,
                bottom_count=11,
            ),
        ),
        Puzzle(
            puzzle_id="curated_heqie_2710",
            category="何切取舍",
            difficulty="进阶",
            title="何切取舍 2 · 留「二七十」还是留普通顺子？",
            prompt="手牌「贰、柒、捌、玖、拾、陆」，已有 5 组明牌，打哪张听牌收益最高？",
            tip="提示：大字「贰柒拾」独占 9 息且带红字加成，优先保住二七十框架！",
            snapshot=_make_snapshot(
                hand_specs=[(2, True), (7, True), (8, True), (9, True), (10, True), (6, True)],
                public_specs=base_public[:-1],
                bottom_count=10,
            ),
        ),
        Puzzle(
            puzzle_id="curated_red_bonus_cut",
            category="红字卡点",
            difficulty="进阶",
            title="红字卡点 · 精准卡「1红加档」翻倍收益",
            prompt="老八开中红字数 ∈ {1, 3, 4, 5, ≥10} 加 1 档，2 张红字却不加档！手牌「五、六、七」，怎么打？",
            tip="提示：目前明牌已有 1 张红字(贰)，打掉小七可把最终红字卡在 1 张，而留小七会落入 2 红尴尬区。",
            snapshot=_make_snapshot(
                hand_specs=[(5, False), (6, False), (7, False)],
                public_specs=base_public,
                bottom_count=12,
            ),
        ),
        Puzzle(
            puzzle_id="curated_counting_dead_wait",
            category="记牌避死听",
            difficulty="基础",
            title="记牌避死听 1 · 识破绝张死听，果断改听活牌",
            prompt="手牌「一、二、三」，看似打三听一二三或打一听二三四，但仔细看场上已亮出的牌！",
            tip="提示：场上已经露出了 3 张小三，加上你手里这张共 4 张——小三已经绝张了！",
            snapshot=_make_snapshot(
                hand_specs=[(1, False), (2, False), (3, False)],
                public_specs=[
                    ("吃牌", [(1, True), (2, True), (3, True)]),
                    ("碰牌", [(3, False), (3, False), (3, False)]),
                    ("碰牌", [(5, False), (5, False), (5, False)]),
                    ("碰牌", [(6, False), (6, False), (6, False)]),
                    ("碰牌", [(8, True), (8, True), (8, True)]),
                    ("碰牌", [(9, True), (9, True), (9, True)]),
                ],
                bottom_count=10,
            ),
        ),
        Puzzle(
            puzzle_id="curated_counting_discards",
            category="记牌避死听",
            difficulty="进阶",
            title="记牌避死听 2 · 紧盯废牌堆避开枯井",
            prompt="手牌「四、五、六」，场上废牌已经扔出了 3 张「三」和 2 张「六」，打四还是打六？",
            tip="提示：数清两边待牌的未见张数——打六听「三(剩1)、六(剩1)」仅 2 张，打四听「四(剩3)、七(剩4)」足足 7 张！",
            snapshot=_make_snapshot(
                hand_specs=[(4, False), (5, False), (6, False)],
                public_specs=[
                    ("碰牌", [(2, True), (2, True), (2, True)]),
                    ("碰牌", [(7, True), (7, True), (7, True)]),
                    ("碰牌", [(8, False), (8, False), (8, False)]),
                    ("碰牌", [(9, False), (9, False), (9, False)]),
                    ("碰牌", [(8, True), (8, True), (8, True)]),
                    ("碰牌", [(9, True), (9, True), (9, True)]),
                ],
                extra_visible_specs=[(3, False), (3, False), (3, False), (6, False), (6, False)],
                bottom_count=8,
            ),
        ),
        Puzzle(
            puzzle_id="curated_baopai_value",
            category="爆牌判断",
            difficulty="进阶",
            title="爆牌判断 · 20张开局听牌，要不要爆牌？",
            prompt="手牌已满足起胡息且听「三」（未见 4 张），当前胡牌 3 档，爆牌可升 4 档（每家 8 点 → 14 点）。",
            tip="提示：活张充足且未达 5 档封顶时，爆牌 +1 档收益非常可观！",
            snapshot=_make_snapshot(
                hand_specs=[(1, False), (2, False)],
                public_specs=base_public,
                kind="baopai",
                bottom_count=19,
            ),
        ),
    ]
    return puzzles


def puzzle_from_mistake(item) -> Puzzle:
    snap = item["snapshot"]
    kind = snap["kind"]
    if kind == "chi":
        t = decode_card(snap["target_card"])
        prompt = f"【实战错题重练】上次面对「{t.char}」你选了「{item['chosen_label']}」（{item['tag']}），这次怎么选？"
    elif kind == "baopai":
        prompt = f"【实战错题重练】上次开局爆牌你选了「{item['chosen_label']}」（{item['tag']}），这次怎么选？"
    else:
        prompt = f"【实战错题重练】上次这手你选了「{item['chosen_label']}」（{item['tag']}），这次重新判断打哪张！"
    return Puzzle(
        puzzle_id=item["id"],
        category=item.get("category", "实战错题"),
        difficulty="实战",
        title=item["title"],
        prompt=prompt,
        tip=f"记录时间：{item.get('timestamp', '')} · 复盘目标：{item.get('mode', '平衡')}",
        snapshot=snap,
        default_mode=item.get("mode", "平衡"),
        source_mistake_id=item["id"],
        previous_wrong=item.get("chosen_label"),
    )


def puzzle_from_review_record(record, mode=None) -> Puzzle:
    """将局后复盘中的任意一步直接转化为可交互重推演的 Puzzle。"""
    snap = record["snapshot"]
    kind = snap["kind"]
    step = record.get("step", 1)
    chosen_label = record.get("label", "")
    use_mode = mode or record.get("mode", "平衡")
    if kind == "chi":
        t = decode_card(snap["target_card"])
        prompt = f"【实战第 {step} 步重演】当时面对「{t.char}」你选了「{chosen_label}」，现在重新试试别的吃法或过牌！"
    elif kind == "baopai":
        prompt = f"【实战第 {step} 步重演】当时开局听牌你选了「{chosen_label}」，现在重新权衡是否爆牌。"
    else:
        prompt = f"【实战第 {step} 步重演】当时手牌 {len(snap['hand'])} 张，你选了「{chosen_label}」，现在重新打一张并可继续往后推演！"
    return Puzzle(
        puzzle_id=f"review_step_{step}_{len(snap['hand'])}",
        category="实战复盘",
        difficulty="实战",
        title=f"实战第 {step} 步重推演 · {record.get('action', '')}",
        prompt=prompt,
        tip=f"原实战选择：{chosen_label} · 复盘目标：{use_mode}",
        snapshot=snap,
        default_mode=use_mode,
        previous_wrong=chosen_label,
    )


def generate_random_puzzle(kind_filter=None, stage="macro", seed=None) -> Puzzle:
    """从真实随机模拟对局中按阶段抽取有深度分差的实战局面。

    stage:
      - "macro":   中前盘大局观（11~20 张手牌，兼顾顺子/大小搭/二七十/暗坎统筹）
      - "chi":     复杂吃牌局面（8~20 张手牌，含多方案或关键吃/不吃抉择）
      - "endgame": 残局收官（3~10 张手牌，精准算听与防绝张）
      - None:      任意阶段
    """
    from game_core import GameCore

    rng = random.Random(seed)
    candidates = []
    if stage == "chi":
        kind_filter = "chi"

    def hand_matches_stage(n):
        if stage == "macro":
            return n >= 11
        if stage == "endgame":
            return 3 <= n <= 10
        return n >= 3

    for _ in range(24):
        if len(candidates) >= 3:
            break
        random.seed(rng.randint(1, 10**7))
        game = GameCore(human_id=0, total_rounds=1)
        game._log_handler = lambda msg: None
        orig_discard = game._do_discard
        orig_chi = game._choose_ai_chi

        def hook_discard(player):
            n = len(player.raw_cards)
            if kind_filter in (None, "discard") and hand_matches_stage(n):
                ps = game._ai_public_state(player)
                coach = DiscardCoach(player, ps)
                ordered_choices = ordered(coach.choices, "平衡")
                if len(ordered_choices) >= 3:
                    top, second = ordered_choices[0], ordered_choices[1]
                    interesting = (
                        (top["winning_copies"] > 0 and second["winning_copies"] == 0)
                        or (top["winning_copies"] > 0 and top["hu_value"] - second["hu_value"] >= 6)
                        or (top["winning_copies"] == 0 and top["shape_score"] - second["shape_score"] >= 5.0)
                    )
                    if interesting:
                        snap = _snapshot_from_player(player, ps, kind="discard")
                        tag = ("大局观 · 听牌冲刺" if top["winning_copies"] > 0 else "大局观 · 整体理牌") if n >= 11 else "残局收官"
                        candidates.append(Puzzle(
                            puzzle_id=f"rand_d_{rng.randint(1000, 999999)}",
                            category="大局观" if n >= 11 else "何切取舍",
                            difficulty="大局观" if n >= 11 else "进阶",
                            title=f"实战抽题（{n}张）· {tag}",
                            prompt=f"真实牌局实况：你当前手牌 {n} 张、副露 {len(player.public_cards)} 组、底牌剩 {ps.bottom_count} 张，打哪张大局最优？",
                            tip="提示：先在心里把顺子、大小搭、暗坎与二七十归类，再结合右上角已亮出的牌判断舍谁！",
                            snapshot=snap,
                        ))
            return orig_discard(player)

        def hook_chi(player, target_card, chi_plans):
            n = len(player.raw_cards)
            if kind_filter in (None, "chi") and chi_plans and (stage != "endgame" or n <= 10):
                ps = game._ai_public_state(player, visible_card=target_card)
                coach = ChiCoach(player, target_card, chi_plans, ps)
                rated = sorted(coach.options, key=lambda o: o.rating("平衡"), reverse=True)
                if len(rated) >= 2:
                    top, second = rated[0], rated[1]
                    tp, sp = top.position("平衡"), second.position("平衡")
                    interesting = (
                        len(chi_plans) >= 2
                        or (top.hu_now is not None and second.hu_now is None)
                        or (tp and sp and tp["winning_copies"] > 0 and sp["winning_copies"] == 0)
                        or (tp and sp and tp["winning_copies"] > 0 and tp["hu_value"] - sp["hu_value"] >= 6)
                        or (tp and sp and tp["shape_score"] - sp["shape_score"] >= 5.0)
                    )
                    if interesting:
                        snap = _snapshot_from_player(
                            player, ps, kind="chi", target_card=target_card, source="接炮"
                        )
                        candidates.append(Puzzle(
                            puzzle_id=f"rand_c_{rng.randint(1000, 999999)}",
                            category="吃牌抉择",
                            difficulty="大局观" if n >= 11 else "进阶",
                            title=f"实战抽题（{n}张）· 面对「{target_card.char}」怎么选？",
                            prompt=f"真实牌局实况：手牌 {n} 张，场上亮出「{target_card.char}」（底牌剩 {ps.bottom_count} 张），选哪种吃法还是直接不吃？",
                            tip="提示：对比吃牌后的剩余手牌骨架、听牌活张、新增息数与过吃禁吃代价。",
                            snapshot=snap,
                        ))
            return orig_chi(player, target_card, chi_plans)

        game._do_discard = hook_discard
        game._choose_ai_chi = hook_chi
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            game.play_one_round()

    if candidates:
        return rng.choice(candidates)
    pool = [p for p in get_curated_puzzles() if stage != "macro" or p.difficulty == "大局观"]
    return rng.choice(pool or get_curated_puzzles())


def advance_puzzle_step(puzzle: Puzzle, chosen_answer, mode="平衡", seed=None) -> Optional[Puzzle]:
    """多步连续推演：执行本手选择后，从剩余未见牌中模拟推进到你的下一个关键抉择点！"""
    player, ps, coach, target = build_puzzle_context(puzzle)
    kind = puzzle.snapshot["kind"]
    counts = list(ps.visible_counts)
    bottom_left = ps.bottom_count

    # 1. 执行本步动作
    if kind == "discard":
        card = next((c for c in player.raw_cards if face(c) == face(chosen_answer)), None)
        if card is None:
            return None
        player.discard_card(card)
    elif kind == "chi":
        if chosen_answer.plan is None:
            player.add_passed_chi(target)
        else:
            player.action_chi(target, chosen_answer.plan, announce=False)
            # 吃完牌后立刻进入下一步：由玩家自己选择打哪张！
            if len(player.raw_cards) >= 2:
                next_ps = PublicState(tuple(counts), bottom_left)
                snap = _snapshot_from_player(player, next_ps, kind="discard")
                return Puzzle(
                    puzzle_id=f"{puzzle.puzzle_id}_step{puzzle.step_no + 1}",
                    category=puzzle.category,
                    difficulty=puzzle.difficulty,
                    title=f"{puzzle.title.split(' · ')[0]} · 第 {puzzle.step_no + 1} 步（吃完出牌）",
                    prompt=f"你刚才选择了「{chosen_answer.title}」，现在轮到你打出一张手牌，怎么打延续大局？",
                    tip="提示：结合刚亮出的副露与手牌剩余结构，选择最顺畅的出牌。",
                    snapshot=snap,
                    default_mode=mode,
                    step_no=puzzle.step_no + 1,
                )
            return None
    elif kind == "baopai":
        return None

    # 2. 模拟其他两家过牌 + 下一张关键来牌（从未见牌中抽取一张能触发吃/碰/招或有意义的牌）
    rng = random.Random(seed)
    unseen_pool = []
    for idx, seen in enumerate(counts):
        rem = max(0, 4 - seen)
        v, u = idx // 2 + 1, bool(idx % 2)
        unseen_pool.extend([(v, u)] * rem)
    if not unseen_pool or bottom_left <= 1 or len(player.raw_cards) < 3:
        return None

    # 模拟 1~2 张对手弃牌增加真实残张变化
    rng.shuffle(unseen_pool)
    for _ in range(min(2, max(0, len(unseen_pool) - 3))):
        dv, du = unseen_pool.pop()
        counts[(dv - 1) * 2 + int(du)] += 1
        bottom_left = max(1, bottom_left - 1)

    # 优先找一张玩家能吃或能碰的牌，让连续推演立刻产生下一个有意义的决策点
    rng.shuffle(unseen_pool)
    for v, u in unseen_pool:
        incoming = Card(v, u)
        if player.check_hu(incoming)[0]:
            continue
        if not player.baopai and player.check_peng(incoming):
            counts[(v - 1) * 2 + int(u)] += 1
            bottom_left = max(1, bottom_left - 1)
            player.action_peng(incoming)
            if len(player.raw_cards) >= 2:
                next_ps = PublicState(tuple(counts), bottom_left)
                snap = _snapshot_from_player(player, next_ps, kind="discard")
                return Puzzle(
                    puzzle_id=f"{puzzle.puzzle_id}_step{puzzle.step_no + 1}",
                    category=puzzle.category,
                    difficulty=puzzle.difficulty,
                    title=f"{puzzle.title.split(' · ')[0]} · 第 {puzzle.step_no + 1} 步（碰「{incoming.char}」后出牌）",
                    prompt=f"推进到下一巡：场上来了一张「{incoming.char}」触发了强制碰牌！碰完后你现在手牌 {len(player.raw_cards)} 张，打哪张？",
                    tip="提示：碰牌后手牌变短、明息增加，重新审视剩余搭子与听牌路线！",
                    snapshot=snap,
                    default_mode=mode,
                    step_no=puzzle.step_no + 1,
                )
        if not player.baopai and player.check_chi_all(incoming):
            counts[(v - 1) * 2 + int(u)] += 1
            bottom_left = max(1, bottom_left - 1)
            next_ps = PublicState(tuple(counts), bottom_left)
            snap = _snapshot_from_player(
                player, next_ps, kind="chi", target_card=incoming, source="接炮"
            )
            return Puzzle(
                puzzle_id=f"{puzzle.puzzle_id}_step{puzzle.step_no + 1}",
                category=puzzle.category,
                difficulty=puzzle.difficulty,
                title=f"{puzzle.title.split(' · ')[0]} · 第 {puzzle.step_no + 1} 步（来牌「{incoming.char}」）",
                prompt=f"推进到下一巡：上家打出「{incoming.char}」（底牌剩 {bottom_left} 张），延续你的大局思路，吃还是不吃？",
                tip="提示：结合刚才打出的牌（已禁吃）和当前整体手牌结构决定是否吃牌。",
                snapshot=snap,
                default_mode=mode,
                step_no=puzzle.step_no + 1,
            )
    return None


def build_puzzle_context(puzzle: Puzzle):
    """把 Puzzle 快照重建为 (player, public_state, coach, target_card)。"""
    snap = puzzle.snapshot
    player = _reconstruct_player(snap)
    ps = _public_state_from_dict(snap)
    kind = snap["kind"]
    target = decode_card(snap["target_card"]) if "target_card" in snap else None

    if kind == "discard":
        coach = DiscardCoach(player, ps)
    elif kind == "chi":
        plans = player.check_chi_all(target)
        coach = ChiCoach(player, target, plans, ps)
    elif kind == "baopai":
        coach = BaopaiCoach(player, ps)
    else:
        raise ValueError(f"未知残局类型: {kind}")
    return player, ps, coach, target


def _format_top_discard_lines(player, ps, coach: DiscardCoach, chosen_card, mode):
    """生成 Top 3 候选出牌大局对比 + 最优拆牌骨架摘要。"""
    ranked = ordered(coach.choices, mode)
    lines = [f"【{mode}目标 · Top 3 大局对比】"]
    for idx, c in enumerate(ranked[:3], start=1):
        card = c["card"]
        mark = " ★最优" if idx == 1 else ""
        if face(card) == face(chosen_card):
            mark += " [你选]"
        if c["winning_copies"]:
            avg = 2 * c["hu_value"] / c["winning_copies"]
            waits = "、".join(f"{Card(v, u).char}({n})" for v, u, n, *_ in c["waiting_cards"][:4])
            lines.append(
                f"  {idx}. 打「{card.char}」{mark}：已听 {waits}（共{c['winning_copies']}张，均得 {avg:.1f} 点）"
            )
        else:
            lines.append(
                f"  {idx}. 打「{card.char}」{mark}：未听，整体牌型潜力分 {c['shape_score']:.1f}"
            )
    # 展示最优出牌后的整体手牌骨架（坎/顺子/大小搭/对子/搭子），帮玩家直观建立大局观
    best_card = ranked[0]["card"]
    rem = list(player.raw_cards)
    for x in rem:
        if face(x) == face(best_card):
            rem.remove(x)
            break
    plan_text = hand_plan(rem, ps, set(player.passed_chi) | {face(best_card)})
    compact_plan = " | ".join(line.strip() for line in plan_text.splitlines() if line.strip())
    lines.append(f"【打「{best_card.char}」后的大局骨架】{compact_plan}")
    return "\n".join(lines)


def _format_top_chi_lines(coach: ChiCoach, chosen_option, mode):
    ranked = sorted(coach.options, key=lambda o: o.rating(mode), reverse=True)
    lines = [f"【{mode}目标 · 吃牌方案对比】"]
    for idx, opt in enumerate(ranked[:3], start=1):
        mark = " ★最优" if idx == 1 else ""
        if opt is chosen_option:
            mark += " [你选]"
        summary = opt.summary(mode).replace("\n", " · ")
        lines.append(f"  {idx}. {opt.title}（{opt.description}）{mark} → {summary}")
    return "\n".join(lines)


def _has_dead_wait_after_discard(player, ps, discard_card):
    """检查打出 discard_card 后，是否陷入了“看似听牌实则待牌已绝张”的死听。"""
    zero_faces = [
        (idx // 2 + 1, bool(idx % 2))
        for idx, cnt in enumerate(ps.visible_counts)
        if cnt >= 4
    ]
    if not zero_faces:
        return False
    sim = player.copy_for_analysis()
    target = next((c for c in sim.raw_cards if face(c) == face(discard_card)), None)
    if target is None:
        return False
    sim.raw_cards.remove(target)
    for v, u in zero_faces:
        if sim.check_hu(Card(v, u))[0]:
            return True
    return False


def pick_proverb(player, ps, kind, coach, chosen=None, mode="平衡"):
    """结合当前局面的牌型特征，匹配一条最贴切的泸州大贰实战口诀。

    返回 dict: {"tag": ..., "motto": ..., "note": ...}
    """
    def make(tag, motto, note):
        return {"tag": tag, "motto": motto, "note": note}

    if kind == "baopai":
        if coach.total_copies == 0:
            return make(
                "爆牌口诀",
                "听口已绝莫盲爆，留活路比锁手高",
                "当前待牌在场上已无未见张，爆牌会锁死吃碰改听，反而不划算。",
            )
        if coach.recommend_baopai():
            return make(
                "爆牌口诀",
                "开局听活未封顶，果断爆牌多一档",
                "开局即听且活张充足、尚未到 5 档封顶时，爆牌白赚 1 档收益非常可观。",
            )
        return make(
            "爆牌口诀",
            "五档封顶不必爆，留手防变最稳妥",
            "当前待牌已经达到 5 档封顶，爆牌无法再加点，不爆反而保留调整空间。",
        )

    all_pub_xi = bool(player.public_cards) and all(
        rules.get_group_xi(g[0], g[1:]) > 0 for g in player.public_cards
    )

    if kind == "discard":
        ranked = ordered(coach.choices, mode)
        if not ranked:
            return make("大局口诀", "先定暗坎与二七十，再留两面大小搭", "稳住核心高息骨架，再理顺剩余搭子。")
        best = ranked[0]
        chosen_c = (next((c for c in coach.choices if face(c["card"]) == face(chosen)), None)
                    if chosen is not None else None)
        comp = chosen_c if (chosen_c is not None and chosen_c is not best) else (ranked[1] if len(ranked) > 1 else None)

        # 1. 绝张死听 / 记牌数废
        if best["winning_copies"] > 0:
            if comp is not None and comp["winning_copies"] == 0 and _has_dead_wait_after_discard(player, ps, comp["card"]):
                return make(
                    "记牌口诀",
                    "三张已亮莫死等，绝张变废早换听",
                    "场上已亮满 4 张的牌绝不会再摸到，别守着绝张死听，果断转听活牌。",
                )
            if comp is not None and comp["winning_copies"] > 0 and best["winning_copies"] - comp["winning_copies"] >= 2:
                return make(
                    "记牌口诀",
                    "两头听口先数废，避开枯井听活水",
                    f"打「{best['card'].char}」听 {best['winning_copies']} 张活牌，比打「{comp['card'].char}」（{comp['winning_copies']} 张）活水多得多。",
                )

        # 2. 有招/隆必须留将
        if player.has_four_group():
            return make(
                "留将口诀",
                "一招一隆须留将，唯一对子莫轻拆",
                "招过或隆过牌后胡牌必须配一对将牌，切忌把唯一对子拆散导致断胡路。",
            )

        # 3. 红字卡点（1/3/4/5/≥10 加档，2 红与 6~9 红不加档）
        if best["winning_copies"] > 0 and comp is not None and comp["winning_copies"] > 0:
            best_avg = 2 * best["hu_value"] / best["winning_copies"]
            comp_avg = 2 * comp["hu_value"] / comp["winning_copies"]
            if best_avg > comp_avg + 0.5 and best["card"].is_red != comp["card"].is_red:
                red_all = player.count_red_all()
                if red_all in (2, 3, 4, 5, 6, 10):
                    return make(
                        "红字口诀",
                        "红字一三四五加，二红尴尬十红狂",
                        f"老八开中 1/3/4/5/≥10 红加 1 档、2 红与 6~9 红不加档；当前手+明牌共 {red_all} 红，舍红留黑差一整档！",
                    )

        # 4. 保「每组有胡子 +1 档」或「十息二档」
        if all_pub_xi and best["winning_copies"] > 0:
            best_tiers = [w[4] for w in best["waiting_details"]]
            comp_tiers = [w[4] for w in comp["waiting_details"]] if (comp and comp["winning_copies"]) else []
            if comp_tiers and max(best_tiers) > max(comp_tiers):
                return make(
                    "满胡口诀",
                    "明牌全息别破格，保住有息多一档",
                    "你已有明牌每组都带息，收官继续凑一二三/二七十或碰坎，能白赚「每组有胡子 +1 档」。",
                )

        # 5. 过吃禁吃陷阱
        if player.passed_chi and best["winning_copies"] == 0:
            return make(
                "过吃口诀",
                "打出过吃永禁吃，留作胡口仍有效",
                "已禁吃的牌不能再吃进成顺，依赖它的搭子价值大跌，优先拆禁吃死搭、转留活搭。",
            )

        # 6. 保二七十 / 一二三 / 暗坎高息骨架
        hand_faces = {face(c) for c in player.raw_cards}
        has_2710 = any(all((v, u) in hand_faces for v in (2, 7, 10)) for u in (False, True))
        if has_2710 and (
            best["card"].value not in (2, 7, 10)
            and (comp is not None and comp["card"].value in (2, 7, 10))
        ):
            return make(
                "息数口诀",
                "先保暗坎二七十，再看顺子大小搭",
                "二七十（小6/大9息）与暗坎是凑够 10 息起胡与冲高档的命脉，优先保住别轻易拆散。",
            )

        # 7. 漏听
        if best["winning_copies"] > 0 and chosen_c is not None and chosen_c["winning_copies"] == 0:
            return make(
                "听牌口诀",
                "能听先听莫贪散，活张在手胡得快",
                f"这手打「{best['card'].char}」已可直接听 {best['winning_copies']} 张活牌，先确保进听再挑高档。",
            )

        # 8. 通用大局观 / 收官口诀
        if len(player.raw_cards) >= 11:
            return make(
                "大局口诀",
                "先定暗坎与二七十，再留两面大小搭",
                "中前盘牌多时先锁定暗坎与高息三张，优先甩孤张边缘牌，少拆兼顾顺子和大小搭的联络张。",
            )
        return make(
            "收官口诀",
            "宁留两面活进张，不守边卡独一张",
            "中后盘进张机会有限，保留两面听或带息好搭，果断舍弃低效孤张。",
        )

    if kind == "chi":
        best = coach.recommendation(mode)
        if best.hu_now is not None:
            return make(
                "吃牌口诀",
                "明吃成胡别犹豫，落袋为安最实在",
                "这手吃完即可直接全明牌胡，第一时间落袋为安，绝不要误点过牌。",
            )
        if best.plan is None and all_pub_xi and any(o.plan is not None and o.added_xi == 0 for o in coach.options):
            return make(
                "满胡口诀",
                "明吃零息毁满胡，保住有息多一档",
                "你已有明牌全都有息，若吃进一组 0 息普通顺子，会直接丢掉「每组有胡子 +1 档」。",
            )
        if best.plan is not None and len(best.plan) > 1:
            return make(
                "比牌口诀",
                "手中有牌吃必比，顺带落息反赚番",
                "手里已有同面牌时吃牌会触发比牌；若能顺势把一二三或二七十一起落袋，反而大赚息数。",
            )
        if best.plan is not None and best.added_xi >= 3:
            return make(
                "息数口诀",
                "二七十与一二三，有息明吃优先落",
                f"这手吃进直接新增 {best.added_xi} 息，既稳凑 10 息起胡底线，又加快整体进听。",
            )
        if best.plan is None:
            return make(
                "吃牌口诀",
                "无息散吃慎出手，莫把好搭吃成孤",
                "普通顺子 0 息且会暴露手牌；吃不进听或会拆散原有好骨架时，宁可过吃保形。",
            )
        best_pos = best.position(mode)
        if best_pos and best_pos["winning_copies"] > 0:
            return make(
                "吃牌口诀",
                "一吃进听莫迟疑，先手听牌占大机",
                f"吃完后立刻听 {best_pos['winning_copies']} 张活牌，抢先听牌往往比贪大牌更容易胡出。",
            )
        return make(
            "吃牌口诀",
            "吃牌先看后一手，牌型变顺才出手",
            "吃牌后要立刻打出一张，务必先想好吃完打哪张、剩余手牌是否更通顺。",
        )

    return make("大局口诀", "先定暗坎与二七十，再留两面大小搭", "统筹全局再做取舍。")


def evaluate_puzzle_answer(puzzle: Puzzle, answer, mode="平衡"):
    """按真实引擎判定玩家作答，接受所有并列最优解，并返回大局观 Top-3 对比与情境口诀。"""
    player, ps, coach, _ = build_puzzle_context(puzzle)
    kind = puzzle.snapshot["kind"]
    proverb = pick_proverb(player, ps, kind, coach, chosen=answer, mode=mode)

    if kind == "discard":
        best = coach.recommendation(mode)
        rec_faces = coach.recommended_faces(mode)
        correct = face(answer) in rec_faces
        best_names = " / ".join(Card(v, u).char for v, u in sorted(rec_faces))
        top_text = _format_top_discard_lines(player, ps, coach, answer, mode)
        return {
            "correct": correct,
            "headline": f"✅ 答对了！打「{answer.char}」正是 {mode} 目标下的最优大局解。"
                        if correct else f"❌ 这手建议打「{best_names}」（你选了打「{answer.char}」）",
            "explanation": coach.review(answer, mode) + "\n" + top_text,
            "full_analysis": coach.details(mode),
            "best_label": f"打 {best_names}" if best else "",
            "best_answer": best["card"] if best else None,
            "proverb": proverb,
        }

    if kind == "chi":
        best = coach.recommendation(mode)
        best_rating = best.rating(mode)
        correct = answer.rating(mode) == best_rating
        tied = [o.title for o in coach.options if o.rating(mode) == best_rating]
        best_names = " / ".join(tied)
        top_text = _format_top_chi_lines(coach, answer, mode)
        return {
            "correct": correct,
            "headline": f"✅ 答对了！选「{answer.title}」正是 {mode} 目标下的最优解。"
                        if correct else f"❌ 这手建议选「{best_names}」（你选了「{answer.title}」）",
            "explanation": coach.review(answer, mode) + "\n" + top_text,
            "full_analysis": coach.details(mode),
            "best_label": best_names,
            "best_answer": best,
            "proverb": proverb,
        }

    if kind == "baopai":
        rec = coach.recommend_baopai()
        correct = bool(answer) == rec
        best_label = "爆牌" if rec else "不爆牌"
        chosen_label = "爆牌" if answer else "不爆牌"
        title, detail = coach.summary()
        return {
            "correct": correct,
            "headline": f"✅ 判断准确！「{chosen_label}」是最优选择。"
                        if correct else f"❌ 这手建议「{best_label}」（你选了「{chosen_label}」）",
            "explanation": f"{title}。{detail}",
            "full_analysis": coach.details(mode),
            "best_label": best_label,
            "best_answer": rec,
            "proverb": proverb,
        }

    raise ValueError(f"未知残局类型: {kind}")
