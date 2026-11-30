"""Tests for offline multi-personality AI profiles and GameCore/UI integration."""
import contextlib
import io
import random
import unittest

from ai import AI, AI_PERSONALITIES, PublicState, resolve_personality
from card import Card
from game_core import GameCore
from player import Player


def cards(values, upper=False):
    return [Card(v, upper) for v in values]


def positive_public():
    return [
        ["吃牌", *cards((1, 2, 3), True)],
        ["碰牌", *cards((4, 4, 4))],
        ["碰牌", *cards((5, 5, 5))],
        ["碰牌", *cards((6, 6, 6))],
        ["碰牌", *cards((8, 8, 8), True)],
        ["碰牌", *cards((9, 9, 9), True)],
    ]


class AIPersonalityTests(unittest.TestCase):
    def test_fast_vs_big_personality_diverges_on_speed_vs_tier_tradeoff(self):
        # 手牌 一、二、三 + 6组全有胡子明牌：
        # 打「一」听 一(3张,3档8点)/四(4张,2档5点) 共 7 张活牌（速度快、均点 6.29）；
        # 打「三」听 三(3张,保一二三+每组有胡子,3档8点)（仅 3 张、但均点 8.0 更高！）
        player = Player(1)
        player.public_cards = positive_public()
        player.receive_cards(cards((1, 2, 3)))
        player.sort_hand()
        ps = PublicState.from_cards(player.raw_cards + [c for g in player.public_cards for c in g[1:]])

        fast_pick = AI.select_discard(player, ps, personality="fast")
        big_pick = AI.select_discard(player, ps, personality="big")

        self.assertEqual((fast_pick.value, fast_pick.is_upper), (1, False))
        # 打「二」或打「三」均为保 1-2-3 + 每组有胡子的高档 3 张听口（大牌流额外偏好舍红卡 1 红，选打「二」）
        self.assertIn((big_pick.value, big_pick.is_upper), ((2, False), (3, False)))
        self.assertNotEqual((fast_pick.value, fast_pick.is_upper), (big_pick.value, big_pick.is_upper))

    def test_stealth_declines_zero_xi_chi_while_fast_takes_it(self):
        # 中盘手牌（未听）：面对上家打出普通 0 息顺子张「六」，快胡积极吃进提速，闷牌拒绝露底
        player = Player(1)
        player.public_cards = [
            ["碰牌", *cards((1, 1, 1), True)],
            ["碰牌", *cards((9, 9, 9), True)],
        ]
        player.receive_cards([
            Card(4, False), Card(5, False),
            Card(2, True), Card(7, True),
            Card(8, False), Card(8, False),
            Card(3, True), Card(5, True),
            Card(10, False), Card(1, False),
            Card(9, False), Card(4, True),
            Card(6, True), Card(10, True),
        ])
        player.sort_hand()
        target = Card(6, False)
        plans = player.check_chi_all(target)
        self.assertTrue(plans)
        ps = PublicState.from_cards(
            player.raw_cards + [c for g in player.public_cards for c in g[1:]] + [target]
        )

        fast_plan = AI.choose_chi_with_state(player, target, plans, ps, personality="fast")
        stealth_plan = AI.choose_chi_with_state(player, target, plans, ps, personality="stealth")
        self.assertIsNotNone(fast_plan)
        self.assertIsNone(stealth_plan)

    def test_baopai_threshold_respects_personality(self):
        # 开局听「三」，场上已见 3 张小三 -> 仅剩 1 张未见活牌，且未达 5 档封顶
        player = Player(1)
        player.public_cards = positive_public()
        player.receive_cards(cards((1, 2)))
        player.sort_hand()
        visible = (
            player.raw_cards
            + [c for g in player.public_cards for c in g[1:]]
            + cards((3, 3, 3))
        )
        ps = PublicState.from_cards(visible, bottom_count=19)

        self.assertTrue(AI.want_baopai(player, ps, personality="big"))
        self.assertFalse(AI.want_baopai(player, ps, personality="fast"))
        self.assertFalse(AI.want_baopai(player, ps, personality="stealth"))

    def test_full_ai_game_with_mixed_personalities_runs_cleanly(self):
        for seed in (101, 202, 303):
            random.seed(seed)
            game = GameCore(
                human_id=0,
                total_rounds=1,
                ai_personalities={1: "fast", 2: "big", 3: "stealth"},
            )
            self.assertEqual(game.get_ai_personality(1).key, "fast")
            self.assertEqual(game.get_ai_personality(2).key, "big")
            self.assertEqual(game.get_ai_personality(3).key, "stealth")
            with contextlib.redirect_stdout(io.StringIO()):
                game.play_one_round()
            # 整副 80 张牌守恒校验
            total_cards = (
                len(game.bottom_cards)
                + sum(len(p.raw_cards) + sum(len(g) - 1 for g in p.public_cards) for p in game.players)
                + sum(len(pile) for pile in game.discard_piles.values())
            )
            # 若有人胡牌，胡牌张可能被并入结算但仍来自底牌或手牌，范围应在 79~80
            self.assertIn(total_cards, (79, 80))

    def test_unknown_personality_raises_and_gui_random_assigns_two_distinct_profiles(self):
        with self.assertRaises(ValueError):
            resolve_personality("nonexistent")

        from ui import _build_game_from_config
        game = _build_game_from_config({
            "human_id": 1,
            "total_rounds": 1,
            "ai_strategy": "counting",
            "ai_personality": "random",
        })
        p2 = game.get_ai_personality(2).key
        p3 = game.get_ai_personality(3).key
        self.assertIn(p2, AI_PERSONALITIES)
        self.assertIn(p3, AI_PERSONALITIES)
        self.assertNotEqual(p2, p3)


if __name__ == "__main__":
    unittest.main()
