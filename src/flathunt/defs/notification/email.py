import html
import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage

import rightmove
from flathunt.defs.resources import SmtpResource
from flathunt.listings.model import Listing


def _format_size(prop: Listing) -> str:
    if prop.size_sqm is not None:
        return f"{prop.size_sqm:.0f} sqm"
    return "—"


def _format_price(prop: Listing) -> str:
    if prop.price_gbp:
        return f"£{prop.price_gbp:,}"
    return "—"


def _format_max_commute(prop: Listing) -> str:
    durations = [d for d in prop.commute_durations if d is not None]
    if not durations:
        return "—"
    return f"{max(durations)} mins"


def _format_council_tax(prop: Listing) -> str:
    band = prop.council_tax_band or prop.extracted_council_tax_band
    return html.escape(f"Band {band}") if band else "—"


def _format_tenure(prop: Listing) -> str:
    tenure = prop.tenure_type or prop.extracted_tenure_type
    lease = prop.years_remaining_on_lease or prop.extracted_years_remaining_on_lease
    if not tenure:
        return "—"
    label = html.escape(tenure)
    if lease is not None:
        label += f" ({lease:,} yrs)"
    return label


def _unread_page_note(prop: Listing) -> str:
    """Say that the advert page was not read, and which criteria that left open.

    The alert email or search result may have stated some of these facts itself.
    """
    unknown = {
        "size": prop.size_sqm is None,
        "photos": prop.photo_count is None,
        "floor plan": prop.floorplan_count is None,
        "travel time": prop.latitude is None or prop.longitude is None,
    }
    note = "Advert page could not be read."
    if any(unknown.values()):
        unchecked = ", ".join(name for name, missing in unknown.items() if missing)
        note += f" Not checked: {unchecked}."
    return note


def _property_card(prop: Listing, index: int) -> str:
    address = html.escape(prop.display_address)
    price = _format_price(prop)
    beds = str(prop.bedrooms) if prop.bedrooms is not None else "—"
    baths = str(prop.bathrooms) if prop.bathrooms is not None else "—"
    size = _format_size(prop)
    commute = _format_max_commute(prop)
    council_tax = _format_council_tax(prop)
    tenure = _format_tenure(prop)

    view_button = ""
    if prop.property_url:
        if prop.source == "zoopla":
            url = html.escape(prop.property_url)
            label = "View on Zoopla"
        else:
            url = html.escape(rightmove.api.property_url(prop.property_url))
            label = "View on Rightmove"
        view_button = (
            f'<a href="{url}" style="display: inline-block; margin-top: 16px; '
            f"padding: 10px 20px; background-color: #00aeef; color: #ffffff; "
            f"text-decoration: none; border-radius: 4px; font-weight: bold; "
            f'font-size: 14px;">{label} &rarr;</a>'
        )

    stat_style = (
        "display: inline-block; margin: 4px 8px 4px 0; padding: 4px 10px; "
        "background: #f0f0f0; border-radius: 3px; font-size: 13px; color: #555;"
    )

    stats = "".join(
        f'<span style="{stat_style}">{label}</span>'
        for label in [
            f"&#127968; {beds} bed",
            f"&#128703; {baths} bath",
            f"&#9634; {size}",
            f"&#128651; {commute}",
            f"&#127981; {council_tax}",
            f"&#128196; {tenure}",
        ]
    )

    note = ""
    if not prop.page_read:
        note = (
            '<div style="margin: 8px 0 4px; padding: 8px 12px; background: #fff4e0; '
            "border-left: 3px solid #e09a2b; border-radius: 3px; font-size: 13px; "
            f'color: #6b4a10;">{_unread_page_note(prop)}</div>'
        )

    border_color = "#00aeef" if index % 2 == 0 else "#e05c5c"
    return (
        f'<div style="border: 1px solid #e0e0e0; border-left: 4px solid {border_color}; '
        f"border-radius: 4px; padding: 20px 24px; margin-bottom: 16px; "
        f'background: #ffffff; font-family: sans-serif;">'
        f'<div style="font-size: 18px; font-weight: bold; color: #222; margin-bottom: 4px;">'
        f"{address}</div>"
        f'<div style="font-size: 22px; font-weight: bold; color: #00aeef; margin-bottom: 12px;">'
        f"{price}</div>"
        f'<div style="margin-bottom: 4px;">{stats}</div>'
        f"{note}"
        f"{view_button}"
        f"</div>"
    )


def build_html_email(new_properties: list[Listing]) -> str:
    n = len(new_properties)
    now = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M UTC")
    plural = "y" if n == 1 else "ies"

    cards = "\n".join(_property_card(p, i) for i, p in enumerate(new_properties))

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
<body style="margin: 0; padding: 0; background-color: #f5f5f5; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;">
  <div style="max-width: 640px; margin: 0 auto; padding: 24px 16px;">

    <!-- Header -->
    <div style="background: linear-gradient(135deg, #1a1a4e 0%, #00aeef 100%); border-radius: 8px; padding: 28px 32px; margin-bottom: 24px; color: white;">
      <div style="font-size: 13px; text-transform: uppercase; letter-spacing: 1px; opacity: 0.8; margin-bottom: 8px;">Flathunt Alert</div>
      <div style="font-size: 28px; font-weight: bold; margin-bottom: 4px;">{n} new propert{plural} found</div>
      <div style="font-size: 13px; opacity: 0.7;">{now}</div>
    </div>

    <!-- Property cards -->
    {cards}

    <!-- Footer -->
    <div style="text-align: center; padding: 16px; color: #aaa; font-size: 12px;">
      Sent by Flathunt
    </div>

  </div>
</body>
</html>"""


def send_email(smtp: SmtpResource, subject: str, html_body: str) -> None:
    to = ", ".join(smtp.to_addresses)
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp.from_address
    msg["To"] = to
    msg.set_content("See the HTML version of this email for property details.")
    msg.add_alternative(html_body, subtype="html")
    with smtplib.SMTP(smtp.host, smtp.port) as server:
        server.ehlo()
        server.starttls()
        server.login(smtp.username, smtp.password)
        server.send_message(msg)
