from collections import Counter
import unittest
from unittest.mock import Mock, patch

from ai import AI, PublicState, _shape_evaluator
import benchmark_ai
from card import Card
from game_core import GameCore
from player import Player


def cards(values, upper=False):
    return [Card(value, upper) for value in values]


def positive_public():
    return [["吃牌", *cards((1, 2, 3), True)],
            ["碰牌", *cards((4, 4, 4))],
            ["碰牌", *cards((5, 5, 5))],
            ["碰牌", *cards((6, 6, 6))],
            ["碰牌", *cards((8, 8, 8), True)],
            ["碰牌", *cards((9, 9, 9), True)]]


class CountingAITests(unittest.TestCase):
    def player(self, values=(1, 2, 4), public=None):
        player = Player(1)
        player.receive_cards(cards(values))
        player.public_cards = positive_public() if public is None else public
        player.sort_hand()
        return player

    def snapshot(self, player, extra=()):
        return PublicState.from_cards(player.raw_cards + [c for g in player.public_cards for c in g[1:]] + list(extra))

    def test_counting_distinguishes_case_and_deduplicates_card_identity(self):
        first, second = Card(4, True), Card(4, True)
        view = PublicState.from_cards([first, first, second, Card(4, False)], 12)
        self.assertEqual(view.unseen(4, True), 2)
        self.assertEqual(view.unseen(4, False), 3)
        self.assertEqual(view.bottom_count, 12)

    def test_all_visible_copies_have_zero_unseen_copies(self):
        view = PublicState.from_cards(cards((3, 3, 3, 3)))
        self.assertEqual(view.unseen(3, False), 0)

    def test_candidate_selection_and_scoring_do_not_mutate_live_player(self):
        player = self.player()
        player.passed_chi.add((8, True))
        before_hand = player.raw_cards[:]
        before_matrix = [g[:] for g in player.hand_matrix]
        before_public = [g[:] for g in player.public_cards]
        before_pass = player.passed_chi.copy()
        choices = AI.evaluate_discards(player, self.snapshot(player))
        self.assertEqual(len(choices), 3)
        self.assertIn(AI.select_discard(player, self.snapshot(player)), before_hand)
        self.assertEqual(player.raw_cards, before_hand)
        self.assertEqual(player.hand_matrix, before_matrix)
        self.assertEqual(player.public_cards, before_public)
        self.assertEqual(player.passed_chi, before_pass)

    def test_duplicate_faces_are_evaluated_once(self):
        player = self.player((1, 1, 2, 4))
        choices = AI.evaluate_discards(player, self.snapshot(player))
        self.assertEqual(len(choices), 3)
        self.assertEqual(len({(c["card"].value, c["card"].is_upper) for c in choices}), 3)

    def test_higher_scoring_wait_is_preferred(self):
        player = self.player()
        choices = AI.evaluate_discards(player, self.snapshot(player))
        by_value = {c["card"].value: c for c in choices}
        self.assertGreater(by_value[4]["hu_value"], by_value[1]["hu_value"])
        self.assertEqual(AI.select_discard(player, self.snapshot(player)).value, 4)

    def test_live_wait_is_preferred_to_legacy_dead_wait(self):
        public = positive_public()
        public[1] = ["碰牌", *cards((3, 3, 3))]
        player = self.player((1, 2, 3), public)
        view = self.snapshot(player)
        self.assertEqual(view.unseen(3, False), 0)
        choices = AI.evaluate_discards(player, view)
        dead = next(c for c in choices if c["card"].value == 3)
        self.assertEqual(dead["winning_copies"], 0)
        self.assertEqual(AI.select_discard(player, view).value, 1)
        legacy = self.player((1, 2, 3), public)
        self.assertEqual(legacy.discard_worst_card().value, 3)

    def test_current_discard_remains_visible_during_simulation(self):
        player = self.player((1, 2, 3))
        view = self.snapshot(player)
        choices = AI.evaluate_discards(player, view)
        choice = next(c for c in choices if c["card"].value == 3)
        waiting_three = next(wait for wait in choice["waiting_cards"] if wait[:2] == (3, False))
        self.assertEqual(waiting_three[2], 3)

    def test_chi_ban_does_not_remove_a_legal_hu_wait(self):
        player = self.player()
        player.add_passed_chi(Card(3, False))
        choices = AI.evaluate_discards(player, self.snapshot(player))
        best = next(c for c in choices if c["card"].value == 4)
        self.assertTrue(any(wait[:2] == (3, False) for wait in best["waiting_cards"]))

    def test_shape_evaluation_respects_passed_chi_and_stays_within_card_counts(self):
        hand = cards((1, 2))
        view = PublicState.from_cards(hand)
        normal = _shape_evaluator(view, set())(hand, False)
        blocked = _shape_evaluator(view, {(3, False)})(hand, False)
        self.assertGreater(normal, blocked)

    def test_simulation_includes_the_new_discard_chi_ban(self):
        player = self.player((1, 2, 4), public=[])
        with patch("ai._shape_evaluator", return_value=lambda hand, pair: 0.0) as shape:
            AI.evaluate_discards(player, self.snapshot(player))
        observed = [args.args[1].copy() for args in shape.call_args_list]
        self.assertEqual({next(iter(ban)) for ban in observed}, {(1, False), (2, False), (4, False)})

    def test_choose_discard_executes_exactly_one_discard_and_records_ban(self):
        player = self.player()
        before = Counter(map(id, player.raw_cards))
        result = AI.choose_discard(player, self.snapshot(player))
        self.assertEqual(result.value, 4)
        self.assertNotIn(result, player.raw_cards)
        self.assertEqual(len(player.raw_cards), sum(before.values()) - 1)
        self.assertTrue(player.is_chi_passed(result))

    def test_empty_and_baopai_players_do_not_discard(self):
        player = self.player((), public=[])
        self.assertIsNone(AI.choose_discard(player))
        player.receive_cards(cards((1, 2, 3)))
        player.sort_hand()
        player.baopai = True
        self.assertEqual(AI.evaluate_discards(player), [])
        self.assertIsNone(AI.choose_discard(player))
        self.assertEqual(len(player.raw_cards), 3)


