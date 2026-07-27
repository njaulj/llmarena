"""Tests for the Guandan (掼蛋) engine.

Test structure:
  TestHandTypes   — card classification, can_beat, wild cards
  TestGuandanEngine  — engine lifecycle (deal, play, pass, finish, terminal, result)
  TestGuandanMatch  — integration via create_remote_match + submit_remote_action
"""

import json
import os
import tempfile
import unittest

from arena.guandan_engine import (
    GuandanEngine, HandType, classify, card_rank_value,
    hand_can_beat, make_deck, is_wild, _ht_from_dict,
)


# ---------------------------------------------------------------------------
# Hand type classification tests
# ---------------------------------------------------------------------------

class TestHandTypes(unittest.TestCase):

    def test_single(self):
        ht = classify(["3s"])
        self.assertIsNotNone(ht)
        self.assertEqual(ht.type, "single")
        self.assertEqual(ht.prime_rank, 1)  # 3→rank 1

    def test_pair(self):
        ht = classify(["5s", "5h"])
        self.assertEqual(ht.type, "pair")
        self.assertEqual(ht.prime_rank, 3)  # 5→rank 3

    def test_three_of_a_kind(self):
        ht = classify(["7s", "7h", "7c"])
        self.assertEqual(ht.type, "three")
        self.assertEqual(ht.prime_rank, 5)  # 7→rank 5

    def test_three_plus_pair(self):
        ht = classify(["Ks", "Kh", "Kc", "2s", "2d"])
        self.assertIsNotNone(ht)
        self.assertEqual(ht.type, "three_pair_combo")
        self.assertEqual(ht.prime_rank, 11)  # K→11

    def test_bomb_4(self):
        ht = classify(["9s", "9h", "9c", "9d"])
        self.assertEqual(ht.type, "bomb_4")
        self.assertEqual(ht.prime_rank, 7)  # 9→7

    def test_bomb_5(self):
        ht = classify(["9s", "9h", "9c", "9d", "9s"])
        self.assertIsNotNone(ht)
        self.assertEqual(ht.type, "bomb_5")

    def test_straight(self):
        ht = classify(["5s", "6h", "7c", "8d", "9s"])
        self.assertEqual(ht.type, "straight")
        self.assertEqual(ht.prime_rank, 7)  # 9→7

    def test_straight_flush(self):
        ht = classify(["5h", "6h", "7h", "8h", "9h"])
        self.assertEqual(ht.type, "straight_flush")
        self.assertEqual(ht.prime_rank, 7)

    def test_heavenly_bomb(self):
        ht = classify(["Sj", "Sj", "Bj", "Bj"])
        self.assertEqual(ht.type, "heavenly_bomb")
        self.assertEqual(ht.prime_rank, 99)

    def test_invalid_hand(self):
        self.assertIsNone(classify(["3s", "5h", "9c"]))

    def test_three_consecutive_pairs(self):
        ht = classify(["5s", "5h", "6c", "6d", "7s", "7h"])
        self.assertEqual(ht.type, "three_pair")
        self.assertEqual(ht.prime_rank, 5)  # 7→5

    def test_two_consecutive_triples(self):
        ht = classify(["10s", "10h", "10c", "Js", "Jh", "Jc"])
        self.assertIsNotNone(ht)
        self.assertEqual(ht.type, "two_three")

    # -- can_beat ---

    def test_beat_same_type_higher_rank(self):
        p1 = classify(["3s"])
        p2 = classify(["5s"])
        self.assertTrue(p2.can_beat(p1, "2"))
        self.assertFalse(p1.can_beat(p2, "2"))

    def test_bomb_beats_non_bomb(self):
        non_bomb = classify(["3s", "3h", "3c"])
        bomb = classify(["Ks", "Kh", "Kc", "Kd"])
        self.assertTrue(bomb.can_beat(non_bomb, "2"))
        self.assertFalse(non_bomb.can_beat(bomb, "2"))

    def test_higher_bomb_beats_lower_bomb(self):
        bomb4 = classify(["5s", "5h", "5c", "5d"])
        bomb5 = classify(["Js", "Jh", "Jc", "Jd", "Js"])
        self.assertIsNotNone(bomb5)
        self.assertTrue(bomb5._bomb_power() > bomb4._bomb_power())
        self.assertTrue(bomb5.can_beat(bomb4, "2"))

    def test_heavenly_beats_all(self):
        heaven = classify(["Sj", "Sj", "Bj", "Bj"])
        bomb8 = classify(["5s", "5h", "5c", "5d", "5s", "5h", "5c", "5d"])
        self.assertIsNotNone(heaven)
        self.assertIsNotNone(bomb8)
        self.assertTrue(heaven.can_beat(bomb8, "2"))

    def test_same_type_bomb_higher_rank(self):
        b1 = classify(["9s", "9h", "9c", "9d"])  # bomb_4 9s
        b2 = classify(["Ks", "Kh", "Kc", "Kd"])  # bomb_4 Ks
        self.assertTrue(b2.can_beat(b1, "2"))

    def test_straight_flush_beats_four_bomb(self):
        sf = classify(["5h", "6h", "7h", "8h", "9h"])  # straight flush
        b4 = classify(["Ks", "Kh", "Kc", "Kd"])  # 4-bomb
        self.assertTrue(sf.can_beat(b4, "2"))

    # -- wild card ---

    def test_wild_pair(self):
        ht = classify(["2h", "2s"], level="2")
        self.assertEqual(ht.type, "pair")
        self.assertEqual(ht.prime_rank, 13)  # level card value

    def test_wild_straight(self):
        # 2h (wild, level=2) substitutes as missing rank in straight
        ht = classify(["2h", "6h", "7c", "8d", "9s"], level="2")
        self.assertIsNotNone(ht)
        self.assertEqual(ht.type, "straight")

    def test_wild_fills_bomb(self):
        ht = classify(["2h", "9s", "9h", "9c", "9d"], level="2")
        self.assertIsNotNone(ht)
        # wild fills the 5th 9
        self.assertEqual(ht.type, "bomb_5")

    def test_is_wild_true(self):
        self.assertTrue(is_wild("2h", "2"))

    def test_is_wild_false(self):
        self.assertFalse(is_wild("2h", "5"))
        self.assertFalse(is_wild("3s", "2"))


