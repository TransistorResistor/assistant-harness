import unittest
from unittest.mock import MagicMock
from activity import preview, summaries
from harness import Assistant


class ActivityTests(unittest.TestCase):
    def test_summary_filter(self):
        message = {"reasoning": "private", "reasoning_details": [
            {"type": "reasoning.text", "text": "private"},
            {"type": "reasoning.summary", "summary": "Public summary"}]}
        self.assertEqual(list(summaries(message)), ["Public summary"])
        self.assertEqual(list(summaries({"reasoning": "private"})), [])

    def test_preview(self):
        text = preview({"a": "data:image/png;base64,ABC123", "b": "my-key",
                        "c": "sk-testkey", "password": "pass123"}, ("my-key",))
        for secret in ["ABC123", "my-key", "sk-testkey", "pass123"]:
            self.assertNotIn(secret, text)
        self.assertIn("truncated", preview("z" * 4000))

    def test_tool_turn(self):
        events = []
        session = MagicMock()
        workspace = MagicMock(cancel=None, python=False)
        workspace.run.return_value = "test value"
        agent = Assistant(session, "https://test.invalid/?secret=hidden", "test", workspace,
                          activity=lambda name, value: events.append((name, value)))
        response = session.post.return_value.__enter__.return_value
        response.status_code = 200
        call = dict(id="one", type="function", function=dict(name="read_file", arguments='{"path":"a.txt"}'))
        response.json.side_effect = [
            {"choices": [{"message": {"tool_calls": [call], "reasoning": "private",
                                      "reasoning_summary": "Reading a file"}}],
             "usage": {"prompt_tokens": 11, "completion_tokens": 5, "total_tokens": 16}},
            {"choices": [{"message": {"content": "OK"}}]}]
        self.assertEqual(agent.chat("personal prompt"), "OK")
        self.assertEqual([e[0] for e in events], ["API request", "API response", "Tokens",
            "Provider summary", "Tool call", "Tool result", "API request", "API response"])
        for value in ("private", "personal prompt", "hidden"):
            self.assertNotIn(value, str(events))
        for value in ("test value", "a.txt", "Total 16"):
            self.assertIn(value, str(events))