class CoreAIObservationTests(unittest.TestCase):
    def test_public_snapshot_never_reads_hidden_hands_or_bottom_order(self):
        class HiddenOpponent:
            public_cards = [["碰牌", *cards((8, 8, 8), True)]]
            @property
            def raw_cards(self):
                raise AssertionError("Opponent hand was read")
        class HiddenDeck:
            def __len__(self):
                return 11
            def __iter__(self):
                raise AssertionError("Bottom order was read")
        game = GameCore()
        player = game.players[0]
        player.receive_cards(cards((1, 2, 4)))
        player.sort_hand()
        game.players = [player, HiddenOpponent(), HiddenOpponent()]
        game.bottom_cards = HiddenDeck()
        game.discard_piles[2] = cards((6, 6))
        view = game._ai_public_state(player)
        self.assertEqual(view.bottom_count, 11)
        self.assertEqual(view.unseen(6, False), 2)
        self.assertIn(AI.select_discard(player, view), player.raw_cards)

    def test_hidden_hand_and_deck_permutations_do_not_change_choice(self):
        game = GameCore(human_id=0)
        player = game.players[0]
        player.receive_cards(cards((1, 2, 4)))
        player.public_cards = positive_public()
        player.sort_hand()
        game.bottom_cards = cards((7, 8, 9))
        before = game._ai_public_state(player)
        choice = AI.select_discard(player, before)
        game.players[1].receive_cards(cards((1, 1, 5, 6, 8), True))
        game.players[2].receive_cards(cards((2, 2, 4, 7, 10)))
        game.bottom_cards.reverse()
        after = game._ai_public_state(player)
        self.assertEqual(before, after)
        self.assertIs(AI.select_discard(player, after), choice)

    def test_core_uses_new_policy_by_default_and_legacy_only_when_selected(self):
        game = GameCore(human_id=0)
        player = game.players[0]
        player.receive_cards(cards((1, 2, 4)))
        player.sort_hand()
        with patch.object(AI, "choose_discard", return_value=player.raw_cards[0]) as counting:
            game._do_discard(player)
            counting.assert_called_once()
            self.assertIsInstance(counting.call_args.args[1], PublicState)
        game.ai_strategies[1] = "legacy"
        player.discard_worst_card = Mock(return_value=player.raw_cards[0])
        with patch.object(AI, "choose_discard") as counting:
            game._do_discard(player)
            counting.assert_not_called()
            player.discard_worst_card.assert_called_once()

    def test_human_discard_still_uses_human_choice(self):
        game = GameCore(human_id=1)
        game.players[0].receive_cards(cards((5,)))
        game.players[0].sort_hand()
        game._ask_discard = Mock(return_value=Card(5, False))
        with patch.object(AI, "choose_discard") as counting:
            game._do_discard(game.players[0])
            counting.assert_not_called()
            game._ask_discard.assert_called_once_with(game.players[0])


class BenchmarkTests(unittest.TestCase):
    def test_benchmark_pairs_deals_and_balances_seats(self):
        decks = []
        class RecordingGame(GameCore):
            def start_new_round(self):
                super().start_new_round()
                decks.append(tuple((card.value, card.is_upper) for card in self.deck))
        with patch.object(benchmark_ai, "GameCore", RecordingGame):
            result = benchmark_ai.benchmark(seeds=1, start_seed=42, progress=False)
        self.assertEqual(result["games"], 6)
        self.assertEqual(len(decks), 6)
        self.assertTrue(all(deck == decks[0] for deck in decks))
        self.assertEqual(result["policies"]["counting"]["player_rounds"], 9)
        self.assertEqual(result["policies"]["legacy"]["player_rounds"], 9)
        self.assertEqual(sum(policy["score"] for policy in result["policies"].values()), 0)

    def test_benchmark_game_results_are_reproducible(self):
        first = benchmark_ai.benchmark(seeds=1, start_seed=99, progress=False)
        second = benchmark_ai.benchmark(seeds=1, start_seed=99, progress=False)
        for policy in ("counting", "legacy"):
            for field in ("player_rounds", "score", "wins", "average_score", "win_rate", "decisions"):
                self.assertEqual(first["policies"][policy][field], second["policies"][policy][field])


if __name__ == "__main__":
    unittest.main()
