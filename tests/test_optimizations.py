"""Regression tests for rule fixes, smart AI chi, BaopaiCoach, and GUI smoke checks."""
import contextlib
import io
import unittest
from unittest.mock import Mock

from ai import AI, PublicState
from card import Card
from coach import BaopaiCoach, DiscardCoach
from game_core import GameCore
import hu_check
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


class RuleFixTests(unittest.TestCase):
    def test_is_ready_rejects_zero_xi_shape_below_min_hu_xi(self):
        # 20张全为 0 息顺子/大小搭，差 1 张就能拆完，但总息=0 < 10，绝不能判听牌/爆牌
        player = Player(1)
        hand = (cards((4, 5, 6)) * 2 + cards((7, 8, 9)) * 2 +
                cards((4, 5, 6), True) * 2 + cards((8, 9), True))
        self.assertEqual(len(hand), 20)
        player.receive_cards(hand)
        player.sort_hand()
        self.assertFalse(player.is_ready())
        self.assertFalse(hu_check.is_ready(player.raw_cards, player.public_cards))

    def test_is_ready_accepts_zhao_hu_with_held_kan_and_pair(self):
        # 手里 3 张大肆(坎) + 1 对小九(将)，再加 5 组明牌，等第 4 张大肆招牌胡
        public = positive_public()
        del public[1]  # 保留 5 组明牌 (15张)
        player = Player(1)
        player.public_cards = public
        player.receive_cards(cards((4, 4, 4), True) + cards((9, 9)))
        player.sort_hand()
        self.assertTrue(player.is_ready())
        waits = player.get_waiting_details()
        self.assertTrue(any(v == 4 and u for v, u, *_ in waits))

    def test_is_ready_rejects_dead_wait_when_all_four_owned(self):
        # 手里 2 张 1、2 张 2，明牌已经碰了 3 张 3 且手里有 1 张 3（共4张3），不能算听3
        public = positive_public()
        public[1] = ["碰牌", *cards((3, 3, 3))]
        player = Player(1)
        player.public_cards = public
        # 只有 1,2，差一张 3 但自己可见牌已占满 4 张 3（把第4张放入另一明牌吃牌中模拟）
        public[2] = ["吃牌", Card(1, False), Card(2, False), Card(3, False)]
        player.receive_cards(cards((1, 2)))
        player.sort_hand()
        self.assertFalse(player.is_ready())

    def test_opening_multi_long_replenishes_bottom_cards(self):
        game = GameCore(human_id=0)
        game._log_handler = lambda msg: None
        # 构造完整的 80 张牌堆，确保玩家1开局双隆(4张小四 + 4张小五)，其余两家无隆
        p1_cards = (cards((4, 4, 4, 4)) + cards((5, 5, 5, 5)) +
                    cards((1, 2, 3, 6, 7, 8, 9, 10)) + cards((1, 2, 3, 6), True))
        p2_cards = [Card(v, True) for v in (4, 5, 7, 8, 9, 10) for _ in range(3)] + cards((1, 2), True)
        p3_cards = [Card(v, False) for v in (1, 2, 3, 6, 7, 8, 9, 10) for _ in range(2)] + cards((3, 6, 4, 5), True)
        bottom = (cards((1, 2, 3, 6, 7, 8, 9, 10), False) +
                  cards((1, 2, 3, 6, 7, 8, 9, 10, 4, 5, 7, 8), True))
        custom_deck = p1_cards + p2_cards + p3_cards + bottom
        self.assertEqual(len(custom_deck), 80)

        with contextlib.redirect_stdout(io.StringIO()):
            import game_core
            old_gen = game_core.generate_deck
            old_shuffle = game_core.random.shuffle
            try:
                game_core.generate_deck = lambda: list(custom_deck)
                game_core.random.shuffle = lambda seq: None
                game.start_new_round()
            finally:
                game_core.generate_deck = old_gen
                game_core.random.shuffle = old_shuffle

        p1 = game.players[0]
        self.assertEqual(p1.count_long(), 2)
        # 原 20 张 - 8 张双隆 + 1 张补牌 = 13 张手牌 (加8张明隆=21张，胡第22张)
        self.assertEqual(len(p1.raw_cards), 13)
        self.assertEqual(len(game.bottom_cards), len(bottom) - 1)

    def test_priority_hu_follows_turn_order_from_discarder(self):
        # 玩家 2(index=1) 出牌，玩家 3(index=2, 下家) 和 玩家 1(index=0, 对家) 都可胡 -> 应先判给下家玩家 3
        game = GameCore(human_id=0)
        game._log_handler = lambda msg: None
        game._settle_win = Mock()
        for p in game.players:
            p.check_hu = Mock(return_value=(True, 18, 18, None))
        result = game._check_priority_interrupt(Card(3, False), current_index=1)
        self.assertEqual(result, "win")
        self.assertEqual(game._last_winner, 3)

    def test_full_ming_empty_hand_without_hu_sets_draw_not_winner(self):
        game = GameCore(human_id=0)
        game._log_handler = lambda msg: None
        game._last_winner = 1
        player = game.players[0]
        player.raw_cards = []
        player.public_cards = [["吃牌", *cards((4, 5, 6))]] * 7  # 0 息不能胡
        ended = game._check_full_ming_hu(player, "吃牌")
        self.assertTrue(ended)
        self.assertIsNone(game._last_winner)

    def test_settlement_records_winning_groups_and_xi_breakdown(self):
        game = GameCore(human_id=0)
        game._log_handler = lambda msg: None
        winner = game.players[0]
        winner.public_cards = positive_public()
        winner.receive_cards(cards((1, 2)))
        winner.sort_hand()
        target = Card(3, False)
        game.round_no = 1
        game._settle_win(winner, target, tianhu=False)
        entry = game.round_log[-1]
        self.assertIn("groups", entry)
        self.assertEqual(entry["dead_xi"] + entry["live_xi"], entry["xi"])
        self.assertIs(entry["winning_card"], target)
        self.assertEqual(sum(g["xi"] for g in entry["groups"]), entry["xi"])

    def test_held_kan_cannot_be_split_for_ready_or_hu(self):
        # 实战回归：手握暗坎 四四四 与 伍伍伍，不能拆坎去凑 三四五 / 四四肆 / 肆伍陆 听牌或天胡
        player = Player(1)
        player.receive_cards(
            cards((1, 2, 3), True)
            + cards((2, 7, 10), False)
            + [Card(3, False)]
            + cards((4, 4, 4), False)
            + cards((4, 4), True)
            + cards((5, 5, 5), True)
            + [Card(6, True), Card(5, False)]
            + cards((8, 9, 10), True)
        )
        player.sort_hand()
        self.assertEqual(len(player.raw_cards), 20)
        self.assertFalse(player.is_ready())
        self.assertFalse(player.check_hu(Card(5, False))[0])

        # 手握暗坎四四四 + 三五（无将），来第4张小四只能走招牌胡（需要一对将），不可当单张并入三四五
        p_kan4 = Player(1)
        p_kan4.public_cards = positive_public()[:-1]
        p_kan4.receive_cards(cards((4, 4, 4, 3, 5), False))
        p_kan4.sort_hand()
        self.assertFalse(p_kan4.check_hu(Card(4, False))[0])


