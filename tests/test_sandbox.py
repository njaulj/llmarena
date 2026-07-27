"""Tests for the WASM sandbox layer.

Test structure:
  TestWasmCompile     — WAT→WASM compilation, load_wasm_engine
  TestWasmRpsAdapter  — RPS engine execute, ABI conversion, multi-tick games
  TestSandboxRuntime  — execute_engine, StateDelta production & verification
  TestReplayVerifier  — verify_replay_chain
"""

import hashlib
import os
import json
import tempfile
import unittest


class TestWasmCompile(unittest.TestCase):

    def test_compile_wat_to_bytes(self):
        from arena.sandbox import compile_wat_to_wasm_bytes
        wat = """(module
          (memory (export "memory") 1)
          (func (export "hello") (result i32) i32.const 42)
        )"""
        wasm_bytes = compile_wat_to_wasm_bytes(wat)
        self.assertGreater(len(wasm_bytes), 10)

    def test_load_wasm_engine_by_id(self):
        """Loading by game ID 'rps' resolves arena/engines/rps.wasm."""
        from arena.sandbox import load_wasm_engine
        adapter = load_wasm_engine('rps')
        self.assertIsNotNone(adapter)
        self.assertIn('execute', adapter.exports)
        self.assertIn('init', adapter.exports)

    def test_load_wasm_engine_by_path(self):
        from arena.sandbox import load_wasm_engine
        adapter = load_wasm_engine('arena/engines/rps.wasm')
        self.assertIsNotNone(adapter)
        self.assertIn('init', adapter.exports)

    def test_load_wasm_engine_by_wat_path(self):
        """Loading a .wat file auto-compiles to WASM."""
        from arena.sandbox import load_wasm_engine
        adapter = load_wasm_engine('arena/engines/rps.wat')
        self.assertIsNotNone(adapter)
        self.assertIn('execute', adapter.exports)

    def test_load_wasm_engine_by_bytes(self):
        from arena.sandbox import load_wasm_engine
        with open('arena/engines/rps.wasm', 'rb') as f:
            wasm_bytes = f.read()
        adapter = load_wasm_engine(wasm_bytes)
        self.assertIsNotNone(adapter)
        self.assertIn('get_round', adapter.exports)

    def test_invalid_game_id(self):
        from arena.sandbox import load_wasm_engine
        with self.assertRaises(FileNotFoundError):
            load_wasm_engine('nonexistent_game')

    def test_runtime_detection_includes_wasmtime(self):
        from arena.sandbox import SandboxRuntime
        runtime = SandboxRuntime()
        self.assertIn('wasmtime', runtime.available_runtimes)
        self.assertIn('mock', runtime.available_runtimes)

    def test_reset_adapter(self):
        from arena.sandbox import load_wasm_engine
        adapter = load_wasm_engine('rps')
        state1 = adapter.execute({}, {'p1': 0, 'p2': 2})
        self.assertEqual(state1['round'], 2)
        adapter.reset()
        state2 = adapter.execute({}, {'p1': 1, 'p2': 0})
        self.assertEqual(state2['round'], 2)  # fresh game


