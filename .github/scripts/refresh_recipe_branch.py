"""Refresh a submission branch and rebuild its generated indexes on current main."""

import json
import re
import subprocess
from pathlib import Path

from website_recipe import CATEGORIES, add_author, add_recipe_to_nav


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def main():
    if subprocess.run(["git", "merge-base", "--is-ancestor", "origin/main", "HEAD"], check=False).returncode == 0:
        return
    base = git("merge-base", "HEAD", "origin/main")
    paths = git("diff", "--name-only", "-z", "--diff-filter=A", base, "HEAD", "--", "docs/recipes").split("\0")
    published = {Path(path).name for path in
                 git("ls-tree", "-r", "--name-only", "-z", "origin/main", "--", "docs/recipes").split("\0")
                 if path and len(Path(path).parts) == 4}
    navigation = Path("mkdocs.yml").read_text(encoding="utf-8")
    recipes = []
    for path in filter(None, paths):
        page = Path(path)
        if page.name in published:
            raise SystemExit("duplicate-recipe")
        category = next(name for name, (folder, _) in CATEGORIES.items() if folder == page.parent.name)
        title = re.search(rf"^      - (.+): {re.escape(path.removeprefix('docs/'))}$",
                          navigation, re.MULTILINE).group(1)
        author = re.search(r"^author: (.+)$", page.read_text(encoding="utf-8"), re.MULTILINE)
        recipes.append((page, category, title, json.loads(author.group(1)) if author else ""))

    merge = subprocess.run(["git", "merge", "--no-commit", "--no-ff", "origin/main"], check=False)
    shared = {"mkdocs.yml", "docs/authors.md"}
    conflicts = set(filter(None, git("diff", "--name-only", "-z", "--diff-filter=U").split("\0")))
    if merge.returncode and (not conflicts or conflicts - shared):
        raise subprocess.CalledProcessError(merge.returncode, merge.args)
    for path in sorted(shared):
        content = subprocess.check_output(["git", "show", f"origin/main:{path}"])
        Path(path).write_bytes(content)
    for page, category, title, author in recipes:
        add_recipe_to_nav("mkdocs.yml", page.name, title, category, page.parent.name)
        if author:
            add_author("docs/authors.md", author)
    subprocess.run(["git", "add", "--", *sorted(shared)], check=True)
    subprocess.run(["git", "commit", "--no-edit"], check=True)


if __name__ == "__main__":
    main()
