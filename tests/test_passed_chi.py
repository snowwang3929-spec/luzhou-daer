import contextlib
import io
import unittest
from unittest.mock import Mock

from card import Card
from game_core import GameCore
from player import Player


def cards(values, upper=False):
    return [Card(value, upper) for value in values]


class PassedChiPlayerTests(unittest.TestCase):
    def player(self, values=(1, 2, 3), upper=False):
        player = Player(1)
        player.receive_cards(cards(values, upper))
        player.sort_hand()
        return player

    def test_hand_discard_bans_later_chi_of_same_face(self):
        player = self.player()
        discarded = next(c for c in player.raw_cards if c.value == 3)
        self.assertIs(player.discard_card(discarded), discarded)
        self.assertTrue(player.is_chi_passed(Card(3, False)))
        self.assertEqual(player.check_chi_all(Card(3, False)), [])
        player.passed_chi.clear()
        self.assertTrue(player.check_chi_all(Card(3, False)))

    def test_console_index_discard_records_ban(self):
        player = self.player()
        discarded = player.discard_by_index(2)
        self.assertEqual(discarded.value, 3)
        self.assertTrue(player.is_chi_passed(Card(3, False)))

    def test_ai_discard_branches_all_record_ban(self):
        for values, four_group in (((1, 2, 3), False), ((3, 3, 5, 5), False),
                                    ((3, 3, 5, 5), True), ((3, 3, 3), False),
                                    ((3, 3, 3, 3), False)):
            with self.subTest(values=values, four_group=four_group):
                player = self.player(values)
                if four_group:
                    player.public_cards = [["招牌", *cards((4, 4, 4, 4))]]
                discarded = player.discard_worst_card()
                self.assertIsNotNone(discarded)
                self.assertTrue(player.is_chi_passed(discarded))

    def test_invalid_discard_does_not_create_ban(self):
        player = self.player((1, 2))
        before = player.raw_cards[:]
        with self.assertRaises(ValueError):
            player.discard_card(Card(3, False))
        self.assertFalse(player.passed_chi)
        self.assertEqual(player.raw_cards, before)
        self.assertIsNone(player.discard_by_index(99))
        self.assertFalse(player.passed_chi)

    def test_action_guard_rejects_stale_chi_plan_without_mutation(self):
        player = self.player((1, 2))
        target = Card(3, False)
        stale_plan = player.check_chi_all(target)[0]
        before = player.raw_cards[:]
        player.add_passed_chi(target)
        with self.assertRaises(ValueError):
            player.action_chi(Card(3, False), stale_plan)
        self.assertEqual(player.raw_cards, before)
        self.assertFalse(player.public_cards)

    def test_small_and_big_faces_have_separate_bans(self):
        player = self.player((1, 2), upper=True)
        player.add_passed_chi(Card(3, False))
        self.assertEqual(player.check_chi_all(Card(3, False)), [])
        self.assertTrue(player.check_chi_all(Card(3, True)))

    def test_normal_chi_does_not_mark_consumed_cards_as_discards(self):
        player = self.player((1, 2))
        target = Card(3, False)
        with contextlib.redirect_stdout(io.StringIO()):
            player.action_chi(target, player.check_chi_all(target)[0])
        self.assertFalse(player.passed_chi)

    def test_passed_face_does_not_change_mandatory_peng_and_zhao(self):
        player = self.player((3, 3))
        target = Card(3, False)
        player.add_passed_chi(target)
        self.assertTrue(player.check_peng(target))
        player.receive_cards(cards((3, 3, 3)))
        player.sort_hand()
        self.assertTrue(player.check_zhao(target))

    def test_ban_clears_at_round_reset(self):
        player = self.player()
        player.add_passed_chi(Card(3, False))
        player.reset_round()
        player.receive_cards(cards((1, 2)))
        player.sort_hand()
        self.assertFalse(player.passed_chi)
        self.assertTrue(player.check_chi_all(Card(3, False)))


