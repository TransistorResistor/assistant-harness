import json
import unittest
from unittest.mock import MagicMock, patch

import llm_connection as llm
from context_budget import Budget, cost, parse_window
from harness import Assistant


def user(text):
    return dict(role="user", content=text)


def answer(text):
    return dict(role="assistant", content=text)


def batch(i, size):
    call = dict(id=str(i), type="function", function=dict(
        name="read_file", arguments=json.dumps({"path": "notes.txt"})))
    return [dict(role="assistant", content=None, tool_calls=[call]),
            dict(role="tool", tool_call_id=str(i), content=json.dumps({"result": "a" * size}))]


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.system = dict(role="system", content="Rules")
        self.agent = Assistant(MagicMock(), "local", "test", MagicMock(cancel=None, python=False), window=4096)

    def test_dedupe(self):
        history = [self.system, user("read"), *batch(1, 4100), *batch(2, 3800)]
        result = Budget(4096).prepare(history, [])
        self.assertIn("omitted", result[3]["content"])
        self.assertEqual(result[-1], history[-1])
        self.assertNotIn("omitted", history[3]["content"])

    def test_older_exchanges(self):
        history = [self.system, user("Original goal"), answer("Decided to keep SQLite"),
                   user("keep tests"), answer("large " * 1750), user("current request")]
        budget = Budget(4096)
        result = budget.prepare(history, [])
        self.assertIn("Original goal", budget.memory())
        self.assertIn("SQLite", budget.memory())
        self.assertEqual(result, [self.system, user("current request")])
        self.assertEqual(budget.wire(result)[0], self.system)
        self.assertLess(budget.estimate(result, []), 2048)

    def test_pairs_and_clipping(self):
        history = [self.system, user("inspect"), *batch(1, 1500), *batch(2, 20000)]
        budget = Budget(4096)
        result = budget.prepare(history, [])
        self.assertEqual([m["role"] for m in result], ["system", "user", "assistant", "tool"])
        self.assertEqual(result[-2]["tool_calls"][0]["id"], result[-1]["tool_call_id"])
        self.assertTrue(json.loads(result[-1]["content"])["truncated"])
        self.assertIn("read_file", budget.memory())

    def test_no_send_when_overflow(self):
        original = self.agent.messages[:]
        with self.assertRaises(llm.ContextOverflow):
            self.agent.chat("a" * 20000)
        self.agent.session.post.assert_not_called()
        self.assertEqual(self.agent.messages, original)

    def test_retry_and_rollback(self):
        self.agent.messages += [user("start"), answer("done")]
        previous = self.agent.messages[:]
        with patch("llm_connection.complete", side_effect=llm.ContextOverflow("full")) as mock:
            with self.assertRaises(llm.ContextOverflow):
                self.agent.chat("next")
            self.assertEqual(mock.call_count, 2)
        self.assertEqual(self.agent.messages, previous)
        self.assertFalse(self.agent.budget.memory())

    def test_detection(self):
        with patch("llm_connection.create_session") as create:
            self.assertIsNone(llm.detect_window("http://localhost","m"))
            create.assert_not_called()
            response = create.return_value.__enter__.return_value.get.return_value.__enter__.return_value
            response.status_code = 200
            response.json.return_value = {"data": [{"id": "m", "context_length": 123456}]}
            self.assertEqual(llm.detect_window("https://openrouter.ai/api/v1/chat/completions","m"),123456)
            create.assert_called_once_with()

    def test_usage_and_images(self):
        budget = Budget()
        budget.observe(1500, 1000)
        self.assertEqual(budget.scale, 1.5)
        self.assertIsNone(parse_window("Auto"))
        with self.assertRaises(ValueError):
            parse_window(-1)
        self.assertLess(cost(user([{"type": "image_url", "image_url": {"url": "a"*99999}}])), 2100)
