"""Winning-card provenance determines peng/kan and zhao/long xi."""
from collections import Counter
import unittest
from unittest.mock import Mock

from card import Card
from game_core import GameCore
import hu_check
from player import Player


def cards(values, upper=False):
    return [Card(value, upper) for value in values]


def exposed_groups():
    return [["吃牌", *cards((1, 2, 3), True)],
            ["碰牌", *cards((4, 4, 4))],
            ["碰牌", *cards((5, 5, 5))],
            ["碰牌", *cards((6, 6, 6))],
            ["碰牌", *cards((8, 8, 8), True)],
            ["碰牌", *cards((9, 9, 9), True)]]


class WinningXiTests(unittest.TestCase):
    def player(self, values, upper=True, public=None):
        player = Player(1)
        player.receive_cards(cards(values, upper))
        player.public_cards = exposed_groups() if public is None else public
        player.sort_hand()
        return player

    def test_two_big_fours_plus_winning_card_score_three_in_both_solvers(self):
        incoming = Card(4, True)
        hand = cards((4, 4), True) + [incoming]
        self.assertEqual(hu_check.best_live_xi_split(hand, False, winning_card=incoming), (True, 3))
        ok, xi, groups = hu_check.best_live_xi_split_with_plan(hand, False, winning_card=incoming)
        self.assertTrue(ok)
        self.assertEqual(xi, 3)
        self.assertEqual(groups[0]["kind"], "碰牌")
        self.assertIn(incoming, groups[0]["cards"])

    def test_all_red_and_case_categories_use_peng_xi_for_winning_triplets(self):
        for upper, value, expected in ((False, 4, 1), (True, 4, 3), (False, 7, 6), (True, 7, 9)):
            with self.subTest(upper=upper, value=value):
                incoming = Card(value, upper)
                hand = cards((value, value), upper) + [incoming]
                self.assertEqual(hu_check.best_live_xi_split(hand, False, winning_card=incoming), (True, expected))
                for full_xi in (False, True):
                    ok, xi, groups = hu_check.best_live_xi_split_with_plan(
                        hand, False, full_xi, winning_card=incoming)
                    self.assertTrue(ok)
                    self.assertEqual(xi, expected)
                    self.assertEqual(groups[0]["kind"], "碰牌")

    def test_three_original_big_fours_still_score_nine_as_kan(self):
        hand = cards((4, 4, 4), True)
        self.assertEqual(hu_check.best_live_xi_split(hand, False), (True, 9))
        ok, xi, groups = hu_check.best_live_xi_split_with_plan(hand, False)
        self.assertTrue(ok)
        self.assertEqual((xi, groups[0]["kind"]), (9, "坎"))

    def test_other_original_kan_is_not_downgraded(self):
        incoming = Card(4, True)
        hand = cards((4, 4, 5, 5, 5), True) + [incoming]
        self.assertEqual(hu_check.best_live_xi_split(hand, False, winning_card=incoming), (True, 12))
        _, xi, groups = hu_check.best_live_xi_split_with_plan(hand, False, winning_card=incoming)
        self.assertEqual(xi, 12)
        self.assertEqual(sorted((g["kind"], g["xi"]) for g in groups), [("坎", 9), ("碰牌", 3)])

    def test_winning_card_in_a_sequence_is_not_forced_into_a_peng(self):
        incoming = Card(4, True)
        hand = cards((4, 4, 2, 3, 3, 5, 5, 6), True) + [incoming]
        self.assertEqual(hu_check.best_live_xi_split(hand, False, winning_card=incoming), (True, 0))
        _, xi, groups = hu_check.best_live_xi_split_with_plan(hand, False, winning_card=incoming)
        self.assertEqual(xi, 0)
        self.assertTrue(all(g["kind"] == "顺子" for g in groups))
        self.assertEqual(Counter(id(c) for c in hand), Counter(id(c) for g in groups for c in g["cards"]))

    def test_real_21_card_hu_check_and_settlement_both_count_big_four_peng(self):
        player = self.player((4, 4))
        incoming = Card(4, True)
        self.assertEqual(player.check_hu(incoming)[:3], (True, 18, 3))
        scoring = player.get_hu_scoring(incoming)
        self.assertEqual((scoring["xi"], scoring["live_xi"]), (18, 3))
        winning_group = next(g for g in scoring["groups"] if incoming in g["cards"])
        self.assertEqual((winning_group["kind"], winning_group["xi"]), ("碰牌", 3))
        self.assertTrue(scoring["no_kan_zhao_long"])
        self.assertTrue(scoring["all_have_xi"])

    def test_inflated_kan_xi_cannot_incorrectly_cross_minimum_hu_threshold(self):
        public = [["吃牌", *cards((1, 2, 3), True)],
                  ["吃牌", *cards((4, 5, 6))], ["吃牌", *cards((4, 5, 6))],
                  ["吃牌", *cards((7, 8, 9))], ["吃牌", *cards((7, 8, 9))],
                  ["吃牌", Card(10, False), Card(10, False), Card(10, True)]]
        player = self.player((4, 4), public=public)
        incoming = Card(4, True)
        self.assertEqual(player.check_hu(incoming)[:3], (False, 9, 3))
        with self.assertRaises(ValueError):
            player.get_hu_scoring(incoming)

    def test_baopai_hu_still_uses_peng_xi_without_performing_peng(self):
        player = self.player((4, 4))
        player.baopai = True
        incoming = Card(4, True)
        self.assertFalse(player.check_peng(incoming))
        self.assertEqual(player.check_hu(incoming)[:3], (True, 18, 3))
        self.assertEqual(player.get_hu_scoring(incoming)["live_xi"], 3)

    def test_big_four_zhao_hu_scores_twelve_not_long_fifteen(self):
        public = exposed_groups()
        del public[1]
        player = self.player((4, 4, 4), public=public)
        player.raw_cards.extend(cards((9, 9)))
        player.sort_hand()
        incoming = Card(4, True)
        self.assertEqual(player.check_hu(incoming)[:3], (True, 26, 0))
        scoring = player.get_hu_scoring(incoming)
        self.assertEqual(scoring["xi"], 26)
        group = next(g for g in scoring["groups"] if incoming in g["cards"])
        self.assertEqual((group["kind"], group["xi"]), ("招牌", 12))

    def test_all_zhao_categories_use_zhao_scores(self):
        public = exposed_groups()
        del public[1]
        for upper, value, expected in ((False, 4, 9), (True, 4, 12), (False, 7, 12), (True, 7, 15)):
            with self.subTest(upper=upper, value=value):
                player = self.player((value, value, value), upper, public)
                player.raw_cards.extend(cards((9, 9)))
                player.sort_hand()
                incoming = Card(value, upper)
                scoring = player.get_hu_scoring(incoming)
                group = next(g for g in scoring["groups"] if incoming in g["cards"])
                self.assertEqual((group["kind"], group["xi"]), ("招牌", expected))

    def test_four_original_big_fours_are_still_long_fifteen(self):
        public = exposed_groups()
        del public[1]
        player = self.player((4, 4, 4, 4), public=public)
        player.raw_cards.extend(cards((9, 9)))
        player.sort_hand()
        self.assertEqual(player.check_hu()[:3], (True, 29, 0))
        scoring = player.get_hu_scoring()
        group = next(g for g in scoring["groups"] if g["kind"] == "隆牌")
        self.assertEqual(group["xi"], 15)

    def test_self_draw_and_external_discard_routes_settle_correct_peng_and_zhao(self):
        for source in ("draw", "discard"):
            for count, expected_xi in ((2, 18), (3, 26)):
                with self.subTest(source=source, count=count):
                    public = exposed_groups()
                    if count == 3:
                        del public[1]
                    player = self.player((4,) * count, public=public)
                    if count == 3:
                        player.raw_cards.extend(cards((9, 9)))
                        player.sort_hand()
                    game = GameCore(human_id=0)
                    game.players[0] = player
                    game._log_handler = lambda message: None
                    game._present_action = Mock()
                    incoming = Card(4, True)
                    result = (game._handle_drawn_card(player, incoming, 0) if source == "draw"
                              else game._broadcast_interrupt(incoming, 1))
                    self.assertEqual(result, "win")
                    self.assertEqual(game.round_log[-1]["xi"], expected_xi)
                    self.assertEqual(game.round_log[-1]["tier"], 4)
                    self.assertEqual([p.total_score for p in game.players], [28, -14, -14])
                    self.assertTrue(all(call.args[0] != "long" for call in game._present_action.call_args_list))


if __name__ == "__main__":
    unittest.main()