class SmartAIChiAndCoachTests(unittest.TestCase):
    def test_counting_ai_declines_chi_that_destroys_high_xi_ready_hand(self):
        # 手里 1-2-3(3息) + 7,10(听2成二七十6息且全组有胡子加档)；若用2,3吃4成0息顺子会丢息丢加档，AI 应选择不吃
        player = Player(1)
        player.public_cards = positive_public()[:-1]  # 5组全有息明牌
        player.receive_cards(cards((1, 2, 3, 7, 10)))
        player.sort_hand()
        target = Card(4, False)
        plans = player.check_chi_all(target)
        self.assertTrue(plans)
        public_state = PublicState.from_cards(
            player.raw_cards + [c for g in player.public_cards for c in g[1:]] + [target]
        )
        chosen = AI.choose_chi_with_state(player, target, plans, public_state)
        self.assertIsNone(chosen)

    def test_legacy_choose_chi_plan_prefers_scoring_meld(self):
        # 目标牌为小二，方案1是普通顺子 2-3-4(0息)，方案2是 1-2-3(3息)，方案3是 2-7-10(6息)
        target = Card(2, False)
        p_normal = [[Card(3, False), Card(4, False)]]
        p_123 = [[Card(1, False), Card(3, False)]]
        p_2710 = [[Card(7, False), Card(10, False)]]
        best = AI.choose_chi_plan([p_normal, p_123, p_2710], target)
        self.assertIs(best, p_2710)

    def test_baopai_coach_and_tied_discard_faces(self):
        player = Player(1)
        player.public_cards = positive_public()
        player.receive_cards(cards((1, 2)))
        player.sort_hand()
        ps = PublicState.from_cards(player.raw_cards + [c for g in player.public_cards for c in g[1:]])
        bc = BaopaiCoach(player, ps)
        self.assertTrue(bc.recommend_baopai())
        self.assertIn("建议爆牌", bc.summary()[0])
        self.assertIn("待牌 三", bc.details())

        # 并列最优出牌：明牌已有6张红字(6/7均无红字加成)，手牌 叁肆伍 打 叁 或 伍 均听 7 张同档牌
        public_6_red = [
            ["碰牌", *cards((2, 2, 2))],
            ["碰牌", *cards((7, 7, 7))],
            ["碰牌", *cards((4, 4, 4))],
            ["碰牌", *cards((5, 5, 5))],
            ["碰牌", *cards((8, 8, 8))],
            ["碰牌", *cards((9, 9, 9))],
        ]
        player2 = Player(1)
        player2.public_cards = public_6_red
        player2.receive_cards(cards((3, 4, 5), True))
        player2.sort_hand()
        ps2 = PublicState.from_cards(player2.raw_cards + [c for g in player2.public_cards for c in g[1:]])
        dc = DiscardCoach(player2, ps2)
        self.assertEqual(dc.recommended_faces("平衡"), {(3, True), (5, True)})


