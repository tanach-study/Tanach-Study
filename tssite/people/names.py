"""How the site writes teachers' and readers' names.

Each of these reproduces a string the Gatsby site built in a different place,
including its quirks, so the pages read the same.
"""


def _middle(mname: str | None) -> str:
    return f" {mname} " if mname else " "


def display_name(title: str, fname: str, mname: str | None, lname: str) -> str:
    """ "Mr. Jesse Salem", or "Mr. Jesse S. Salem" with a middle name.

    Used for the teacher chips and cards.
    """
    return f"{title} {fname}{_middle(mname)}{lname}"


def player_name(title: str, fname: str, mname: str | None, lname: str) -> str:
    """The name shown in the media player.

    With no middle name this has two spaces in a row ("Mr. Jesse  Salem"), which
    shows up in the image's alt text.
    """
    return f"{title} {fname} {mname or ''} {lname}"


def reader_name(title: str, fname: str, mname: str | None, lname: str) -> str:
    """The name of a teamim reader.

    With a middle name there is no space before the last name, as on the Gatsby
    site.
    """
    return f"{title} {fname} {mname or ''}{lname}"


def teacher_slug(title: str, fname: str, mname: str | None, lname: str) -> str:
    """The path segment of a teacher's page: "mr-jesse-salem".

    One function for every link to a teacher. (The Gatsby site built these two
    different ways, so some links did not match the pages.)
    """
    parts = [title, fname, mname, lname] if mname else [title, fname, lname]
    name = " ".join(p or "" for p in parts)
    return name.replace(" ", "-").replace(".", "").lower()
