"""Tests for MistakeBook persistence, curated/random endgame puzzles, and TrainingStudio UI."""
from pathlib import Path
import tempfile
import unittest

from ai import PublicState
from card import Card
from coach import BaopaiCoach, ChiCoach, DiscardCoach
from player import Player
from training import (
    MistakeBook,
    _snapshot_from_player,
    advance_puzzle_step,
    build_puzzle_context,
    evaluate_puzzle_answer,
    generate_random_puzzle,
    get_curated_puzzles,
    pick_proverb,
    puzzle_from_mistake,
    puzzle_from_review_record,
)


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


class CuratedPuzzleTests(unittest.TestCase):
    def test_all_curated_puzzles_solve_and_have_expected_optimal_answers(self):
        puzzles = {p.puzzle_id: p for p in get_curated_puzzles()}
        self.assertEqual(len(puzzles), 16)

        # 验证所有 6 道大局观满手/中盘题均具有 12~18 张手牌、非平凡候选与 Top-3 大局对比输出
        macro_ids = [pid for pid in puzzles if pid.startswith("macro_")]
        self.assertGreaterEqual(len(macro_ids), 8)
        for pid in macro_ids:
            p = puzzles[pid]
            player, ps, coach, target = build_puzzle_context(p)
            self.assertGreaterEqual(len(player.raw_cards), 12, pid)
            if p.snapshot["kind"] == "discard":
                best = coach.recommendation("平衡")["card"]
                res = evaluate_puzzle_answer(p, best, "平衡")
                self.assertTrue(res["correct"], pid)
                self.assertIn("Top 3 大局对比", res["explanation"])
                self.assertIn("大局骨架", res["explanation"])
            else:
                best = coach.recommendation("平衡")
                res = evaluate_puzzle_answer(p, best, "平衡")
                self.assertTrue(res["correct"], pid)
                self.assertIn("吃牌方案对比", res["explanation"])
                # 多方案吃牌题应至少有 2 种吃法 + 不吃
                self.assertGreaterEqual(len(coach.options), 3, pid)

        # 1. 何切护全组有胡子：打小四留一二听三
        res1 = evaluate_puzzle_answer(puzzles["curated_heqie_all_xi"], Card(4, False))
        self.assertTrue(res1["correct"], res1)
        self.assertFalse(evaluate_puzzle_answer(puzzles["curated_heqie_all_xi"], Card(1, False))["correct"])

        # 2. 记牌避死听：小三绝张，必须打一听四，打三是死听
        res2 = evaluate_puzzle_answer(puzzles["curated_counting_dead_wait"], Card(1, False))
        self.assertTrue(res2["correct"], res2)
        self.assertFalse(evaluate_puzzle_answer(puzzles["curated_counting_dead_wait"], Card(3, False))["correct"])

        # 3. 红字卡点：打小七卡 1 红加档
        res3 = evaluate_puzzle_answer(puzzles["curated_red_bonus_cut"], Card(7, False))
        self.assertTrue(res3["correct"], res3)

        # 4. 留二七十：打陆保留 贰柒拾 + 柒捌玖 听牌结构
        p4 = puzzles["curated_heqie_2710"]
        _, _, coach4, _ = build_puzzle_context(p4)
        best4 = coach4.recommendation("平衡")["card"]
        self.assertTrue(evaluate_puzzle_answer(p4, best4)["correct"])
        self.assertNotIn((2, True), coach4.recommended_faces("平衡"))
        self.assertNotIn((7, True), coach4.recommended_faces("平衡"))
        self.assertNotIn((10, True), coach4.recommended_faces("平衡"))

        # 5. 吃牌抉择：应选不吃保高息与全组有胡子
        p5 = puzzles["curated_chi_decline_keep_xi"]
        _, _, coach5, _ = build_puzzle_context(p5)
        self.assertTrue(evaluate_puzzle_answer(p5, coach5.options[0])["correct"])
        self.assertFalse(evaluate_puzzle_answer(p5, coach5.options[1])["correct"])

        # 6. 吃牌抉择：应果断吃一二三进听
        p6 = puzzles["curated_chi_accept_tenpai"]
        _, _, coach6, _ = build_puzzle_context(p6)
        self.assertFalse(evaluate_puzzle_answer(p6, coach6.options[0])["correct"])
        self.assertTrue(evaluate_puzzle_answer(p6, coach6.options[1])["correct"])

        # 7. 紧盯废牌堆避开枯井：打四听四/七(7张) 优于打六听三/六(2张)
        res7 = evaluate_puzzle_answer(puzzles["curated_counting_discards"], Card(4, False))
        self.assertTrue(res7["correct"], res7)
        self.assertFalse(evaluate_puzzle_answer(puzzles["curated_counting_discards"], Card(6, False))["correct"])

        # 8. 爆牌判断：应爆牌
        self.assertTrue(evaluate_puzzle_answer(puzzles["curated_baopai_value"], True)["correct"])
        self.assertFalse(evaluate_puzzle_answer(puzzles["curated_baopai_value"], False)["correct"])

    def test_random_practical_puzzle_generator_produces_valid_puzzle(self):
        puzzle = generate_random_puzzle(stage="macro", seed=2026)
        player, ps, coach, target = build_puzzle_context(puzzle)
        self.assertGreaterEqual(len(player.raw_cards), 11)
        self.assertGreater(ps.bottom_count, 0)
        if puzzle.snapshot["kind"] == "discard":
            best = coach.recommendation("平衡")["card"]
            self.assertTrue(evaluate_puzzle_answer(puzzle, best)["correct"])
        elif puzzle.snapshot["kind"] == "chi":
            best = coach.recommendation("平衡")
            self.assertTrue(evaluate_puzzle_answer(puzzle, best)["correct"])

    def test_multi_step_puzzle_continuation_advances_hand(self):
        puzzles = {p.puzzle_id: p for p in get_curated_puzzles()}
        p = puzzles["macro_18_size_vs_seq"]
        _, _, coach, _ = build_puzzle_context(p)
        best_card = coach.recommendation("平衡")["card"]
        step2 = advance_puzzle_step(p, best_card, mode="平衡", seed=42)
        self.assertIsNotNone(step2)
        self.assertEqual(step2.step_no, 2)
        player2, _, coach2, _ = build_puzzle_context(step2)
        self.assertTrue(player2.raw_cards)
        self.assertIsNotNone(coach2)