class TestWasmRpsAdapter(unittest.TestCase):

    def setUp(self):
        from arena.sandbox import load_wasm_engine
        self.adapter = load_wasm_engine('rps')

    def test_single_tick(self):
        result = self.adapter.execute({}, {'p1': 0, 'p2': 2})
        self.assertEqual(result['round'], 2)
        self.assertEqual(result['p1_score'], 1)
        self.assertEqual(result['p2_score'], 0)
        self.assertEqual(result['result'], 1)  # p1 wins
        self.assertEqual(result['winner'], 'player_1')

    def test_best_of_3_p1_wins(self):
        """Two consecutive p1 wins should end the game."""
        r1 = self.adapter.execute({}, {'p1': 0, 'p2': 2})  # rock beats scissors
        r2 = self.adapter.execute(r1, {'p1': 1, 'p2': 0})  # paper beats rock
        self.assertEqual(r2['state'], 1)  # terminal
        self.assertEqual(r2['winner'], 'player_1')
        self.assertEqual(r2['p1_score'], 2)

    def test_draw(self):
        r1 = self.adapter.execute({}, {'p1': 0, 'p2': 0})
        self.assertEqual(r1['result'], 0)  # draw
        self.assertEqual(r1['p1_score'], 0)
        self.assertEqual(r1['p2_score'], 0)
        self.assertEqual(r1['state'], 0)  # still running

    def test_string_moves(self):
        result = self.adapter.execute({}, {'player_1': 'rock', 'player_2': 'scissors'})
        self.assertEqual(result['winner'], 'player_1')

    def test_dict_moves(self):
        result = self.adapter.execute(
            {},
            {'p1': {'type': 'move', 'value': 'rock'},
             'p2': {'type': 'move', 'value': 'scissors'}}
        )
        self.assertEqual(result['winner'], 'player_1')

    def test_p2_wins(self):
        r1 = self.adapter.execute({}, {'p1': 0, 'p2': 1})  # rock vs paper
        self.assertEqual(r1['winner'], 'player_2')
        self.assertEqual(r1['p2_score'], 1)

    def test_full_best_of_3_p2_wins(self):
        r1 = self.adapter.execute({}, {'p1': 0, 'p2': 1})  # rock vs paper → p2 wins
        r2 = self.adapter.execute(r1, {'p1': 1, 'p2': 2})  # paper vs scissors → p2 wins again
        self.assertEqual(r2['state'], 1)
        self.assertEqual(r2['winner'], 'player_2')
        self.assertEqual(r2['p2_score'], 2)

    def test_export_access(self):
        self.assertIn('memory', self.adapter.exports)
        self.assertIn('init', self.adapter.exports)
        self.assertIn('execute', self.adapter.exports)
        self.assertIn('set_actions', self.adapter.exports)
        self.assertIn('get_round', self.adapter.exports)
        self.assertIn('get_p1_score', self.adapter.exports)
        self.assertIn('is_terminal', self.adapter.exports)
        self.assertIn('get_winner', self.adapter.exports)

    def test_rps_wasm_binary_exists(self):
        self.assertTrue(os.path.isfile('arena/engines/rps.wasm'))
        size = os.path.getsize('arena/engines/rps.wasm')
        self.assertGreater(size, 100)


class TestSandboxRuntime(unittest.TestCase):

    def setUp(self):
        from arena.sandbox import load_wasm_engine, WASMEngineSpec, SandboxRuntime
        self.adapter = load_wasm_engine('rps')
        with open('arena/engines/rps.wasm', 'rb') as f:
            self.engine_digest = hashlib.sha256(f.read()).hexdigest()
        self.spec = WASMEngineSpec(
            id='rps', version='1.0',
            exports=['init', 'execute', 'set_actions', 'get_round',
                     'get_p1_score', 'get_p2_score', 'is_terminal', 'get_winner'],
            imports=[],
            engine_digest=self.engine_digest,
        )
        self.runtime = SandboxRuntime(runtime=self.adapter)

    def test_execute_engine_returns_delta(self):
        state = {'round': 1, 'p1_score': 0, 'p2_score': 0, 'state': 0, 'result': 0}
        actions = {'p1': 0, 'p2': 2}
        delta = self.runtime.execute_engine(
            self.spec, state, actions,
            match_id='m-001', tick=1,
        )
        self.assertEqual(delta.match_id, 'm-001')
        self.assertEqual(delta.tick, 1)
        self.assertEqual(delta.engine_digest, self.engine_digest)
        self.assertIsNotNone(delta.parent_state_hash)
        self.assertIsNotNone(delta.new_state_hash)
        self.assertEqual(delta.actions, actions)

    def test_delta_new_state(self):
        state = {'round': 1, 'p1_score': 0, 'p2_score': 0, 'state': 0, 'result': 0}
        delta = self.runtime.execute_engine(self.spec, state, {'p1': 0, 'p2': 2},
                                            match_id='m-001', tick=1)
        self.assertEqual(delta.new_state['p1_score'], 1)
        self.assertEqual(delta.new_state['result'], 1)

    def test_verify_state_delta(self):
        state = {'round': 1, 'p1_score': 0, 'p2_score': 0, 'state': 0, 'result': 0}
        delta = self.runtime.execute_engine(self.spec, state, {'p1': 0, 'p2': 2},
                                            match_id='m-001', tick=1)
        self.assertTrue(self.runtime.verify_state_delta(delta))

    def test_tampered_delta_fails_verification(self):
        state = {'round': 1, 'p1_score': 0, 'p2_score': 0, 'state': 0, 'result': 0}
        delta = self.runtime.execute_engine(self.spec, state, {'p1': 0, 'p2': 2},
                                            match_id='m-001', tick=1)
        # Tamper with the new state
        delta.new_state['p1_score'] = 99
        self.assertFalse(self.runtime.verify_state_delta(delta))

    def test_to_replay_entry(self):
        state = {'round': 1, 'p1_score': 0, 'p2_score': 0, 'state': 0, 'result': 0}
        delta = self.runtime.execute_engine(self.spec, state, {'p1': 0, 'p2': 2},
                                            match_id='m-001', tick=1)
        entry = delta.to_replay_entry()
        self.assertEqual(entry['type'], 'state_delta')
        self.assertEqual(entry['tick'], 1)
        self.assertIn('delta_hash', entry)
        self.assertIn('new_state', entry)
        self.assertIn('actions', entry)

    def test_multi_tick_deltas(self):
        """Execute two ticks and verify both deltas are valid."""
        state = {'round': 1, 'p1_score': 0, 'p2_score': 0, 'state': 0, 'result': 0}
        d1 = self.runtime.execute_engine(self.spec, state, {'p1': 0, 'p2': 2},
                                         match_id='m-001', tick=1)
        self.assertTrue(self.runtime.verify_state_delta(d1))

        d2 = self.runtime.execute_engine(self.spec, d1.new_state, {'p1': 1, 'p2': 0},
                                         match_id='m-001', tick=2)
        self.assertTrue(self.runtime.verify_state_delta(d2))

        # Chain integrity: parent of d2 matches d1's new_state_hash
        self.assertEqual(d2.parent_state_hash, d1.new_state_hash)

    def test_delta_with_seed_fragment(self):
        state = {'round': 1, 'p1_score': 0, 'p2_score': 0, 'state': 0, 'result': 0}
        delta = self.runtime.execute_engine(self.spec, state, {'p1': 0, 'p2': 2},
                                            match_id='m-001', tick=1,
                                            seed_fragment='abc123')
        self.assertEqual(delta.seed_fragment, 'abc123')
        self.assertTrue(self.runtime.verify_state_delta(delta))


