# Car screens (spec 78)

Source for CarPlay and Android Auto, kept outside the generated `ios/` and
`android/` folders (which `npx cap add` creates; see ../README.md). Nothing here
is built, signed or published until decision **D-19** (store accounts) and the
CarPlay audio entitlement, which only the Apple developer account owner can
request.

Both read `GET /accounts/car/browse/` (on when `CAR_ENABLED=1`) with the signed-in
web view's cookies:

```json
{"today": {"title": "Today", "items": [{"id": "12", "title": "Yehoshua 3", "subtitle": "R. ...", "url": "https://cdn...", "offset_ms": 0}]},
 "continue": {"title": "Continue", "items": [...]},
 "playlists": {"title": "My playlists", "lists": [{"id": "playlist-3", "title": "Shmuel on the way to work", "items": [...]}]}}
```

`playlists` is there only when `PLAYLISTS_ENABLED=1` (spec 58). Each list holds the
items its private podcast shows now (a paced playlist releases them day by day).

On Shabbat and yom tov "Today" is titled "Review (Shabbat)" and holds the last
learning day's perakim. Lists stay short and text-free, as the platforms require.

## Android Auto

1. `npx cap add android`, then copy `android/src/main/...` into
   `android/app/src/main/` (the service goes to `com/tanachstudy/app/car/`).
2. Merge `android/AndroidManifest.snippet.xml` and add the Media3 dependencies.
3. Test in the Desktop Head Unit (DHU); take screenshots for the PR.

## CarPlay

1. `npx cap add ios`, add `ios/App/CarPlaySceneDelegate.swift` to the App target.
2. Merge `ios/Info.plist.snippet.xml`; add the `com.apple.developer.carplay-audio`
   entitlement once Apple grants it.
3. Test in Xcode's CarPlay simulator (I/O > External Displays > CarPlay).

Not tested here: there is no Android SDK or Xcode on the build machine.
