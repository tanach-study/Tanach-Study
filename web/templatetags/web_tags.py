import re

from django import template
from django.utils.html import conditional_escape
from django.utils.safestring import SafeString, mark_safe

from tssite.core import files
from tssite.library.api import gematriya as to_gematriya
from tssite.people.api import initials as teacher_initials_of
from web.i18n import localized

register = template.Library()

register.filter("cdn_url", files.cdn_url)
# {{ "/library/"|lang_url }}: the address in the language being shown (spec 38)
register.filter("lang_url", localized)


@register.filter
def gematriya(value: int | str) -> str:
    return to_gematriya(value)


# A run of Hebrew words (letters, vowels, maqaf, geresh and gershayim), with the
# spaces and dashes between the words (a range such as "י״ד ב–ט״ו א" is one run);
# digits and other punctuation around it are not part of it.
_HEBREW_RUN = re.compile(
    r"[\u0590-\u05ff]+(?:(?:[ \u00a0]+|[ \u00a0]*[-\u2013][ \u00a0]*)[\u0590-\u05ff]+)*"
)
_LATIN = re.compile(r"[A-Za-z]")


@register.filter
def bidi(value: str) -> SafeString:
    """Text that mixes English and Hebrew, with each Hebrew run isolated.

    Inside an English paragraph a bare Hebrew run drags the numbers and
    punctuation next to it into right-to-left order ("פרקים 3-16" shows as
    "16-3 פרקים"). Wrapping the run in <bdi lang="he"> keeps the English line
    in order and the Hebrew words in order. Text with no Hebrew, or no English,
    is only escaped.
    """
    text = str(conditional_escape(value))
    if not _LATIN.search(text):
        return mark_safe(text)
    return mark_safe(
        _HEBREW_RUN.sub(lambda m: f'<bdi lang="he">{m.group(0)}</bdi>', text)
    )


@register.filter
def teacher_initials(name: str) -> str:
    """Initials for a teacher-with-no-photo avatar."""
    return teacher_initials_of(name)
