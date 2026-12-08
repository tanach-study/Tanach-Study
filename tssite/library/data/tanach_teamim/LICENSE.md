# Text with טעמים (cantillation): licence and credit

The Hebrew text in these files is **"Miqra according to the Masorah"** (MAM,
מקרא על פי המסורה), a digital Hebrew edition of the Tanach based on the Aleppo
Codex and related manuscripts, with vowels, cantillation marks, paragraph marks
(פתוחה and סתומה) and ketiv/qere. Editor: Dovi (Hebrew Wikisource,
<https://he.wikisource.org/wiki/משתמש:Dovi/מקרא_על_פי_המסורה>), as published in
the public export of Sefaria (<https://www.sefaria.org/versions/Miqra_according_to_the_Masorah>);
the edition's documentation notes are at <https://bdenckla.github.io/MAM-with-doc/>.

Licence: **Creative Commons Attribution-ShareAlike 4.0 (CC BY-SA 4.0)**,
<https://creativecommons.org/licenses/by-sa/4.0/>.

What this site changed: the markup around the text was taken out (footnotes,
spans, the HTML for ketiv/qere and paragraph marks); the qere is the word in
the text and the ketiv is kept in `ketiv_qere`; each verse's paragraph mark is
kept in `marks`. The Hebrew letters, vowels, cantillation marks, meteg, maqaf
and paseq are exactly as published.

Because the licence is share-alike, these files (and changes to them) stay
under CC BY-SA 4.0; the rest of the code of this repository is not affected.
The site shows this credit on every page that shows the text (spec 36).

Rebuild: `python manage.py import_mam_text` (downloads from Sefaria's public
export) or `--source <folder>` for files already downloaded.
