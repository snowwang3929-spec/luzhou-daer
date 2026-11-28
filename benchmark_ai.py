"""Compare counting and legacy discard policies with paired deals and rotated seats.

Run: python benchmark_ai.py --seeds 100 --start-seed 0 --output ai_benchmark.json
"""
import argparse
import contextlib
import io
import json
from pathlib import Path
import random
import time

from game_core import GameCore


def benchmark(seeds=100, start_seed=0, progress=True):
    totals = {name: {"player_rounds": 0, "score": 0, "wins": 0, "decision_ms": []}
              for name in ("counting", "legacy")}
    games, no_hu = 0, 0
    started = time.perf_counter()
    for seed in range(start_seed, start_seed + seeds):
        # Each policy plays every seat both as the single policy and as the majority.
        for single_policy in ("counting", "legacy"):
            other_policy = "legacy" if single_policy == "counting" else "counting"
            for single_seat in (1, 2, 3):
                strategies = {seat: single_policy if seat == single_seat else other_policy for seat in (1, 2, 3)}
                random.seed(seed)
                game = GameCore(human_id=0, total_rounds=1, ai_strategies=strategies)
                game._log_handler = lambda message: None
                discard = game._do_discard
                def timed_discard(player):
                    before = time.perf_counter()
                    card = discard(player)
                    totals[strategies[player.player_id]]["decision_ms"].append(
                        (time.perf_counter() - before) * 1000)
                    return card
                game._do_discard = timed_discard
                with contextlib.redirect_stdout(io.StringIO()):
                    game.run()
                for player in game.players:
                    total = totals[strategies[player.player_id]]
                    total["player_rounds"] += 1
                    total["score"] += player.total_score
                    total["wins"] += player.win_count
                games += 1
                no_hu += not bool(game.round_log)
                if progress and games % 30 == 0:
                    print(f"Completed {games}/{seeds * 6} games", flush=True)
    result = {"seeds": seeds, "start_seed": start_seed, "games": games,
              "rounds_without_hu": no_hu, "elapsed_seconds": round(time.perf_counter() - started, 3),
              "policies": {}}
    for name, total in totals.items():
        timings = sorted(total.pop("decision_ms"))
        total.update(average_score=round(total["score"] / total["player_rounds"], 4),
                     win_rate=round(total["wins"] / total["player_rounds"], 4),
                     decisions=len(timings),
                     average_decision_ms=round(sum(timings) / len(timings), 3) if timings else 0,
                     p95_decision_ms=round(timings[min(len(timings) - 1, int(len(timings) * .95))], 3) if timings else 0,
                     max_decision_ms=round(max(timings), 3) if timings else 0)
        result["policies"][name] = total
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    result = benchmark(args.seeds, args.start_seed)
    encoded = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
