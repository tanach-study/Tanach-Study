import json
from functools import cache
from pathlib import Path

from django.shortcuts import render

from web.programs import DEFAULT_PROGRAM, get_program

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def render_page(request, template, context=None, program=DEFAULT_PROGRAM):
    """Render a page of the public site with its program's theme."""
    context = dict(context or {})
    context["program"] = get_program(program)
    return render(request, template, context)


@cache
def load_data(name):
    """Load a small JSON data file from web/data/ (cached)."""
    with open(DATA_DIR / name, encoding="utf-8") as f:
        return json.load(f)
