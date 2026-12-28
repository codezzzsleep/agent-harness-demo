import os
import sys
from collections.abc import Callable

from colorama import Fore, Style, just_fix_windows_console
from dotenv import load_dotenv

from model import OpenAICompatibleModel
from runtime import AgentSession


def run_chat(
    session: AgentSession,
    read: Callable[[str], str] = input,
    write: Callable[[str], object] = print,
) -> None:
    write("Agent Harness. Type /exit or /quit to leave.")
    while True:
        try:
            user_text = read(f"{Fore.CYAN}you>{Style.RESET_ALL} ").strip()
        except EOFError:
            write("")
            return

        if not user_text:
            continue
        if user_text.lower() in {"/exit", "/quit"}:
            return

        try:
            reply = session.respond(
                user_text, trace=lambda event: write(f"{Fore.MAGENTA}tool>{Style.RESET_ALL} {event}")
            )
        except Exception as exc:
            write(f"{Fore.RED}error>{Style.RESET_ALL} {exc}")
            continue

        if reply.reasoning:
            write(f"{Fore.YELLOW}thinking>{Style.RESET_ALL} {reply.reasoning}")
        write(f"{Fore.GREEN}agent>{Style.RESET_ALL} {reply.text}")


def confirm_action(action: str) -> bool:
    if not sys.stdin.isatty():
        return False
    answer = input(f"{Fore.YELLOW}Allow {action}? [y/N]{Style.RESET_ALL} ")
    return answer.strip().lower() in {"y", "yes"}


def main() -> None:
    just_fix_windows_console()
    load_dotenv()
    api_key = os.environ.get("MINIMAX_API_KEY")
    model_name = os.environ.get("MINIMAX_MODEL", "MiniMax-M4")
    if not api_key:
        print("Set MINIMAX_API_KEY in the project .env file.", file=sys.stderr)
        raise SystemExit(2)

    base_url = os.environ.get("MINIMAX_BASE_URL") or "https://api.minimax.io/v1"
    model = OpenAICompatibleModel(api_key, base_url, model_name)
    try:
        run_chat(AgentSession(model, confirm=confirm_action))
    except KeyboardInterrupt:
        print("\nSession ended.")


if __name__ == "__main__":
    main()
