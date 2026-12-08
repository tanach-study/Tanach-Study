"""Which program a recording belongs to, and how teachers are ordered in lists."""

from tssite.people.api import Teacher

TALMUD = "talmud"
NACH_DIVISIONS = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")

# (key, the corpora it covers); keys are the track programs (tssite.schedules)
PROGRAM_CORPORA: dict[str, tuple[str, ...]] = {
    "tanach": NACH_DIVISIONS,
    "tehillim": ("ketuvim",),
    "parasha": ("torah",),
    "parasha-plus": ("parasha",),
    "mishna": ("mishna",),
    "talmud": (TALMUD,),
}


def program_of(corpus: str, book: str) -> str:
    """The program a book of a corpus is part of (Tehillim is its own, not Tanach)."""
    if corpus == "ketuvim" and book == "tehillim":
        return "tehillim"
    for key, corpora in PROGRAM_CORPORA.items():
        if corpus in corpora and key != "tehillim":
            return key
    return ""


def tradition_rank(teacher: Teacher | None) -> int:
    """Sephardic teachers first, then Tanach Study's own (no tradition set),
    then the rest. Python's sort is stable, so the catalog's order holds inside."""
    if teacher is None or teacher.tradition == Teacher.Tradition.UNSPECIFIED:
        return 1
    return 0 if teacher.tradition == Teacher.Tradition.SEPHARDIC else 2
