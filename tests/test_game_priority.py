"""Regression checks for drawn-card priority and baopai restrictions."""
import contextlib
import io
import random
import unittest
from unittest.mock import Mock

from ai import AI
from card import Card
from game_core import GameCore
from player import Player


NO_HU = (False, 0, 0, None)
CAN_HU = (True, 18, 18, None)


class DrawPriorityTests(unittest.TestCase):
    def setUp(self):
        self.output = contextlib.redirect_stdout(io.StringIO())
        self.output.__enter__()
        self.addCleanup(self.output.__exit__, None, None, None)
        self.game = GameCore(human_id=0)
        self.game._log_handler = lambda message: None
        self.game._present_action = Mock()
        self.game._settle_win = Mock()
        self.game._do_discard = Mock(return_value=None)
        self.card = Card(3, False)
        for player in self.game.players:
            self.hand(player)
            player.check_hu = Mock(return_value=NO_HU)
        self.owner, self.next_player, self.third = self.game.players

    def hand(self, player, *values):
        player.receive_cards([Card(v, False) for v in values] +
                             [Card(v, True) for v in (1, 4, 6, 8, 9, 10)])
        player.sort_hand()

    def resolve(self, **kwargs):
        return self.game._handle_drawn_card(self.owner, self.card, 0, **kwargs)

    def test_self_hu_precedes_other_hu_and_chi(self):
        self.hand(self.owner, 1, 2)
        self.owner.check_hu.return_value = CAN_HU
        self.next_player.check_hu.return_value = CAN_HU
        self.assertEqual(self.resolve(), "win")
        self.game._settle_win.assert_called_once_with(self.owner, self.card, tianhu=False)
        self.next_player.check_hu.assert_not_called()
        self.assertEqual(self.game._last_winner, 1)

    def test_other_hu_precedes_owner_chi(self):
        self.hand(self.owner, 1, 2)
        self.third.check_hu.return_value = CAN_HU
        self.assertEqual(self.resolve(), "win")
        self.game._settle_win.assert_called_once_with(self.third, self.card, tianhu=False)
        self.assertFalse(self.owner.public_cards)

    def test_human_self_hu_confirmation_precedes_other_hu(self):
        self.owner.is_human = True
        self.owner.check_hu.return_value = CAN_HU
        self.next_player.check_hu.return_value = CAN_HU
        self.game._ask_hu_self = Mock(return_value=True)
        self.assertEqual(self.resolve(), "win")
        self.game._ask_hu_self.assert_called_once_with(self.owner)
        self.next_player.check_hu.assert_not_called()

    def test_declined_self_hu_allows_other_hu_before_chi(self):
        self.hand(self.owner, 1, 2)
        self.owner.is_human = True
        self.owner.check_hu.return_value = CAN_HU
        self.third.check_hu.return_value = CAN_HU
        self.game._ask_hu_self = Mock(return_value=False)
        self.assertEqual(self.resolve(), "win")
        self.game._ask_hu_self.assert_called_once_with(self.owner)
        self.game._settle_win.assert_called_once_with(self.third, self.card, tianhu=False)
        self.assertFalse(self.owner.public_cards)

    def test_other_hu_precedes_owner_peng_or_long(self):
        for values in ((3, 3), (3, 3, 3)):
            with self.subTest(values=values):
                self.hand(self.owner, *values)
                self.game._settle_win.reset_mock()
                self.third.check_hu.return_value = CAN_HU
                self.assertEqual(self.resolve(), "win")
                self.assertFalse(self.owner.public_cards)
                self.game._settle_win.assert_called_once_with(self.third, self.card, tianhu=False)

    def test_other_hu_precedes_another_players_zhao(self):
        self.hand(self.next_player, 3, 3, 3)
        self.third.check_hu.return_value = CAN_HU
        self.assertEqual(self.resolve(), "win")
        self.assertFalse(self.next_player.public_cards)

    def test_other_zhao_precedes_owner_chi(self):
        self.hand(self.owner, 1, 2)
        self.hand(self.next_player, 3, 3, 3)
        self.assertEqual(self.resolve(), (None, 2))
        self.assertEqual(self.next_player.public_cards[0][0], "招牌")
        self.assertIn(self.card, self.next_player.public_cards[0][1:])
        self.assertFalse(self.owner.public_cards)

    def test_other_peng_precedes_owner_chi(self):
        self.hand(self.owner, 1, 2)
        self.hand(self.third, 3, 3)
        self.assertEqual(self.resolve(), (None, 0))
        self.assertEqual(self.third.public_cards[0][0], "碰牌")
        self.assertIn(self.card, self.third.public_cards[0][1:])
        self.assertFalse(self.owner.public_cards)

    def test_owner_peng_precedes_next_chi(self):
        self.hand(self.owner, 3, 3)
        self.hand(self.next_player, 1, 2)
        self.resolve()
        self.assertEqual(self.owner.public_cards[0][0], "碰牌")
        self.assertFalse(self.next_player.public_cards)

    def test_non_baopai_self_fourth_card_is_zhao_and_first_zhao_discards(self):
        self.hand(self.owner, 3, 3, 3)
        discard = Card(8, True)
        self.game._do_discard.return_value = discard
        self.assertEqual(self.resolve(), (discard, None))
        self.assertEqual(self.owner.public_cards[0][0], "招牌")
        self.assertIn(self.card, self.owner.public_cards[0][1:])
        self.game._do_discard.assert_called_once_with(self.owner)

    def test_non_baopai_second_self_zhao_does_not_discard(self):
        self.owner.public_cards = [["招牌", Card(5, False), Card(5, False), Card(5, False), Card(5, False)]]
        self.hand(self.owner, 3, 3, 3)
        self.assertIsNone(self.resolve())
        self.assertEqual(self.owner.public_cards[-1][0], "招牌")
        self.game._do_discard.assert_not_called()

    def test_zhao_after_opening_long_does_not_discard(self):
        self.owner.public_cards = [["隆牌", Card(5, False), Card(5, False), Card(5, False), Card(5, False)]]
        self.hand(self.owner, 3, 3, 3)
        self.assertIsNone(self.resolve())
        self.assertEqual(self.owner.public_cards[-1][0], "招牌")
        self.game._do_discard.assert_not_called()

    def test_owner_chi_precedes_next_chi(self):
        self.hand(self.owner, 1, 2)
        self.hand(self.next_player, 1, 2)
        self.resolve()
        self.assertEqual(self.owner.public_cards[0][0], "吃牌")
        self.assertFalse(self.next_player.public_cards)

    def test_declined_owner_chi_allows_next_chi(self):
        self.hand(self.owner, 1, 2)
        self.hand(self.next_player, 1, 2)
        self.owner.is_human = True
        self.game._ask_chi_plan = Mock(return_value=None)
        self.resolve()
        self.assertFalse(self.owner.public_cards)
        self.assertTrue(self.owner.is_chi_passed(self.card))
        self.assertEqual(self.next_player.public_cards[0][0], "吃牌")

    def test_only_next_player_may_chi_after_owner_passes(self):
        self.hand(self.third, 1, 2)
        self.resolve()
        self.assertFalse(self.third.public_cards)

    def test_declined_other_hu_is_not_asked_again_for_same_draw(self):
        self.next_player.is_human = True
        self.next_player.check_hu.return_value = CAN_HU
        self.game._ask_hu_other = Mock(return_value=False)
        self.resolve()
        self.game._ask_hu_other.assert_called_once_with(self.next_player, self.card)

    def test_new_discard_after_chi_gets_fresh_hu_checks(self):
        self.hand(self.owner, 1, 2)
        discard = Card(6, False)
        self.third.check_hu.side_effect = lambda c=None: CAN_HU if c is discard else NO_HU
        self.game._do_discard.return_value = discard
        self.assertEqual(self.resolve(), "win")
        self.game._settle_win.assert_called_once_with(self.third, discard, tianhu=False)
        self.assertEqual(self.owner.public_cards[0][0], "吃牌")

    def test_actual_discard_hu_precedes_chi(self):
        self.hand(self.next_player, 1, 2)
        self.third.check_hu.return_value = CAN_HU
        self.assertEqual(self.game._broadcast_interrupt(self.card, 0), "win")
        self.assertFalse(self.next_player.public_cards)

    def test_first_dealer_draw_uses_other_hu_priority(self):
        self.hand(self.owner, 1, 2)
        self.third.check_hu.return_value = CAN_HU
        self.game.start_new_round = Mock()
        self.game._opening_baopai_phase = Mock()
        self.game.draw_card = Mock(return_value=self.card)
        self.assertEqual(self.game.play_one_round(), 3)
        self.assertFalse(self.owner.public_cards)

    def test_tianhu_is_still_first(self):
        self.owner.check_hu.return_value = CAN_HU
        self.next_player.check_hu.return_value = CAN_HU
        self.assertEqual(self.resolve(tianhu=True), "win")
        self.game._settle_win.assert_called_once_with(self.owner, self.card, tianhu=True)
        self.next_player.check_hu.assert_not_called()

    def test_last_bottom_card_still_checks_other_hu_before_chi(self):
        self.hand(self.owner, 1, 2)
        self.third.check_hu.return_value = CAN_HU
        self.game.bottom_cards = [self.card]
        self.assertEqual(self.game._continue_loop(0), 3)
        self.assertFalse(self.owner.public_cards)

    def test_baopai_owner_cannot_chi_or_peng_even_if_detector_is_wrong(self):
        for human in (False, True):
            with self.subTest(human=human):
                self.hand(self.owner, 1, 2)
                self.owner.baopai = True
                self.owner.is_human = human
                self.owner.check_peng = Mock(return_value=True)
                self.owner.check_chi_all = Mock(return_value=[[self.owner.raw_cards[:2]]])
                self.owner.check_self_long_with = Mock(return_value=True)
                before = self.owner.raw_cards[:]
                self.resolve()
                self.assertEqual(self.owner.raw_cards, before)
                self.assertFalse(self.owner.public_cards)
                self.owner.check_peng.assert_not_called()
                self.owner.check_chi_all.assert_not_called()
                self.owner.check_self_long_with.assert_not_called()
                self.game._do_discard.assert_not_called()

    def test_baopai_other_cannot_chi_or_peng(self):
        self.hand(self.next_player, 1, 2)
        self.next_player.baopai = True
        self.next_player.check_peng = Mock(return_value=True)
        self.next_player.check_chi_all = Mock(return_value=[[self.next_player.raw_cards[:2]]])
        self.game._broadcast_interrupt(self.card, 0)
        self.next_player.check_peng.assert_not_called()
        self.next_player.check_chi_all.assert_not_called()
        self.assertFalse(self.next_player.public_cards)

    def test_baopai_self_fourth_card_is_zhao_without_discard(self):
        self.hand(self.owner, 3, 3, 3)
        self.owner.baopai = True
        self.assertIsNone(self.resolve())
        self.assertEqual(self.owner.public_cards[0][0], "招牌")
        self.assertIn(self.card, self.owner.public_cards[0][1:])
        self.assertFalse(self.owner.should_discard_after_zhao())
        self.game._do_discard.assert_not_called()

    def test_baopai_other_zhao_is_allowed_without_discard(self):
        self.hand(self.next_player, 3, 3, 3)
        self.next_player.baopai = True
        self.assertEqual(self.resolve(), (None, 2))
        self.assertEqual(self.next_player.public_cards[0][0], "招牌")
        self.game._do_discard.assert_not_called()

    def test_baopai_hu_remains_allowed(self):
        self.owner.baopai = True
        self.owner.check_hu.return_value = CAN_HU
        self.assertEqual(self.resolve(), "win")


