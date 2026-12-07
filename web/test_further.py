"""Spec 32: Go further: the outside tools linked from a perek, a mishna and a daf."""

import io
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase, override_settings

from tssite.content.api import (
    ExternalLink,
    ExternalResource,
    Status,
    chapter_number_929,
    for_daf,
    for_mishna,
    for_perek,
    hatanakh_book_number,
    import_links,
    perek_links,
    standard_order,
)
from tssite.library.api import BOOKS, chapter_count
from tssite.testing import make_recording


def resource(key: str, **fields: str) -> ExternalResource:
    return ExternalResource.objects.create(
        key=key, name=fields.pop("name", key.title()), **fields
    )


class ComputedLinkTests(TestCase):
    def test_every_perek_of_tanach_gets_well_formed_links(self) -> None:
        count = 0
        for book in BOOKS:
            for number in range(1, chapter_count(book) + 1):
                links = perek_links(book.key, str(number))
                keys = {link.resource for link in links}
                self.assertLessEqual(
                    {"sefaria", "alhatorah", "hatanakh", "929", "koren"}, keys
                )
                for link in links:
                    self.assertTrue(link.url.startswith("https://"), link.url)
                    self.assertNotIn(" ", link.url)
                    self.assertTrue(link.synopsis)
                    self.assertTrue(link.credit)
                count += 1
        self.assertEqual(count, 929)

    def test_the_hatanakh_numbers_are_zero_based(self) -> None:
        def url(sefer: str, perek: str) -> str:
            found = [
                link.url for link in perek_links(sefer, perek) if "/tanach/" in link.url
            ]
            self.assertEqual(len(found), 1)
            return found[0]

        self.assertEqual(
            url("bereshit", "1"), "https://www.hatanakh.com/en/tanach/0.0.0"
        )
        self.assertEqual(
            url("yehoshua", "1"), "https://www.hatanakh.com/en/tanach/5.0.0"
        )
        self.assertEqual(
            url("melachim2", "1"), "https://www.hatanakh.com/en/tanach/10.0.0"
        )
        self.assertEqual(
            url("shofetim", "6"), "https://www.hatanakh.com/en/tanach/6.5.0"
        )
        self.assertEqual(hatanakh_book_number("yehoshua"), 5)
        self.assertIsNone(hatanakh_book_number("nope"))

    def test_the_929_pages_count_every_chapter_once(self) -> None:
        numbers = [
            chapter_number_929(book.key, n)
            for book in standard_order()
            for n in range(1, chapter_count(book) + 1)
        ]
        self.assertEqual(sorted(n for n in numbers if n), list(range(1, 930)))
        # the pages checked on 929.org.il
        self.assertEqual(chapter_number_929("bereshit", 1), 1)
        self.assertEqual(chapter_number_929("yehoshua", 1), 188)
        self.assertEqual(chapter_number_929("tehillim", 1), 568)
        self.assertEqual(chapter_number_929("divre-hayamim-2", 36), 929)
        self.assertIsNone(chapter_number_929("yehoshua", 25))

    def test_a_perek_that_does_not_exist_has_no_links(self) -> None:
        self.assertEqual(perek_links("yehoshua", "25"), [])
        self.assertEqual(perek_links("yehoshua", "0"), [])
        self.assertEqual(perek_links("yehoshua", "x"), [])
        self.assertEqual(perek_links("nope", "1"), [])

    def test_the_koren_and_sefaria_addresses(self) -> None:
        by_key = {link.resource: link.url for link in perek_links("shemuel1", "3")}
        self.assertEqual(
            by_key["sefaria"], "https://www.sefaria.org/I_Samuel.3?lang=bi"
        )
        self.assertEqual(
            by_key["koren"],
            "https://www.sefaria.org/I_Samuel.3?lang=bi&ven=The_Koren_Jerusalem_Bible",
        )

    def test_steinsaltz_is_left_out_until_asked_for(self) -> None:
        self.assertNotIn(
            "steinsaltz", {item.resource for item in perek_links("yehoshua", "1")}
        )
        links = perek_links("yehoshua", "1", steinsaltz=True)
        urls = [item.url for item in links if item.resource == "steinsaltz"]
        self.assertEqual(urls, ["https://www.sefaria.org/Steinsaltz_on_Joshua.1.1"])

    def test_the_929_link_is_marked_as_hebrew(self) -> None:
        link = next(
            item for item in perek_links("yehoshua", "1") if item.resource == "929"
        )
        self.assertTrue(link.is_hebrew)
        self.assertEqual(link.url, "https://www.929.org.il/page/188")


