# Connector listing pack (spec 54): DRAFT, nothing submitted

Everything the ChatGPT app directory and the Claude connectors directory ask
for, ready for Jesse to review. **No agent submits anything.** Joey submits
after Jesse's written OK (D-23), once the connector runs in production and the
real Privacy and Terms text is approved (D-35). Each directory's requirements
change: check them on the day of submission.

## Name and descriptions

- **Name:** Tanach Study
- **Short description (EN):** Search Tanach Study's free classes on all of Tanach, Mishna and Daf Yomi, and get today's learning. Every answer links back to the class.
- **Short description (HE):** חפשו בשיעורים החינמיים של Tanach Study על כל התנ״ך, המשנה והדף היומי, וקבלו את הלימוד של היום. כל תשובה מקשרת לשיעור.
- **Long description (EN):** Tanach Study has free audio and video classes on every perek of Tanach, the daily parasha, Mishna and Daf Yomi, with Sephardic teachers first. This connector lets you search the classes by sefer, perek, teacher or topic, hear what a teacher said at the exact minute, find a pasuk from a few Hebrew words, and get today's learning for שניים ליום, the daily parasha, Mishna and Daf Yomi. It is read-only and needs no account.
- **Category:** Education
- **Server URL:** `https://www.tanachstudy.com/mcp` (Streamable HTTP, no auth)
- **Website / how-to:** `https://www.tanachstudy.com/connector/`
- **Privacy policy:** `https://www.tanachstudy.com/privacy/` (needs the connector section below, D-35)
- **Terms:** `https://www.tanachstudy.com/terms/` (same)
- **Support email:** to be chosen by Jesse (the audit found no MX record for info@tanachstudy.com yet)

## Icon

The ת mark on the teal tile (#00748D) from the brand package, already in the
repo: `web/static/web/brand/android-chrome-512x512.png` (512 px),
`android-chrome-192x192.png`, `icon.svg` (vector).

## Test prompts and expected answers

| Prompt | Expected |
|---|---|
| What is today's Tanach Study perek and who teaches it? | Calls `todays_learning` (`shnayim`); names the two perakim and the teacher, with tanachstudy.com links. |
| What is today's daf? (asked on Nov 19, 2026) | `todays_learning` (`daf`): Arachin 2 (ערכין ב), R. Joseph Salem's recording. |
| What's the daily parasha portion on Shabbat? | `todays_learning` (`parasha`) for a Saturday: a rest day, with the reason (שבת) and the next learning day. |
| Find a Tanach Study class on Gideon threshing wheat in a winepress. | `search_recordings`: Shofetim 6 classes, Sephardic teacher first, with links (and the minute once transcripts are reviewed). |
| Where does it say חזק ואמץ? | `find_pasuk`: Devarim 31 and Yehoshua 1 among others, with links. |
| Tell me about Yehoshua chapter 1 on Tanach Study. | `get_perek`: the classes, the summary if published, the text link. |

## Screenshots to take (after it is live)

1. ChatGPT answering the first prompt, showing the tanachstudy.com link.
2. Claude answering the Daf Yomi prompt.
3. The /connector/ page at 1440 px and 390 px.

## Privacy section (DRAFT for D-35, not published)

> **The Tanach Study connector for AI tools.** If you add the Tanach Study
> connector to ChatGPT, Claude or another AI tool, that tool sends our server
> the searches it makes for you (for example a sefer and perek, or words to look
> for). We use them only to answer. We do not receive your name, account or
> conversation, we do not set cookies, and our server logs only which tool was
> used and how long it took. Your conversations with the AI tool are governed by
> that tool's own privacy policy.

### If personal tools are turned on (spec 76, D-23)

> **Connecting your account.** You can connect your Tanach Study account to an
> AI tool. You choose what it may do on the consent screen (see your schedule
> and progress, mark a perek learned, change your daily email). The AI tool
> never receives your email address or password. You can disconnect it at any
> time from Connected apps in your account, and it loses access at once.

## Terms section (DRAFT for D-35, not published)

> **The connector.** The connector lets AI tools search Tanach Study's classes
> and link to them. Our classes remain ours: an AI tool may show short excerpts
> and must credit the teacher and link to the class. We may limit or change the
> connector at any time. AI tools can make mistakes; for the full teaching,
> listen to the class.
