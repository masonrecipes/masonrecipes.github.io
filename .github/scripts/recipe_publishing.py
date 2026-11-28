#!/usr/bin/env python3
"""Decide whether an issue author may publish a recipe automatically."""

import json
import sys
from pathlib import Path


AUTO_PUBLISHERS = Path(__file__).resolve().parents[1] / "recipe-auto-publish-users.txt"


def trusted_issue_author(issue):
    """Allow automatic publishing only for the website account and named users."""
    login = str(issue.get("user", {}).get("login", "")).casefold()
    if login == "masonrecipes":
        return True
    allowed = {
        line.strip().casefold()
        for line in AUTO_PUBLISHERS.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    return login in allowed


def main():
    event_path = Path(sys.argv[1])
    event = json.loads(event_path.read_text(encoding="utf-8"))
    issue = event.get("issue", event)
    print("true" if trusted_issue_author(issue) else "false")


if __name__ == "__main__":
    main()
