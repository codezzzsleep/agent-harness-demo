from copy import deepcopy
import unittest

from colorama import Fore

from cli import run_chat
from model import ModelReply
from runtime import AgentSession, SYSTEM_PROMPT


class FakeClient:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = []

    def complete(self, messages, tools):
        self.calls.append(deepcopy(messages))
        return ModelReply(next(self.replies), "brief test reasoning")


class ChatTests(unittest.TestCase):
    def test_session_sends_system_prompt_and_user_message(self):
        client = FakeClient(["Hello!"])
        session = AgentSession(client)

        result = session.respond("hi")

        self.assertEqual(result.text, "Hello!")
        self.assertEqual(client.calls[0], [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "hi"},
        ])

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


if __name__ == "__main__":
    unittest.main()