class PlayerRestrictionTests(unittest.TestCase):
    def test_baopai_detectors_and_ai_reject_chi_peng(self):
        player = Player(1)
        player.receive_cards([Card(v, False) for v in (1, 1, 2, 2, 3, 3, 5, 6, 8, 9)])
        player.sort_hand()
        target = Card(3, False)
        self.assertTrue(player.check_chi_all(target))
        self.assertTrue(player.check_peng(target))
        player.baopai = True
        self.assertEqual(player.check_chi_all(target), [])
        self.assertIsNone(player.check_chi(target))
        self.assertFalse(player.check_peng(target))
        self.assertFalse(AI.want_chi(player))
        self.assertFalse(AI.want_peng(player))

    def test_illegal_actions_fail_before_mutating_hand(self):
        player = Player(1)
        player.receive_cards([Card(v, False) for v in (1, 2, 3, 3, 3, 5)])
        player.sort_hand()
        player.baopai = True
        target = Card(3, False)
        before = player.raw_cards[:]
        actions = (lambda: player.action_chi(target, [[before[0], before[1]]]),
                   lambda: player.action_peng(target),
                   lambda: player.action_self_long_with(target),
                   player.action_self_long)
        for action in actions:
            with self.subTest(action=action), self.assertRaises(ValueError):
                action()
            self.assertEqual(player.raw_cards, before)
            self.assertFalse(player.public_cards)
        self.assertTrue(player.check_zhao(target))
        self.assertFalse(player.check_self_long_with(target))

    def test_real_hu_detection_is_unchanged_after_baopai(self):
        player = Player(1)
        player.receive_cards([Card(v, upper) for upper in (False, True)
                              for v in (1, 2, 3) for _ in range(3)] + [Card(4, False), Card(4, False)])
        player.sort_hand()
        target = Card(4, False)
        before = player.check_hu(target)
        self.assertTrue(before[0])
        player.baopai = True
        self.assertEqual(player.check_hu(target), before)


