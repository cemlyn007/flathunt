"""Parse Zoopla property-alert emails."""

import email
import email.policy
import email.utils
import re
from datetime import UTC

from bs4 import BeautifulSoup, Tag

from zoopla.listing_id import LISTING_ID, extract_listing_id
from zoopla.models import AlertType, ZooplaProperty, ZooplaPropertyAlert

__all__ = [
    "count_zoopla_alert_listing_ids",
    "parse_zoopla_alert_email",
    "parse_zoopla_alert_html",
]

_LISTING_URL = re.compile(r"zoopla\.co\.uk/(?:for-sale|new-homes)/details/\d+")
_PRICE_AMOUNT = re.compile(r"£([\d,]+)")
_AGENT_LOGO = re.compile(r"agent_logo")
_PHONE_HREF = re.compile(r"^tel:")
_PROPERTY_TYPE = re.compile(r"\b(?:for sale|to rent)\b")
_REDUCED = "Reduced by"
# The announced count, as in "3 new properties" or "12 new listings"; anchored
# so a postcode or bedroom count elsewhere in the subject is not mistaken for it.
_COUNT = re.compile(r"(\d+)\s+(?:new\s+)?(?:propert|listing)", re.IGNORECASE)
_SIMILAR_HEADING = re.compile(r"^\s*similar properties", re.IGNORECASE)
_HEADING_TAGS = ("h1", "h2", "h3", "h4", "p")


def _parse_price(text: str) -> int | None:
    match = _PRICE_AMOUNT.search(text)
    if match:
        return int(match.group(1).replace(",", ""))
    return None


def _href(tag: Tag) -> str:
    value = tag.get("href")
    return value if isinstance(value, str) else ""


def _src(tag: Tag | None) -> str | None:
    value = tag.get("src") if tag is not None else None
    return value if isinstance(value, str) else None


def _listing_links(node: Tag) -> list[Tag]:
    return [a for a in node.find_all("a", href=_LISTING_URL) if isinstance(a, Tag)]


def _similar_listing_ids(soup: BeautifulSoup) -> set[str]:
    """IDs of listings shown under a "Similar properties nearby" heading.

    Those are Zoopla's suggestions, not matches for the saved search, so they
    are not part of the alert.  A listing that is also a genuine match appears
    before the heading too and is kept.
    """
    heading = next(
        (
            tag
            for tag in soup.find_all(_HEADING_TAGS)
            if _SIMILAR_HEADING.match(tag.get_text())
        ),
        None,
    )
    if heading is None:
        return set()
    after = {
        extract_listing_id(_href(a))
        for a in heading.find_all_next("a", href=_LISTING_URL)
        if isinstance(a, Tag)
    }
    before = {
        extract_listing_id(_href(a))
        for a in heading.find_all_previous("a", href=_LISTING_URL)
        if isinstance(a, Tag)
    }
    return {i for i in after - before if i is not None}


def _card_for(link: Tag, listing_id: str) -> Tag:
    """The largest element around ``link`` that mentions only this listing.

    Zoopla restyles its alert emails without notice, so cards are located from
    the listing links they must contain rather than from their markup.
    """
    card = link
    for parent in link.parents:
        ids = {extract_listing_id(_href(a)) for a in _listing_links(parent)}
        if ids != {listing_id}:
            break
        card = parent
    return card


