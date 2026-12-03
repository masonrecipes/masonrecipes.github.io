#!/usr/bin/env python3
"""Serve the site with a generated nutrition example, then remove the fixture."""

import signal
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".github/scripts"))
import website_recipe  # noqa: E402

FIXTURE = ROOT / "docs/recipes/breakfast/e2e_nutrition_sample.md"

NUTRIENTS = ("calories", "protein_g", "fat_g", "carbs_g")
ingredients = [
    {"ingredient": "2 lb ground beef with Worcestershire sauce", "calories": "243.3", "protein_g": "30.25", "fat_g": "12.25", "carbs_g": "0"},
    {"ingredient": "1 can beans (15 oz)", "calories": "137.3", "protein_g": "7.15", "fat_g": "0.45", "carbs_g": "23.55"},
    {"ingredient": "1 cup slow-roasted tomato and roasted red pepper enchilada sauce, divided", "calories": "1950", "protein_g": "10", "fat_g": "3", "carbs_g": "4"},
]
ingredients = [{key: Decimal(value) if key in NUTRIENTS else value for key, value in row.items()}
               for row in ingredients]
whole = {key: sum((row[key] for row in ingredients), Decimal(0)) for key in NUTRIENTS}
per_serving = {key: value / 2 for key, value in whole.items()}

recipe = {
    "title": "Nutrition Example",
    "category": "Breakfast",
    "groups": [{"heading": "", "items": [row["ingredient"] for row in ingredients]}],
    "steps": ["Cook the ingredients."],
    "notes": [],
    "warnings": [],
    "nutrition": {
        "servings": 2,
        "ingredients": ingredients,
        "whole_dish": whole,
        "per_serving": per_serving,
        "assumptions": website_recipe.NUTRITION_ASSUMPTION,
    },
}


def stop(signum, frame):
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, stop)
server = None
try:
    FIXTURE.write_text(website_recipe.render_recipe(recipe, "", ""), encoding="utf-8")
    server = subprocess.Popen(["zensical", "serve", "--dev-addr", "127.0.0.1:8000"], cwd=ROOT)
    raise SystemExit(server.wait())
except KeyboardInterrupt:
    pass
finally:
    if server and server.poll() is None:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
    FIXTURE.unlink(missing_ok=True)