class CuratedLinkTests(TestCase):
    def setUp(self) -> None:
        self.recording = make_recording(section="yehoshua", unit="1")
        self.unit = self.recording.part.unit
        self.alex = resource(
            "alex-israel-podcast",
            name="The Tanakh Podcast",
            credit="Rabbi Alex Israel",
            kind=ExternalResource.Kind.AUDIO,
        )

    def link(self, **fields: object) -> ExternalLink:
        values: dict[str, object] = {
            "resource": self.alex,
            "unit": self.unit,
            "url": "https://example.org/josh1",
            "title": "Joshua 1: taking over",
            "synopsis": "Moshe's death and Yehoshua's charge.",
            "status": Status.PUBLISHED,
        }
        values.update(fields)
        return ExternalLink.objects.create(**values)

    def test_a_published_link_shows_with_its_credit_and_a_draft_does_not(self) -> None:
        self.link()
        self.link(url="https://example.org/draft", title="A draft", status=Status.DRAFT)
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, "Joshua 1: taking over")
        self.assertContains(response, "Rabbi Alex Israel")
        self.assertContains(response, "Moshe&#x27;s death and Yehoshua&#x27;s charge.")
        self.assertNotContains(response, "A draft")

    def test_a_published_link_without_a_synopsis_shows_its_title_only(self) -> None:
        self.link(synopsis="")
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, "Joshua 1: taking over")
        self.assertContains(response, 'class="further-item"', count=7)
        self.assertContains(response, 'class="further-synopsis"', count=6)

    def test_a_link_on_another_perek_is_not_shown(self) -> None:
        other = make_recording(section="yehoshua", unit="2").part.unit
        self.link(unit=other, title="Elsewhere")
        self.assertNotContains(
            self.client.get("/tanach-study/perakim/yehoshua/1/"), "Elsewhere"
        )

    def test_a_series_on_the_whole_sefer_belongs_to_each_perek(self) -> None:
        self.link(unit=None, book=self.unit.book, title="The whole of Yehoshua")
        for perek in ("1", "2"):
            titles = [item.title for item in for_perek("yehoshua", perek)]
            self.assertIn("The whole of Yehoshua", titles)
        self.assertNotIn(
            "The whole of Yehoshua", [item.title for item in for_perek("shofetim", "1")]
        )

    def test_a_resource_we_may_not_link_to_is_never_shown(self) -> None:
        self.link()
        self.alex.permission = ExternalResource.Permission.NONE
        self.alex.save()
        resource("sefaria", permission=ExternalResource.Permission.NONE)
        keys = {item.resource for item in for_perek("yehoshua", "1")}
        self.assertNotIn("alex-israel-podcast", keys)
        self.assertNotIn("sefaria", keys)
        self.assertIn("alhatorah", keys)

    def test_an_outside_teacher_is_left_to_the_teachers_block(self) -> None:
        self.alex.kind = ExternalResource.Kind.TEACHER
        self.alex.save()
        self.link()
        self.assertNotIn(
            "alex-israel-podcast",
            {item.resource for item in for_perek("yehoshua", "1")},
        )

    def test_the_order_is_ours_then_sephardic_then_others_then_the_tools(self) -> None:
        own = resource("tanach-study", credit="Tanach Study")
        sabato = resource("sabato", credit="Rabbi David Sabato")
        har = resource("har-etzion", credit="Yeshivat Har Etzion")
        self.link(resource=har, url="https://example.org/har", title="Har Etzion")
        self.link(resource=sabato, url="https://example.org/sabato", title="Sabato")
        self.link(resource=own, url="https://example.org/own", title="Ours")
        self.link()
        keys = [item.resource for item in for_perek("yehoshua", "1")]
        self.assertEqual(
            keys[:4], ["tanach-study", "sabato", "har-etzion", "alex-israel-podcast"]
        )
        self.assertEqual(keys[4], "sefaria")

    def test_a_hebrew_link_is_marked_and_set_right_to_left(self) -> None:
        self.link(language="he", title="שיעור על יהושע א")
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, 'lang="he" dir="rtl">שיעור על יהושע א</a>')


