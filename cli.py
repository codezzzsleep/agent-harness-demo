import argparse
import os
import sys
from collections.abc import Callable
from pathlib import Path

from colorama import Fore, Style, just_fix_windows_console
from dotenv import load_dotenv

from model import OpenAICompatibleModel, TokenBudget
from runtime import AgentSession
from session import SessionStore


SESSION_DIR = Path(__file__).resolve().parent / "sessions"


def show_sessions(
    store: SessionStore, current: str | None, write: Callable[[str], object], *, numbered: bool = False,
) -> list[str]:
    available = []
    for session_id in store.list_ids():
        try:
            title = store.load(session_id).title
        except (ValueError, OSError):
            write(f"  -  {session_id}  (unreadable)")
            continue
        available.append(session_id)
        marker = "*" if session_id == current else " "
        label = f"{len(available)}. [{session_id[:8]}]" if numbered else session_id
        write(f"{marker} {label}  {title}")
    if not available:
        write("No saved sessions available.")
    return available


def pick_session(
    store: SessionStore, current: str | None,
    read: Callable[[str], str], write: Callable[[str], object],
) -> str | None:
    # Resolve numbers against the displayed order, even if another window saves meanwhile.
    ids = show_sessions(store, current, write, numbered=True)
    if not ids:
        return None
    numbers = {str(i): session_id for i, session_id in enumerate(ids, 1)}
    while True:
        try:
            choice = read("选择会话编号或 ID（回车取消）> ").strip()
        except (EOFError, KeyboardInterrupt):
            write("")
            return None
        if not choice or choice.lower() in {"q", "/cancel"}:
            return None
        if choice in numbers:
            return numbers[choice]
        if len(choice) >= 8:
            matches = [key for key in ids if key.startswith(choice)]
            if len(matches) == 1:
                return matches[0]
        write(f"请输入 1 到 {len(ids)} 之间的编号，或唯一的会话 ID。")


def run_chat(
    session: AgentSession,
    read: Callable[[str], str] = input,
    write: Callable[[str], object] = print,
) -> None:
    def trace(event: str) -> None:
        if event.startswith("context: "):
            write(f"{Fore.CYAN}context>{Style.RESET_ALL} {event.removeprefix('context: ')}")
        else:
            write(f"{Fore.MAGENTA}tool>{Style.RESET_ALL} {event}")

    write("Agent Harness. Type /exit or /quit to leave.")
    if session.store:
        write(f"Session {session.session_id}  |  /new  /sessions  /resume [id]")
    while True:
        try:
            label = f"{session.session_id[:8]} {session.title}"
            user_text = read(f"{Fore.CYAN}[{label}] you>{Style.RESET_ALL} ").strip()
        except EOFError:
            write("")
            return

        if not user_text:
            continue
        if user_text.lower() in {"/exit", "/quit"}:
            return

        try:
            if session.store and user_text.startswith("/"):
                command, *args = user_text.split()
                command = command.lower()
                if command == "/sessions" and not args:
                    show_sessions(session.store, session.session_id, write)
                    continue
                if command == "/new" and not args:
                    session.switch()
                elif command == "/resume" and len(args) <= 1:
                    target = args[0] if args else pick_session(session.store, session.session_id, read, write)
                    if target is None:
                        continue
                    session.switch(target)
                else:
                    write("Use /new, /sessions, /resume [id] or /exit.")
                    continue
                write(f"Session {session.session_id}  {session.title}")
                continue

            reply = session.respond(user_text, trace=trace)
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


def load_token_budget() -> TokenBudget:
    return TokenBudget(
        context_window=int(os.getenv("MINIMAX_CONTEXT_WINDOW", TokenBudget.context_window)),
        max_completion_tokens=int(os.getenv("MINIMAX_MAX_COMPLETION_TOKENS",
                                            TokenBudget.max_completion_tokens)),
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Chat with a new or saved session.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--resume", nargs="?", const="", metavar="ID",
                       help="choose a saved session or resume the given ID")
    group.add_argument("--list-sessions", action="store_true", help="list saved sessions and exit")
    args = parser.parse_args(argv)
    just_fix_windows_console()
    store = SessionStore(SESSION_DIR)
    if args.list_sessions:
        show_sessions(store, None, print)
        return
    if args.resume == "":
        args.resume = pick_session(store, None, input, print)
        if args.resume is None:
            return

    load_dotenv()
    api_key = os.environ.get("MINIMAX_API_KEY")
    model_name = os.environ.get("MINIMAX_MODEL", "MiniMax-M4")
    if not api_key:
        print("Set MINIMAX_API_KEY in the project .env file.", file=sys.stderr)
        raise SystemExit(2)

    base_url = os.environ.get("MINIMAX_BASE_URL") or "https://api.minimax.io/v1"
    try:
        model = OpenAICompatibleModel(api_key, base_url, model_name, budget=load_token_budget())
        run_chat(AgentSession(model, confirm=confirm_action, store=store, session_id=args.resume))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        print("\nSession ended.")


if __name__ == "__main__":
    main()