def _parse_card(card: Tag, link: Tag, listing_id: str) -> ZooplaProperty:
    texts = [t for t in card.stripped_strings if t]

    price_text = next((t for t in texts if "£" in t and _REDUCED not in t), "")
    reduction_text = next((t for t in texts if _REDUCED in t), None)

    property_type: str | None = None
    address: str | None = None
    type_index = next(
        (i for i, t in enumerate(texts) if _PROPERTY_TYPE.search(t)), None
    )
    if type_index is not None:
        property_type = texts[type_index]
        if type_index + 1 < len(texts):
            address = texts[type_index + 1]
    else:
        # Digest cards carry no "… for sale" line: the address is the last
        # linked text, after the price and the bedroom count.
        linked = [
            text
            for a in _listing_links(card)
            if (text := a.get_text(strip=True)) and "£" not in text
        ]
        if len(linked) > 1:
            address = linked[-1]

    image_link = next((a for a in _listing_links(card) if a.find("img")), None)
    image = image_link.find("img") if image_link is not None else None

    # The agent row sits inside the card in newer templates and in the table row
    # after it in older ones.
    scopes: list[Tag] = [card]
    row = card if card.name == "tr" else card.find_parent("tr")
    next_row = row.find_next_sibling("tr") if row is not None else None
    if isinstance(next_row, Tag) and not _listing_links(next_row):
        scopes.append(next_row)

    agent_logo_url: str | None = None
    agent_phone: str | None = None
    for scope in scopes:
        if agent_logo_url is None:
            logo = scope.find("img", src=_AGENT_LOGO)
            agent_logo_url = _src(logo if isinstance(logo, Tag) else None)
        if agent_phone is None:
            phone = scope.find("a", href=_PHONE_HREF)
            if isinstance(phone, Tag):
                agent_phone = _href(phone)[len("tel:") :].strip() or None

    return ZooplaProperty(
        listing_id=listing_id,
        url=_href(link).split("?")[0],
        image_url=_src(image if isinstance(image, Tag) else None),
        price_gbp=_parse_price(price_text),
        price_text=price_text,
        reduction_gbp=_parse_price(reduction_text) if reduction_text else None,
        reduction_text=reduction_text,
        property_type=property_type,
        address=address,
        agent_logo_url=agent_logo_url,
        agent_phone=agent_phone,
    )


def parse_zoopla_alert_html(html: str) -> list[ZooplaProperty]:
    """Parse every listing a Zoopla alert email reports, in document order.

    Listings under a "Similar properties nearby" heading are left out.
    """
    soup = BeautifulSoup(html, "html.parser")
    similar = _similar_listing_ids(soup)

    properties: list[ZooplaProperty] = []
    seen: set[str] = set()
    for link in _listing_links(soup):
        listing_id = extract_listing_id(_href(link))
        if listing_id is None or listing_id in seen or listing_id in similar:
            continue
        seen.add(listing_id)
        properties.append(_parse_card(_card_for(link, listing_id), link, listing_id))
    return properties


def _declared_count(subject: str, html: str) -> int | None:
    """How many listings the email announces, from its subject or headline."""
    match = _COUNT.search(subject)
    if match is None:
        headline = BeautifulSoup(html, "html.parser").find("h1")
        match = _COUNT.search(headline.get_text()) if headline else None
    return int(match.group(1)) if match else None


def count_zoopla_alert_listing_ids(html: str) -> int:
    """Count distinct listing IDs linked anywhere in an alert email.

    Deliberately independent of the HTML structure, so it keeps working when
    the parser does not: a non-zero count beside zero parsed properties means
    the email layout has changed.
    """
    return len(set(LISTING_ID.findall(html)))


def parse_zoopla_alert_email(raw_bytes: bytes) -> ZooplaPropertyAlert:
    msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)

    message_id: str | None = msg.get("Message-ID")
    if not message_id:
        raise ValueError("Email is missing Message-ID header")

    subject: str | None = msg.get("Subject")
    if not subject:
        raise ValueError("Email is missing Subject header")

    date_str: str | None = msg.get("Date")
    if date_str:
        received_at = email.utils.parsedate_to_datetime(date_str)
        if received_at.tzinfo is None:
            received_at = received_at.replace(tzinfo=UTC)
        else:
            received_at = received_at.astimezone(UTC)
    else:
        raise ValueError("Email is missing Date header")

    alert_type = (
        AlertType.PRICE_REDUCED if "Price reduced" in subject else AlertType.NEW_LISTING
    )

    html_content: str | None = None
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            html_content = part.get_content()
            break

    if html_content is None:
        raise ValueError("No HTML part found in email")

    properties = parse_zoopla_alert_html(html_content)

    return ZooplaPropertyAlert(
        message_id=message_id.strip(),
        subject=subject,
        received_at=received_at,
        alert_type=alert_type,
        properties=properties,
        declared_count=_declared_count(subject, html_content),
        linked_listing_count=count_zoopla_alert_listing_ids(html_content),
    )
