"""Links to outside resources, as the pages read them: published, with a
synopsis, and never for a resource we have no permission to link to."""

from dataclasses import dataclass

from tssite.content.models import ExternalLink, ExternalResource, Status

NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")


@dataclass(frozen=True)
class OutsideLink:
    resource: str
    credit: str
    title: str
    url: str
    synopsis: str


def outside_teachers_for_perek(sefer: str, perek: str) -> list[OutsideLink]:
    """Outside teachers of a perek of Nach (J1e): published links of resources
    of kind "teacher", each with the line that says what they teach on it."""
    links = (
        ExternalLink.objects.filter(
            status=Status.PUBLISHED,
            resource__kind=ExternalResource.Kind.TEACHER,
            unit__slug=perek,
            unit__book__slug=sefer,
            unit__book__group__corpus__key__in=NACH,
        )
        .exclude(synopsis="")
        .exclude(resource__permission=ExternalResource.Permission.NONE)
        .select_related("resource")
    )
    return [
        OutsideLink(
            resource=link.resource.name,
            credit=link.resource.credit,
            title=link.title or link.resource.name,
            url=link.url,
            synopsis=link.synopsis,
        )
        for link in links
    ]
