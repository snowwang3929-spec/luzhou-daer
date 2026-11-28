"""Tier bonuses use actual winning groups, including exposed groups and eyes."""
from collections import Counter
import random
import unittest

from card import Card
from game_core import GameCore
import hu_check
from player import Player
import rules


def cards(values, upper=False):
    return [Card(value, upper) for value in values]


def positive_public():
    return [["吃牌", *cards((1, 2, 3), True)],
            ["碰牌", *cards((4, 4, 4))],
            ["碰牌", *cards((5, 5, 5))],
            ["碰牌", *cards((6, 6, 6))],
            ["碰牌", *cards((8, 8, 8), True)],
            ["碰牌", *cards((9, 9, 9), True)]]


class TierBonusTests(unittest.TestCase):
    def player(self, hand=(1, 2), public=None):
        player = Player(1)
        player.receive_cards(cards(hand))
        player.public_cards = positive_public() if public is None else public
        player.sort_hand()
        return player

    def assert_plan(self, player, target, scoring):
        expected = player.raw_cards + [c for group in player.public_cards for c in group[1:]]
        if target is not None:
            expected = expected + [target]
        actual = [c for group in scoring["groups"] for c in group["cards"]]
        self.assertEqual(Counter(map(id, expected)), Counter(map(id, actual)))
        self.assertEqual(scoring["xi"], sum(group["xi"] for group in scoring["groups"]))

    def test_both_bonuses_apply_to_a_real_21_card_hand(self):
        player = self.player()
        target = Card(3, False)
        self.assertTrue(player.check_hu(target)[0])
        scoring = player.get_hu_scoring(target)
        self.assertEqual(scoring["xi"], 18)
        self.assertTrue(scoring["no_kan_zhao_long"])
        self.assertTrue(scoring["all_have_xi"])
        self.assertEqual(scoring["tier"], 3)
        self.assert_plan(player, target, scoring)

    def test_winning_card_completing_a_triplet_is_not_a_held_kan(self):
        player = self.player((8, 8))
        scoring = player.get_hu_scoring(Card(8, False))
        self.assertTrue(scoring["no_kan_zhao_long"])
        self.assertTrue(scoring["all_have_xi"])

    def test_held_kan_disables_only_the_no_kan_bonus(self):
        public = positive_public()[:-1]
        player = self.player((1, 2, 8, 8, 8), public)
        scoring = player.get_hu_scoring(Card(3, False))
        self.assertFalse(scoring["no_kan_zhao_long"])
        self.assertTrue(scoring["all_have_xi"])

    def test_public_zhao_and_long_disable_no_kan_and_allow_zero_xi_pair(self):
        for kind in ("招牌", "隆牌"):
            with self.subTest(kind=kind):
                public = positive_public()[:-1]
                public[1] = [kind, *cards((4, 4, 4, 4))]
                player = self.player((1, 2, 9, 9), public)
                target = Card(3, False)
                scoring = player.get_hu_scoring(target)
                self.assertFalse(scoring["no_kan_zhao_long"])
                self.assertTrue(scoring["all_have_xi"])
                pairs = [g for g in scoring["groups"] if g["kind"] == "将"]
                self.assertEqual(len(pairs), 1)
                self.assertEqual(pairs[0]["xi"], 0)
                self.assert_plan(player, target, scoring)

    def test_pair_exception_does_not_excuse_another_zero_xi_group(self):
        public = positive_public()[:-1]
        public[1] = ["招牌", *cards((4, 4, 4, 4))]
        player = self.player((7, 8, 10, 10), public)
        scoring = player.get_hu_scoring(Card(9, False))
        self.assertFalse(scoring["all_have_xi"])

    def test_zero_xi_public_chi_disables_all_have_xi(self):
        public = positive_public()
        public[1] = ["吃牌", *cards((4, 5, 6))]
        player = self.player(public=public)
        scoring = player.get_hu_scoring(Card(3, False))
        self.assertTrue(scoring["no_kan_zhao_long"])
        self.assertFalse(scoring["all_have_xi"])

    def test_zero_xi_public_bi_disables_all_have_xi(self):
        public = positive_public()
        public[1] = ["比牌", *cards((4, 5, 6))]
        scoring = self.player(public=public).get_hu_scoring(Card(3, False))
        self.assertFalse(scoring["all_have_xi"])

    def test_zero_xi_hand_sequence_disables_all_have_xi(self):
        scoring = self.player((4, 5)).get_hu_scoring(Card(6, False))
        self.assertTrue(scoring["no_kan_zhao_long"])
        self.assertFalse(scoring["all_have_xi"])

    def test_zero_xi_mixed_case_group_disables_all_have_xi(self):
        scoring = self.player((1, 1)).get_hu_scoring(Card(1, True))
        self.assertFalse(scoring["all_have_xi"])

    def test_virtual_zhao_in_winning_hand_is_counted(self):
        public = positive_public()
        del public[1]
        player = self.player((4, 4, 4, 9, 9), public)
        target = Card(4, False)
        before = player.raw_cards[:]
        scoring = player.get_hu_scoring(target)
        self.assertFalse(scoring["no_kan_zhao_long"])
        self.assertTrue(scoring["all_have_xi"])
        self.assertTrue(any(g["kind"] == "招牌" for g in scoring["groups"]))
        self.assert_plan(player, target, scoring)
        self.assertEqual(player.raw_cards, before)

    def test_virtual_long_in_hand_is_counted(self):
        public = positive_public()
        del public[1]
        player = self.player((4, 4, 4, 4, 9, 9), public)
        scoring = player.get_hu_scoring()
        self.assertFalse(scoring["no_kan_zhao_long"])
        self.assertTrue(scoring["all_have_xi"])
        self.assert_plan(player, None, scoring)

    def test_required_pair_is_also_allowed_for_multiple_four_card_groups(self):
        public = [["招牌", *cards((4, 4, 4, 4))],
                  ["隆牌", *cards((5, 5, 5, 5))],
                  ["碰牌", *cards((8, 8, 8), True)],
                  ["碰牌", *cards((9, 9, 9), True)],
                  ["吃牌", *cards((1, 2, 3), True)]]
        player = self.player((1, 2, 9, 9), public)
        scoring = player.get_hu_scoring(Card(3, False))
        self.assertTrue(scoring["all_have_xi"])

    def test_bonuses_stack_with_existing_rules_and_keep_five_tier_cap(self):
        self.assertEqual(rules.get_final_tier(18), 1)
        self.assertEqual(rules.get_final_tier(18, no_kan_zhao_long=True), 2)
        self.assertEqual(rules.get_final_tier(18, all_have_xi=True), 2)
        self.assertEqual(rules.get_final_tier(18, no_kan_zhao_long=True, all_have_xi=True), 3)
        self.assertEqual(rules.get_final_tier(18, red_count=3, baopai=True, tianhu=True,
                                            no_kan_zhao_long=True, all_have_xi=True), 5)

    def test_no_bonus_circumvents_minimum_hu_xi(self):
        player = self.player(public=[])
        self.assertFalse(player.check_hu(Card(3, False))[0])
        with self.assertRaises(ValueError):
            player.get_hu_scoring(Card(3, False))

    def test_settlement_transfers_new_points_and_records_bonus_reasons(self):
        game = GameCore(human_id=0)
        winner = self.player()
        game.players[0] = winner
        game._log_handler = lambda message: None
        game.round_no = 1
        game._settle_win(winner, Card(3, False), tianhu=False)
        self.assertEqual([p.total_score for p in game.players], [16, -8, -8])
        self.assertEqual(game.round_log[-1]["tier"], 3)
        self.assertIn("无坎、招、隆 +1档", game.round_log[-1]["bonuses"])
        self.assertIn("每组有胡子 +1档", game.round_log[-1]["bonuses"])

    def test_plan_solver_matches_existing_hu_solver(self):
        rng = random.Random(20261006)
        for _ in range(300):
            deck = [Card(v, upper) for v in range(1, 11) for upper in (False, True) for _ in range(4)]
            hand = rng.sample(deck, rng.randint(0, 23))
            for need_pair in (False, True):
                expected = hu_check.best_live_xi_split(hand, need_pair)
                ok, xi, groups = hu_check.best_live_xi_split_with_plan(hand, need_pair)
                self.assertEqual((ok, xi), expected)
                if ok:
                    self.assertEqual(Counter(id(c) for c in hand),
                                     Counter(id(c) for g in groups for c in g["cards"]))
                    self.assertEqual(xi, sum(g["xi"] for g in groups))


if __name__ == "__main__":
    unittest.main()
