from django import template

from tssite.core import files
from tssite.library.api import gematriya as to_gematriya

register = template.Library()

register.filter("cdn_url", files.cdn_url)


@register.filter
def gematriya(value: int | str) -> str:
    return to_gematriya(value)
