"""Detail-page fill-rate checks for Zoopla and Rightmove."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import dagster as dg
import pytest

import rightmove.models
from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.defs.rightmove_email.property_details import (
    rightmove_details_filled,
    rightmove_fill_report,
)
from flathunt.defs.zoopla.enriched import zoopla_details_filled, zoopla_fill_report
from rightmove.email_models import RightmoveProperty, RightmovePropertyAlert
from tests.rightmove.payloads import living_costs
from zoopla.models import (
    AlertType,
    ZooplaListingDetail,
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
        "date_posted": None,
        "latitude": 51.5,
        "longitude": -0.1,
    }
    fields.update(overrides)
    return ZooplaListingDetail(**fields)


def _unparsed_zoopla(listing_id: str) -> ZooplaListingDetail:
    return _zoopla_detail(
        listing_id,
        address=None,
        latitude=None,
        longitude=None,
        price_gbp=None,
        bedrooms=None,
        description=None,
    )


_IDS = [str(i) for i in range(1, 11)]


class TestZooplaFillReport:
    def test_fully_parsed_batch_passes(self) -> None:
        report = zoopla_fill_report(
            [_zoopla_alert(_IDS)], [_zoopla_detail(i) for i in _IDS]
        )

        assert report.passed
        assert report.attempted == 10
        assert report.failed == 0
        assert set(report.missing.values()) == {0}

    def test_no_listings_passes(self) -> None:
        assert zoopla_fill_report([_zoopla_alert([])], []).passed

    def test_listings_shared_between_alerts_are_counted_once(self) -> None:
        report = zoopla_fill_report(
            [_zoopla_alert(["1", "2"]), _zoopla_alert(["2", "3"])],
            [_zoopla_detail(i) for i in ("1", "2", "3")],
        )

        assert report.attempted == 3

    def test_one_bot_walled_page_in_a_small_batch_passes(self) -> None:
        report = zoopla_fill_report(
            [_zoopla_alert(["1", "2"])], [_zoopla_detail("1"), _unparsed_zoopla("2")]
        )

        assert report.passed
        assert report.failed == 1

    def test_mostly_unparsed_batch_fails(self) -> None:
        # Given  ten listings, six of which came back empty
        details = [_zoopla_detail(i) for i in _IDS[:4]] + [
            _unparsed_zoopla(i) for i in _IDS[4:]
        ]

        # When   the batch is measured
        report = zoopla_fill_report([_zoopla_alert(_IDS)], details)

        # Then   it fails on the unparsed share alone
        assert report.problems == [
            "6 of 10 detail pages could not be fetched or parsed"
        ]

    def test_pages_that_raised_count_as_failed(self) -> None:
        # Given  ten listings, five of which raised and so are absent
        details = [_zoopla_detail(i) for i in _IDS[:5]]

        # When   the batch is measured
        report = zoopla_fill_report([_zoopla_alert(_IDS)], details)

        # Then   the absent ones are counted as failed
        assert report.failed == 5
        assert not report.passed

    @pytest.mark.parametrize(
        ("field", "overrides"),
        [
            ("coordinates", {"latitude": None, "longitude": None}),
            ("price", {"price_gbp": None}),
            ("description", {"description": None}),
            ("description", {"description": ""}),
        ],
    )
    def test_core_field_lost_across_the_batch_fails(
        self, field: str, overrides: dict[str, Any]
    ) -> None:
        # Given  pages that parse but have all lost one core field
        details = [_zoopla_detail(i, **overrides) for i in _IDS]

        # When   the batch is measured
        report = zoopla_fill_report([_zoopla_alert(_IDS)], details)

        # Then   the check names the field
        assert report.problems == [f"10 of 10 parsed listings have no {field}"]

    def test_address_lost_across_the_batch_fails(self) -> None:
        details = [_zoopla_detail(i, address=None) for i in _IDS]

        report = zoopla_fill_report([_zoopla_alert(_IDS)], details)

        assert "10 of 10 parsed listings have no address" in report.problems

    def test_a_few_listings_without_bedrooms_pass(self) -> None:
        # Given  four studios among ten listings
        details = [_zoopla_detail(i, bedrooms=None) for i in _IDS[:4]] + [
            _zoopla_detail(i) for i in _IDS[4:]
        ]

        # When / Then  that is within what real listings look like
        assert zoopla_fill_report([_zoopla_alert(_IDS)], details).passed

    def test_bedrooms_lost_across_the_batch_fails(self) -> None:
        details = [_zoopla_detail(i, bedrooms=None) for i in _IDS]

        report = zoopla_fill_report([_zoopla_alert(_IDS)], details)

        assert report.problems == ["10 of 10 parsed listings have no bedrooms"]


def test_zoopla_check_fails_and_emails_the_owner(
    cache: CacheResource, smtp: SmtpResource
) -> None:
    # Given  a batch whose pages all came back without coordinates
    details = [_zoopla_detail(i, latitude=None, longitude=None) for i in _IDS]

    # When   the check runs
    with patch("flathunt.defs.guards.send_email") as send:
        result = zoopla_details_filled(
            dg.build_asset_check_context(),
            cache=cache,
            smtp=smtp,
            zoopla_enriched_properties=details,
            zoopla_property_alerts=[_zoopla_alert(_IDS)],
        )

    # Then   it fails with the counts, and the owner is told
    assert isinstance(result, dg.AssetCheckResult)
    assert not result.passed
    assert result.metadata["attempted_count"].value == 10
    assert result.metadata["missing_coordinates_count"].value == 10
    send.assert_called_once()
    assert "zoopla_details_filled" in send.call_args.args[1]
    assert "have no coordinates" in send.call_args.args[2]


def test_zoopla_check_passes_quietly(cache: CacheResource, smtp: SmtpResource) -> None:
    with patch("flathunt.defs.guards.send_email") as send:
        result = zoopla_details_filled(
            dg.build_asset_check_context(),
            cache=cache,
            smtp=smtp,
            zoopla_enriched_properties=[_zoopla_detail(i) for i in _IDS],
            zoopla_property_alerts=[_zoopla_alert(_IDS)],
        )

    assert isinstance(result, dg.AssetCheckResult)
    assert result.passed
    send.assert_not_called()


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
    }
    for key in without:
        del payload[key]
    return rightmove.models.PropertyDetailsFetchResult(
        details=rightmove.models.PropertyDetails.model_validate(payload)
    )


_FAILED = rightmove.models.PropertyDetailsFetchResult()
_DELISTED = rightmove.models.PropertyDetailsFetchResult(is_delisted=True)


class TestRightmoveFillReport:
    def test_fully_parsed_batch_passes(self) -> None:
        report = rightmove_fill_report(
            [_rightmove_alert(_IDS)], {i: _rightmove_result(i) for i in _IDS}
        )

        assert report.passed
        assert report.attempted == 10
        assert set(report.missing.values()) == {0}

    def test_no_listings_passes(self) -> None:
        assert rightmove_fill_report([], {}).passed

    def test_delisted_listings_are_left_out(self) -> None:
        # Given  a batch where most listings were confirmed delisted
        results = dict.fromkeys(_IDS[:8], _DELISTED) | {
            i: _rightmove_result(i) for i in _IDS[8:]
        }

        # When   the batch is measured
        report = rightmove_fill_report([_rightmove_alert(_IDS)], results)

        # Then   only the live ones are judged
        assert report.attempted == 2
        assert report.failed == 0
        assert report.passed

    def test_one_failed_fetch_in_a_small_batch_passes(self) -> None:
        report = rightmove_fill_report(
            [_rightmove_alert(["1", "2"])], {"1": _rightmove_result("1"), "2": _FAILED}
        )

        assert report.passed
        assert report.failed == 1

    def test_mostly_failed_batch_fails(self) -> None:
        results = dict.fromkeys(_IDS[:7], _FAILED) | {
            i: _rightmove_result(i) for i in _IDS[7:]
        }

        report = rightmove_fill_report([_rightmove_alert(_IDS)], results)

        assert report.problems == [
            "7 of 10 detail pages could not be fetched or parsed"
        ]

    @pytest.mark.parametrize(
        ("field", "payload_key"),
        [
            ("coordinates", "location"),
            ("bedrooms", "bedrooms"),
            ("description", "text"),
        ],
    )
    def test_detail_field_lost_across_the_batch_fails(
        self, field: str, payload_key: str
    ) -> None:
        results = {i: _rightmove_result(i, without=(payload_key,)) for i in _IDS}

        report = rightmove_fill_report([_rightmove_alert(_IDS)], results)

        assert report.problems == [f"10 of 10 parsed listings have no {field}"]

    @pytest.mark.parametrize(
        ("field", "card_overrides"),
        [("address", {"address": None}), ("price", {"price_gbp": None})],
    )
    def test_card_field_lost_across_the_batch_fails(
        self, field: str, card_overrides: dict[str, Any]
    ) -> None:
        # Given  alert cards that have all lost their address or price
        alerts = [_rightmove_alert(_IDS, **card_overrides)]
        results = {i: _rightmove_result(i) for i in _IDS}

        # When   the batch is measured
        report = rightmove_fill_report(alerts, results)

        # Then   the check names the field
        assert report.problems == [f"10 of 10 parsed listings have no {field}"]


def test_rightmove_check_fails_and_emails_the_owner(
    cache: CacheResource, smtp: SmtpResource
) -> None:
    # Given  a batch whose detail pages could not be parsed at all
    with patch("flathunt.defs.guards.send_email") as send:
        # When   the check runs
        result = rightmove_details_filled(
            dg.build_asset_check_context(),
            cache=cache,
            smtp=smtp,
            rightmove_email_property_details=dict.fromkeys(_IDS, _FAILED),
            rightmove_property_alerts=[_rightmove_alert(_IDS)],
        )

    # Then   it fails with the counts, and the owner is told
    assert isinstance(result, dg.AssetCheckResult)
    assert not result.passed
    assert result.metadata["failed_count"].value == 10
    send.assert_called_once()
    assert "rightmove_details_filled" in send.call_args.args[1]


def test_rightmove_check_passes_quietly(
    cache: CacheResource, smtp: SmtpResource
) -> None:
    with patch("flathunt.defs.guards.send_email") as send:
        result = rightmove_details_filled(
            dg.build_asset_check_context(),
            cache=cache,
            smtp=smtp,
            rightmove_email_property_details={i: _rightmove_result(i) for i in _IDS},
            rightmove_property_alerts=[_rightmove_alert(_IDS)],
        )

    assert isinstance(result, dg.AssetCheckResult)
    assert result.passed
    send.assert_not_called()
