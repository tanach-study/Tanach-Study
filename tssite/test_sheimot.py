"""Spec 23: the שמות הקודש substitution (decision D-17: a rav must confirm the
table). Pure text in, text out; and a check over the whole of Nach."""

import re
import unittest

from tssite.library.api import print_safe, print_safe_english, texts

NACH_FILES = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim", "torah")


class NameTests(unittest.TestCase):
    def test_the_four_letter_name_becomes_hei_geresh(self) -> None:
        cases = {
            "יְהוָה": "ה׳",
            "יְהֹוָה": "ה׳",
            "יֱהֹוִה": "ה׳",
            "לַיהוָה": "לַה׳",
            "וַיהוָה": "וַה׳",
            "בַּיהוָה": "בַּה׳",
            "מֵיְהוָה": "מֵה׳",
            "וּבַיהוָה": "וּבַה׳",
            "אֶל־יְהוָה": "אֶל־ה׳",
        }
        for written, printed in cases.items():
            self.assertEqual(print_safe(written), printed, written)

    def test_elohim_and_its_prefixed_forms(self) -> None:
        cases = {
            "אֱלֹהִים": "אֱ־לֹהִים",
            "וֵאלֹהִים": "וֵא־לֹהִים",
            "הָאֱלֹהִים": "הָאֱ־לֹהִים",
            "לֵאלֹהִים": "לֵא־לֹהִים",
            "בֵּאלֹהִים": "בֵּא־לֹהִים",
            "אֱלֹהֵי": "אֱ־לֹהֵי",
            "אֱלֹהֶיךָ": "אֱ־לֹהֶיךָ",
            "אֱלֹהֵינוּ": "אֱ־לֹהֵינוּ",
            "אֱלוֹהַּ": "אֱ־לוֹהַּ",
            "אֱלָהָא": "אֱ־לָהָא",
        }
        for written, printed in cases.items():
            self.assertEqual(print_safe(written), printed, written)

    def test_unpointed_elohim(self) -> None:
        self.assertEqual(print_safe("בראשית ברא אלהים"), "בראשית ברא א־להים")
        self.assertEqual(print_safe("ויאמר אלהים"), "ויאמר א־להים")

    def test_adonai_only_with_the_names_vowel(self) -> None:
        self.assertEqual(print_safe("אֲדֹנָי"), "אֲדֹ־נָי")
        self.assertEqual(print_safe("לַאדֹנָי"), "לַאדֹ־נָי")
        # "my lord", "his master", "lords" are people
        for person in ("אֲדֹנִי", "אֲדֹנָיו", "אֲדֹנֵי", "אֲדֹנִים", "אֲדֹנִיָּהוּ"):
            self.assertEqual(print_safe(person), person, person)

    def test_adonai_before_the_four_letter_name(self) -> None:
        self.assertEqual(print_safe("אֲדֹנָי יֱהֹוִה"), "אֲדֹ־נָי ה׳")

    def test_shaddai_but_not_my_field(self) -> None:
        self.assertEqual(print_safe("שַׁדַּי"), "שַׁ־דַּי")
        for field in ("שָׂדַי", "שָׂדִי", "שְׂדֵי", "כַּשְׂדִּים"):
            self.assertEqual(print_safe(field), field, field)

    def test_el_only_in_the_fixed_phrases(self) -> None:
        self.assertEqual(print_safe("אֵל שַׁדַּי"), "אֵ־ל שַׁ־דַּי")
        self.assertEqual(print_safe("אֵל עֶלְיוֹן"), "אֵ־ל עֶלְיוֹן")
        self.assertEqual(print_safe("אֵל עוֹלָם"), "אֵ־ל עוֹלָם")
        # "to" (אֶל), a place, and a name that merely contains it
        for plain in (
            "אֶל־שַׁדַּי".replace("שַׁדַּי", "הָעָם"),
            "בֵּית־אֵל",
            "וַיֹּאמֶר אֵלָיו",
            "יִשְׂרָאֵל",
            "אֶל עֶלְיוֹן",
        ):
            self.assertEqual(print_safe(plain), plain, plain)

    def test_tzevaot_only_after_a_name(self) -> None:
        self.assertEqual(print_safe("יְהוָה צְבָאוֹת"), "ה׳ צְ־בָאוֹת")
        self.assertEqual(print_safe("לַיהוָה צְבָאוֹת"), "לַה׳ צְ־בָאוֹת")
        self.assertEqual(print_safe("אֱלֹהֵי הַצְּבָאוֹת"), "אֱ־לֹהֵי הַצְּ־בָאוֹת")
        for army in ("כָּל־צִבְאוֹת יְהוָה".replace("יְהוָה", "הַשָּׁמַיִם"), "מַלְכֵי צְבָאוֹת"):
            self.assertEqual(print_safe(army), army, army)

    def test_kah_only_as_a_word(self) -> None:
        self.assertEqual(print_safe("הַלְלוּ־יָהּ"), "הַלְלוּ־קָ־הּ")
        self.assertEqual(print_safe("בְּיָהּ"), "בְּקָ־הּ")
        # והיה ("and it was") contains יה but is not the Name
        self.assertEqual(print_safe("וְהָיָה"), "וְהָיָה")
        self.assertEqual(print_safe("יֵה"), "יֵה")

    def test_everything_else_is_left_alone(self) -> None:
        text = "וַיְהִי אוֹר׃ (1) הֵם 12 ּ"
        self.assertEqual(print_safe(text), text)
        self.assertEqual(print_safe(""), "")
        self.assertEqual(print_safe("abc אֱלֹהִים def"), "abc אֱ־לֹהִים def")

    def test_whole_verses(self) -> None:
        verses = {
            "בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ׃": "בְּרֵאשִׁית בָּרָא אֱ־לֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ׃",
            "שְׁמַע יִשְׂרָאֵל יְהוָה אֱלֹהֵינוּ יְהוָה אֶחָד׃": "שְׁמַע יִשְׂרָאֵל ה׳ אֱ־לֹהֵינוּ ה׳ אֶחָד׃",
            "וַיֹּאמֶר אַבְרָם אֲדֹנָי יֱהֹוִה מַה־תִּתֶּן־לִי": "וַיֹּאמֶר אַבְרָם אֲדֹ־נָי ה׳ מַה־תִּתֶּן־לִי",
            "אֲנִי־אֵל שַׁדַּי פְּרֵה וּרְבֵה": "אֲנִי־אֵ־ל שַׁ־דַּי פְּרֵה וּרְבֵה",
            "וַיֹּאמֶר אֲדֹנִי אִם־נָא מָצָאתִי חֵן בְּעֵינֶיךָ": "וַיֹּאמֶר אֲדֹנִי אִם־נָא מָצָאתִי חֵן בְּעֵינֶיךָ",
            "קָדוֹשׁ קָדוֹשׁ קָדוֹשׁ יְהוָה צְבָאוֹת": "קָדוֹשׁ קָדוֹשׁ קָדוֹשׁ ה׳ צְ־בָאוֹת",
            "הַלְלוּ־יָהּ הַלְלוּ אֶת־שֵׁם יְהוָה": "הַלְלוּ־קָ־הּ הַלְלוּ אֶת־שֵׁם ה׳",
            "וַיָּבֹא אֶל־בֵּית־אֵל וַיִּקְרָא בְּשֵׁם יְהוָה": "וַיָּבֹא אֶל־בֵּית־אֵל וַיִּקְרָא בְּשֵׁם ה׳",
            "כִּי שָׂדַי לֹא נִשְׁמָר": "כִּי שָׂדַי לֹא נִשְׁמָר",
            "וַיְדַבֵּר אֱלֹהִים אֶל־נֹחַ לֵאמֹר": "וַיְדַבֵּר אֱ־לֹהִים אֶל־נֹחַ לֵאמֹר",
            "וְהָיָה אִם־שָׁמוֹעַ תִּשְׁמְעוּ בְּקוֹל יְהוָה אֱלֹהֶיךָ": "וְהָיָה אִם־שָׁמוֹעַ תִּשְׁמְעוּ בְּקוֹל ה׳ אֱ־לֹהֶיךָ",
            "וְאָהַבְתָּ אֵת יְהוָה אֱלֹהֶיךָ בְּכָל־לְבָבְךָ": "וְאָהַבְתָּ אֵת ה׳ אֱ־לֹהֶיךָ בְּכָל־לְבָבְךָ",
        }
        self.assertGreaterEqual(len(verses), 12)
        for written, printed in verses.items():
            self.assertEqual(print_safe(written), printed, written)

    def test_english(self) -> None:
        self.assertEqual(
            print_safe_english("And the LORD said unto God; the Lord GOD"),
            "And the L-RD said unto G-d; the L-rd G-D",
        )
        self.assertEqual(print_safe_english("God's"), "G-d's")
        for plain in ("my lord the king", "the gods of Egypt", "Godlike", "Lordship"):
            self.assertEqual(print_safe_english(plain), plain)


class WholeNachTests(unittest.TestCase):
    """Over every verse of Torah, Neviim and Ketuvim: no Name is left whole."""

    def test_no_name_survives_a_printout(self) -> None:
        word = re.compile("[א-ת\u0591-\u05bd\u05bf-\u05c7]+")
        verses = names = 0
        for name in NACH_FILES:
            for book in texts.load_text_file("tanach", name).values():
                for chapter in book.hebrew:
                    for verse in chapter:
                        verses += 1
                        printed = print_safe(verse)
                        for token in word.findall(printed):
                            letters = "".join(re.findall("[א-ת]", token))
                            self.assertNotRegex(letters, "יהוה", verse)
                            self.assertFalse(
                                re.fullmatch("[והבלכמש]{0,3}אלהים", letters), verse
                            )
                            if re.fullmatch("[והבלכמש]{0,3}אדני", letters):
                                self.assertNotRegex(token, "נ[\u05b7\u05b8]י$", verse)
                        names += printed.count("ה׳")
        self.assertGreater(verses, 23000)
        self.assertGreater(names, 6500)  # the Name is some 6,800 times in Tanach
