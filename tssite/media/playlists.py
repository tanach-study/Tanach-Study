"""The channel's playlists and what each one holds (spec 20, J20c).

A typed table, written once from the channel's 62 playlists. `kind` says what a
video in the playlist is likely to be, so a new upload is classified on each
sync even when its title has no reference in it. Update it when a playlist is
added (`sync_youtube --playlists` prints the ones missing from this table).
"""

from dataclasses import dataclass

from tssite.media.models import VideoLink

Kind = VideoLink.Kind


@dataclass(frozen=True)
class Playlist:
    playlist_id: str
    title: str
    kind: str
    size: int  # videos in it when the table was written


PLAYLISTS: tuple[Playlist, ...] = (
    Playlist("PLI9prGk2hvf8", "17 BeTamuz 2026", Kind.EVENT, 16),
    Playlist(
        "PLH9Ufrvy3Q2XmgVbUWHfpRV2ayKo6mzYg", "Tanach Study Jr. Siyum", Kind.EVENT, 8
    ),
    Playlist(
        "PLH9Ufrvy3Q2UmGm-CMAkiCDOasLhPUAyu",
        "Masechet Eduyot - Jesse Salem",
        Kind.MISHNA,
        16,
    ),
    Playlist(
        "PLH9Ufrvy3Q2VXmKfaT7EIWQ4dKG0v2EcC",
        "Masechet Shevuot - Jesse Salem",
        Kind.MISHNA,
        61,
    ),
    Playlist(
        "PLH9Ufrvy3Q2XLajI2dh7lxObsPq2STzPq",
        "Masechet Makkot - Jesse Salem",
        Kind.MISHNA,
        34,
    ),
    Playlist(
        "PLH9Ufrvy3Q2USdQur6EkP1Z1kavoUPR3u",
        "HaRambam's Introduction to Perek Helek | Jesse Salem",
        Kind.MISHNA,
        7,
    ),
    Playlist(
        "PLH9Ufrvy3Q2XWv5s2pxHZnag66PUIz45S",
        "Masechet Sanhedrin | Mishnah with Perush HaRambam - Jesse Salem",
        Kind.MISHNA,
        77,
    ),
    Playlist("PLH9Ufrvy3Q2UYiN-2pZuOv7tgqtZTBppm", "17 BeTamuz 2024", Kind.EVENT, 9),
    Playlist(
        "PLH9Ufrvy3Q2VDUw75Ypc2ZuiOkp7X5SBe",
        "Masechet Ketubot - Jesse Salem",
        Kind.MISHNA,
        38,
    ),
    Playlist(
        "PLH9Ufrvy3Q2VcwKr5K6yza-aMAokHem6y",
        "Masechet Moed Katan - Jesse Salem",
        Kind.MISHNA,
        18,
    ),
    Playlist(
        "PLH9Ufrvy3Q2UV_NEAzEpYeMi3oXdjp_Dx",
        "Masechet Megillah - Jesse Salem",
        Kind.MISHNA,
        33,
    ),
    Playlist(
        "PLH9Ufrvy3Q2WvHd8Cy6_qcJXT31fr4-bH",
        "Masechet Taanit - Jesse Salem",
        Kind.MISHNA,
        34,
    ),
    Playlist(
        "PLH9Ufrvy3Q2UnQWdlWGuCE3oeI_x6Viq2",
        "Masechet Rosh Hashanah - Jesse Salem",
        Kind.MISHNA,
        35,
    ),
    Playlist(
        "PLH9Ufrvy3Q2UzTFxq8ionP9zWdxLHS_bJ",
        "Masechet Besa - Jesse Salem",
        Kind.MISHNA,
        40,
    ),
    Playlist(
        "PLH9Ufrvy3Q2WLrFUzLyM2JGg9Q5M1iGX7",
        "Masechet Sukkah - Jesse Salem",
        Kind.MISHNA,
        53,
    ),
    Playlist(
        "PLH9Ufrvy3Q2UoH2Pf64bsJWF6aZQgEzzH",
        "Masechet Yoma - Jesse Salem",
        Kind.MISHNA,
        60,
    ),
    Playlist(
        "PLH9Ufrvy3Q2X6CBAJ3aXbseFOziXosXFJ",
        "Masechet Shekalim - Jesse Salem",
        Kind.MISHNA,
        51,
    ),
    Playlist(
        "PLH9Ufrvy3Q2Un2sXkoonJacp-0LIB2Gxj",
        "Masechet Pesahim - Jesse Salem",
        Kind.MISHNA,
        87,
    ),
    Playlist(
        "PLH9Ufrvy3Q2Um05uO4kCZsXY-5-R3787f",
        "Masechet Eruvin - Jesse Salem",
        Kind.MISHNA,
        95,
    ),
    Playlist(
        "PLH9Ufrvy3Q2XtY5i2fq2NCEzKpUe2qaGv",
        "The Israel Experience | In the Footsteps of Our Forefathers",
        Kind.EVENT,
        12,
    ),
    Playlist(
        "PLH9Ufrvy3Q2WZAnPw_BrFVnmVzxURs63V",
        "Masechet Shabbat - Jesse Salem",
        Kind.MISHNA,
        139,
    ),
    Playlist(
        "PLH9Ufrvy3Q2VimrlnOweFX6n4Y8-hY5Dl",
        "Masechet Bikkurim - Jesse Salem",
        Kind.MISHNA,
        34,
    ),
    Playlist(
        "PLH9Ufrvy3Q2VRb2jQMHM4qj7jUjQ3ziLD",
        "R Yis'hak Arama in Parasha - R Nathan Zaboulani",
        Kind.PARASHA,
        15,
    ),
    Playlist(
        "PLH9Ufrvy3Q2XjdwuLV2IdxpSqbUNoZ_Q6",
        "Masechet Orlah - Jesse Salem",
        Kind.MISHNA,
        36,
    ),
    Playlist(
        "PLH9Ufrvy3Q2XnUKBYUOTbM0cpGJAwPRak",
        "Masechet Hallah - Jesse Salem",
        Kind.MISHNA,
        38,
    ),
    Playlist(
        "PLH9Ufrvy3Q2UmFYpcwzkzOxJ_Ts3IIk-T",
        "Masechet Maaser Sheni - Jesse Salem",
        Kind.MISHNA,
        58,
    ),
    Playlist(
        "PLH9Ufrvy3Q2WCHHVEJsKJn419xywcBTUz",
        "Masechet Maasrot - Jesse Salem",
        Kind.MISHNA,
        39,
    ),
    Playlist(
        "PLH9Ufrvy3Q2Ul8HoYUj6ZfvgbmeamtZTL",
        "Shiv'a Asar BeTamuz 5781/2022",
        Kind.EVENT,
        8,
    ),
    Playlist(
        "PLH9Ufrvy3Q2XQrMI4DbKvOXVuKSQT6CLS",
        "Masechet Terumot - Jesse Salem",
        Kind.MISHNA,
        102,
    ),
    Playlist(
        "PLH9Ufrvy3Q2UFqgmsK1i7QtXtIoMqlA1s",
        "Masechet Sheviit - Jesse Salem",
        Kind.MISHNA,
        90,
    ),
    Playlist(
        "PLH9Ufrvy3Q2W6s4nZZOiZ7iDkCRAD86z7",
        "Masechet Kilayim - Jesse Salem",
        Kind.MISHNA,
        78,
    ),
    Playlist(
        "PLH9Ufrvy3Q2VM9HfAkxGYxK5HCcUvTZ7p",
        "Masechet Demai - Jesse Salem",
        Kind.MISHNA,
        54,
    ),
    Playlist(
        "PLH9Ufrvy3Q2XrJqxPz_zUIjyUn3TjJjel",
        "Masechet Peah - Jesse Salem",
        Kind.MISHNA,
        70,
    ),
    Playlist(
        "PLH9Ufrvy3Q2Wax4LeySgTiINkW56zD3XR",
        "Midrash in Parasha (YR 3) - Rabbi Shabtai Sabato הרב שבתי סבתו",
        Kind.PARASHA,
        5,
    ),
    Playlist(
        "PLH9Ufrvy3Q2WxqFTThe-7CLvSJOLEv9_3",
        "Rabbenu Abraham ben HaRambam in Parasha - Rabbi Nathan Zaboulani",
        Kind.PARASHA,
        9,
    ),
    Playlist(
        "PLH9Ufrvy3Q2UTGRmXM4g2RlhOGqj8B4IH",
        "Ibn Ezra in Parasha - Rabbi Nathan Dweck",
        Kind.PARASHA,
        8,
    ),
    Playlist(
        "PLH9Ufrvy3Q2VUGVLVoM6Vw_AdA21uYlIy",
        "Maimonides 13 Principles of Faith - Rabbi Harold Sutton",
        Kind.OTHER,
        15,
    ),
    Playlist(
        "PLH9Ufrvy3Q2XYd1CFJD8yDXHm_vzeuUL5",
        "Mishna Study: Masechet Shevuot - Rabbi David Tawil",
        Kind.MISHNA,
        17,
    ),
    Playlist(
        "PLH9Ufrvy3Q2W-42eGbS4qELUUcZrwhK-L",
        "Mishna Study: Introduction to Perek Helek - Rabbi Harold Sutton",
        Kind.MISHNA,
        10,
    ),
    Playlist(
        "PLH9Ufrvy3Q2W8ut1fhZD-AB9AIyHI9R5I",
        "Sefer Study: Overview and Meaning of Torah",
        Kind.OTHER,
        5,
    ),
    Playlist(
        "PLH9Ufrvy3Q2VpAw38-64C1GGUsV23yekD",
        "Archaeology in Tanach - Nachliel Selavan",
        Kind.OTHER,
        34,
    ),
    Playlist(
        "PLH9Ufrvy3Q2W9_Abl8kwwQqoY8faRmfrb",
        "Haftara in Parasha - Rabbi Yitzchak Etshalom",
        Kind.PARASHA,
        48,
    ),
    Playlist(
        "PLH9Ufrvy3Q2XanatnPAeJSN_KcqsXZRWb",
        "Misvah in Parasha - Rabbi Ikey Tawil",
        Kind.PARASHA,
        48,
    ),
    Playlist(
        "PLH9Ufrvy3Q2W0gxrh8w3-zeVR3rq9qP7U",
        "Rashi in Parasha - Rabbi Albert Setton",
        Kind.PARASHA,
        45,
    ),
    Playlist("PLH9Ufrvy3Q2WbUPcaU1OaoD0a7MUj32jm", "Shavuot 5779-2020", Kind.EVENT, 14),
    Playlist(
        "PLH9Ufrvy3Q2WqY9CWRWo72-NXtE_pNVMD",
        "Yom Yerushalayim Israel 5779-2020",
        Kind.EVENT,
        16,
    ),
    Playlist(
        "PLH9Ufrvy3Q2Wm0Gh9ujZAAcA0VXCA7PNx",
        "Yom Ya'asmaut Israel 5779/2020",
        Kind.EVENT,
        51,
    ),
    Playlist("PLH9Ufrvy3Q2W0xkm_v6A6HWTfSLmUbboi", "Pesah 5779-2020", Kind.EVENT, 13),
    Playlist(
        "PLH9Ufrvy3Q2VAlxmPmUVBWpatA2TuKsZv",
        "Shiv'a Asar BeTamuz 5779/2020",
        Kind.EVENT,
        16,
    ),
    Playlist(
        "PLH9Ufrvy3Q2VLwtEN7ECOozNx5YV-40ej",
        "Parasha Plus: MIDRASH in Parasha - Rabbi Shabtai Sabato הרב שבתי סבתו",
        Kind.PARASHA,
        49,
    ),
    Playlist(
        "PLH9Ufrvy3Q2WPxg5FWpEvHKZgsYJXbF20", "Shiv'a Asar BeTamuz 5779", Kind.EVENT, 11
    ),
    Playlist(
        "PLH9Ufrvy3Q2XYCeRwd6jAz1IKFJVhaYiB",
        "Rabbi Dr. Elie Assis - Herzog College / AFTS Series",
        Kind.OTHER,
        9,
    ),
    Playlist(
        "PLH9Ufrvy3Q2VCR3oZobxclHLQO4elc021", "Shiv'a Asar BeTamuz 5778", Kind.EVENT, 9
    ),
    Playlist(
        "PLH9Ufrvy3Q2Wcgh4C8Q3eIt8W5WJumNc5",
        "Yom Ha'Atsmaut Boker Iyun B'Tanach 5778",
        Kind.EVENT,
        4,
    ),
    Playlist("PLH9Ufrvy3Q2XkaE-GmluIq-EagnOvV3iU", "Nach Siyum 2017", Kind.EVENT, 5),
    Playlist(
        "PLH9Ufrvy3Q2UOvelm_Ea5BQPD_8U67C2z", "Shiv'a Asar BeTamuz 5776", Kind.EVENT, 10
    ),
    Playlist(
        "PLH9Ufrvy3Q2XR_waLu8ggHpM8FtfBOV21",
        "Tanach Celebration Event & Siyum Nevi'im",
        Kind.EVENT,
        5,
    ),
    Playlist(
        "PLH9Ufrvy3Q2Xn6lxf8a1jEAdN-Z6jN9n3", "Shiv'a Asar BeTamuz 5775", Kind.EVENT, 7
    ),
    Playlist(
        "PLH9Ufrvy3Q2XhCHWxuyLc3leeCbqY-kh_", "Nevi'im Rishonim Siyum", Kind.EVENT, 4
    ),
    Playlist(
        "PLH9Ufrvy3Q2Wtpooyis5cCzSmls3ok3gk", "Q&A Sessions from Classes", Kind.OTHER, 4
    ),
    Playlist(
        "PLH9Ufrvy3Q2V7979Z0zgBdBjfShFH_3xS",
        "Rabbi H. Sutton Weekly Classes",
        Kind.OTHER,
        27,
    ),
    Playlist("PLH9Ufrvy3Q2W2SoRof3jFidzhUsRfjGOl", "Guest Speakers", Kind.OTHER, 101),
)

BY_ID = {playlist.playlist_id: playlist for playlist in PLAYLISTS}


def playlist_kind(playlist_ids: list[str]) -> str:
    """What the first known playlist of a video says it is ("" if none is known)."""
    for playlist_id in playlist_ids:
        playlist = BY_ID.get(playlist_id)
        if playlist is not None and playlist.kind != Kind.OTHER:
            return playlist.kind
    return ""


def unknown_playlists(playlist_ids: list[str]) -> list[str]:
    return [playlist_id for playlist_id in playlist_ids if playlist_id not in BY_ID]
