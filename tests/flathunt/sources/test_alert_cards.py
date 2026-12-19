"""A listing that several alert emails announce is handled once."""

from dataclasses import dataclass

from flathunt.sources.alert_cards import unique_cards


@dataclass(frozen=True)
class _Card:
    listing_id: str
    price_gbp: int = 0


@dataclass(frozen=True)
class _Alert:
    properties: list[_Card]


def test_unique_cards_keeps_the_first_card_of_each_listing() -> None:
    first, other, repeat = _Card("1"), _Card("2"), _Card("1", price_gbp=1)

    assert unique_cards([_Alert([first, other]), _Alert([repeat])]) == {
        "1": first,
        "2": other,
    }
