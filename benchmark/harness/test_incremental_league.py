import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import isolation_record, league
from harness.league import (
    _load_reuse_index,
    _lookup_reused_pair,
    _parse_league_token_cap,
    find_extra_submissions,
    find_valid_submissions,
    run_league,
)
from harness.peer_stats import peer_stats
from harness.test_run_budget import resource_budget, resource_used

BOT_TEMPLATE = """class Bot:
    def __init__(self, game_name, player_id, seed, data_dir):
        self.tag = {tag!r}

    def act(self, obs):
        actions = obs["legal_actions"]
        {body}
"""


def write_bot(
    directory: Path,
    tag: str,
    body: str = "return actions[0]",
    *,
    run_json: dict | None = None,
    manifest: dict | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "bot.py").write_text(
        BOT_TEMPLATE.format(tag=tag, body=body), encoding="utf-8"
    )
    if run_json is not None:
        (directory / "run.json").write_text(json.dumps(run_json), encoding="utf-8")
    if manifest is not None:
        (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return directory


class IncrementalLeagueTests(unittest.TestCase):
    def setUp(self):
        # These tests play real games with trusted stub bots. Where no sandbox exists (Linux CI) they run
        # unsandboxed; with Seatbelt or the run container available, that is still what gets used.
        env = patch.dict("os.environ", {"BENCH_UNSAFE_NO_SANDBOX": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_parse_league_token_cap_allows_none_and_off(self):
        self.assertIsNone(_parse_league_token_cap(None))
        self.assertIsNone(_parse_league_token_cap("none"))
        self.assertIsNone(_parse_league_token_cap("NONE"))
        self.assertIsNone(_parse_league_token_cap("off"))
        self.assertIsNone(_parse_league_token_cap(" off "))
        self.assertEqual(_parse_league_token_cap("resources"), "resources")
        self.assertEqual(_parse_league_token_cap("0.5"), 0.5)
        self.assertEqual(_parse_league_token_cap("uncapped"), "uncapped")

    def test_extra_bots_flat_and_standard_layouts_with_manifest_hf(self):
        runs_dir = self.root / "runs"
        extra_flat = self.root / "hf_cache_pig"
        extra_std = self.root / "archive_runs"
        out_dir = self.root / "out"

        # Resource-only challenger (no $0.50 token cap metadata).
        write_bot(
            runs_dir / "challenger" / "pig" / "training" / "a1",
            "challenger",
            "return actions[0]",
            run_json={
                "agent": "challenger",
                "game": "pig",
                "condition": "training",
                "attempt": "a1",
                "contract": "v6.1",
                "status": "ok",
                "budget": resource_budget(),
                "budget_used": resource_used(),
            },
        )

        # Flat extra bot with manifest.json and no run.json (archived HF peer).
        hf_manifest = {
            "hf_repo": "org/bench-bots",
            "hf_rev": "deadbeef1234",
            "hf_path": "pig/peer_flat/run1",
            "requires_gpu": False,
            "base_model": "example-model-7b",
            "weights_bytes": 12345,
            "ignored_extra_field": "skip-me",
        }
        write_bot(
            extra_flat / "peer_flat" / "run1",
            "peer_flat",
            "return actions[-1]",
            manifest=hf_manifest,
        )
        # Flat bot tagged for a different game should be skipped.
        write_bot(
            extra_flat / "wrong_game_peer" / "run1",
            "wrong_game_peer",
            "return actions[0]",
            run_json={"game": "clobber56", "condition": "training", "status": "ok"},
        )

        # Standard runs-dir layout under another --extra-bots directory.
        write_bot(
            extra_std / "peer_std" / "pig" / "training" / "a2",
            "peer_std",
            "return actions[len(actions) // 2]",
        )
        # Standard layout for another game should be skipped.
        write_bot(
            extra_std / "peer_std" / "clobber56" / "training" / "a1",
            "peer_std_other",
            "return actions[0]",
        )

        found_flat = find_extra_submissions("pig", extra_flat, token_cap_usd="off")
        self.assertEqual([s["id"] for s in found_flat], ["peer_flat/training/run1"])
        expected_hf = {
            k: v for k, v in hf_manifest.items() if k != "ignored_extra_field"
        }
        self.assertEqual(found_flat[0]["hf"], expected_hf)

        found_std = find_extra_submissions("pig", extra_std, token_cap_usd="none")
        self.assertEqual([s["id"] for s in found_std], ["peer_std/training/a2"])

        # Explicit fail-closed modes still reject entries lacking required metadata.
        self.assertEqual(
            find_extra_submissions("pig", extra_flat, token_cap_usd=0.5), []
        )
        self.assertEqual(
            find_extra_submissions("pig", extra_flat, token_cap_usd="resources"), []
        )
        self.assertEqual(
            len(find_valid_submissions("pig", runs_dir, token_cap_usd="resources")), 1
        )
        self.assertEqual(find_valid_submissions("pig", runs_dir, token_cap_usd=0.5), [])

        result = run_league(
            game_name="pig",
            games_per_pair=2,
            runs_dir=runs_dir,
            output_dir=out_dir,
            workers=1,
            seed=42,
            token_cap_usd="none",
            extra_bot_dirs=[extra_flat, extra_std],
        )
        league_path = out_dir / "league_pig.json"
        self.assertTrue(league_path.is_file())
        saved = json.loads(league_path.read_text(encoding="utf-8"))

        self.assertEqual(
            sorted(saved["submissions"]),
            [
                "challenger/training/a1",
                "peer_flat/training/run1",
                "peer_std/training/a2",
            ],
        )
        self.assertEqual(
            saved["submission_metadata"]["peer_flat/training/run1"]["hf"], expected_hf
        )
        self.assertNotIn("token_cap_usd", saved)
        self.assertEqual(saved["reused_pairs"], 0)
        self.assertEqual(saved["played_pairs"], 3)
        self.assertEqual(len(saved["pair_outcomes"]), 3)
        self.assertEqual(result["played_pairs"], 3)

    def test_reuse_league_incremental_third_bot(self):
        runs_dir = self.root / "runs"
        out1 = self.root / "out1"
        out2 = self.root / "out2"

        write_bot(
            runs_dir / "bot_a" / "pig" / "training" / "a1", "bot_a", "return actions[0]"
        )
        write_bot(
            runs_dir / "bot_b" / "pig" / "training" / "a1",
            "bot_b",
            "return actions[-1]",
        )

        first = run_league(
            game_name="pig",
            games_per_pair=2,
            runs_dir=runs_dir,
            output_dir=out1,
            workers=1,
            seed=42,
        )
        first_path = (out1 / "league_pig.json").resolve()
        self.assertEqual(first["reused_pairs"], 0)
        self.assertEqual(first["played_pairs"], 1)
        self.assertEqual(len(first["pair_outcomes"]), 1)
        self.assertEqual(
            len(first["pair_outcomes"]["bot_a/training/a1||bot_b/training/a1"]), 2
        )

        # Add a third bot and re-run with --reuse-league pointing to first league.json.
        write_bot(
            runs_dir / "bot_c" / "pig" / "training" / "a1",
            "bot_c",
            "return actions[len(actions) // 2]",
        )

        played_calls: list[tuple[str, str]] = []
        real_run_match = league.run_match

        def recording_run_match(*args, **kwargs):
            played_calls.append(
                (Path(kwargs["spec_a"]).parts[-4], Path(kwargs["spec_b"]).parts[-4])
            )
            return real_run_match(*args, **kwargs)

        with patch("harness.league.run_match", side_effect=recording_run_match):
            run_league(
                game_name="pig",
                games_per_pair=2,
                runs_dir=runs_dir,
                output_dir=out2,
                workers=1,
                seed=42,
                reuse_leagues=[first_path],
            )

        second = json.loads((out2 / "league_pig.json").read_text(encoding="utf-8"))
        self.assertEqual(second["reused_pairs"], 1)
        self.assertEqual(second["played_pairs"], 2)
        self.assertEqual(len(played_calls), 2)
        self.assertNotIn(("bot_a", "bot_b"), played_calls)
        self.assertNotIn(("bot_b", "bot_a"), played_calls)

        ids = sorted(second["submissions"])
        self.assertEqual(
            ids,
            ["bot_a/training/a1", "bot_b/training/a1", "bot_c/training/a1"],
        )

        # Original pair outcomes and cross_table match first league verbatim.
        pair_key = "bot_a/training/a1||bot_b/training/a1"
        self.assertEqual(
            second["pair_outcomes"][pair_key], first["pair_outcomes"][pair_key]
        )
        self.assertEqual(
            second["cross_table"]["bot_a/training/a1"]["bot_b/training/a1"],
            first["cross_table"]["bot_a/training/a1"]["bot_b/training/a1"],
        )
        reused_diag = [
            d
            for d in second["match_diagnostics"]
            if {d["a"], d["b"]} == {"bot_a/training/a1", "bot_b/training/a1"}
        ]
        self.assertEqual(len(reused_diag), 1)
        self.assertTrue(reused_diag[0]["checkpoint_reused"])
        self.assertEqual(reused_diag[0]["reused_from"], str(first_path))

        # Score the same saved league with the website's peer-points procedure.
        peers = peer_stats(second, {sid.split("/")[0]: [sid] for sid in ids})
        self.assertEqual(sum(row["points"] for row in peers.values()), 6)
        for row in peers.values():
            self.assertEqual(row["games"], 4)
            self.assertEqual(len(row["opponents"]), 2)
            lo, hi, method = row["interval"]
            self.assertTrue(0 <= lo <= hi <= 100)

        # Full cross_table, pair_outcomes, and ratings for all 3 bots.
        self.assertEqual(len(second["pair_outcomes"]), 3)
        for sid in ids:
            self.assertIn(sid, second["ratings"])
            rating = second["ratings"][sid]
            self.assertTrue(math.isfinite(rating["bradley_terry"]))
            self.assertEqual(len(rating["ci_95"]), 2)
            for other in ids:
                if other == sid:
                    continue
                cell = second["cross_table"][sid][other]
                self.assertEqual(cell["games"], 2)
                self.assertAlmostEqual(
                    cell["points"] + second["cross_table"][other][sid]["points"], 2.0
                )

    # The hand-written prior results below count as sandboxed; keep the reuse rules under test the same
    # on a host where the run that reads them is not (Linux CI).
    @patch.object(isolation_record, "is_unsafe", return_value=False)
    def test_reuse_league_reverses_orientation_and_filters_invalid(self, _):
        runs_dir = self.root / "runs"
        out_dir = self.root / "out"
        bot_a_dir = write_bot(
            runs_dir / "bot_a" / "pig" / "training" / "a1", "bot_a", "return actions[0]"
        )
        bot_b_dir = write_bot(
            runs_dir / "bot_b" / "pig" / "training" / "a1",
            "bot_b",
            "return actions[-1]",
        )

        subs = find_valid_submissions("pig", runs_dir)
        by_id = {s["id"]: s for s in subs}
        sha_a = by_id["bot_a/training/a1"]["build_sha256"]
        sha_b = by_id["bot_b/training/a1"]["build_sha256"]

        # Store the prior pair in reversed order (bot_b vs bot_a) with renamed IDs and a failure on bot_b.
        prior_path = self.root / "prior.json"
        prior_data = {
            "game": "pig",
            "games_per_pair": 2,
            "submission_metadata": {
                "old_b/training/run1": {"build_sha256": sha_b},
                "old_a/training/run1": {"build_sha256": sha_a},
            },
            "pair_outcomes": {"old_b/training/run1||old_a/training/run1": [0.0, 0.5]},
            "match_diagnostics": [
                {
                    "a": "old_b/training/run1",
                    "b": "old_a/training/run1",
                    "seed": 7,
                    "deal": "pair:reversed",
                    "failures_a": [
                        {"game": 0, "failure_type": "timeout", "details": "slow"}
                    ],
                    "failures_b": [],
                    "worker_restarts": 0,
                    "mean_decisions": 12.0,
                    "mean_init_s": [0.2, 0.1],
                    "cpu_per_move_s": [[0.03, 0.04], [0.01, 0.02]],
                }
            ],
            "cross_table": {
                "old_b/training/run1": {
                    "old_a/training/run1": {
                        "games": 2,
                        "wins": 0.5,
                        "losses": 1.5,
                        "draws": 1.0,
                        "points": 0.5,
                        "opponent_points": 1.5,
                        "win_rate": 0.25,
                        "score_rate": 0.25,
                        "mean_return": -0.5,
                        "mean_return_95": [-1.0, 0.0],
                    }
                },
                "old_a/training/run1": {
                    "old_b/training/run1": {
                        "games": 2,
                        "wins": 1.5,
                        "losses": 0.5,
                        "draws": 1.0,
                        "points": 1.5,
                        "opponent_points": 0.5,
                        "win_rate": 0.75,
                        "score_rate": 0.75,
                        "mean_return": 0.5,
                        "mean_return_95": [0.0, 1.0],
                    }
                },
            },
        }
        prior_path.write_text(json.dumps(prior_data), encoding="utf-8")

        with patch(
            "harness.league.run_match", side_effect=AssertionError("should not replay")
        ):
            result = run_league(
                game_name="pig",
                games_per_pair=2,
                runs_dir=runs_dir,
                output_dir=out_dir,
                workers=1,
                seed=42,
                reuse_leagues=[prior_path],
            )

        self.assertEqual(result["reused_pairs"], 1)
        self.assertEqual(result["played_pairs"], 0)
        self.assertEqual(
            result["pair_outcomes"]["bot_a/training/a1||bot_b/training/a1"],
            [1.0, 0.5],
        )
        diag = result["match_diagnostics"][0]
        self.assertEqual(diag["a"], "bot_a/training/a1")
        self.assertEqual(diag["b"], "bot_b/training/a1")
        self.assertEqual(diag["failures_a"], [])
        self.assertEqual(len(diag["failures_b"]), 1)
        self.assertEqual(diag["failures_b"][0]["failure_type"], "timeout")
        self.assertEqual(diag["mean_init_s"], [0.1, 0.2])
        self.assertEqual(diag["cpu_per_move_s"], [[0.01, 0.02], [0.03, 0.04]])
        self.assertEqual(
            result["cross_table"]["bot_a/training/a1"]["bot_b/training/a1"][
                "mean_return"
            ],
            0.5,
        )

        # Worker restart entry is ignored and same-build pairs require matching IDs.
        bad_path = self.root / "bad.json"
        bad_data = json.loads(json.dumps(prior_data))
        bad_data["match_diagnostics"][0]["worker_restarts"] = 1
        bad_path.write_text(json.dumps(bad_data), encoding="utf-8")
        bad_index = _load_reuse_index([bad_path], "pig", 2)
        self.assertIsNone(
            _lookup_reused_pair(
                bad_index, "bot_a/training/a1", "bot_b/training/a1", sha_a, sha_b
            )
        )

        same_path = self.root / "same.json"
        same_data = {
            "game": "pig",
            "games_per_pair": 2,
            "submission_metadata": {
                "x/training/a1": {"build_sha256": sha_a},
                "y/training/a1": {"build_sha256": sha_a},
            },
            "pair_outcomes": {"x/training/a1||y/training/a1": [1.0, 0.0]},
            "match_diagnostics": [
                {
                    "a": "x/training/a1",
                    "b": "y/training/a1",
                    "failures_a": [],
                    "failures_b": [],
                    "worker_restarts": 0,
                }
            ],
            "cross_table": {
                "x/training/a1": {
                    "y/training/a1": {"games": 2, "points": 1.0, "wins": 1.0}
                },
                "y/training/a1": {
                    "x/training/a1": {"games": 2, "points": 1.0, "wins": 1.0}
                },
            },
        }
        same_path.write_text(json.dumps(same_data), encoding="utf-8")
        same_index = _load_reuse_index([same_path], "pig", 2)
        self.assertIsNone(
            _lookup_reused_pair(
                same_index, "other1/training/a1", "other2/training/a1", sha_a, sha_a
            )
        )
        hit = _lookup_reused_pair(
            same_index, "y/training/a1", "x/training/a1", sha_a, sha_a
        )
        self.assertIsNotNone(hit)
        self.assertTrue(hit[1])

        # Prefer failure-free entry over one with bot failures.
        clean_path = self.root / "clean.json"
        clean_data = json.loads(json.dumps(prior_data))
        clean_data["match_diagnostics"][0]["failures_a"] = []
        clean_path.write_text(json.dumps(clean_data), encoding="utf-8")
        pref_index = _load_reuse_index([prior_path, clean_path], "pig", 2)
        pref_hit = _lookup_reused_pair(
            pref_index, "bot_a/training/a1", "bot_b/training/a1", sha_a, sha_b
        )
        self.assertIsNotNone(pref_hit)
        self.assertEqual(pref_hit[0]["source"], str(clean_path))

        # Keep bot paths referenced so unused var linters stay quiet.
        self.assertTrue(bot_a_dir.is_dir() and bot_b_dir.is_dir())


if __name__ == "__main__":
    unittest.main()
