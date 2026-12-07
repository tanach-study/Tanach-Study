from django.core.management.base import BaseCommand

from tssite.content.api import ExternalResource

Kind = ExternalResource.Kind

# key, name, site, kind, credit. All start as link-only: nothing more is done
# with a site until a person records the permission (D-8, D-9, D-10, D-30).
RESOURCES: tuple[tuple[str, str, str, str, str], ...] = (
    ("tanach-study", "Tanach Study", "https://www.tanachstudy.com", Kind.AUDIO, "Tanach Study"),
    ("sefaria", "Sefaria", "https://www.sefaria.org", Kind.TEXT, "Sefaria"),
    ("alhatorah", "AlHaTorah", "https://www.alhatorah.org", Kind.TEXT, "AlHaTorah"),
    ("hatanakh", "Herzog College (hatanakh.com)", "https://www.hatanakh.com", Kind.TEXT, "Herzog College"),
    ("929", "929: Tanakh Together", "https://www.929.org.il", Kind.AUDIO, "929: Tanakh Together"),
    ("koren", "Koren, on Sefaria", "https://www.korenpub.com", Kind.TEXT, "Koren Publishers Jerusalem"),
    ("steinsaltz", "Steinsaltz Center, on Sefaria", "https://www.steinsaltz.org", Kind.TEXT, "Steinsaltz Center"),
    ("bartenura", "Bartenura, on Sefaria", "https://www.sefaria.org", Kind.TEXT, "Sefaria"),
    ("mishnah-yomit", "Mishnah Yomit, on Sefaria", "https://www.sefaria.org", Kind.TEXT, "Mishnah Yomit"),
    ("kollel-iyun-hadaf", "Kollel Iyun Hadaf", "https://www.dafyomi.co.il", Kind.TEXT, "Kollel Iyun Hadaf (D.A.F.)"),
    ("alex-israel-podcast", "The Tanakh Podcast (R. Alex Israel)", "https://www.alexisrael.org", Kind.AUDIO, "Rabbi Alex Israel"),
    ("har-etzion", "Yeshivat Har Etzion (Virtual Beit Midrash)", "https://etzion.org.il", Kind.TEXT, "Yeshivat Har Etzion"),
    ("birkat-moshe", "Yeshivat Birkat Moshe", "https://www.birkatmoshe.org.il", Kind.AUDIO, "Yeshivat Birkat Moshe"),
    ("sabato", "R. David Sabato", "https://www.birkatmoshe.org.il", Kind.AUDIO, "Rabbi David Sabato"),
    ("ou-nach-yomi", "OU Nach Yomi", "https://www.ou.org", Kind.AUDIO, "Orthodox Union"),
    ("virtual-mishkan", "Virtual Mishkan (AlHaTorah)", "https://alhatorah.org/Parashat_Terumah/VirtualMishkan", Kind.TOOL, "David Rabinowitz, on AlHaTorah"),
    ("bethhamikdach", "Beit HaMikdach (bethhamikdach.com)", "https://bethhamikdach.com/", Kind.TOOL, "bethhamikdach.com"),
    ("playtime613", "Playtime613 (games for kids)", "https://www.playtime613.com/", Kind.TOOL, "Playtime613"),
    ("archive-shelf", "Archive shelf", "", Kind.TEXT, "The archive"),
)  # fmt: skip


class Command(BaseCommand):
    help = (
        "Create the outside resources that Go further links to (link-only). "
        "Safe to run again: a resource that exists is left as it is, so "
        "permissions recorded by a person are never reset."
    )

    def handle(self, *args: object, **options: object) -> None:
        created = 0
        for key, name, site, kind, credit in RESOURCES:
            _resource, made = ExternalResource.objects.get_or_create(
                key=key,
                defaults={"name": name, "site": site, "kind": kind, "credit": credit},
            )
            created += made
        self.stdout.write(
            f"created {created}; {len(RESOURCES) - created} already there"
        )
