"""Detail-page fill-rate checks for Zoopla and Rightmove."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import dagster as dg
import pytest

import rightmove.models
from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.defs.rightmove_email.property_details import rightmove_details_filled
from flathunt.defs.zoopla.enriched import zoopla_details_filled
from rightmove.email_models import RightmoveProperty, RightmovePropertyAlert
from tests.rightmove.payloads import living_costs
from zoopla.models import (
    AlertType,
    ZooplaListingDetail,
    ZooplaListingFetchResult,
    ZooplaProperty,
    ZooplaPropertyAlert,
)

_RECEIVED = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def cache(tmp_path: Path) -> CacheResource:
    return CacheResource(data_dir=str(tmp_path))


@pytest.fixture
def smtp() -> SmtpResource:
    return SmtpResource(
        host="smtp.example.com",
        username="user",
        password="pass",
        from_address="flathunt@example.com",
        to_addresses=["owner@example.com"],
    )


# ---------------------------------------------------------------------------
# Zoopla
# ---------------------------------------------------------------------------


def _zoopla_alert(listing_ids: list[str]) -> ZooplaPropertyAlert:
    return ZooplaPropertyAlert(
        message_id="<alert@example.com>",
        subject="New listings",
        received_at=_RECEIVED,
        alert_type=AlertType.NEW_LISTING,
        properties=[
            ZooplaProperty(
                listing_id=listing_id,
                url=f"https://www.zoopla.co.uk/for-sale/details/{listing_id}/",
                image_url=None,
                price_gbp=500_000,
                price_text="£500,000",
                reduction_gbp=None,
                reduction_text=None,
                property_type="2 bed flat for sale",
                address="1 Test Street, London",
                agent_logo_url=None,
                agent_phone=None,
            )
            for listing_id in listing_ids
        ],
    )


def _zoopla_detail(listing_id: str, **overrides: Any) -> ZooplaListingDetail:
    fields: dict[str, Any] = {
        "listing_id": listing_id,
        "url": f"https://www.zoopla.co.uk/for-sale/details/{listing_id}/",
        "price_gbp": 500_000,
        "price_qualifier": None,
        "address": "1 Test Street, London",
        "property_type": "flat",
        "bedrooms": 2,
        "bathrooms": 1,
        "receptions": 1,
        "floor_area_sqft": 800,
        "tenure": "leasehold",
        "service_charge": None,
        "council_tax_band": "C",
        "ground_rent": None,
        "ground_rent_review_date": None,
        "chain_free": None,
        "listing_condition": None,
        "description": "A bright flat.",
        "key_features": [],
        "agent_name": None,
        "agent_logo_url": None,
        "image_urls": [],
        "floorplan_urls": ["https://media.zoopla.co.uk/plan.png"],
        "date_posted": None,
        "latitude": 51.5,
        "longitude": -0.1,
    }
    fields.update(overrides)
    return ZooplaListingDetail(**fields)


_IDS = [str(i) for i in range(1, 11)]


# ---------------------------------------------------------------------------
# Rightmove
# ---------------------------------------------------------------------------


def _rightmove_alert(
    listing_ids: list[str], **card_overrides: Any
) -> RightmovePropertyAlert:
    cards: list[RightmoveProperty] = []
    for listing_id in listing_ids:
        fields: dict[str, Any] = {
            "listing_id": listing_id,
            "url": f"https://www.rightmove.co.uk/properties/{listing_id}",
            "image_url": None,
            "price_gbp": 500_000,
            "price_text": "£500,000",
            "price_qualifier": None,
            "is_reduced": False,
            "property_type": "2 bedroom flat for sale",
            "address": "1 Test Street, London",
            "marketed_by": None,
            "agent_phone": None,
            "photo_count": None,
            "floorplan_count": None,
        }
        fields.update(card_overrides)
        cards.append(RightmoveProperty(**fields))
    return RightmovePropertyAlert(
        message_id="<alert@example.com>",
        subject="New properties",
        received_at=_RECEIVED,
        properties=cards,
    )


def _rightmove_result(
    listing_id: str, *, without: tuple[str, ...] = ()
) -> rightmove.models.PropertyDetailsFetchResult:
    payload: dict[str, Any] = {
        "id": listing_id,
        "livingCosts": living_costs(),
        "location": {"latitude": 51.5, "longitude": -0.1},
        "bedrooms": 2,
        "text": {"description": "A bright flat."},
        "floorplans": [{"url": "https://media.rightmove.co.uk/plan.png"}],
    }
    for key in without:
        del payload[key]
    return rightmove.models.PropertyDetailsFetchResult(
        details=rightmove.models.PropertyDetails.model_validate(payload)
    )


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Outcome:
    passed: bool
    counts: dict[str, Any]
    owner_email: str | None


# Runs a site's check on ten listings. ``lost`` is a field none of the pages
# has, ``unread`` the listings whose page could not be read, and ``delisted`` those
# the site confirmed to be gone.
type Check = Callable[..., Outcome]


def _zoopla_check(
    cache: CacheResource,
    smtp: SmtpResource,
    *,
    lost: str | None = None,
    unread: Sequence[str] = (),
    delisted: Sequence[str] = (),
) -> Outcome:
    without: dict[str | None, dict[str, Any]] = {
        None: {},
        "address": {"address": None},
        "price": {"price_gbp": None},
        "coordinates": {"latitude": None, "longitude": None},
        "bedrooms": {"bedrooms": None},
        "description": {"description": ""},
        "floorplans": {"floorplan_urls": []},
    }
    with patch("flathunt.defs.guards.send_email") as send:
        result = zoopla_details_filled(
            dg.build_asset_check_context(),
            cache=cache,
            smtp=smtp,
            zoopla_enriched_properties={
                i: ZooplaListingFetchResult(is_delisted=i in delisted)
                if i in unread or i in delisted
                else ZooplaListingFetchResult(detail=_zoopla_detail(i, **without[lost]))
                for i in _IDS
            },
            zoopla_property_alerts=[_zoopla_alert(_IDS)],
        )
    return _outcome(result, send)


def _rightmove_check(
    cache: CacheResource,
    smtp: SmtpResource,
    *,
    lost: str | None = None,
    unread: Sequence[str] = (),
    delisted: Sequence[str] = (),
) -> Outcome:
    on_card: dict[str | None, dict[str, Any]] = {
        "address": {"address": None},
        "price": {"price_gbp": None},
    }
    on_page: dict[str | None, tuple[str, ...]] = {
        "coordinates": ("location",),
        "bedrooms": ("bedrooms",),
        "description": ("text",),
        "floorplans": ("floorplans",),
    }
    with patch("flathunt.defs.guards.send_email") as send:
        result = rightmove_details_filled(
            dg.build_asset_check_context(),
            cache=cache,
            smtp=smtp,
            rightmove_email_property_details={
                i: rightmove.models.PropertyDetailsFetchResult(
                    is_delisted=i in delisted
                )
                if i in unread or i in delisted
                else _rightmove_result(i, without=on_page.get(lost, ()))
                for i in _IDS
            },
            rightmove_property_alerts=[_rightmove_alert(_IDS, **on_card.get(lost, {}))],
        )
    return _outcome(result, send)


def _outcome(result: object, send: MagicMock) -> Outcome:
    assert isinstance(result, dg.AssetCheckResult)
    return Outcome(
        passed=result.passed,
        counts={k: v.value for k, v in result.metadata.items()},
        owner_email=" ".join(send.call_args.args[1:3]) if send.called else None,
    )


both_sites = pytest.mark.parametrize(
    ("check", "name"),
    [
        pytest.param(_zoopla_check, "zoopla_details_filled", id="zoopla"),
        pytest.param(_rightmove_check, "rightmove_details_filled", id="rightmove"),
    ],
)


@both_sites
def test_fully_read_batch_passes_quietly(
    check: Check, name: str, cache: CacheResource, smtp: SmtpResource
) -> None:
    outcome = check(cache, smtp)

    assert outcome.passed, name
    assert outcome.owner_email is None
    assert outcome.counts["attempted_count"] == 10
    assert outcome.counts["parsed_count"] == 10


@both_sites
@pytest.mark.parametrize(
    "field",
    ["address", "price", "coordinates", "bedrooms", "description", "floorplans"],
)
def test_field_lost_on_every_page_fails_and_emails_the_owner(
    check: Check, name: str, field: str, cache: CacheResource, smtp: SmtpResource
) -> None:
    outcome = check(cache, smtp, lost=field)

    assert not outcome.passed
    assert outcome.counts[f"missing_{field}_count"] == 10
    assert outcome.owner_email is not None
    assert name in outcome.owner_email
    assert f"10 of 10 parsed listings have no {field}" in outcome.owner_email


@both_sites
def test_unread_pages_fail_the_check_but_are_not_measured(
    check: Check, name: str, cache: CacheResource, smtp: SmtpResource
) -> None:
    outcome = check(cache, smtp, unread=_IDS[:6])

    assert not outcome.passed
    assert outcome.counts["failed_count"] == 6
    assert {v for k, v in outcome.counts.items() if k.startswith("missing_")} == {0}
    assert outcome.owner_email is not None
    assert name in outcome.owner_email
    assert "6 of 10 detail pages could not be fetched or parsed" in outcome.owner_email


@both_sites
def test_one_unread_page_passes(
    check: Check, name: str, cache: CacheResource, smtp: SmtpResource
) -> None:
    outcome = check(cache, smtp, unread=_IDS[:1])

    assert outcome.passed, name
    assert outcome.counts["failed_count"] == 1


@both_sites
def test_delisted_listings_are_left_out(
    check: Check, name: str, cache: CacheResource, smtp: SmtpResource
) -> None:
    outcome = check(cache, smtp, delisted=_IDS[:8])

    assert outcome.passed, name
    assert outcome.counts["attempted_count"] == 2
    assert outcome.counts["failed_count"] == 0