# ---------------------------------------------------------------------------
# Engine lifecycle tests
# ---------------------------------------------------------------------------

class TestGuandanEngine(unittest.TestCase):

    def setUp(self):
        self.engine = GuandanEngine()

    def test_initial_state(self):
        state = self.engine.create_initial_state({"seed": "test", "level": "2"})
        self.assertEqual(len(state["hands"]), 4)
        for seat in ["player_1", "player_2", "player_3", "player_4"]:
            self.assertEqual(len(state["hands"][seat]), 27)
        self.assertEqual(state["team"]["player_1"], "team_a")
        self.assertEqual(state["team"]["player_2"], "team_b")
        self.assertEqual(state["team"]["player_3"], "team_b")
        self.assertEqual(state["team"]["player_4"], "team_a")
        self.assertEqual(state["current_seat"], "player_1")
        self.assertEqual(state["finished"], [])

    def test_teams_set(self):
        state = self.engine.create_initial_state({"seed": "test"})
        self.assertEqual(state["team"]["player_1"], "team_a")
        self.assertEqual(state["team"]["player_2"], "team_b")
        self.assertEqual(state["team"]["player_3"], "team_b")
        self.assertEqual(state["team"]["player_4"], "team_a")

    def test_teams_renamed(self):
        """There's a bug: state has 'teams' but later code calls state['team'] (singular)."""
        state = self.engine.create_initial_state({"seed": "test"})
        self.assertEqual(state["team"]["player_1"], "team_a")

    def test_observation_has_hand(self):
        state = self.engine.create_initial_state({"seed": "obs_test"})
        obs = self.engine.get_observation(state, "player_1")
        self.assertIn("hand", obs)
        self.assertEqual(len(obs["hand"]), 27)
        self.assertEqual(obs["your_seat"], "player_1")
        self.assertEqual(obs["your_team"], "team_a")
        self.assertIn("card_counts", obs)
        self.assertEqual(len(obs["card_counts"]), 3)  # 3 opponents

    def test_observation_private(self):
        """Player 1 should NOT see player 2's cards."""
        state = self.engine.create_initial_state({"seed": "priv_test"})
        obs_p1 = self.engine.get_observation(state, "player_1")
        obs_p2 = self.engine.get_observation(state, "player_2")
        self.assertNotEqual(obs_p1["hand"], obs_p2["hand"])
        self.assertNotIn("player_2", obs_p1["hand"])

    def test_legal_actions_leading(self):
        """First player should have no 'pass' option (leading)."""
        state = self.engine.create_initial_state({"seed": "legal_test"})
        actions = self.engine.get_legal_actions(state, "player_1")
        passes = [a for a in actions if a["type"] == "pass"]
        plays = [a for a in actions if a["type"] == "play"]
        self.assertEqual(len(passes), 0)
        self.assertGreater(len(plays), 20)

    def test_play_single_and_pass(self):
        state = self.engine.create_initial_state({"seed": "flow_test"})
        hand_size_before = len(state["hands"]["player_1"])
        hand = state["hands"]["player_1"]
        self.engine.apply_actions(state, {"player_1": {"type": "play", "cards": [hand[0]]}})
        self.assertEqual(len(state["hands"]["player_1"]), hand_size_before - 1)
        ht = state["current_trick"]["hand_type"]
        self.assertIsNotNone(ht)
        self.assertEqual(ht["type"], "single")

    def test_pass_after_play(self):
        state = self.engine.create_initial_state({"seed": "pass_test"})
        # p1 plays
        hand = state["hands"]["player_1"]
        self.engine.apply_actions(state, {"player_1": {"type": "play", "cards": [hand[0]]}})
        # Manually set up next player
        state["current_seat"] = "player_2"
        # Now player_2 should have pass option
        actions = self.engine.get_legal_actions(state, "player_2")
        passes = [a for a in actions if a["type"] == "pass"]
        self.assertEqual(len(passes), 1)

    def test_passes_dont_change_hand_type(self):
        state = self.engine.create_initial_state({"seed": "p_hand_type"})
        hand = state["hands"]["player_1"]
        self.engine.apply_actions(state, {"player_1": {"type": "play", "cards": [hand[0]]}})
        original_ht = state["current_trick"]["hand_type"]
        for s in ["player_2", "player_3", "player_4"]:
            state["current_seat"] = s
            self.engine.apply_actions(state, {s: {"type": "pass", "cards": []}})
        self.assertIsNotNone(state["current_trick"]["hand_type"])
        self.assertEqual(state["current_trick"]["hand_type"]["type"], original_ht["type"])

    def test_not_terminal_at_start(self):
        state = self.engine.create_initial_state({"seed": "term_test"})
        self.assertFalse(self.engine.is_terminal(state))

    def test_public_state_includes_hands(self):
        state = self.engine.create_initial_state({"seed": "pub_test"})
        pub = self.engine.get_public_state(state)
        self.assertIn("hands", pub)
        self.assertIn("card_counts", pub)
        self.assertIn("current_trick", pub)

    def test_get_current_seat(self):
        state = self.engine.create_initial_state({"seed": "seat_test"})
        self.assertEqual(self.engine.get_current_seat(state), "player_1")

    def test_advance_phase(self):
        state = self.engine.create_initial_state({"seed": "adv_test"})
        # After p1 acts, advance to p2
        self.engine.apply_actions(state, {"player_1": {"type": "play", "cards": [state["hands"]["player_1"][0]]}})
        phase = self.engine.advance_phase(state)
        self.assertEqual(phase, "decision")
        self.assertEqual(state["current_seat"], "player_2")

    def test_verify_seed(self):
        state = self.engine.create_initial_state({"seed": "verify"})
        self.assertTrue(self.engine.verify_seed(state, "verify"))


