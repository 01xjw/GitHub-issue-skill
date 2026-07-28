#!/usr/bin/env python3
"""Compatibility entry point for the standalone radeon-issue package."""

from radeon_issue.cli import main


if __name__ == "__main__":
    raise SystemExit(main())
