import os
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from colorama import Fore

from cli import load_token_budget, main, run_chat
from model import ModelReply, TokenBudget
from runtime import AgentSession, SYSTEM_PROMPT
from session import SessionStore


class FakeClient:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = []

    def complete(self, messages, tools):
        self.calls.append(deepcopy(messages))
        return ModelReply(next(self.replies), "brief test reasoning")


class ChatTests(unittest.TestCase):
    def test_token_budget_defaults_and_overrides(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(load_token_budget().input_limit, 892_627)
            os.environ.update(MINIMAX_CONTEXT_WINDOW='4096', MINIMAX_MAX_COMPLETION_TOKENS='1024')
            self.assertEqual(load_token_budget(), TokenBudget(4096, 1024))
            os.environ['MINIMAX_MAX_COMPLETION_TOKENS'] = '4096'
            with self.assertRaisesRegex(ValueError, 'below the context window'):
                load_token_budget()

    def test_summary_trace_is_separate_from_tools_and_chat_history(self):
        client = FakeClient(['ok', 'summary', 'ok'])
        client.budget = TokenBudget(4000, 500)
        session = AgentSession(client)
        incoming = iter(['一' * 2300, '二' * 200, '/exit'])
        output = []
        run_chat(session, lambda _: next(incoming), output.append)
        self.assertTrue(any('context>' in line and 'summarized' in line for line in output))
        self.assertNotIn('tool>', str(output))
        self.assertNotIn('summary', str(session.messages))

    def test_session_sends_system_prompt_and_user_message(self):
        client = FakeClient(["Hello!"])
        session = AgentSession(client)

        result = session.respond("hi")

        self.assertEqual(result.text, "Hello!")
        system, user = client.calls[0]
        self.assertEqual(system["role"], "system")
        self.assertTrue(system["content"].startswith(SYSTEM_PROMPT))
        self.assertIn("memory only", system["content"])
        self.assertNotIn("/resume", system["content"])
        self.assertEqual(user, {"role": "user", "content": "hi"})

    def test_model_sees_storage_rules_on_creation_and_resume(self):
        with TemporaryDirectory() as directory:
            store = SessionStore(Path(directory))
            client = FakeClient(["Saved", "Resume the same session"])
            first = AgentSession(client, store=store)
            first.respond("Do my todos survive closing the CLI?")
            resumed = AgentSession(client, store=store, session_id=first.session_id)
            resumed.respond("How do I get them back?")
            for request in client.calls:
                prompt = request[0]["content"]
                self.assertIn("history and todos", prompt)
                self.assertIn("saved locally", prompt)
                self.assertIn("/sessions", prompt)
                self.assertIn("/resume <id>", prompt)
                self.assertNotIn("memory only", prompt)
            self.assertNotIn("/resume", str(store.load(first.session_id).messages))

    def test_chat_keeps_history_between_turns(self):
        client = FakeClient(["First reply", "Second reply"])
        incoming = iter(["hello", "follow up", "/exit"])
        output = []

        session = AgentSession(client)
        run_chat(session, lambda _: next(incoming), output.append)

        self.assertEqual(len(client.calls), 2)
        second_turn = client.calls[1]
        self.assertEqual(
            [message["role"] for message in second_turn],
            ["system", "user", "assistant", "user"],
        )
        self.assertEqual(second_turn[2]["reasoning_content"], "brief test reasoning")
        self.assertIn(f"{Fore.GREEN}agent>", output[-1])
        self.assertTrue(output[-1].endswith("Second reply"))

    def test_switch_commands_stay_out_of_model_history(self):
        with TemporaryDirectory() as directory:
            client = FakeClient(["rain", "report", "still raining"])
            store = SessionStore(Path(directory))
            session = AgentSession(client, store=store)
            original = session.session_id
            incoming = iter(["weather. Use mock data", "/new", "weekly", "/sessions", "/resume bad",
                             f"/resume {original[:8]}", "still?", "/quit"])
            output = []
            run_chat(session, lambda _: next(incoming), output.append)
            self.assertEqual(len(client.calls), 3)
            self.assertEqual(session.session_id, original)
            self.assertEqual(len(store.list_ids()), 2)
            self.assertEqual([m["content"] for m in client.calls[1][1:]], ["weekly"])
            self.assertEqual([m["content"] for m in client.calls[2][1:]],
                             ["weather. Use mock data", "rain", "still?"])
            self.assertTrue(any(line == f"  {original}  weather" for line in output))
            self.assertTrue(any("Invalid session ID" in line for line in output))

    def test_resume_picker_switches_by_displayed_number(self):
        with TemporaryDirectory() as directory:
            client = FakeClient(["rain", "report", "still raining"])
            store = SessionStore(Path(directory))
            session = AgentSession(client, store=store)
            session.respond("杭州天气")
            target = session.session_id
            session.switch()
            session.respond("写周报")
            current = session.session_id
            order = store.list_ids()
            number = order.index(target) + 1
            incoming = iter(["/resume  ", "0", str(number), "明天呢", "/exit"])
            output = []
            run_chat(session, lambda _: next(incoming), output.append)
            self.assertTrue(any(f"{number}. [{target[:8]}]" in line and "杭州天气" in line
                                for line in output))
            self.assertTrue(any(line.startswith("*") and current[:8] in line for line in output))
            self.assertEqual(session.session_id, target)
            self.assertEqual(len(client.calls), 3)
            self.assertEqual([m["content"] for m in client.calls[-1][1:]],
                             ["杭州天气", "rain", "明天呢"])

    def test_cancel_resume_keeps_current_session(self):
        with TemporaryDirectory() as directory:
            client = FakeClient([])
            session = AgentSession(client, store=SessionStore(Path(directory)))
            initial = session.session_id
            incoming = iter(["/resume", "", "/exit"])
            run_chat(session, lambda _: next(incoming), lambda _: None)
            self.assertEqual(session.session_id, initial)
            self.assertEqual(client.calls, [])

    def test_startup_picker_cancel_does_not_create_a_session_or_load_model(self):
        with TemporaryDirectory() as directory, patch("cli.SESSION_DIR", Path(directory)), \
                patch("cli.just_fix_windows_console"), patch("cli.load_dotenv") as load_env, \
                patch("builtins.input", return_value="") as select, patch("builtins.print"):
            store = SessionStore(Path(directory))
            main(["--resume"])
            select.assert_not_called()
            session = AgentSession(FakeClient([]), store=store)
            main(["--resume"])
            select.assert_called_once()
            load_env.assert_not_called()
            self.assertEqual(store.list_ids(), [session.session_id])


if __name__ == "__main__":
    unittest.main()
