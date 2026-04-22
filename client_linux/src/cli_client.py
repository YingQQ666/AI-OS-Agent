"""Command-line client for Hackathon Agent.

Usage:
    cd /home/ubuntu/claude_home/hackathon_agent/client_linux/src
    python cli_client.py --server http://localhost:8000 --username test --password test

Or with env vars:
    export HACKATHON_SERVER=http://localhost:8000
    export HACKATHON_USERNAME=test
    export HACKATHON_PASSWORD=test
    python cli_client.py
"""

import argparse
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from client import HTTPClient


def print_banner():
    print("=" * 50)
    print("  Hackathon Agent - CLI Mode")
    print("  Type 'quit' or 'exit' to leave")
    print("=" * 50)


def main():
    parser = argparse.ArgumentParser(description="Hackathon Agent CLI")
    parser.add_argument("--server", default=os.environ.get("HACKATHON_SERVER", "http://localhost:8000"))
    parser.add_argument("--username", default=os.environ.get("HACKATHON_USERNAME", ""))
    parser.add_argument("--password", default=os.environ.get("HACKATHON_PASSWORD", ""))
    args = parser.parse_args()

    if not args.username or not args.password:
        args.username = input("Username: ").strip()
        args.password = input("Password: ").strip()

    print(f"\nConnecting to {args.server} ...")
    client = HTTPClient(args.server, args.username, args.password)
    try:
        client.login()
        print(f"Login successful. Token: {client.access_token[:20]}...\n")
    except Exception as e:
        print(f"Login failed: {e}")
        sys.exit(1)

    print_banner()

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "q"):
            print("Goodbye.")
            break

        try:
            result = client.api_post("/api/execute", {"command": user_input, "confirmed": False})
        except Exception as e:
            print(f"Agent: Request error: {e}")
            continue

        if result.get("requires_confirmation") and not result.get("success"):
            prompt = result.get("message", "This command requires confirmation. Continue?")
            print(f"\nAgent: [CONFIRMATION REQUIRED]")
            print(f"  Risk level: {result.get('risk_level', 'unknown')}")
            print(f"  Reason: {prompt}")
            confirm = input("  Confirm? (y/N): ").strip().lower()
            if confirm in ("y", "yes"):
                try:
                    result = client.api_post("/api/execute", {"command": user_input, "confirmed": True})
                except Exception as e:
                    print(f"Agent: Request error: {e}")
                    continue
            else:
                print("Agent: Command cancelled.")
                continue

        if result.get("success"):
            msg = result.get("message", "Done")
            data = result.get("data")
            print(f"\nAgent: {msg}")
            if data:
                if isinstance(data, list):
                    for item in data[:20]:
                        print(f"  {item}")
                    if len(data) > 20:
                        print(f"  ... and {len(data) - 20} more items")
                else:
                    print(f"  {data}")
        else:
            print(f"\nAgent: [FAILED] {result.get('message', 'Unknown error')}")
            if result.get("risk_level"):
                print(f"  Risk level: {result.get('risk_level')}")

    client.close()


if __name__ == "__main__":
    main()
