"""Zoopla alert emails in every layout seen in the mailbox.

The fixtures are real alert emails with tracking links, account links and
personal details removed. Zoopla sends several layouts side by side and has
changed them without notice, so each one is pinned here.
"""

import email
import email.message
import email.policy
import re
from dataclasses import dataclass
from pathlib import Path

import dagster as dg
import pytest

from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.defs.zoopla.alerts import zoopla_alerts_fully_parsed
from zoopla.alert_parser import (
    _declared_count,
    parse_zoopla_alert_email,
    parse_zoopla_alert_html,
)
from zoopla.models import AlertType, ZooplaPropertyAlert

_FIXTURES = Path(__file__).parent / "fixtures"


@dataclass(frozen=True)
class _Layout:
    fixture: str
    alert_type: AlertType
    declared_count: int
    listing_ids: tuple[str, ...]
    first_price_gbp: int
    first_address: str
    first_property_type: str | None
    first_reduction_gbp: int | None = None
    has_agent: bool = True


_LAYOUTS = [
    _Layout(
        fixture="new_listings_card_layout_with_similar",
        alert_type=AlertType.NEW_LISTING,
        declared_count=2,
        listing_ids=("75019769", "75019770"),
        first_price_gbp=265000,
        first_address="Barker House, Dulwich SE21",
        first_property_type="1 bed flat for sale",
    ),
    _Layout(
        fixture="new_listings_card_layout_over_ten",
        alert_type=AlertType.NEW_LISTING,
        declared_count=21,
        listing_ids=(
            "74917125",
            "74934928",
            "74945696",
            "74970090",
            "74917110",
            "74917114",
            "74917115",
            "74917093",
            "74917077",
            "74917078",
        ),
        first_price_gbp=685000,
        first_address="East Hill, London SW18",
        first_property_type="3 bed flat for sale",
    ),
    _Layout(
        fixture="price_reduced_card_layout_with_similar",
        alert_type=AlertType.PRICE_REDUCED,
        declared_count=1,
        listing_ids=("72337250",),
        first_price_gbp=795000,
        first_address="Links Road, London SW17",
        first_property_type="4 bed end terrace for sale",
        first_reduction_gbp=30000,
    ),
    _Layout(
        fixture="new_listings_split_layout_with_similar",
        alert_type=AlertType.NEW_LISTING,
        declared_count=3,
        listing_ids=("75019681", "75019674", "75019665"),
        first_price_gbp=870000,
        first_address="Wimbledon Place, Wimbledon SW19",
        first_property_type="2 bed flat for sale",
    ),
    _Layout(
        fixture="price_reduced_split_layout_with_similar",
        alert_type=AlertType.PRICE_REDUCED,
        declared_count=1,
        listing_ids=("73711163",),
        first_price_gbp=600000,
        first_address="Winchester Road, London NW3",
        first_property_type="2 bed flat for sale",
        first_reduction_gbp=100000,
    ),
    _Layout(
        fixture="weekly_update",
        alert_type=AlertType.NEW_LISTING,
        declared_count=5,
        listing_ids=("74984559", "74984560", "74984532", "74984405", "74984390"),
        first_price_gbp=290000,
        first_address="Thread Street, Wallington SM6",
        first_property_type=None,
        has_agent=False,
    ),
]

_layouts = pytest.mark.parametrize("layout", _LAYOUTS, ids=lambda x: x.fixture)


def _raw(layout: _Layout) -> bytes:
    return (_FIXTURES / f"{layout.fixture}.eml").read_bytes()


def _html(raw: bytes) -> str:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    return message.get_content()


def _email(subject: str, html: str) -> bytes:
    message = email.message.EmailMessage(policy=email.policy.default)
    message["Message-ID"] = "<test@example.com>"
    message["Subject"] = subject
    message["Date"] = "Sat, 19 Dec 2026 12:00:00 +0000"
    message.set_content(html, subtype="html")
    return message.as_bytes()


@_layouts
def test_every_reported_listing_is_parsed_in_order(layout: _Layout) -> None:
    # Given  a real alert email in one of Zoopla's layouts
    # When   it is parsed
    alert = parse_zoopla_alert_email(_raw(layout))

    # Then   exactly the listings the email reports come back, in order
    assert tuple(p.listing_id for p in alert.properties) == layout.listing_ids
    assert alert.alert_type == layout.alert_type


@_layouts
def test_parsed_alert_reports_no_missing_listings(layout: _Layout) -> None:
    # Given  a real alert email
    # When   it is parsed
    alert = parse_zoopla_alert_email(_raw(layout))

    # Then   the count it announces is captured and nothing is missing
    assert alert.declared_count == layout.declared_count
    assert alert.linked_listing_count >= len(layout.listing_ids)
    assert alert.missing_count == 0


@_layouts
def test_first_listing_fields(layout: _Layout) -> None:
    # Given  a real alert email
    # When   it is parsed
    first = parse_zoopla_alert_email(_raw(layout)).properties[0]

    # Then   the first listing carries its price, address and type
    assert first.price_gbp == layout.first_price_gbp
    assert first.address == layout.first_address
    assert first.property_type == layout.first_property_type
    assert first.reduction_gbp == layout.first_reduction_gbp