class PassedChiFlowTests(unittest.TestCase):
    def setUp(self):
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        self.game = GameCore(human_id=0)
        self.game._log_handler = lambda message: None
        self.game._present_action = Mock()
        self.game._do_discard = Mock(return_value=None)
        self.game._settle_win = Mock()
        self.target = Card(3, False)
        for player in self.game.players:
            self.hand(player)
            player.check_hu = Mock(return_value=(False, 0, 0, None))
        self.owner, self.next, self.third = self.game.players

    def hand(self, player, *values):
        player.receive_cards(cards(values) + cards((1, 4, 6, 8, 9, 10), True))
        player.sort_hand()

    def assert_future_chi_blocked(self, player):
        self.hand(player, 1, 2)
        self.assertTrue(player.is_chi_passed(Card(3, False)))
        self.assertEqual(player.check_chi_all(Card(3, False)), [])

    def test_unwanted_bottom_without_current_chi_plan_still_bans_future_chi(self):
        self.assertFalse(self.owner.check_chi_all(self.target))
        self.game._handle_drawn_card(self.owner, self.target, 0)
        self.assert_future_chi_blocked(self.owner)

    def test_upstream_discard_without_current_chi_plan_still_bans_future_chi(self):
        self.assertFalse(self.next.check_chi_all(self.target))
        self.game._broadcast_interrupt(self.target, 0)
        self.assert_future_chi_blocked(self.next)
        self.assertFalse(self.third.is_chi_passed(self.target))

    def test_declined_upstream_chi_bans_future_chi(self):
        self.hand(self.next, 1, 2)
        self.next.is_human = True
        self.game._ask_chi_plan = Mock(return_value=None)
        self.game._broadcast_interrupt(self.target, 0)
        self.game._ask_chi_plan.assert_called_once()
        self.assert_future_chi_blocked(self.next)

    def test_successful_chi_does_not_ban_same_face_for_receiver(self):
        self.hand(self.next, 1, 2)
        self.game._broadcast_interrupt(self.target, 0)
        self.assertEqual(self.next.public_cards[0][0], "吃牌")
        self.assertFalse(self.next.is_chi_passed(self.target))
        self.assertTrue(self.owner.is_chi_passed(self.target))

    def test_no_chi_opportunity_due_to_peng_or_zhao_does_not_record_pass(self):
        for values in ((3, 3), (3, 3, 3)):
            with self.subTest(values=values):
                self.hand(self.next, 1, 2)
                self.third.public_cards = []
                self.hand(self.third, *values)
                self.game._broadcast_interrupt(self.target, 0)
                self.assertFalse(self.next.is_chi_passed(self.target))
                self.assertTrue(self.next.check_chi_all(self.target))

    def test_source_is_banned_even_if_discard_is_claimed_by_someone_else(self):
        self.hand(self.third, 3, 3)
        self.game._broadcast_interrupt(self.target, 0)
        self.assertTrue(self.owner.is_chi_passed(self.target))
        self.assertFalse(self.game.discard_piles[1])
        self.assert_future_chi_blocked(self.owner)

    def test_draw_claimed_before_drawer_can_chi_is_not_drawers_pass(self):
        self.hand(self.next, 3, 3)
        self.game._handle_drawn_card(self.owner, self.target, 0)
        self.assertFalse(self.owner.is_chi_passed(self.target))

    def test_previously_passed_face_is_not_offered_to_human_again(self):
        self.hand(self.next, 1, 2)
        self.next.is_human = True
        self.next.add_passed_chi(self.target)
        self.game._ask_chi_plan = Mock(side_effect=AssertionError("Should not offer chi"))
        self.game._broadcast_interrupt(Card(3, False), 0)
        self.game._ask_chi_plan.assert_not_called()
        self.assertFalse(self.next.public_cards)

    def test_real_hu_of_a_passed_face_remains_available_for_draw_and_discard(self):
        for source in ("draw", "discard"):
            with self.subTest(source=source):
                game = GameCore(human_id=0)
                game._log_handler = lambda message: None
                player = game.players[0]
                player.receive_cards(cards((1, 2)))
                player.public_cards = [["吃牌", *cards((1, 2, 3), True)],
                                       ["碰牌", *cards((4, 4, 4))],
                                       ["碰牌", *cards((5, 5, 5))],
                                       ["碰牌", *cards((6, 6, 6))],
                                       ["碰牌", *cards((8, 8, 8), True)],
                                       ["碰牌", *cards((9, 9, 9), True)]]
                player.sort_hand()
                target = Card(3, False)
                before = player.check_hu(target)
                self.assertTrue(before[0])
                player.add_passed_chi(target)
                self.assertEqual(player.check_chi_all(target), [])
                self.assertEqual(player.check_hu(target), before)
                result = (game._handle_drawn_card(player, target, 0) if source == "draw"
                          else game._broadcast_interrupt(target, 2))
                self.assertEqual(result, "win")
                self.assertEqual(player.win_count, 1)


if __name__ == "__main__":
    unittest.main()
