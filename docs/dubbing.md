# AI-dubbed shiurim (spec 79)

Selected classes in Spanish (first) and Hebrew, in the teacher's own voice. Off
until `DUBBING_ENABLED` (decisions **D-22**: languages and which teachers consent;
**D-18**: the AI provider and its budget).

## Rules

- **Consent first.** A teacher's signed consent is recorded per language in the
  admin (Teacher dub consents: signed on, where the form is kept). Without it
  nothing is made. Revoking it (`revoked_on`, or `revoke_dub_consent`) withdraws
  that teacher's dubs in that language at once.
- **Review before anyone hears it.** A new dub is a draft. In the admin (Dubs) a
  reviewer listens, reads the translated transcript, checks the Torah terms, and
  chooses "Mark reviewed … by me"; then "Publish". Only published dubs are offered
  to learners, labelled "AI-dubbed (Español) · reviewed by …".
- **Torah terms stay.** A glossary per language goes to the provider: Spanish keeps
  Shabbat, Mishkan, Beit HaMikdash, perek, pasuk… as they are; Hebrew uses שבת,
  משכן… (`tssite/media/dubbing_service.py`).
- Dubs are `Dub` rows (migration `0092_release_13_dubbing`), not extra
  `Recording`s, so they never show up as extra classes in listings, schedules,
  feeds or progress. The audio is stored under `dubs/<language>/` on the CDN.

## Making one

```
uv run python manage.py dub_recording <recording id> --language es
```

The provider is behind `DubProvider` (`dub(audio, target, glossary, voice_of)`).
Only `FakeDubProvider` exists; wiring a real one (after D-18) is one class. Pilot
with one teacher and one ספר.

Settings: `DUBBING_ENABLED`, `DUB_LANGUAGES` (`es,he`).

## On the perek page

While `DUBBING_ENABLED` is on, a class with published dubs gets "Listen in another
language: Español · עברית" under its player in the Listen rail (Spanish first,
Hebrew right to left). Each dub is labelled "AI-dubbed (Spanish) · reviewed by …"
and plays on its own; listening to a dub does not count toward progress.
Drafts, unreviewed dubs and dubs whose teacher revoked consent are never shown.
Classes without dubs, and every page while the setting is off, are unchanged.
The perek page is cached by the CDN, so a newly published dub shows once the
page's cache expires.
