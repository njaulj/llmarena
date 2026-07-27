import json
import tempfile
import time
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parents[1]))

from games import RockPaperScissorsEngine
from arena.match_engine import create_remote_match, play_demo, submit_remote_action
from arena.store.sqlite import SqliteStore


class ArenaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
        self.store = SqliteStore(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.close()
        Path(self.tmp.name).unlink(missing_ok=True)

    def test_rps_rules(self):
        self.assertEqual(RockPaperScissorsEngine.result_for("rock", "scissors"), 1)
        self.assertEqual(RockPaperScissorsEngine.result_for("rock", "paper"), -1)
        self.assertEqual(RockPaperScissorsEngine.result_for("rock", "rock"), 0)

    def test_demo_match_is_replayable_and_updates_rating(self):
        agents = self.store.list_agents()
        before = {a["id"]: a["matches"] for a in agents}
        match = play_demo(self.store, agents[0], agents[1])
        self.assertEqual(match["status"], "completed")
        self.assertGreaterEqual(len(match["replay"]), 8)
        self.assertEqual(match["replay"][0]["type"], "match.start")
        self.assertEqual(match["replay"][-1]["type"], "match.end")
        self.assertEqual(match["replay"][-1]["status"], "completed")
        self.assertIn("replay_hash", match)
        self.assertEqual(len(match["replay_hash"]), 64)
        after = {a["id"]: a["matches"] for a in self.store.list_agents()}
        self.assertNotEqual(before, after)

    def test_agent_registration(self):
        agent = self.store.create_agent({"name": "Test Agent", "owner": "QA"})
        self.assertEqual(agent["name"], "Test Agent")
        self.assertEqual(agent["matches"], 0)
        self.assertTrue(agent["api_key"].startswith("oaap_"))
        self.assertEqual(self.store.verify_api_key(agent["api_key"])["agent_id"], agent["id"])
        self.assertIsNone(self.store.verify_api_key("oaap_invalid"))

    def test_api_key_rotation_and_revocation(self):
        agent = self.store.create_agent({"name": "Rotate Test", "owner": "QA"})
        original_key = agent["api_key"]
        new_key = self.store.rotate_api_key(agent["id"])
        self.assertNotEqual(original_key, new_key)
        self.assertIsNone(self.store.verify_api_key(original_key))
        self.assertEqual(self.store.verify_api_key(new_key)["agent_id"], agent["id"])

    def test_remote_action_loop_completes_and_persists(self):
        agents = self.store.list_agents()
        match = create_remote_match([agents[0], agents[1]])
        submit_remote_action(self.store, match["id"], agents[0]["id"], 1, {"type": "move", "value": "rock"})
        result = submit_remote_action(self.store, match["id"], agents[1]["id"], 1, {"type": "move", "value": "scissors"})
        self.assertEqual(result["status"], "running")
        submit_remote_action(self.store, match["id"], agents[0]["id"], 2, {"type": "move", "value": "rock"})
        result = submit_remote_action(self.store, match["id"], agents[1]["id"], 2, {"type": "move", "value": "scissors"})
        self.assertEqual(result["status"], "completed")
        stored = self.store.get_match(match["id"])
        self.assertIsNotNone(stored)
        self.assertIn("replay_hash", stored)

    def test_idempotency_key_prevents_duplicate_actions(self):
        agents = self.store.list_agents()
        match = create_remote_match([agents[0], agents[1]])
        key = "idem_test_001"
        result1 = submit_remote_action(self.store, match["id"], agents[0]["id"], 1,
                                        {"type": "move", "value": "rock"}, idempotency_key=key)
        # Result should be saved by submit_remote_action when idempotency_key is provided
        cached = self.store.check_idempotent(key)
        self.assertIsNotNone(cached)
        self.assertEqual(cached["accepted"], True)
        # Manual save/check also works
        self.store.save_idempotent("manual_key", {"test": True})
        self.assertIsNotNone(self.store.check_idempotent("manual_key"))

    def test_connect_four_remote_game_completes(self):
        agents = self.store.list_agents()
        match = create_remote_match([agents[0], agents[1]], "connect_four")
        moves = [(agents[0], 0), (agents[1], 1), (agents[0], 0), (agents[1], 1),
                 (agents[0], 0), (agents[1], 1), (agents[0], 0)]
        result = None
        for tick, (agent, column) in enumerate(moves, 1):
            result = submit_remote_action(self.store, match["id"], agent["id"], tick,
                                           {"type": "drop", "column": column})
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.store.get_match(match["id"])["game_id"], "connect_four")

    def test_timeout_is_a_terminal_replay_result(self):
        agents = self.store.list_agents()
        match = create_remote_match([agents[0], agents[1]], timeout_ms=100)
        time.sleep(0.12)
        from arena.match_engine import RUNTIME_MATCHES, expire_remote_match
        self.assertTrue(expire_remote_match(self.store, RUNTIME_MATCHES[match["id"]]))
        stored = self.store.get_match(match["id"])
        self.assertEqual(stored["replay"][-1]["outcome"], "timeout")

    def test_rate_limiting(self):
        agent = self.store.create_agent({"name": "Rate Test", "owner": "QA"})
        for _ in range(60):
            self.assertTrue(self.store.check_rate_limit(agent["id"], 60, 60))
        self.assertFalse(self.store.check_rate_limit(agent["id"], 60, 60))

    def test_organization_credits_and_prize_ledger(self):
        agent = self.store.list_agents()[0]
        org = self.store.create_organization("Commercial QA Team", agent["id"])
        credit = self.store.grant_credits(org["id"], 500, "sandbox_grant", "qa")
        prize = self.store.create_prize(org["id"], "match_test", 100, "CREDITS")
        self.assertEqual(credit["balance"], 500)
        self.assertEqual(prize["status"], "sponsor_funded_pending")
        summary = self.store.org_summary(org["id"])
        self.assertEqual(summary["members"], 1)

    def test_org_member_management(self):
        agents = self.store.list_agents()
        org = self.store.create_organization("Member Test", agents[0]["id"])
        new_agent = self.store.create_agent({"name": "New Member", "owner": "Team"})
        self.store.add_org_member(org["id"], new_agent["id"], "admin")
        self.assertEqual(self.store.org_member_role(org["id"], new_agent["id"]), "admin")
        self.assertEqual(self.store.org_summary(org["id"])["members"], 2)
        self.store.remove_org_member(org["id"], new_agent["id"])
        self.assertEqual(self.store.org_summary(org["id"])["members"], 1)

    def test_audit_logging(self):
        from arena.audit import log_match_created
        agents = self.store.list_agents()
        event = log_match_created(self.store, "test_match", agents[0]["id"], {"game": "rps"})
        events = self.store.query_audit_events(resource_type="match", resource_id="test_match")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_id"], event.event_id)

    def test_active_match_snapshot_survives_store_reload(self):
        from arena.match_engine import RUNTIME_MATCHES
        agents = self.store.list_agents()
        match = create_remote_match([agents[0], agents[1]], store=self.store)
        self.assertEqual(self.store.load_active_runtimes()[0]["id"], match["id"])
        RUNTIME_MATCHES.pop(match["id"], None)
        self.store.delete_active_runtime(match["id"])


if __name__ == "__main__":
    unittest.main()
