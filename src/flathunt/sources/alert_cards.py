"""The listings of a batch of alert emails, whichever site sent them."""

from collections.abc import Iterable, Sequence
from typing import Protocol

__all__ = ["unique_cards"]


class _Card(Protocol):
    @property
    def listing_id(self) -> str: ...


class _Alert[C: _Card](Protocol):
    @property
    def properties(self) -> Sequence[C]: ...


def unique_cards[C: _Card](alerts: Iterable[_Alert[C]]) -> dict[str, C]:
    """Return the cards of the alert emails by listing ID, the first of each."""
    cards: dict[str, C] = {}
    for alert in alerts:
        for card in alert.properties:
            cards.setdefault(card.listing_id, card)
    return cards
