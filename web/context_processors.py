from django.http import HttpRequest

from . import brand
from .views.marketing import chrome


def site_chrome(request: HttpRequest) -> dict[str, object]:
    """The menu, CDN address and brand the base templates need, for every template.

    That includes allauth's pages, which no view of ours renders. It must never
    read request.user: the pages built on this layout are cached and shared.
    """
    return {**chrome(request), "brand": brand.context()}
