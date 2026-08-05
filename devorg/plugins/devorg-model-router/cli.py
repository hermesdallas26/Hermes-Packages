#!/usr/bin/env python3
"""CLI entry point for the devorg-model-router plugin.

Usage:

    python3 cli.py format --model <model_id> --message '<delegation message>'

Examples:

    python3 cli.py format --model deepseek/deepseek-v4-flash \\
        --message 'Implement the login endpoint'

    python3 cli.py format --model minimax/minimax-m2.7 \\
        --message 'Analyze the performance metrics'
"""

from __future__ import annotations

import argparse
import logging
import sys
import textwrap

# Allow running directly from the plugin directory
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from __init__ import format_delegation_message  # noqa: E402

logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s | %(message)s",
    stream=sys.stderr,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Format a delegation message for a target model.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    fmt = subparsers.add_parser("format", help="Format a delegation message")
    fmt.add_argument(
        "--model",
        required=True,
        help="Model ID (e.g. deepseek/deepseek-v4-flash)",
    )
    fmt.add_argument(
        "--message",
        required=True,
        help="Delegation message to format",
    )

    args = parser.parse_args()

    if args.command == "format":
        result = format_delegation_message(args.model, args.message)
        print(result)


if __name__ == "__main__":
    main()
