"""Teachers: the list, and a page for each teacher."""

from django.http import Http404, HttpRequest, HttpResponse

from tssite.catalog.api import teachers
from tssite.people.api import Teacher
from tssite.schedules.api import get_program

from .common import Context, render_page

PROGRAM = "tanachstudy"


def teacher_list(request: HttpRequest) -> HttpResponse:
    people = [
        {
            "name": teachers.list_name(teacher),
            "url": f"/teachers/{teachers.slug_of(teacher)}/",
            "image": teacher.image_url,
        }
        for teacher in teachers.ordered_for_list(teachers.all_teachers())
    ]
    return render_page(
        request, "web/teachers/list.html", {"teachers": people}, program=PROGRAM
    )


def _links(teacher: Teacher) -> list[Context]:
    """The teacher's own public output, only the ones that are filled in."""
    wanted = (
        ("Podcast", teacher.podcast_url),
        ("YouTube", teacher.youtube_url),
        ("Articles", teacher.articles_url),
        ("Website", teacher.website_url),
    )
    return [{"label": label, "url": url} for label, url in wanted if url]


def teacher_page(request: HttpRequest, slug: str) -> HttpResponse:
    for teacher in teachers.all_teachers():
        if teachers.slug_of(teacher) == slug:
            break
    else:
        raise Http404
    groups = teachers.sefarim_taught(teacher)
    taught = []
    for group in groups:
        program = get_program(group.program)
        taught.append(
            {
                "name": program.name,
                "hebrew": program.hebrew,
                "colour": program.colour,
                "classes": group.classes,
                "key": group.program,
                "sefarim": group.sefarim,
            }
        )
    return render_page(
        request,
        "web/teachers/teacher.html",
        {
            "name": teachers.full_name(teacher),
            "slug": slug,
            "short_bio": teacher.short_bio,
            "long_bio": teacher.long_bio,
            "image": teacher.image_url,
            "links": _links(teacher),
            "taught": taught,
            "total_classes": sum(group.classes for group in groups),
        },
        program=PROGRAM,
    )
