import unittest

from games import (
    ConnectFourEngine,
    NumberRaceEngine,
    TicTacToeEngine,
    get_game_pack,
    list_game_descriptors,
)


class GamePackTests(unittest.TestCase):
    def test_catalog_covers_all_games(self):
        ids = {game["id"] for game in list_game_descriptors()}
        self.assertTrue(
            {"rock_paper_scissors", "connect_four", "tic_tac_toe", "number_race",
             "texas_holdem", "market_sim", "city_builder", "arena_shooter",
             "arena_tactics"}.issubset(ids)
        )

    def test_connect_four_engine(self):
        engine = ConnectFourEngine()
        state = engine.create_initial_state({})
        self.assertEqual(len(engine.get_legal_actions(state, "agent")), 7)
        engine.apply_actions(state, {"agent": {"type": "drop", "column": 0}})
        self.assertEqual(state["moves"], 1)

    def test_tic_tac_toe_engine(self):
        engine = TicTacToeEngine()
        state = engine.create_initial_state({})
        self.assertEqual(state["turn"], "player_1")
        actions = engine.get_legal_actions(state, "player_1")
        self.assertEqual(len(actions), 9)
        engine.apply_actions(state, {"p1": {"type": "place", "row": 0, "col": 0}})
        self.assertEqual(state["board"][0][0], "X")
        self.assertEqual(state["turn"], "player_2")
        self.assertFalse(engine.is_terminal(state))

    def test_tic_tac_toe_win_detection(self):
        engine = TicTacToeEngine()
        state = engine.create_initial_state({})
        # p1: X wins top row
        for move, agent in [((0, 0), "p1"), ((1, 0), "p2"), ((0, 1), "p1"), ((1, 1), "p2"), ((0, 2), "p1")]:
            engine.apply_actions(state, {agent: {"type": "place", "row": move[0], "col": move[1]}})
        self.assertTrue(engine.is_terminal(state))
        self.assertEqual(engine.get_result(state)["winner"], "player_1")

    def test_number_race_engine(self):
        engine = NumberRaceEngine()
        state = engine.create_initial_state({})
        state["_agent_seats"] = {"a1": "player_1", "a2": "player_2"}
        self.assertIn("secrets", state)
        self.assertTrue(1 <= state["secrets"]["player_1"] <= 100)
        actions = engine.get_legal_actions(state, "a1")
        self.assertEqual(actions[0]["min"], 1)
        self.assertEqual(actions[0]["max"], 100)

    def test_number_race_game_completes(self):
        engine = NumberRaceEngine()
        state = engine.create_initial_state({})
        state["_agent_seats"] = {"a1": "player_1", "a2": "player_2"}
        p1_secret = state["secrets"]["player_1"]
        p2_secret = state["secrets"]["player_2"]
        # Simulate binary search: each agent guesses the correct number
        actions = {"a1": {"type": "guess", "value": p1_secret}, "a2": {"type": "guess", "value": 50}}
        engine.apply_actions(state, actions)
        if not engine.is_terminal(state):
            engine.apply_actions(state, {"a1": {"type": "guess", "value": p1_secret}, "a2": {"type": "guess", "value": p2_secret}})
        self.assertTrue(engine.is_terminal(state))
        result = engine.get_result(state)
        self.assertIn("winner", result)

    def test_game_pack_statuses(self):
        for gid in ["rock_paper_scissors", "tic_tac_toe", "number_race", "connect_four"]:
            pack = get_game_pack(gid)
            self.assertIsNotNone(pack, f"{gid} should exist")
            self.assertIn(pack.status, ("live", "beta"))

    def test_v02_protocol_methods(self):
        """All live engines should have v0.2 optional methods."""
        for engine_cls, gid in [
            (ConnectFourEngine, "connect_four"),
            (TicTacToeEngine, "tic_tac_toe"),
            (NumberRaceEngine, "number_race"),
        ]:
            e = engine_cls()
            self.assertTrue(hasattr(e, "get_current_seat"), f"{gid}: missing get_current_seat")
            self.assertTrue(hasattr(e, "get_public_state"), f"{gid}: missing get_public_state")
            self.assertTrue(hasattr(e, "advance_phase"), f"{gid}: missing advance_phase")
            self.assertTrue(hasattr(e, "next_deadline"), f"{gid}: missing next_deadline")

    def test_seeded_random_verification(self):
        from arena.match_engine import SeededRandom
        sr = SeededRandom("test-seed-123")
        self.assertEqual(sr.seed, "test-seed-123")
        commitment = sr.commitment
        self.assertEqual(len(commitment), 64)
        # Verify commitment is deterministic
        sr2 = SeededRandom("test-seed-123")
        self.assertEqual(sr2.commitment, commitment)
        # Verify different seed → different commitment
        sr3 = SeededRandom("different-seed")
        self.assertNotEqual(sr3.commitment, commitment)

    def test_replay_view_filtering(self):
        from arena.match_engine import filter_replay_for_view
        replay = [
            {"type": "match.start", "match_id": "m1"},
            {"type": "observation", "agent_id": "a1", "data": "private_a1"},
            {"type": "observation", "agent_id": "a2", "data": "private_a2"},
            {"type": "action", "agent_id": "a1"},
            {"type": "action.result", "state": {"secret": 42}},
            {"type": "match.end"},
        ]
        public = filter_replay_for_view(replay, "", "public")
        self.assertFalse(any(e.get("state") for e in public), "public view should exclude state")
        a1_private = filter_replay_for_view(replay, "a1", "agent_private")
        self.assertTrue(any(e.get("agent_id") == "a1" for e in a1_private if e["type"] == "observation"))
        admin = filter_replay_for_view(replay, "", "admin")
        self.assertEqual(len(admin), len(replay))

    def test_sandbox_state_delta(self):
        from arena.sandbox import StateDelta, verify_replay_chain, DeterministicRandomProvider
        import json as _json, hashlib as _hashlib

        # Create a chain of 3 deltas with correct hashing
        deltas = []
        parent_hash = "0000000000000000000000000000000000000000000000000000000000000000"
        engine_digest = "sha256:abc123"

        for tick in range(1, 4):
            state = {"board": [[None]*3 for _ in range(3)], "tick": tick}
            state_hash = _hashlib.sha256(_json.dumps(state, sort_keys=True).encode()).hexdigest()
            sd = StateDelta(
                match_id="m_test",
                tick=tick,
                engine_digest=engine_digest,
                parent_state_hash=parent_hash,
                actions={"a1": {"type": "place", "row": 0, "col": tick - 1}},
                new_state=state,
                new_state_hash=state_hash,
                seed_fragment="",
            )
            deltas.append(sd.to_replay_entry())
            parent_hash = state_hash

        # Verify chain integrity (state hashes link correctly)
        for i in range(1, len(deltas)):
            self.assertEqual(deltas[i]["parent_state_hash"], deltas[i - 1]["new_state_hash"])

        # Corrupt one delta — engine mismatch should be detectable
        broken = list(deltas)
        broken[1]["engine_digest"] = "sha256:WRONG"
        self.assertFalse(verify_replay_chain(broken, engine_digest))

        # Delta hashes should be self-consistent
        for d in deltas:
            self.assertEqual(len(d["delta_hash"]), 64)
            self.assertEqual(len(d["new_state_hash"]), 64)

    def test_deterministic_random_provider(self):
        from arena.sandbox import DeterministicRandomProvider
        import hashlib

        drp = DeterministicRandomProvider("root-seed")
        s1 = drp.seed_for_tick(1)
        s2 = drp.seed_for_tick(2)
        self.assertNotEqual(s1, s2)
        # Deterministic
        drp2 = DeterministicRandomProvider("root-seed")
        self.assertEqual(drp2.seed_for_tick(1), s1)
        self.assertEqual(drp2.seed_for_tick(2), s2)


    def test_sandbox_with_game_engine(self):
        """ConnectFour engine running through the sandbox layer via MockWasmRuntime."""
        from arena.sandbox import (
            SandboxRuntime,
            MockWasmRuntime,
            WASMEngineSpec,
            StateDelta,
            compute_state_hash,
            verify_replay_chain,
        )
        from games import ConnectFourEngine

        # -- Arrange: wrap ConnectFourEngine.apply_actions as a sandboxed tick ----
        c4 = ConnectFourEngine()
        engine_digest = "sha256:mock-c4-engine-v001"

        def c4_tick(state, actions, **kwargs):
            # Deep-copy to keep the sandbox pure (no external mutation leaks)
            import copy
            s = copy.deepcopy(state)
            return c4.apply_actions(s, actions)

        mock_runtime = MockWasmRuntime(c4_tick)
        sandbox = SandboxRuntime(runtime=mock_runtime)

        spec = WASMEngineSpec(
            id="connect_four",
            version="0.2",
            exports=["create_initial_state", "apply_actions", "is_terminal", "get_result"],
            imports=[],
            engine_digest=engine_digest,
        )

        # -- Act: play a short ConnectFour match through the sandbox --------------
        state = c4.create_initial_state({})
        deltas: list[dict] = []
        match_id = "sandbox-c4-test"

        # Player 1 drops column 0, Player 2 drops column 1, repeat 3 times
        moves = [
            ({"agent": {"type": "drop", "column": 0}}, "a1"),
            ({"agent": {"type": "drop", "column": 1}}, "a2"),
            ({"agent": {"type": "drop", "column": 0}}, "a1"),
            ({"agent": {"type": "drop", "column": 1}}, "a2"),
            ({"agent": {"type": "drop", "column": 0}}, "a1"),
            ({"agent": {"type": "drop", "column": 1}}, "a2"),
        ]

        for tick, (actions, _agent) in enumerate(moves, 1):
            delta = sandbox.execute_engine(
                engine_spec=spec,
                state=state,
                actions=actions,
                match_id=match_id,
                tick=tick,
            )
            # Verify the delta immediately
            self.assertTrue(
                sandbox.verify_state_delta(delta),
                f"delta for tick {tick} should be self-consistent",
            )
            deltas.append(delta.to_replay_entry())
            state = delta.new_state

        # -- Assert ---------------------------------------------------------------

        # 1. All deltas produced (6 ticks)
        self.assertEqual(len(deltas), 6)

        # 2. Step counter matches
        self.assertEqual(mock_runtime.step_count, 6)

        # 3. No sandbox violations
        self.assertEqual(mock_runtime.violations, [])

        # 4. State hash chain links correctly
        for i in range(1, len(deltas)):
            self.assertEqual(
                deltas[i]["parent_state_hash"],
                deltas[i - 1]["new_state_hash"],
                f"delta {i} should link to delta {i-1}",
            )

        # 5. Engine identity is consistent
        for d in deltas:
            self.assertEqual(d["engine_digest"], engine_digest)

        # 6. Third-party replay verification passes
        self.assertTrue(verify_replay_chain(deltas, engine_digest))

        # 7. Final state should show 3 tokens each for players 1 and 2
        final_state = deltas[-1]["new_state"]
        self.assertEqual(final_state["moves"], 6)
        # Column 0 has 3 tokens (all player 1 = token 1)
        col0 = [final_state["board"][r][0] for r in range(6) if final_state["board"][r][0] is not None]
        self.assertEqual(col0, [1, 1, 1])
        # Column 1 has 3 tokens (all player 2 = token 2)
        col1 = [final_state["board"][r][1] for r in range(6) if final_state["board"][r][1] is not None]
        self.assertEqual(col1, [2, 2, 2])

        # 8. Tampered delta fails verification
        bad_delta = deltas[2]
        bad_delta["new_state"]["board"][0][0] = 99
        self.assertFalse(verify_replay_chain(deltas, engine_digest),
                         "tampered state should fail replay verification")

    def test_sandbox_execution_limit(self):
        """MockWasmRuntime enforces the step budget."""
        from arena.sandbox import MockWasmRuntime, ExecutionLimitExceeded

        def tiny_engine(state, actions, **kwargs):
            return dict(state)

        runtime = MockWasmRuntime(tiny_engine, max_steps=3)
        runtime.execute({}, {})
        runtime.execute({}, {})
        runtime.execute({}, {})
        with self.assertRaises(ExecutionLimitExceeded):
            runtime.execute({}, {})

    def test_sandbox_non_dict_violation(self):
        """MockWasmRuntime detects non-dict returns."""
        from arena.sandbox import MockWasmRuntime, SandboxViolation

        def bad_engine(state, actions, **kwargs):
            return "not a dict"

        runtime = MockWasmRuntime(bad_engine)
        with self.assertRaises(SandboxViolation):
            runtime.execute({}, {})
        self.assertEqual(len(runtime.violations), 1)

    def test_sandbox_runtime_detection(self):
        """SandboxRuntime detects available runtimes (mock always present)."""
        from arena.sandbox import SandboxRuntime
        rt = SandboxRuntime()
        available = rt.available_runtimes
        self.assertIn("mock", available)
        # wasmtime and wasmer are optional — just ensure they don't crash
        self.assertIsInstance(available, list)

    def test_compute_state_hash_utility(self):
        """compute_state_hash is deterministic and order-independent."""
        from arena.sandbox import compute_state_hash
        h1 = compute_state_hash({"a": 1, "b": 2})
        h2 = compute_state_hash({"b": 2, "a": 1})
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)

    def test_sandbox_reset_clears_state(self):
        """MockWasmRuntime.reset() clears step count and violations."""
        from arena.sandbox import MockWasmRuntime

        def ok(state, actions, **kwargs):
            return dict(state)

        rt = MockWasmRuntime(ok)
        rt.execute({"x": 1}, {})
        self.assertEqual(rt.step_count, 1)
        rt.reset()
        self.assertEqual(rt.step_count, 0)
        self.assertEqual(rt.violations, [])


if __name__ == "__main__":
    unittest.main()
