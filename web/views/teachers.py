"""Teachers: the list, and a page for each teacher."""

from django.http import Http404, HttpRequest, HttpResponse

from tssite.library.api import teachers

from .common import render_page

PROGRAM = "tanachstudy"


def teacher_list(request: HttpRequest) -> HttpResponse:
    people = [
        {
            "name": teachers.list_name(teacher),
            "url": f"/teachers/{teachers.slug_of(teacher)}/",
            "image": teacher.image_url,
        }
        for teacher in teachers.all_teachers()
    ]
    return render_page(
        request, "web/teachers/list.html", {"teachers": people}, program=PROGRAM
    )


def teacher_page(request: HttpRequest, slug: str) -> HttpResponse:
    for teacher in teachers.all_teachers():
        if teachers.slug_of(teacher) == slug:
            break
    else:
        raise Http404
    return render_page(
        request,
        "web/teachers/teacher.html",
        {
            "name": teachers.full_name(teacher),
            "short_bio": teacher.short_bio,
            "long_bio": teacher.long_bio,
            "image": teacher.image_url,
        },
        program=PROGRAM,
    )
