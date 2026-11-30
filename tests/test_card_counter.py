"""Tests for the optional CardCounterWindow and zero-cheat public card counting state."""
import unittest

from card import Card
from game_core import GameCore
from ui_counter import compute_card_counter_state


def cards(values, upper=False):
    return [Card(v, upper) for v in values]


class CardCounterTests(unittest.TestCase):
    def test_counter_tracks_hand_table_dead_waits_and_never_reads_hidden_cards(self):
        game = GameCore(human_id=1, total_rounds=1)
        p1, p2, p3 = game.players
        p1.public_cards = [
            ["吃牌", *cards((1, 2, 3), True)],
            ["碰牌", *cards((4, 4, 4))],
            ["碰牌", *cards((5, 5, 5))],
            ["碰牌", *cards((6, 6, 6))],
            ["碰牌", *cards((8, 8, 8), True)],
            ["碰牌", *cards((9, 9, 9), True)],
        ]
        p1.receive_cards(cards((1, 2)))
        p1.add_passed_chi(Card(7, False))

        # 场上公开亮出 1 张小四（加上 p1 明碰 3 张小四 -> 小四共 4 张绝张！）和 2 张小三（剩 2 张）
        game.discard_piles[2] = [Card(4, False), Card(3, False)]
        game.discard_piles[3] = [Card(3, False)]
        game.bottom_cards = cards((10, 10, 10, 10))
        # 对手暗牌放满小三，记牌器绝不能偷看对手暗牌！
        p2.receive_cards(cards((3, 3)))
        p3.receive_cards(cards((7, 7, 7)))

        state = compute_card_counter_state(game, p1)
        by_face = {(e["value"], e["is_upper"]): e for e in state["entries"]}

        # 小四：手0 桌4 -> 剩 0（绝张）
        self.assertEqual(by_face[(4, False)]["unseen"], 0)
        self.assertEqual(by_face[(4, False)]["in_hand"], 0)
        self.assertEqual(by_face[(4, False)]["on_table"], 4)
        self.assertTrue(any((c.value, c.is_upper) == (4, False) for c in state["dead_cards"]))

        # 小三：桌面可见 2 张，对手暗牌里另外 2 张不可见 -> 必须显示剩 2 张，且标为当前听口！
        self.assertEqual(by_face[(3, False)]["unseen"], 2)
        self.assertEqual(by_face[(3, False)]["on_table"], 2)
        self.assertTrue(by_face[(3, False)]["is_wait"])

        # 小七：已过吃应标为 is_banned，且不受 p3 暗牌里 3 张小七影响（仍为剩 4 张）
        self.assertTrue(by_face[(7, False)]["is_banned"])
        self.assertEqual(by_face[(7, False)]["unseen"], 4)

        # 改动对手暗牌和底牌内容（不改张数）绝不影响记牌结果
        p2.raw_cards = cards((1, 2, 5, 6), True)
        game.bottom_cards = cards((1, 1, 1, 1))
        state2 = compute_card_counter_state(game, p1)
        self.assertEqual(
            [(e["seen"], e["unseen"], e["in_hand"], e["on_table"]) for e in state["entries"]],
            [(e["seen"], e["unseen"], e["in_hand"], e["on_table"]) for e in state2["entries"]],
        )

    def test_gui_card_counter_toggle_and_live_refresh(self):
        import tkinter as tk
        from ui import GameUI
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError:
            self.skipTest("No display available for tkinter")
        try:
            game = GameCore(human_id=1, total_rounds=1)
            game.start_new_round()
            ui = GameUI(root, game, coach_enabled=False, sound_enabled=False)
            ui.refresh()
            # 默认关闭
            self.assertFalse(ui._card_counter_visible())
            # 点击开启并实时同步
            ui._toggle_card_counter()
            root.update()
            self.assertTrue(ui._card_counter_visible())
            self.assertIsNotNone(ui._counter_window._state)
            self.assertEqual(len(ui._counter_window._state["entries"]), 20)
            # 再次点击隐藏
            ui._toggle_card_counter()
            root.update()
            self.assertFalse(ui._card_counter_visible())
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
