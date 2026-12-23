"""Regression tests for TAG's Sushi Go and Love Letter seat views."""

import random
import unittest
from unittest.mock import patch

from tag_games import load_game
from tag_games.core import JAR_PATH


def setUpModule():
    if not JAR_PATH.is_file():
        raise unittest.SkipTest("Optional TAG.jar is absent")


class SeatViewTest(unittest.TestCase):
    def test_sushi_go_views_preserve_the_referee_turn_and_replay(self):
        def play(request_views):
            game = load_game("sushigo", seed=0)
            rng = random.Random(0)
            trace = []
            for _ in range(100):
                if game.is_terminal():
                    return trace, game.get_scores(), game.get_results()
                actor = game.current_player()
                if request_views:
                    owner = game.raw_state.getTurnOwner()
                    view = game.get_player_view(1 - actor)
                    self.assertEqual(view.current_player(), actor)
                    self.assertEqual(game.raw_state.getTurnOwner(), owner)
                    self.assertEqual(game.current_player(), actor)
                actions = game.get_legal_actions()
                action, name = rng.choice(actions)
                trace.append((actor, name))
                game.apply_action(action)
            self.fail("Sushi Go did not finish")

        self.assertEqual(play(True), play(False))

    def test_sushi_go_opponent_cannot_read_a_pending_choice_from_history(self):
        game = load_game("sushigo", seed=0)
        game.apply_action(0)
        self.assertTrue(list(game.raw_state.getHistory()))
        view = game.get_player_view(game.current_player())
        self.assertEqual(list(view.raw.getHistory()), [])
        self.assertEqual(list(view.raw.getHistoryAsText()), [])

    def test_love_letter_resamples_reserved_card_at_the_last_draw(self):
        game = load_game("loveletter", seed=0)
        raw = game.raw_state
        # Set up an empty stock directly so the fixture does not depend on the
        # engine's random move ordering or the hand ending before the last draw.
        raw.getDrawPile().clear()
        self.assertFalse(game.is_terminal())
        original_id = raw.getRemovedCard().getComponentID()
        with patch("tag_games.core._HIDE_RNG", random.Random(0)):
            observed_ids = {
                game.get_player_view(game.current_player())
                .raw.getRemovedCard()
                .getComponentID()
                for _ in range(64)
            }
        self.assertIn(original_id, observed_ids)
        self.assertEqual(len(observed_ids), 2)
        self.assertEqual(raw.getRemovedCard().getComponentID(), original_id)
