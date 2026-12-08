"""The image library behind the "See it" panel.

Every picture is stored with its licence, author, source link and credit line,
and is linked to the pesukim it illustrates (`ImageUse`). Nothing shows on the
public site until a person has approved it, and a sensitive picture (idols,
the Mikdash and its vessels, violence, AI images ...) only after a member of the
"Image reviewers" group has. The files themselves live on the CDN under
`assets/images/` (never in the repo or the Docker image); the database holds the
key. Other packages use this one through `tssite.images.api`.
"""
