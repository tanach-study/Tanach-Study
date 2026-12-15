# Tanakh text files

`torah.json`, `neviim_rishonim.json`, `neviim_aharonim.json`, `tere_assar.json`
and `ketuvim.json` hold, for each book (by this site's slug), `hebrew` and
`english`: a list of chapters, each a list of verses. The two always have the
same chapters and verses.

Both are copied from **Sefaria's public export**
(<https://github.com/Sefaria/Sefaria-Export>; the text is in its Google Cloud
Storage bucket). Nothing in the application calls Sefaria; the files are read
from here.

| Text | Sefaria version | Licence |
|---|---|---|
| Hebrew with nikud and te'amim | "Miqra according to the Masorah" (MAM), editor Dovi, [Hebrew Wikisource](https://he.wikisource.org/wiki/משתמש:Dovi/מקרא_על_פי_המסורה); notes at <https://bdenckla.github.io/MAM-with-doc/> | **CC BY-SA 4.0** |
| English | "The Holy Scriptures: A New Translation (JPS 1917)" | Public domain |

The licence of each version is what Sefaria's export says in its `license`
field (checked again against Sefaria's API when the files were imported).
`sources.json` records, for every file and book, the Sefaria version, its
licence and source, the address of the exported file, the Sefaria-Export commit
and the import date.

**What the import changes:** the markup is taken out (footnotes, the HTML
around words, the paragraph marks פ and ס), a ketiv/qere pair becomes the qere
(the word that is read), a line break in the English becomes a space, and two errors in Sefaria's JPS 1917 are repaired without changing a word: an opening single quote exported as a closing one (`’Come` becomes `‘Come`) and the space lost after a plural possessive (`hinds’feet` becomes `hinds’ feet`). The
Hebrew letters, vowels, cantillation marks, meteg, maqaf and paseq are exactly
as published.

**Share-alike:** the MAM Hebrew is CC BY-SA 4.0, so these files, and changes to
them, stay under that licence; the rest of this repository is not affected. The
site credits both texts in its footer.

**Update them** (on a developer's machine, then commit the result):

```
uv run python manage.py import_sefaria_text --commit <Sefaria-Export commit>
```

`--index books.json` uses a local copy of the index, `--cache DIR` keeps the
downloads between runs. The page script (`web/static/web/js/text-prefs.js`)
takes the nikud or te'amim off for readers who switch them off.
