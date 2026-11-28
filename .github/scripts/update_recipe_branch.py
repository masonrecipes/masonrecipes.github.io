#!/usr/bin/env python3
"""Prepare a generated recipe branch with the latest submission output."""

import argparse
import shutil
import subprocess
from pathlib import Path


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def allowed_path(value):
    path = Path(value)
    return value in {"mkdocs.yml", "docs/authors.md"} or (
        path.parts[:2] == ("docs", "recipes") and len(path.parts) == 4 and ".." not in path.parts)


def prepare_recipe_branch(branch_dir, source_dir, base_ref, recipe_path):
    branch_dir, source_dir = Path(branch_dir), Path(source_dir)
    if not allowed_path(recipe_path) or not recipe_path.startswith("docs/recipes/"):
        raise ValueError("invalid generated recipe path")
    if git(branch_dir, "status", "--porcelain").stdout:
        raise RuntimeError("recipe branch checkout is not clean")

    git(branch_dir, "merge", "--no-edit", base_ref)
    changed = git(branch_dir, "diff", "--name-only", f"{base_ref}...HEAD").stdout.splitlines()
    if any(not allowed_path(path) for path in changed):
        raise RuntimeError("existing recipe branch contains changes outside generated recipe files")
    if changed:
        git(branch_dir, "restore", f"--source={base_ref}", "--staged", "--worktree", "--", *changed)

    paths = ["mkdocs.yml", "docs/authors.md", recipe_path]
    for relative in paths:
        source = source_dir / relative
        if not source.is_file():
            raise FileNotFoundError(f"generated recipe output is missing: {relative}")
        destination = branch_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    git(branch_dir, "add", "--all", "--", "docs/recipes", "docs/authors.md", "mkdocs.yml")
    return git(branch_dir, "diff", "--cached", "--name-status").stdout.splitlines()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--branch-dir", required=True, type=Path)
    parser.add_argument("--source-dir", required=True, type=Path)
    parser.add_argument("--base-ref", required=True)
    parser.add_argument("--recipe-path-file", required=True, type=Path)
    args = parser.parse_args()
    recipe_path = args.recipe_path_file.read_text(encoding="utf-8").strip()
    changes = prepare_recipe_branch(args.branch_dir, args.source_dir, args.base_ref, recipe_path)
    print(f"Prepared {len(changes)} recipe branch changes")


if __name__ == "__main__":
    main()