class GUISmokeTests(unittest.TestCase):
    def test_gui_initializes_for_non_first_human_seat(self):
        import tkinter as tk
        from ui import GameUI
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError:
            self.skipTest("No display available for tkinter")
        try:
            game = GameCore(human_id=2, total_rounds=2)
            game.start_new_round()
            ui = GameUI(root, game, coach_enabled=True, sound_enabled=False)
            ui.refresh()
            self.assertEqual(ui._human_player.player_id, 2)
            self.assertEqual(ui._right_player.player_id, 3)
            self.assertEqual(ui._left_player.player_id, 1)
            self.assertIn("死息", ui.hand_stats_var.get())
            ui._toggle_coach()
            self.assertFalse(ui._coach_enabled)
            ui._toggle_coach()
            self.assertTrue(ui._coach_enabled)
            # 局后可视化复盘仪可独立打开并支持放大（不设 transient），关闭后自动清理
            studio = ui._show_coach_details()
            self.assertIsNotNone(studio)
            self.assertEqual(studio.win.resizable(), (1, 1))
            self.assertEqual(studio.win.transient(), "")
            studio.close()
            self.assertIsNone(ui._review_studio)
        finally:
            root.destroy()

    def test_setup_dialog_is_visible_when_root_is_withdrawn(self):
        import tkinter as tk
        from ui_dialogs import show_setup_dialog
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError:
            self.skipTest("No display available for tkinter")
        try:
            observed = {}
            def confirm():
                tops = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
                if tops:
                    observed["viewable"] = tops[0].winfo_viewable()
                    tops[0].event_generate("<Return>")
            root.after(150, confirm)
            result = show_setup_dialog(root)
            self.assertEqual(observed.get("viewable"), 1)
            self.assertIsNotNone(result)
            self.assertEqual(result["total_rounds"], 3)
        finally:
            root.destroy()

    def test_round_end_showdown_reveals_all_hands_and_remaining_bottom(self):
        import tkinter as tk
        from ui import GameUI
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError:
            self.skipTest("No display available for tkinter")
        try:
            game = GameCore(human_id=1, total_rounds=2)
            game._log_handler = lambda m: None
            game.start_new_round()
            ui = GameUI(root, game, coach_enabled=False, sound_enabled=False)
            report = {
                "round": 1,
                "total_rounds": 2,
                "winner": None,
                "settlement": None,
                "next_dealer": 2,
                "is_final": False,
                "remaining_bottom": list(game.bottom_cards[:6]),
                "hands": {p.player_id: list(p.raw_cards) for p in game.players},
                "publics": {p.player_id: [list(g) for g in p.public_cards] for p in game.players},
                "scores": [{"player_id": p.player_id, "is_human": p.is_human,
                            "round_score": 0, "total_score": 0, "win_count": 0}
                           for p in game.players],
            }
            observed = {}
            def finish_showdown():
                texts = [ui.table_canvas.itemcget(i, "text")
                         for i in ui.table_canvas.find_all()
                         if ui.table_canvas.type(i) == "text"]
                observed["has_bottom_reveal"] = any("剩余底牌摊开" in t for t in texts)
                observed["ai_reveals"] = sum(1 for t in texts if "亮牌(" in t)
                ui._showdown_var.set(True)
            root.after(120, finish_showdown)
            ui.show_round_summary(report)
            self.assertTrue(observed.get("has_bottom_reveal"))
            self.assertEqual(observed.get("ai_reveals"), 2)
            self.assertIsNone(ui._showdown_report)
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