class PageTests(TestCase):
    def setUp(self) -> None:
        make_recording(section="yehoshua", unit="1")

    def test_the_perek_page_has_a_go_further_tab_that_is_not_the_first(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, 'aria-controls="further"')
        self.assertContains(response, 'id="further"')
        html = response.content.decode()
        self.assertLess(html.index('id="tab-read"'), html.index('id="tab-further"'))
        for text in (
            "https://www.sefaria.org/Joshua.1?lang=bi",
            "https://mg.alhatorah.org/Tanakh/Yehoshua/1",
            "https://www.hatanakh.com/en/tanach/5.0.0",
            "https://www.hatanakh.com/en/map",
            "https://www.929.org.il/page/188",
        ):
            self.assertContains(response, f'href="{text}"')
        self.assertContains(response, '<span lang="he">עברית</span>')

    def test_links_open_in_a_new_tab_safely_and_nothing_is_embedded(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        html = response.content.decode()
        section = html[
            html.index('id="further"') : html.index(
                "</section>", html.index('id="further"')
            )
        ]
        self.assertNotIn("<iframe", section)
        self.assertEqual(
            section.count('target="_blank"'), section.count('rel="noopener"')
        )
        self.assertGreater(section.count("noopener"), 4)

    def test_no_new_frame_host_is_added(self) -> None:
        policy = self.client.get("/tanach-study/perakim/yehoshua/1/")[
            "Content-Security-Policy-Report-Only"
        ]
        frames = next(d for d in policy.split("; ") if d.startswith("frame-src"))
        for host in ("alhatorah", "sefaria", "929.org", "dafyomi", "korenpub"):
            self.assertNotIn(host, frames)
        self.assertNotIn(
            "<iframe",
            self.client.get("/tanach-study/perakim/yehoshua/1/")
            .content.decode()
            .split('id="further"')[1],
        )

    def test_steinsaltz_shows_only_when_the_setting_is_on(self) -> None:
        url = "/tanach-study/perakim/yehoshua/1/"
        self.assertNotContains(self.client.get(url), "Steinsaltz")
        with override_settings(GO_FURTHER_STEINSALTZ_ENABLED=True):
            self.assertContains(
                self.client.get(url),
                'href="https://www.sefaria.org/Steinsaltz_on_Joshua.1.1"',
            )

    def test_a_perek_without_a_class_has_the_tab_too(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/5/")
        self.assertContains(response, 'aria-controls="further"')
        self.assertContains(response, "https://www.929.org.il/page/192")

    def test_a_mishna_perek_has_its_own_set(self) -> None:
        make_recording(
            division="mishna",
            segment="zeraim",
            section="berachot",
            section_title="Berachot",
            unit="1",
            part="1",
        )
        response = self.client.get("/mishna-study/perek/zeraim/berachot/1/")
        self.assertContains(response, "Go further")
        self.assertContains(
            response, "https://www.sefaria.org/Mishnah_Berakhot.1?lang=bi"
        )
        self.assertContains(response, "with=Bartenura")
        self.assertContains(response, "with=Mishnah%20Yomit")
        self.assertNotContains(response, "dafyomi.co.il")
        self.assertNotContains(response, "alhatorah")

    def test_the_mishna_links_use_the_name_sefaria_gives_avot(self) -> None:
        urls = [item.url for item in for_mishna("avot", "Pirkei Avot", "3")]
        self.assertTrue(urls[0].startswith("https://www.sefaria.org/Pirkei_Avot.3?"))
        self.assertEqual(for_mishna("avot", "", "3"), [])

    def test_a_curated_mishna_link_is_matched_by_its_reference(self) -> None:
        rec = make_recording(
            division="mishna",
            segment="zeraim",
            section="peah",
            section_title="Peah",
            unit="2",
            part="1",
        )
        del rec
        res = resource("kulp", credit="Dr. Kulp")
        ExternalLink.objects.create(
            resource=res,
            mishna_ref="peah.2.3",
            url="https://example.org/p23",
            title="Peah 2:3",
            synopsis="On the corner.",
            status=Status.PUBLISHED,
        )
        ExternalLink.objects.create(
            resource=res,
            mishna_ref="peah.20",
            url="https://example.org/p20",
            title="Peah 20",
            synopsis="Not this one.",
            status=Status.PUBLISHED,
        )
        titles = [item.title for item in for_mishna("peah", "Peah", "2")]
        self.assertIn("Peah 2:3", titles)
        self.assertNotIn("Peah 20", titles)

    def test_a_daf_page_has_kollel_iyun_hadaf(self) -> None:
        make_recording(
            division="talmud",
            segment="zeraim",
            section="berachot",
            section_title="Berachot",
            unit="2",
        )
        response = self.client.get("/talmud-study/dapim/zeraim/berachot/2/")
        self.assertContains(response, "Go further")
        self.assertContains(
            response, 'href="https://www.dafyomi.co.il/berachos/index.htm"'
        )
        self.assertNotContains(response, "Bartenura")

    def test_a_masechet_without_a_known_folder_links_to_the_front_page(self) -> None:
        links = for_daf("gittin", "2")
        self.assertEqual([item.url for item in links], ["https://www.dafyomi.co.il/"])

    def test_a_curated_daf_link_is_matched_by_its_reference(self) -> None:
        res = resource("salem-notes", credit="R. Salem")
        ExternalLink.objects.create(
            resource=res,
            daf_ref="berachot.2",
            url="https://example.org/b2",
            title="Berachot 2 notes",
            synopsis="Why the day starts at night.",
            status=Status.PUBLISHED,
        )
        self.assertIn(
            "Berachot 2 notes", [item.title for item in for_daf("berachot", "2")]
        )
        self.assertNotIn(
            "Berachot 2 notes", [item.title for item in for_daf("berachot", "3")]
        )


CSV_HEADER = (
    "resource,url,sefer,perek,mishna_ref,daf_ref,title,synopsis,language,status,sort\n"
)


class ImportTests(TestCase):
    def setUp(self) -> None:
        make_recording(section="yehoshua", unit="1")
        call_command("seed_external_resources", stdout=io.StringIO())

    def test_rows_are_created_as_drafts_unless_they_say_published(self) -> None:
        report = import_links(
            CSV_HEADER
            + "har-etzion,https://example.org/a,yehoshua,1,,,A,About a,en,,\n"
            + "alex-israel-podcast,https://example.org/b,yehoshua,1,,,B,About b,en,published,2\n"
            + "kollel-iyun-hadaf,https://example.org/c,,,,berachot.2,C,About c,,published,\n"
            + "sefaria,https://example.org/d,,,peah.1,,D,About d,,draft,\n"
        )
        self.assertEqual((report.created, report.problems), (4, []))
        statuses = dict(ExternalLink.objects.values_list("title", "status"))
        self.assertEqual(
            statuses,
            {"A": "draft", "B": "published", "C": "published", "D": "draft"},
        )
        titles = [item.title for item in for_perek("yehoshua", "1")]
        self.assertIn("B", titles)
        self.assertNotIn("A", titles)

    def test_running_it_again_changes_nothing_and_published_is_kept(self) -> None:
        text = (
            CSV_HEADER
            + "har-etzion,https://example.org/a,yehoshua,1,,,A,About a,en,draft,\n"
            + "sefaria,https://example.org/b,yehoshua,1,,,B,About b,en,published,\n"
        )
        import_links(text)
        again = import_links(text)
        self.assertEqual(
            (again.created, again.updated, again.unchanged, again.kept_published),
            (0, 0, 1, 1),
        )
        edited = text.replace("About a", "About a better").replace("About b", "Changed")
        third = import_links(edited)
        self.assertEqual((third.updated, third.kept_published), (1, 1))
        self.assertEqual(ExternalLink.objects.get(title="B").synopsis, "About b")
        self.assertEqual(ExternalLink.objects.get(title="A").synopsis, "About a better")

    def test_bad_rows_are_reported_and_skipped(self) -> None:
        report = import_links(
            CSV_HEADER
            + "nobody,https://example.org/a,yehoshua,1,,,A,x,,,\n"
            + "sefaria,http://example.org/a,yehoshua,1,,,A,x,,,\n"
            + "sefaria,https://example.org/a,yehoshua,99,,,A,x,,,\n"
            + "sefaria,https://example.org/a,nowhere,,,,A,x,,,\n"
            + "sefaria,https://example.org/a,yehoshua,1,peah.1,,A,x,,,\n"
            + "sefaria,https://example.org/a,,,,,A,x,,,\n"
            + "sefaria,https://example.org/a,yehoshua,1,,,A,x,fr,,\n"
            + "sefaria,https://example.org/a,yehoshua,1,,,A,x,,live,\n"
        )
        self.assertEqual(report.created, 0)
        self.assertEqual(len(report.problems), 8)
        self.assertEqual(ExternalLink.objects.count(), 0)

    def test_a_dry_run_writes_nothing(self) -> None:
        report = import_links(
            CSV_HEADER + "har-etzion,https://example.org/a,yehoshua,1,,,A,x,,,\n",
            dry_run=True,
        )
        self.assertEqual(report.created, 1)
        self.assertEqual(ExternalLink.objects.count(), 0)

    def test_a_csv_without_the_columns_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            import_links("title\nx\n")

    def test_the_command_reads_a_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "links.csv"
            path.write_text(
                CSV_HEADER + "har-etzion,https://example.org/a,yehoshua,1,,,A,x,,,\n"
            )
            out = io.StringIO()
            call_command("import_external_links", str(path), stdout=out)
        self.assertIn("created 1", out.getvalue())


class SeedTests(TestCase):
    def test_seeding_twice_creates_once_and_keeps_a_recorded_permission(self) -> None:
        call_command("seed_external_resources", stdout=io.StringIO())
        count = ExternalResource.objects.count()
        self.assertGreaterEqual(count, 15)
        sefaria = ExternalResource.objects.get(key="sefaria")
        self.assertEqual(sefaria.permission, ExternalResource.Permission.LINK_ONLY)
        sefaria.permission = ExternalResource.Permission.EXCERPT
        sefaria.save()
        call_command("seed_external_resources", stdout=io.StringIO())
        self.assertEqual(ExternalResource.objects.count(), count)
        sefaria.refresh_from_db()
        self.assertEqual(sefaria.permission, ExternalResource.Permission.EXCERPT)
