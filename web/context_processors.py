from django.http import HttpRequest

from . import brand
from .views.marketing import chrome
from .views.menu import sign_in_url, sub_menu, top_menu


def site_chrome(request: HttpRequest) -> dict[str, object]:
    """The menus, CDN address and brand the base templates need, for every template.

    That includes allauth's pages, which no view of ours renders. It must never
    read request.user: the pages built on these layouts are cached and shared.
    """
    return {
        **chrome(request),
        "brand": brand.context(),
        "top_menu": top_menu(request.path),
        "top_menu_sub": sub_menu(request.path),
        "top_menu_sign_in": sign_in_url(),
    }