class MistakeBookTests(unittest.TestCase):
    def test_record_persist_reload_retry_and_master_discard_mistake(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mistakes.json"
            book = MistakeBook(path)

            player = Player(1, is_human=True)
            player.public_cards = positive_public()
            player.receive_cards(cards((1, 2, 4)))
            player.sort_hand()
            ps = PublicState.from_cards(player.raw_cards + [c for g in player.public_cards for c in g[1:]])
            coach = DiscardCoach(player, ps)

            # 打最优牌（四）不应记入错题本
            self.assertIsNone(book.record_discard_mistake(player, ps, coach, Card(4, False), "平衡"))
            self.assertEqual(book.pending_count(), 0)

            # 打错牌（二 -> 漏听）应记入错题本并持久化
            rec = book.record_discard_mistake(player, ps, coach, Card(2, False), "平衡")
            self.assertIsNotNone(rec)
            self.assertEqual(rec["tag"], "漏听")
            self.assertEqual(book.pending_count(), 1)

            # 重新加载后还原为残局题并答对 -> 标记已掌握
            reloaded = MistakeBook(path)
            self.assertEqual(reloaded.pending_count(), 1)
            puzzle = puzzle_from_mistake(reloaded.items[0])
            grade = evaluate_puzzle_answer(puzzle, Card(4, False), "平衡")
            self.assertTrue(grade["correct"])
            reloaded.mark_attempt(puzzle.source_mistake_id, True)
            self.assertEqual(reloaded.pending_count(), 0)
            self.assertEqual(reloaded.clear_mastered(), 1)
            self.assertEqual(len(reloaded.items), 0)

    def test_record_chi_mistake_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = MistakeBook(Path(tmp) / "chi_mistakes.json")
            player = Player(1, is_human=True)
            player.public_cards = positive_public()[:-1]
            player.receive_cards(cards((1, 2, 5, 6)) + [Card(9, True)])
            player.sort_hand()
            target = Card(3, False)
            plans = player.check_chi_all(target)
            ps = PublicState.from_cards(player.raw_cards + [c for g in player.public_cards for c in g[1:]] + [target])
            coach = ChiCoach(player, target, plans, ps)

            # 误选不吃导致漏听
            rec = book.record_chi_mistake(player, target, plans, ps, coach, coach.options[0], mode="平衡")
            self.assertIsNotNone(rec)
            self.assertEqual(rec["tag"], "吃牌漏听")

            puzzle = puzzle_from_mistake(rec)
            _, _, rebuilt_coach, rebuilt_target = build_puzzle_context(puzzle)
            self.assertEqual((rebuilt_target.value, rebuilt_target.is_upper), (3, False))
            self.assertTrue(evaluate_puzzle_answer(puzzle, rebuilt_coach.options[1], "平衡")["correct"])


class TrainingStudioGUITests(unittest.TestCase):
    def test_training_studio_opens_solves_and_switches_tabs(self):
        import tkinter as tk
        from ui_training import open_training_studio
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError:
            self.skipTest("No display available for tkinter")
        with tempfile.TemporaryDirectory() as tmp:
            try:
                book = MistakeBook(Path(tmp) / "ui_book.json")
                studio = open_training_studio(root, mistake_book=book, initial_tab="puzzles", sound_enabled=False)
                root.update()
                self.assertIsNotNone(studio.current_puzzle)
                # 确认窗口支持自由缩放和放大（未设 transient）
                self.assertEqual(studio.win.resizable(), (1, 1))
                self.assertEqual(studio.win.transient(), "")
                # 解答当前第一道大局观题并验证支持竖列/平铺切换
                _, _, coach, _ = build_puzzle_context(studio.current_puzzle)
                best = coach.recommendation("平衡")["card"]
                studio._submit_answer(best)
                self.assertTrue(studio.answered)
                self.assertTrue(studio.last_result["correct"])
                self.assertIn("proverb", studio.last_result)
                self.assertTrue(studio.proverb_var.get().startswith("💡"))
                studio._toggle_hand_layout()
                # 切到错题本标签（空状态不报错）
                studio._switch_tab("mistakes")
                root.update()
                studio.close()
            finally:
                root.destroy()


class ProverbAndReviewStudioTests(unittest.TestCase):
    def test_contextual_proverbs_match_luzhou_daer_patterns(self):
        puzzles = {p.puzzle_id: p for p in get_curated_puzzles()}

        # 1. 绝张死听 -> 记牌口诀
        res_dead = evaluate_puzzle_answer(puzzles["curated_counting_dead_wait"], Card(3, False))
        self.assertEqual(res_dead["proverb"]["tag"], "记牌口诀")
        self.assertIn("绝张", res_dead["proverb"]["motto"])

        # 2. 红字卡点 -> 红字口诀
        res_red = evaluate_puzzle_answer(puzzles["curated_red_bonus_cut"], Card(5, False))
        self.assertEqual(res_red["proverb"]["tag"], "红字口诀")
        self.assertIn("红字", res_red["proverb"]["motto"])

        # 3. 招牌后需留将 -> 留将口诀
        p_zhao = puzzles["macro_16_keep_pair_after_zhao"]
        _, _, coach_zhao, _ = build_puzzle_context(p_zhao)
        res_zhao = evaluate_puzzle_answer(p_zhao, coach_zhao.recommendation("平衡")["card"])
        self.assertEqual(res_zhao["proverb"]["tag"], "留将口诀")
        self.assertIn("留将", res_zhao["proverb"]["motto"])

        # 4. 吃牌保「每组有胡子」 -> 满胡口诀
        p_chi = puzzles["curated_chi_decline_keep_xi"]
        _, _, coach_chi, _ = build_puzzle_context(p_chi)
        res_chi = evaluate_puzzle_answer(p_chi, coach_chi.options[1])
        self.assertEqual(res_chi["proverb"]["tag"], "满胡口诀")

        # 5. 爆牌判断 -> 爆牌口诀
        res_bao = evaluate_puzzle_answer(puzzles["curated_baopai_value"], True)
        self.assertEqual(res_bao["proverb"]["tag"], "爆牌口诀")

    def test_review_studio_displays_filters_bookmarks_and_replays(self):
        import tkinter as tk
        from ui_review import open_review_studio
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError:
            self.skipTest("No display available for tkinter")

        puzzles = {p.puzzle_id: p for p in get_curated_puzzles()}
        records = []

        # Step 1: 答对的出牌（红字卡点打小七）
        p1, ps1, c1, _ = build_puzzle_context(puzzles["curated_red_bonus_cut"])
        records.append({
            "step": 1, "action": "出牌", "kind": "discard", "label": "打 七",
            "chosen": Card(7, False), "correct": True,
            "review": c1.review(Card(7, False), "平衡"), "coach": c1, "mode": "平衡",
            "snapshot": _snapshot_from_player(p1, ps1, kind="discard"),
        })
        # Step 2: 失误的吃牌（误吃 0 息顺子）
        p2, ps2, c2, t2 = build_puzzle_context(puzzles["curated_chi_decline_keep_xi"])
        records.append({
            "step": 2, "action": "吃牌", "kind": "chi", "label": c2.options[1].title,
            "chosen": c2.options[1], "correct": False,
            "review": c2.review(c2.options[1], "平衡"), "coach": c2, "mode": "平衡",
            "snapshot": _snapshot_from_player(p2, ps2, kind="chi", target_card=t2, source="接炮"),
        })
        # Step 3: 爆牌决策
        p3, ps3, c3, _ = build_puzzle_context(puzzles["curated_baopai_value"])
        records.append({
            "step": 3, "action": "开局爆牌", "kind": "baopai", "label": "爆牌",
            "chosen": True, "correct": True,
            "review": "你选爆牌 · 符合建议。", "coach": c3, "mode": "平衡",
            "snapshot": _snapshot_from_player(p3, ps3, kind="baopai"),
        })

        with tempfile.TemporaryDirectory() as tmp:
            try:
                book = MistakeBook(Path(tmp) / "review_book.json")
                replayed = []
                studio = open_review_studio(
                    root, records=records, mistake_book=book, sound_enabled=False,
                    on_replay_step=lambda puz: replayed.append(puz),
                )
                root.update()

                # 可自由放大、不设 transient
                self.assertEqual(studio.win.resizable(), (1, 1))
                self.assertEqual(studio.win.transient(), "")
                # 首次打开自动定位到第一个分歧步（第 2 步）
                self.assertEqual(studio._current_record()["step"], 2)
                self.assertIn("吻合率 67%", studio.summary_var.get())
                self.assertIn("满胡口诀", studio.proverb_var.get())

                # 筛选「只看失误/分歧步」
                studio.only_mistakes_var.set(True)
                studio._refresh_timeline(prefer_first_mistake=False)
                self.assertEqual(len(studio.visible_indices), 1)
                self.assertEqual(studio._current_record()["step"], 2)

                # 手动收藏到错题本
                studio._bookmark_current_step()
                self.assertEqual(book.pending_count(), 1)

                # 一键从这一手重推演
                studio._replay_current_step()
                self.assertEqual(len(replayed), 1)
                self.assertEqual(replayed[0].snapshot["kind"], "chi")

                # 取消筛选并切换步骤
                studio.only_mistakes_var.set(False)
                studio._refresh_timeline(prefer_first_mistake=False)
                self.assertEqual(len(studio.visible_indices), 3)
                studio._step_by(-1)
                self.assertEqual(studio._current_record()["step"], 1)
                studio._step_by(2)
                self.assertEqual(studio._current_record()["step"], 3)

                studio.close()
            finally:
                root.destroy()


if __name__ == "__main__":
    unittest.main()
