"""How a paid dedication is paid for (spec 59; decision D-28).

The site never takes a card itself. A provider turns a pending sponsorship into
the address the sponsor goes to next, and a reference staff can match against
the payment report. Staff confirm the payment and approve the text in the
admin; nothing shows until they do.

- `FakeProvider` (the default, and the one the tests use) takes no money and
  calls nothing: the sponsor sees "we'll be in touch about the gift".
- `DonorboxProvider` sends the sponsor to the Donorbox campaign page already on
  /donate/, with the reference in the address. It makes no call from the server.

A real card integration would be another provider here, used only once Jesse
approves the prices and the flow (D-28) and its keys are set.
"""

import secrets
import urllib.parse
from dataclasses import dataclass
from typing import Protocol

from django.conf import settings

from tssite.content.models import Dedication


@dataclass(frozen=True)
class Checkout:
    reference: str
    # Where the sponsor goes next; "" means stay on our thank-you page
    url: str
    amount_dollars: int | None


class PaymentProvider(Protocol):
    name: str

    def start(self, dedication: Dedication) -> Checkout: ...


def new_reference() -> str:
    """A short reference to quote on the payment, e.g. TS-DED-7KQ2M9."""
    alphabet = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
    return "TS-DED-" + "".join(secrets.choice(alphabet) for _ in range(6))


def price_for(scope: str) -> int | None:
    """The price of a scope in dollars, or None while D-28 is open."""
    prices: dict[str, int] = settings.DEDICATION_PRICES
    return prices.get(scope)


class FakeProvider:
    """Records the request; takes no money and calls nothing."""

    name = "fake"

    def start(self, dedication: Dedication) -> Checkout:
        return Checkout(new_reference(), "", price_for(dedication.scope))


class DonorboxProvider:
    """Links to the Donorbox campaign with the reference; no server call."""

    name = "donorbox"

    def __init__(self, campaign_url: str) -> None:
        self.campaign_url = campaign_url

    def start(self, dedication: Dedication) -> Checkout:
        reference = new_reference()
        amount = price_for(dedication.scope)
        if not self.campaign_url:
            return Checkout(reference, "", amount)
        query: dict[str, str] = {"comment": reference}
        if amount:
            query["amount"] = str(amount)
        joiner = "&" if "?" in self.campaign_url else "?"
        return Checkout(
            reference,
            f"{self.campaign_url}{joiner}{urllib.parse.urlencode(query)}",
            amount,
        )


def payment_provider() -> PaymentProvider:
    """The provider the settings name (DEDICATION_PAYMENT_PROVIDER)."""
    if settings.DEDICATION_PAYMENT_PROVIDER == "donorbox":
        return DonorboxProvider(settings.DONORBOX_DEDICATION_URL)
    return FakeProvider()