class FullGameTests(unittest.TestCase):
    def test_real_ready_hand_beats_drawers_chi_peng_and_long(self):
        # Player 2 needs a small three to complete 2-3-4 plus six triplets.
        # All hands together respect the four copies per face in the deck.
        for owner_values in ((1, 2), (3, 3), (3, 3, 3)):
            with self.subTest(owner_values=owner_values), contextlib.redirect_stdout(io.StringIO()):
                game = GameCore(human_id=0)
                game._log_handler = lambda message: None
                game._present_action = Mock()
                owner, winner, third = game.players
                owner.receive_cards([Card(v, False) for v in owner_values] +
                                    [Card(v, True) for v in (5, 6, 7, 8, 9, 10)])
                winner.receive_cards([Card(v, upper) for upper, v in
                                      ((False, 1), (False, 5), (False, 6),
                                       (True, 1), (True, 2), (True, 3)) for _ in range(3)] +
                                     [Card(2, False), Card(4, False)])
                third.receive_cards([Card(v, False) for v in (7, 8, 9, 10)])
                for player in game.players:
                    player.sort_hand()
                card = Card(3, False)
                self.assertFalse(owner.check_hu(card)[0])
                self.assertTrue(winner.check_hu(card)[0])
                before = owner.raw_cards[:]
                self.assertEqual(game._handle_drawn_card(owner, card, 0), "win")
                self.assertEqual(game._last_winner, 2)
                self.assertEqual(owner.raw_cards, before)
                self.assertFalse(owner.public_cards)
                self.assertEqual(winner.win_count, 1)
                self.assertGreater(winner.total_score, 0)
                self.assertEqual(sum(p.total_score for p in game.players), 0)

    def test_seeded_games_keep_baopai_legal_and_cards_unique(self):
        class AuditUI:
            def __init__(self, game):
                self.game = game

            def pause(self, seconds):
                pass

            def show_game_event(self, action, player=None, card=None):
                if player is not None and player.baopai:
                    if action in ("chi", "peng", "long"):
                        raise AssertionError(f"Illegal baopai action: {action}")
                cards = list(self.game.bottom_cards)
                for current in self.game.players:
                    cards.extend(current.raw_cards)
                    cards.extend(c for group in current.public_cards for c in group[1:])
                if len(cards) != len({id(c) for c in cards}):
                    raise AssertionError("Same card used more than once")

        with contextlib.redirect_stdout(io.StringIO()):
            for seed in range(5):
                with self.subTest(seed=seed):
                    random.seed(seed)
                    game = GameCore(human_id=0, total_rounds=3)
                    game.ui = AuditUI(game)
                    game._log_handler = lambda message: None
                    original_discard = game._do_discard
                    def discard(player):
                        self.assertFalse(player.baopai, "Baopai player cannot discard from hand")
                        return original_discard(player)
                    game._do_discard = discard
                    game.run()
                    self.assertEqual(sum(p.total_score for p in game.players), 0)


if __name__ == "__main__":
    unittest.main()