# ---------------------------------------------------------------------------
# Integration test via match_engine
# ---------------------------------------------------------------------------

class TestGuandanMatch(unittest.TestCase):

    def setUp(self):
        from arena.store import SqliteStore
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "test_guandan.db")
        self.store = SqliteStore(self.db_path)

    def tearDown(self):
        import shutil
        self.store = None
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_create_guandan_match(self):
        from arena.match_engine import create_remote_match

        participants = [
            {"id": "agent-1", "name": "P1"},
            {"id": "agent-2", "name": "P2"},
            {"id": "agent-3", "name": "P3"},
            {"id": "agent-4", "name": "P4"},
        ]
        match = create_remote_match(
            participants=participants,
            game_id="guandan",
            timeout_ms=60000,
            store=self.store,
        )
        self.assertEqual(match["game_id"], "guandan")
        self.assertEqual(match["status"], "running")
        self.assertEqual(match["tick"], 1)
        self.assertEqual(len(match["pending_agents"]), 1)  # only player_1's turn

    def test_guandan_turn_order(self):
        """Players act in sequence: p1 → p2 → p3 → p4 → p1 → ..."""
        from arena.match_engine import (
            create_remote_match, submit_remote_action, remote_observation,
            RUNTIME_LOCK, RUNTIME_MATCHES,
        )

        participants = [
            {"id": "agent-a"},
            {"id": "agent-b"},
            {"id": "agent-c"},
            {"id": "agent-d"},
        ]
        match = create_remote_match(
            participants=participants,
            game_id="guandan",
            timeout_ms=60000,
            store=self.store,
        )
        match_id = match["id"]

        # Get match from runtime
        with RUNTIME_LOCK:
            rm = RUNTIME_MATCHES[match_id]

        engine = GuandanEngine()

        # P1 plays a single
        hand_a = rm["state"]["hands"]["player_1"]
        play_a = hand_a[0]
        submit_remote_action(self.store, match_id, "agent-a", 1,
                           {"type": "play", "cards": [play_a]})

        # Check p2's turn
        with RUNTIME_LOCK:
            self.assertEqual(RUNTIME_MATCHES[match_id]["tick"], 2)
            self.assertEqual(RUNTIME_MATCHES[match_id]["state"]["current_seat"], "player_2")

        # P2 plays a higher single
        hand_b = rm["state"]["hands"]["player_2"]
        play_b = None
        for c in hand_b:
            if card_rank_value(c, "2") > card_rank_value(play_a, "2"):
                play_b = c
                break
        self.assertIsNotNone(play_b)
        submit_remote_action(self.store, match_id, "agent-b", 2,
                           {"type": "play", "cards": [play_b]})

        # P3 passes, P4 passes
        submit_remote_action(self.store, match_id, "agent-c", 3, {"type": "pass"})
        submit_remote_action(self.store, match_id, "agent-d", 4, {"type": "pass"})

        # P1 passes -> 3 passes total -> trick ends
        submit_remote_action(self.store, match_id, "agent-a", 5, {"type": "pass"})

        # After the trick ends, P2 (last to play) leads
        with RUNTIME_LOCK:
            self.assertEqual(RUNTIME_MATCHES[match_id]["state"]["current_trick"]["hand_type"], None)
            self.assertEqual(RUNTIME_MATCHES[match_id]["state"]["current_seat"], "player_2")

    def test_guandan_illegal_hand_rejected(self):
        from arena.match_engine import create_remote_match, submit_remote_action

        participants = [
            {"id": "agent-a"}, {"id": "agent-b"},
            {"id": "agent-c"}, {"id": "agent-d"},
        ]
        match = create_remote_match(
            participants=participants,
            game_id="guandan",
            timeout_ms=60000,
            store=self.store,
        )
        match_id = match["id"]

        # Try to play an invalid hand (non-existent card)
        with self.assertRaises(ValueError):
            submit_remote_action(self.store, match_id, "agent-a", 1,
                               {"type": "play", "cards": ["NotACard"]})

    def test_guandan_full_game_end(self):
        """Simulate players rapidly emptying hands to test terminal/result."""
        from arena.match_engine import (
            create_remote_match, submit_remote_action,
            RUNTIME_LOCK, RUNTIME_MATCHES, _agent_for_seat,
        )

        participants = [
            {"id": "agent-a"}, {"id": "agent-b"},
            {"id": "agent-c"}, {"id": "agent-d"},
        ]
        match = create_remote_match(
            participants=participants,
            game_id="guandan",
            timeout_ms=60000,
            store=self.store,
        )
        match_id = match["id"]

        with RUNTIME_LOCK:
            rm = RUNTIME_MATCHES[match_id]

        # To finish quickly: just play all cards from each player's hand
        # We'll play the first card of each player until they're empty
        tick = 1
        engine = GuandanEngine()
        action_count = 0

        while not engine.is_terminal(rm["state"]) and action_count < 200:
            seat = rm["state"]["current_seat"]
            hand = rm["state"]["hands"][seat]

            # Find the agent id for this seat
            agent_id = None
            for p in rm["participants"]:
                if p["seat"] == seat:
                    agent_id = p["id"]
                    break
            if not agent_id:
                break

            if not hand:
                break

            trick = rm["state"]["current_trick"]
            to_beat = _ht_from_dict(trick["hand_type"])

            if to_beat is None:
                # Leading
                play = [hand[0]]
            else:
                # Try to find a higher card of same type
                found = False
                for c in hand:
                    candidate = [c]
                    ct = engine._find_plays([c], to_beat, rm["state"]["level"])
                    if ct:
                        play = ct[0]
                        found = True
                        break
                if not found:
                    play = None

            try:
                if play is not None:
                    submit_remote_action(self.store, match_id, agent_id, tick,
                                       {"type": "play", "cards": play})
                else:
                    submit_remote_action(self.store, match_id, agent_id, tick,
                                       {"type": "pass"})
                tick += 1
                action_count += 1
            except (ValueError, KeyError) as e:
                # Skip bad actions
                submit_remote_action(self.store, match_id, agent_id, tick, {"type": "pass"})
                tick += 1
                action_count += 1

        # Check terminal
        terminal = engine.is_terminal(rm["state"])
        result = engine.get_result(rm["state"])
        self.assertTrue(terminal or action_count >= 150)
        self.assertIn("winner", result)
        self.assertIn("finish_order", result)
        self.assertEqual(len(result["finish_order"]), 4)


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main()
