import contextlib
import io
import random
import unittest
from unittest.mock import Mock

from card import Card
from game_core import GameCore


class DiscardPileTests(unittest.TestCase):
    def setUp(self):
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        self.game = GameCore(human_id=0)
        self.game._log_handler = lambda message: None
        self.game._present_action = Mock()
        self.game._do_discard = Mock(return_value=None)
        self.game._settle_win = Mock()
        self.card = Card(3, False)
        for player in self.game.players:
            self.hand(player)
            player.check_hu = Mock(return_value=(False, 0, 0, None))

    def hand(self, player, *values):
        player.receive_cards([Card(value, False) for value in values] +
                             [Card(value, True) for value in (1, 4, 6, 8, 9, 10)])
        player.sort_hand()

    def test_unclaimed_discard_goes_to_its_source_seat(self):
        for source in range(3):
            with self.subTest(source=source):
                card = Card(3, False)
                self.assertIsNone(self.game._broadcast_interrupt(card, source))
                self.assertIn(card, self.game.discard_piles[source + 1])

    def test_unwanted_bottom_card_is_recorded_for_drawer(self):
        self.game._handle_drawn_card(self.game.players[0], self.card, 0)
        self.assertEqual(self.game.discard_piles[1], [self.card])

    def test_hu_claimed_card_never_enters_discard_piles(self):
        self.game.players[1].check_hu.return_value = (True, 18, 18, None)
        self.assertEqual(self.game._broadcast_interrupt(self.card, 0), "win")
        self.assertTrue(all(not pile for pile in self.game.discard_piles.values()))

    def test_peng_zhao_and_chi_claimed_cards_never_enter_discard_piles(self):
        for values, kind in (((3, 3), "碰牌"), ((3, 3, 3), "招牌"), ((1, 2), "吃牌")):
            with self.subTest(kind=kind):
                player = self.game.players[1]
                player.public_cards = []
                self.hand(player, *values)
                self.game._broadcast_interrupt(self.card, 0)
                self.assertEqual(player.public_cards[0][0], kind)
                self.assertIn(self.card, player.public_cards[0][1:])
                self.assertTrue(all(not pile for pile in self.game.discard_piles.values()))

    def test_unclaimed_card_after_peng_belongs_to_peng_player(self):
        player = self.game.players[1]
        self.hand(player, 3, 3, 6)
        discarded = next(c for c in player.raw_cards if c.value == 6 and not c.is_upper)
        def discard(current):
            self.assertIs(current, player)
            current.remove_card(discarded)
            return discarded
        self.game._do_discard.side_effect = discard
        self.game._broadcast_interrupt(self.card, 0)
        self.assertEqual(self.game.discard_piles, {1: [], 2: [discarded], 3: []})

    def test_chain_of_peng_claims_only_keeps_final_unclaimed_card(self):
        second, third = self.game.players[1:]
        self.hand(second, 3, 3, 6)
        self.hand(third, 6, 6, 8)
        discarded_six = next(c for c in second.raw_cards if c.value == 6 and not c.is_upper)
        discarded_eight = next(c for c in third.raw_cards if c.value == 8 and not c.is_upper)
        def discard(player):
            card = discarded_six if player is second else discarded_eight
            player.remove_card(card)
            return card
        self.game._do_discard.side_effect = discard
        self.game._broadcast_interrupt(self.card, 0)
        self.assertEqual(self.game.discard_piles, {1: [], 2: [], 3: [discarded_eight]})
        self.assertIn(self.card, second.public_cards[0][1:])
        self.assertIn(discarded_six, third.public_cards[0][1:])

    def test_baopai_next_player_leaves_unclaimed_card_in_source_pile(self):
        self.game.players[1].baopai = True
        self.game._broadcast_interrupt(self.card, 0)
        self.assertEqual(self.game.discard_piles[1], [self.card])

    def test_same_card_is_not_recorded_twice_but_identical_faces_are(self):
        first, second = self.game.players[:2]
        self.game._record_discard(self.card, first)
        self.game._record_discard(self.card, second)
        same_face = Card(3, False)
        self.game._record_discard(same_face, first)
        self.assertEqual(self.game.discard_piles, {1: [self.card, same_face], 2: [], 3: []})

    def test_new_round_clears_all_three_piles(self):
        for player in self.game.players:
            self.game._record_discard(Card(player.player_id, False), player)
        self.game.start_new_round()
        self.assertEqual(self.game.discard_piles, {1: [], 2: [], 3: []})

    def test_depth_limit_does_not_lose_unclaimed_discard(self):
        self.game._broadcast_interrupt(self.card, 0, depth=11)
        self.assertEqual(self.game.discard_piles[1], [self.card])

    def test_seeded_games_never_duplicate_discarded_cards_in_hands_or_melds(self):
        class AuditUI:
            def __init__(self, game):
                self.game = game
            def pause(self, seconds):
                pass
            def show_game_event(self, action, player=None, card=None):
                cards = list(self.game.bottom_cards)
                for current in self.game.players:
                    cards.extend(current.raw_cards)
                    cards.extend(c for group in current.public_cards for c in group[1:])
                    cards.extend(self.game.discard_piles[current.player_id])
                if len(cards) != len({id(c) for c in cards}):
                    raise AssertionError("A discarded card was also owned elsewhere")
                if action == "discard_done" and card not in self.game.discard_piles[player.player_id]:
                    raise AssertionError("Discard attributed to wrong seat")
        for seed in range(3):
            with self.subTest(seed=seed):
                random.seed(seed)
                game = GameCore(human_id=0, total_rounds=3)
                game.ui = AuditUI(game)
                game._log_handler = lambda message: None
                game.run()


if __name__ == "__main__":
    unittest.main()
