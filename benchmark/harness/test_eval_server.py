"""Regression tests for workspace practice requests."""

import json
import socket
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from harness.eval_server import handle_client, league_match, practice_match


class PracticeMatchTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        root = Path(tmp).resolve()
        self.workspace = root / "workspace"
        self.opponent = self.workspace / ".practice" / "other"
        self.opponent.mkdir(parents=True)
        self.outside = root / "outside"
        self.outside.mkdir()
        for directory in (self.workspace, self.opponent, self.outside):
            (directory / "bot.py").touch()
        self.req = {"command": "spar", "a": ".", "b": ".practice/other"}

    def test_dev_socket_rejects_legacy_eval_request(self):
        server, client = socket.socketpair()
        with server, client:
            thread = Thread(
                target=handle_client,
                args=(server, self.workspace, "pig", False),
                daemon=True,
            )
            thread.start()
            client.settimeout(5)
            client.sendall(b'{"command":"eval","baselines":["random"]}\n')
            client.shutdown(socket.SHUT_WR)
            with client.makefile() as responses:
                self.assertEqual(json.loads(responses.readline())["status"], "error")
            thread.join(5)
            self.assertFalse(thread.is_alive())

    def test_refuses_bots_outside_workspace(self):
        (self.workspace / "linked").symlink_to(self.outside, target_is_directory=True)
        for name in ("../outside", str(self.outside), "linked", "baseline:random"):
            with self.subTest(name=name):
                res = practice_match({**self.req, "b": name}, self.workspace, "pig")
                self.assertEqual(res["status"], "error")

        (self.opponent / "bot.py").unlink()
        (self.opponent / "bot.py").symlink_to(self.outside / "bot.py")
        self.assertEqual(
            practice_match(self.req, self.workspace, "pig")["status"], "error"
        )

    @patch("harness.eval_server.run_match")
    def test_uses_workspace_bots_and_worker_cap(self, match):
        match.return_value.summary.return_value = {"games": 4}
        match.return_value.failures_a = []
        match.return_value.failures_b = []
        with patch.dict("os.environ", {"BENCH_EVAL_MAX_WORKERS": "2"}):
            res = practice_match(
                {**self.req, "games": 4, "workers": 10}, self.workspace, "pig"
            )
        self.assertEqual(res["status"], "ok")
        self.assertEqual(
            match.call_args.args, ("pig", str(self.workspace), str(self.opponent), 4)
        )
        self.assertEqual(match.call_args.kwargs["workers"], 2)
        self.assertEqual(
            match.call_args.kwargs["limits"]["practice_workspace"], str(self.workspace)
        )
        self.assertFalse(match.call_args.kwargs["early_stop"])

    @patch("harness.eval_server.run_match")
    def test_league_plays_all_pairs_with_capped_workers(self, match):
        match.return_value.summary.return_value = {"games": 2}
        match.return_value.failures_a = []
        match.return_value.failures_b = []
        req = {
            "command": "spar_league",
            "bots": [".", ".practice/other"],
            "games": 2,
            "workers": 9,
            "seed": 5,
        }
        with patch.dict(
            "os.environ", {"BENCH_EVAL_MAX_WORKERS": "2", "BENCH_MAX_CORES": "2"}
        ):
            res = league_match(req, self.workspace, "pig")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(match.call_count, 1)
        self.assertEqual(
            match.call_args.args, ("pig", str(self.workspace), str(self.opponent), 2)
        )
        self.assertEqual(match.call_args.kwargs["workers"], 2)
        self.assertEqual(match.call_args.kwargs["seed"], 5)
        self.assertFalse(match.call_args.kwargs["early_stop"])
        self.assertEqual(
            match.call_args.kwargs["limits"]["practice_workspace"], str(self.workspace)
        )
        self.assertEqual(res["pairs"][0]["summary"], {"games": 2})

    def test_league_validates_bots_and_stops_on_budget(self):
        req = {"command": "spar_league", "bots": [".", ".practice/other"]}
        self.assertEqual(
            league_match({**req, "bots": [".", "."]}, self.workspace, "pig")["status"],
            "error",
        )
        self.assertEqual(
            league_match({**req, "bots": [".", "../outside"]}, self.workspace, "pig")[
                "status"
            ],
            "error",
        )
        spent = {
            "cpu_core_seconds_cap": 10,
            "cpu_core_seconds_left": 0,
            "wall_seconds_budget": 10,
            "wall_seconds_left": 10,
        }
        with (
            patch("harness.eval_server.read_budget_left", return_value=spent),
            patch("harness.eval_server.run_match") as match,
        ):
            res = league_match(req, self.workspace, "pig")
        self.assertEqual(res["status"], "ok")
        self.assertTrue(res["budget_exhausted"])
        self.assertEqual(res["pairs"], [])
        self.assertEqual(res["skipped_pairs"][0]["reason"], "budget")
        match.assert_not_called()


if __name__ == "__main__":
    unittest.main()