class TestReplayVerifier(unittest.TestCase):

    def setUp(self):
        from arena.sandbox import load_wasm_engine, WASMEngineSpec, SandboxRuntime
        self.adapter = load_wasm_engine('rps')
        with open('arena/engines/rps.wasm', 'rb') as f:
            self.engine_digest = hashlib.sha256(f.read()).hexdigest()
        self.spec = WASMEngineSpec(
            id='rps', version='1.0',
            exports=[],
            imports=[],
            engine_digest=self.engine_digest,
        )
        self.runtime = SandboxRuntime(runtime=self.adapter)

    def _play_simple_match(self):
        """Play a 2-round RPS match and return the replay entries."""
        from arena.sandbox import compute_state_hash
        state = {'round': 1, 'p1_score': 0, 'p2_score': 0, 'state': 0, 'result': 0}
        deltas = []
        for tick, actions in [(1, (0, 2)), (2, (1, 0))]:
            delta = self.runtime.execute_engine(
                self.spec, state, {'p1': actions[0], 'p2': actions[1]},
                match_id='m-replay', tick=tick,
            )
            deltas.append(delta.to_replay_entry())
            state = delta.new_state
        return deltas

    def test_verify_replay_chain_valid(self):
        from arena.sandbox import verify_replay_chain
        deltas = self._play_simple_match()
        self.assertTrue(verify_replay_chain(deltas, self.engine_digest))

    def test_verify_replay_chain_wrong_digest(self):
        from arena.sandbox import verify_replay_chain
        deltas = self._play_simple_match()
        self.assertFalse(verify_replay_chain(deltas, 'fake_digest'))

    def test_verify_replay_chain_tampered_state(self):
        from arena.sandbox import verify_replay_chain
        deltas = self._play_simple_match()
        deltas[0]['new_state']['p1_score'] = 99
        self.assertFalse(verify_replay_chain(deltas, self.engine_digest))

    def test_verify_replay_chain_broken_hash_chain(self):
        from arena.sandbox import verify_replay_chain
        deltas = self._play_simple_match()
        # Break the parent hash chain
        deltas[1]['parent_state_hash'] = '0' * 64
        self.assertFalse(verify_replay_chain(deltas, self.engine_digest))

    def test_verify_empty_is_true(self):
        from arena.sandbox import verify_replay_chain
        self.assertTrue(verify_replay_chain([], 'any_digest'))

    def test_verify_single_delta_chain(self):
        from arena.sandbox import verify_replay_chain
        state = {'round': 1, 'p1_score': 0, 'p2_score': 0, 'state': 0, 'result': 0}
        delta = self.runtime.execute_engine(
            self.spec, state, {'p1': 0, 'p2': 2},
            match_id='m-001', tick=1,
        )
        deltas = [delta.to_replay_entry()]
        self.assertTrue(verify_replay_chain(deltas, self.engine_digest))


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main()
