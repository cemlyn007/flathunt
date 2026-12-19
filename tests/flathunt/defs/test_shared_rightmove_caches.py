"""The two Rightmove pipelines reuse each other's fetched pages and extractions."""

import asyncio
from datetime import datetime
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import dagster as dg
import pytest

import rightmove.models
from flathunt.commute.matching import MatchedProperty
from flathunt.defs.rightmove_email.extracted_attributes import (
    rightmove_email_extracted_attributes,
)
from flathunt.defs.rightmove_email.property_details import (
    rightmove_email_property_details,
)
from flathunt.defs.rightmove_search.details import rightmove_property_details
from flathunt.defs.rightmove_search.extracted_attributes import extracted_attributes
from flathunt.extraction.models import (
    ExtractedAttributes,
    ExtractedPropertyInfo,
    FloorPlanResult,
)
from flathunt.listings.model import Listing
from rightmove.email_models import RightmoveProperty, RightmovePropertyAlert
from tests.rightmove.payloads import living_costs

_ID = 170448896
_MATCHED = [MatchedProperty(property_id=_ID, commute_durations=[20])]
_CANDIDATES = [
    Listing(
        id=_ID,
        source="rightmove",
        display_address="1 Test St",
        property_url=f"/properties/{_ID}#/?channel=RES_BUY",
    )
]
_DETAILS = rightmove.models.PropertyDetails.model_validate({
    "id": str(_ID),
    "livingCosts": living_costs(),
    "text": {"description": "A flat"},
    "floorplans": [{"url": "http://x/fp.jpg"}],
})
_FETCHED = rightmove.models.PropertyDetailsFetchResult(details=_DETAILS)
_ALERT = RightmovePropertyAlert(
    message_id="msg-1",
    subject="New Rightmove properties",
    received_at=datetime(2026, 5, 24, 9, 0, 0),
    properties=[
        RightmoveProperty(
            listing_id=str(_ID),
            url=f"/properties/{_ID}",
            image_url=None,
            price_gbp=500000,
            price_text="£500,000",
            price_qualifier=None,
            is_reduced=False,
            property_type=None,
            address="1 Test St",
            marketed_by=None,
            agent_phone=None,
            photo_count=None,
            floorplan_count=None,
        )
    ],
)


def _cache(tmp_path) -> MagicMock:
    return MagicMock(data_dir=str(tmp_path))


def _search_details(tmp_path) -> Any:
    return rightmove_property_details(
        context=dg.build_asset_context(),
        cache=_cache(tmp_path),
        matched_property_ids=_MATCHED,
        candidate_properties=_CANDIDATES,
    )


def _email_details(tmp_path) -> Any:
    return asyncio.run(
        cast(
            Any,
            rightmove_email_property_details(
                context=dg.build_asset_context(),
                cache=_cache(tmp_path),
                rightmove_property_alerts=[_ALERT],
            ),
        )
    )


def _search_extraction(tmp_path) -> Any:
    return asyncio.run(
        cast(
            Any,
            extracted_attributes(
                context=dg.build_asset_context(),
                cache=_cache(tmp_path),
                matched_property_ids=_MATCHED,
                candidate_properties=_CANDIDATES,
                rightmove_property_details={_ID: _FETCHED},
            ),
        )
    )


def _email_extraction(tmp_path) -> Any:
    return asyncio.run(
        cast(
            Any,
            rightmove_email_extracted_attributes(
                context=dg.build_asset_context(),
                cache=_cache(tmp_path),
                rightmove_email_matched_ids=_MATCHED,
                rightmove_email_property_details={str(_ID): _FETCHED},
            ),
        )
    )


@pytest.mark.parametrize(
    ("first", "second"),
    [(_search_details, _email_details), (_email_details, _search_details)],
    ids=["search-then-email", "email-then-search"],
)
def test_detail_page_is_fetched_once_for_both_pipelines(
    tmp_path, first, second
) -> None:
    client = MagicMock()
    client.get_property_details = AsyncMock(return_value=_DETAILS)
    with patch("rightmove.api.Rightmove", return_value=client):
        [first_result] = first(tmp_path).values()
        [second_result] = second(tmp_path).values()

    assert client.get_property_details.await_count == 1
    assert first_result == second_result == _FETCHED


@pytest.mark.parametrize(
    ("first", "second"),
    [(_search_extraction, _email_extraction), (_email_extraction, _search_extraction)],
    ids=["search-then-email", "email-then-search"],
)
def test_attributes_are_extracted_once_for_both_pipelines(
    tmp_path, first, second
) -> None:
    floor_plan = FloorPlanResult(total_sqm=59.0)
    description = ExtractedPropertyInfo(bedrooms=2)
    module = "flathunt.extraction.batch"
    with (
        patch(f"{module}._download_images", AsyncMock(return_value=[b"\xff\xd8\xff"])),
        patch(f"{module}.submit_batch", return_value="b1") as submit,
        patch(f"{module}.poll_batch_completion", AsyncMock()),
        patch(
            f"{module}._parse_batch_results",
            return_value=({str(_ID): floor_plan}, {str(_ID): description}),
        ),
    ):
        first_result = first(tmp_path)
        second_result = second(tmp_path)

    assert submit.call_count == 1
    assert len(submit.call_args.args[0]) == 2
    expected = ExtractedAttributes(floor_plan=floor_plan, description=description)
    assert first_result == second_result == {str(_ID): expected}
