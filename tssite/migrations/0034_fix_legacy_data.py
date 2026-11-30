"""Make the old Class and TalmudStudy rows agree with each other.

Every row used to carry its own copy of the title, sponsor and number of the book,
perek or seder it belongs to, and some copies drifted apart (a typo, a sponsor on
only some rows of a masechet). The data is about to move to tables that keep one
value per book or perek, so the copies must agree first. The maintainer chose the
value for each disagreement (see docs/design/data-model-and-boundaries.md).

Rows are matched by name, never by id, and each fix only touches rows that still
hold the old value, so running it again changes nothing. It does not undo itself.
"""

from django.db import migrations
from django.db.models import Q

BUDDY = 'In Loving Memory of Mr. Ovadia Buddy Sutton A"H'
SULTAN = 'In Loving Memory of Stephanie Sultan A"H'
SEGAL = "In Loving Memory of Leon & Dorothy Segal"
ZALTA = 'In Memory of Joe Zalta A"H Sponsored by his Loving Family'
FRANCO = "Sponsored by Joey and Raquel Franco"
SAKA = "Sponsored by Margie and Sammy Saka and Family in honor of Rabbi Kassin"
MAZAL = "Sponsored Leiluy Nishmat Mazal bat Adella and Yitzchak ben Esther"
GINDI_COMMA = 'In Memory of Al Gindi, Abraham Nissim ben Esther A"H'
# the two-line form: a literal backslash and n, which the Parasha Study page splits on
GINDI_LINES = 'In Memory of Al Gindi\\nAbraham Nissim ben Esther A"H'
VAERA = "Divine Debut and Deja Vu"
KING_22 = "The Battle at Ramot Gilad and the Prophecy of Mikhayhu"
KING_23 = "Yoshiyahu's Reformation"
NO_SPONSOR = Q(section_sponsor__isnull=True) | Q(section_sponsor="")


def fix(apps, schema_editor=None):
    """Returns how many rows each fix changed (for the tests)."""
    Class = apps.get_model("tssite", "Class")
    TalmudStudy = apps.get_model("tssite", "TalmudStudy")
    mishna = Class.objects.filter(division="mishna")

    fixes = [
        # a stray backslash
        ("mishna sponsor typo", mishna.filter(division_sponsor=BUDDY.replace('"', '\\"')),
         {"division_sponsor": BUDDY}),
        # Bereshit: two lines everywhere
        ("Bereshit sponsor on two lines",
         Class.objects.filter(division="torah", section="bereshit", section_sponsor=GINDI_COMMA),
         {"section_sponsor": GINDI_LINES}),
        # sponsors set on some rows of a book or group and not the others
        ("Introduction group sponsor",
         mishna.filter(segment="introduction", segment_sponsor=SEGAL),
         {"segment_sponsor": SULTAN}),
        ("Perek Helek sponsor",
         mishna.filter(NO_SPONSOR, segment="introduction", section="perek-helek"),
         {"section_sponsor": SULTAN}),
        ("Bava Kamma sponsor",
         mishna.filter(NO_SPONSOR, segment="nezikin", section="bava-kamma"),
         {"section_sponsor": ZALTA}),
        ("Bava Batra sponsor",
         mishna.filter(NO_SPONSOR, segment="nezikin", section="bava-batra"),
         {"section_sponsor": FRANCO}),
        ("Moed Katan sponsor",
         mishna.filter(NO_SPONSOR, segment="moed", section="moed-katan"),
         {"section_sponsor": SAKA}),
        ("Hagiga sponsor",
         mishna.filter(NO_SPONSOR, segment="moed", section="hagiga"),
         {"section_sponsor": MAZAL}),
        # stray titles
        ("Perek Helek 10 title",
         mishna.filter(section="perek-helek", unit="10", unit_title="Perek Helek"),
         {"unit_title": None}),
        ("Yoma 1 title",
         mishna.filter(section="yoma", unit="1",
                       unit_title="Additional Preparations for Yom Kippur"),
         {"unit_title": None}),
        # a title typed into the name: move it to the title, for both rows of the
        # perek so they agree
        ("Vaera haftara title",
         Class.objects.filter(division="parasha", segment="haftara", section="shemot",
                              unit="vaera").exclude(unit_title=VAERA),
         {"unit_title": VAERA}),
        ("Vaera haftara name",
         Class.objects.filter(division="parasha", segment="haftara", section="shemot",
                              unit="vaera", unit_name=VAERA),
         {"unit_name": None}),
        ("Melachim 1 perek 22 title",
         Class.objects.filter(section="melachim1", unit="22").exclude(unit_title=KING_22),
         {"unit_title": KING_22}),
        ("Melachim 2 perek 23 title",
         Class.objects.filter(section="melachim2", unit="23").exclude(unit_title=KING_23),
         {"unit_title": KING_23}),
        # the series of the mishna: one order, no title
        ("mishna series order", mishna.exclude(series_sequence=1), {"series_sequence": 1}),
        ("mishna series title", mishna.filter(series_title="First"), {"series_title": None}),
        # the second round of Parasha Plus is named "Second" on every row
        ("second series name",
         Class.objects.filter(division="parasha", series="second")
         .filter(Q(series_name__isnull=True) | Q(series_name="")),
         {"series_name": "Second"}),
        # the Talmud's numbering
        ("Talmud seder Moed number",
         TalmudStudy.objects.filter(seder="moed").exclude(seder_sequence=2),
         {"seder_sequence": 2}),
        ("Talmud Shabbat number",
         TalmudStudy.objects.filter(masechet="shabbat").exclude(masechet_sequence=1),
         {"masechet_sequence": 1}),
    ]
    changed = {}
    for label, rows, values in fixes:
        changed[label] = rows.update(**values)
    return changed


class Migration(migrations.Migration):
    dependencies = [
        ("tssite", "0033_alter_class_id_alter_talmudsponsor_id_and_more"),
    ]

    operations = [
        migrations.RunPython(fix, migrations.RunPython.noop),
    ]
