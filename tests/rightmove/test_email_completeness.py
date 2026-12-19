"""How the Rightmove alert parser reports listings it failed to return."""

import email.message
import email.policy
from pathlib import Path

from rightmove.email_parser import (
    linked_rightmove_listing_ids,
    parse_rightmove_alert_email,
)

_FIXTURE = next((Path(__file__).parent / "fixtures").glob("*.eml"))


def _card(listing_id: int) -> str:
    return f"""\
<td class="sm-px-0 sm-w-full sm-inline-block" style="width: 50%;" valign="top">
  <table>
    <tr><td><a href="https://www.rightmove.co.uk/properties/{listing_id}?utm_content=image">
      <img alt="image" src="https://media.example.com/{listing_id}.jpeg"/></a></td></tr>
    <tr><td><div><div>£300,000</div><div>Guide Price</div></div></td></tr>
    <tr><td><a href="https://www.rightmove.co.uk/properties/{listing_id}?utm_content=text">
      2 bedroom flat for sale</a></td></tr>
    <tr><td>Test Street, London, E1</td></tr>
    <tr><td>Marketed by Test Agent, London</td></tr>
  </table>
</td>"""


def _restyled_card(listing_id: int) -> str:
    """A listing in markup the parser does not recognise as a card."""
    return (
        f'<div class="listing"><a href="https://www.rightmove.co.uk/properties/'
        f'{listing_id}?utm_content=image">2 bedroom flat for sale</a></div>'
    )


def _email(subject: str, body: str) -> bytes:
    msg = email.message.MIMEPart(policy=email.policy.default)
    msg["Message-ID"] = "<test-rightmove@example.com>"
    msg["Subject"] = subject
    msg["Date"] = "Sun, 26 Apr 2026 13:04:00 +0000"
    msg.set_content(f"<table><tbody><tr>{body}</tr></tbody></table>", subtype="html")
    return msg.as_bytes()


def test_real_email_reports_nothing_missing() -> None:
    # Given  a real alert announcing 15 listings, of which Rightmove shows 14
    # When   it is parsed
    alert = parse_rightmove_alert_email(_FIXTURE.read_bytes())

    # Then   every linked listing was returned, so nothing is missing
    assert alert.declared_count == 15
    assert len(alert.linked_listing_ids) == 14
    assert len(alert.properties) == 14
    assert alert.missing_count == 0


def test_linked_listing_ids_are_distinct_and_ordered() -> None:
    html = _card(222) + _card(111) + _card(222)

    assert linked_rightmove_listing_ids(html) == ["222", "111"]


def test_linked_listing_ids_ignore_other_rightmove_links() -> None:
    html = (
        '<a href="https://www.rightmove.co.uk/property-for-sale/find.html">Search</a>'
        '<a href="https://www.rightmove.co.uk/user/alerts">Manage alerts</a>'
    )

    assert linked_rightmove_listing_ids(html) == []


def test_restyled_cards_are_reported_missing() -> None:
    # Given  an email where two of three listings use markup the parser misses
    body = _card(1) + _restyled_card(2) + _restyled_card(3)
    raw = _email("We've found you 3 properties in London", body)

    # When   it is parsed
    alert = parse_rightmove_alert_email(raw)

    # Then   the two unparsed listings are counted as missing
    assert [p.listing_id for p in alert.properties] == ["1"]
    assert alert.missing_count == 2


def test_fully_restyled_email_is_reported_missing() -> None:
    # Given  an email whose every listing uses unrecognised markup
    raw = _email(
        "We've found you 2 properties in London",
        _restyled_card(1) + _restyled_card(2),
    )

    # When   it is parsed
    alert = parse_rightmove_alert_email(raw)

    # Then   nothing parsed and both listings are missing
    assert alert.properties == []
    assert alert.missing_count == 2


def test_announced_listings_with_no_recognisable_links_are_reported() -> None:
    # Given  an email announcing listings whose links no longer look like
    #        Rightmove listing URLs at all
    body = '<td><a href="https://www.rightmove.co.uk/homes/abc123">A flat</a></td>'
    raw = _email("We've found you 4 properties in London", body)

    # When   it is parsed
    alert = parse_rightmove_alert_email(raw)

    # Then   it is still flagged, on the strength of the subject alone
    assert alert.linked_listing_ids == []
    assert alert.declared_count == 4
    assert alert.missing_count == 1


def test_email_announcing_nothing_and_linking_nothing_is_complete() -> None:
    # Given  an email from the alerts address that is not a listing alert
    raw = _email("Your saved search has been updated", "<td>Nothing to see.</td>")

    # When   it is parsed
    alert = parse_rightmove_alert_email(raw)

    # Then   it is not treated as a parsing failure
    assert alert.declared_count is None
    assert alert.missing_count == 0


def test_single_new_property_subject_is_counted() -> None:
    raw = _email("1 new property matches your search", _card(1))

    alert = parse_rightmove_alert_email(raw)

    assert alert.declared_count == 1
    assert alert.missing_count == 0
