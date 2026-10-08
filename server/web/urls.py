from django.urls import path

from .views import pages

# Every public path ends in a trailing slash, like the Gatsby site's. A request
# without one is redirected by Django's APPEND_SLASH handling.
urlpatterns = [
    path("mishna-study/", pages.mishna_parts),
    path("mishna-study/parts/", pages.mishna_parts),
    path("talmud-study/", pages.talmud_parts),
    path("talmud-study/parts/", pages.talmud_parts),
    path("yerushalmi/", pages.yerushalmi),
]