@_layouts
def test_every_listing_has_the_fields_the_pipeline_uses(layout: _Layout) -> None:
    # Given  a real alert email
    # When   it is parsed
    properties = parse_zoopla_alert_email(_raw(layout)).properties

    # Then   every listing has a clean URL, a price, an address and an image
    for prop in properties:
        assert re.fullmatch(
            rf"https://www\.zoopla\.co\.uk/(for-sale|new-homes)/details/{prop.listing_id}/+",
            prop.url,
        )
        assert prop.price_gbp is not None
        assert prop.address
        assert prop.image_url
        assert (prop.agent_logo_url is not None) == layout.has_agent
        assert (prop.agent_phone is not None) == layout.has_agent


@pytest.mark.parametrize(
    "fixture",
    [
        "new_listings_card_layout_with_similar",
        "new_listings_split_layout_with_similar",
    ],
)
def test_similar_properties_are_not_part_of_the_alert(fixture: str) -> None:
    # Given  an email with a "Similar properties nearby" section
    html = _html((_FIXTURES / f"{fixture}.eml").read_bytes())
    linked = set(re.findall(r"/details/(\d+)/", html))

    # When   it is parsed
    parsed = {p.listing_id for p in parse_zoopla_alert_html(html)}

    # Then   the suggestions are linked in the email but left out of the result
    assert parsed < linked
    assert len(linked - parsed) == 3


@_layouts
def test_parsing_survives_a_restyle(layout: _Layout) -> None:
    # Given  an alert email with every style and class attribute removed, as if
    #        Zoopla had restyled it
    html = re.sub(r'\s(?:style|class)="[^"]*"', "", _html(_raw(layout)))

    # When   it is parsed
    properties = parse_zoopla_alert_html(html)

    # Then   the same listings are still found
    assert tuple(p.listing_id for p in properties) == layout.listing_ids


def test_missing_count_when_fewer_listings_parse_than_the_subject_reports() -> None:
    # Given  an email announcing three listings that links only one
    html = '<a href="https://www.zoopla.co.uk/for-sale/details/1/">£1</a>'
    raw = _email("New listings: 3 new properties for sale in London", html)

    # When   it is parsed
    alert = parse_zoopla_alert_email(raw)

    # Then   two listings are reported missing
    assert len(alert.properties) == 1
    assert alert.missing_count == 2


def test_missing_count_caps_the_reported_number_at_ten() -> None:
    # Given  an email announcing 24 listings; Zoopla shows at most ten
    links = "".join(
        f'<p><a href="https://www.zoopla.co.uk/for-sale/details/{i}/">£{i}</a></p>'
        for i in range(1, 11)
    )
    raw = _email("New listings: 24 new properties for sale in London", links)

    # When   it is parsed
    alert = parse_zoopla_alert_email(raw)

    # Then   nothing is reported missing
    assert alert.missing_count == 0


def _alert(declared: int, parsed: int) -> ZooplaPropertyAlert:
    links = "".join(
        f'<p><a href="https://www.zoopla.co.uk/for-sale/details/{i}/">£{i}</a></p>'
        for i in range(1, parsed + 1)
    )
    subject = f"New listings: {declared} new properties for sale in London"
    return parse_zoopla_alert_email(_email(subject, links))


def _run_check(alerts: list[ZooplaPropertyAlert], tmp_path: Path) -> object:
    # No recipients are configured, so a failing check cannot send anything.
    return zoopla_alerts_fully_parsed(
        dg.build_asset_check_context(),
        cache=CacheResource(data_dir=str(tmp_path)),
        smtp=SmtpResource(
            host="smtp.example.com",
            username="user",
            password="pass",
            from_address="flathunt@example.com",
            to_addresses=[],
        ),
        zoopla_property_alerts=alerts,
    )


def test_check_passes_when_every_alert_is_fully_parsed(tmp_path: Path) -> None:
    # Given  alerts whose listings all parsed
    # When   the check runs
    result = _run_check([_alert(2, 2), _alert(1, 1)], tmp_path)

    # Then   it passes
    assert isinstance(result, dg.AssetCheckResult)
    assert result.passed


def test_check_fails_when_an_alert_lost_listings(tmp_path: Path) -> None:
    # Given  one alert that reports four listings but parsed none
    # When   the check runs
    result = _run_check([_alert(2, 2), _alert(4, 0)], tmp_path)

    # Then   it fails and says how much was lost
    assert isinstance(result, dg.AssetCheckResult)
    assert not result.passed
    assert result.metadata["incomplete_alert_count"].value == 1
    assert result.metadata["missing_property_count"].value == 4


def test_declared_count_ignores_other_numbers_in_the_subject() -> None:
    subject = "New listings: 3 new properties for sale in SW11 2 bed flats"
    assert _declared_count(subject, "") == 3
    assert _declared_count("2 bed flats in SW11", "") is None
    headline = "<h1>12 new  listings have come to market</h1>"
    assert _declared_count("Weekly", headline) == 12
