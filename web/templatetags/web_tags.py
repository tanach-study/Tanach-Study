from django import template

from web import files
from web.gematriya import gematriya as to_gematriya

register = template.Library()

register.filter("cdn_url", files.cdn_url)


@register.filter
def gematriya(value):
    return to_gematriya(value)
