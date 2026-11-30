from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from web.programs import DEFAULT_PROGRAM, get_program

Context = dict[str, object]
"""What a view hands a template."""


def render_page(
    request: HttpRequest,
    template: str,
    context: Context | None = None,
    program: str = DEFAULT_PROGRAM,
) -> HttpResponse:
    """Render a page of the public site with its program's theme."""
    context = dict(context or {})
    context["program"] = get_program(program)
    return render(request, template, context)
