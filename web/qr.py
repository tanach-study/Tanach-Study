"""QR codes for the printed packets (N2, J4b): an inline SVG of an address.

Drawn in black on white with a four-module quiet zone, so a phone camera reads
it from paper. The address is the only thing in the code, so it carries no
Name of God and needs no `print_safe`. Made with `segno` (pure Python, no
network), at error level M so a smudge or a fold still scans.
"""

import segno
from django.utils.safestring import SafeString, mark_safe


def qr_svg(address: str, label: str) -> SafeString:
    """The SVG of `address`; `label` is its accessible name ("QR code: Ruth 1")."""
    code = segno.make(address, error="m", micro=False)
    svg = code.svg_inline(
        scale=1,
        border=4,
        dark="#000",
        light="#fff",
        title=label,
        omitsize=True,
        svgclass="qr",
        lineclass="qr-dark",
    )
    # segno writes only the matrix and the label (escaped by it); a screen
    # reader should announce the picture by that label
    return mark_safe(svg.replace("<svg ", '<svg role="img" ', 1))
