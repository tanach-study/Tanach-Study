# Playlists: your own podcast (spec 58, J8)

**Off by default:** `PLAYLISTS_ENABLED` (needs the CloudFront no-cache behaviour
for `/feeds/podcast/playlist/*` first, D-13).

- Models `Playlist` and `PlaylistItem` in `tssite/progress` (spec 55's fields,
  plus `PlaylistItem.added_at`), migration `0061_release_9_playlists`. Deleted
  with the user.
- `/accounts/playlists/` (make one), `/accounts/playlists/<id>/` (find and add
  classes, ↑ ↓ ✕ buttons, settings, feed link, new link, delete),
  `/accounts/playlists/<id>/reorder/` (JSON, drag and drop from playlist.js).
- Pacing: N classes a learning day from a start date; שבת and the holidays the
  schedules skip release nothing (owner's calendar); "today" is the owner's time
  zone. Unpaced: everything at once.
- Feed `/feeds/podcast/playlist/<token>`: iTunes RSS, `private, no-store`,
  wrong/replaced token or inactive owner → 404, GUID
  `urn:tanachstudy:playlist-item:<recording>` (stable), titles "Shofetim 3 ·
  Teacher (שופטים ג׳)", only playable audio.
- Not built here: "Add to playlist" buttons on library rows (spec 28); the
  playlist page's search covers adding for now.
