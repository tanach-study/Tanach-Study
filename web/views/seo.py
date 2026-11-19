"""robots.txt and sitemap.xml for the public site."""

from django.conf import settings
from django.http import HttpResponse
from django.template.loader import render_to_string

from .common import load_data


def _site_root(request):
    return f"{request.scheme}://{request.get_host()}"


def robots_txt(request):
    host = request.get_host().split(":")[0].lower()
    body = render_to_string(
        "marketing/robots.txt",
        {
            "noindex": host in settings.NOINDEX_HOSTS,
            "sitemap_url": _site_root(request) + "/sitemap.xml",
        },
    )
    return HttpResponse(body, content_type="text/plain; charset=utf-8")


def sitemap_xml(request):
    root = _site_root(request)
    urls = sorted(page["path"] for page in load_data("marketing/pages.json").values())
    body = render_to_string("marketing/sitemap.xml", {"urls": [root + u for u in urls]})
    return HttpResponse(body, content_type="application/xml; charset=utf-8")
