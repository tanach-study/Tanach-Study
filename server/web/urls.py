from django.urls import path

from .views import mishna, pages, parasha, parasha_plus, talmud, tanach, teachers

# Every public path ends in a trailing slash, like the Gatsby site's. A request
# without one is redirected by Django's APPEND_SLASH handling.
urlpatterns = [
    path("manifest.webmanifest", pages.manifest),
    path("mishna-study/", pages.mishna_parts),
    path("mishna-study/parts/", pages.mishna_parts),
    path("talmud-study/", pages.talmud_parts),
    path("talmud-study/parts/", pages.talmud_parts),
    path("yerushalmi/", pages.yerushalmi),
    path("tanach-study/sefarim/<str:sefer>/", tanach.sefer),
    path("tanach-study/perakim/<str:sefer>/<str:perek>/", tanach.perek),
    path("parasha-study/sefarim/<str:sefer>/", parasha.sefer_page),
    path("parasha-study/perakim/<str:sefer>/<str:parasha>/", parasha.parasha_page),
    path("mishna-study/masechet/<str:seder>/<str:masechet>/", mishna.masechet),
    path("mishna-study/perek/<str:seder>/<str:masechet>/<str:perek>/", mishna.perek),
    path("parasha-plus-study/sefarim/<str:track>/<str:sefer>/", parasha_plus.sefer),
    path("talmud-study/masechet/<str:seder>/<str:masechet>/", talmud.masechet),
    path("talmud-study/dapim/<str:seder>/<str:masechet>/<str:daf>/", talmud.daf),
    path("teachers/", teachers.teacher_list),
    path("teachers/<str:slug>/", teachers.teacher_page),
]
