from django import template

from tssite.core import files
from tssite.library.api import gematriya as to_gematriya
from web.i18n import localized

register = template.Library()

register.filter("cdn_url", files.cdn_url)
# {{ "/library/"|lang_url }}: the address in the language being shown (spec 38)
register.filter("lang_url", localized)


@register.filter
def gematriya(value: int | str) -> str:
    return to_gematriya(value)
