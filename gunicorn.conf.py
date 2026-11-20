# Loaded by gunicorn from the working directory (/app in the image).
import gunicorn

# gunicorn answers "Server: gunicorn"; send a name that says nothing about the
# software instead (OWASP HTTP Headers Cheat Sheet: remove it or use a
# non-informative value). CloudFront passes it on.
gunicorn.SERVER = "webserver"
