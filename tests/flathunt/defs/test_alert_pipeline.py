"""What every site's alert-email pipeline is made of, and how it extracts.

What its assets do is tested next to the stage in question: see the contract tests
in this directory.
"""

import asyncio
from pathlib import Path
from typing import Any

import dagster as dg
import pytest

import rightmove.models
from flathunt.commute.matching import MatchedProperty
from flathunt.defs.alert_pipeline import AlertPipeline
from flathunt.defs.resources import CacheResource
from flathunt.defs.rightmove_email import rightmove_email_pipeline
from flathunt.defs.zoopla import zoopla_pipeline
from tests.rightmove.payloads import living_costs
from zoopla.models import ZooplaListingDetail, ZooplaListingFetchResult


def _name(asset: dg.AssetsDefinition) -> str:
    return asset.key.to_user_string()


@pytest.mark.parametrize(
    ("pipeline", "groups", "check_names"),
    [
        pytest.param(
            zoopla_pipeline,
            {
                "zoopla_property_alerts": "zoopla",
                "zoopla_enriched_properties": "zoopla",
                "zoopla_candidate_properties": "zoopla",
                "zoopla_matched_ids": "zoopla",
                "zoopla_extracted_attributes": "zoopla",
                "zoopla_matched_properties": "zoopla",
                "zoopla_notified_properties": "notification",
            },
            [
                "zoopla_alerts_fully_parsed",
                "zoopla_alerts_yield_listings",
                "zoopla_details_filled",
            ],
            id="zoopla",
        ),
        pytest.param(
            rightmove_email_pipeline,
            {
                "rightmove_property_alerts": "rightmove_email",
                "rightmove_email_property_details": "rightmove_email",
                "rightmove_enriched_properties": "rightmove_email",
                "rightmove_email_candidate_properties": "rightmove_email",
                "rightmove_email_matched_ids": "rightmove_email",
                "rightmove_email_extracted_attributes": "rightmove_email",
                "rightmove_email_matched_properties": "rightmove_email",
                "rightmove_notified_properties": "notification",
            },
            [
                "rightmove_alerts_fully_parsed",
                "rightmove_alerts_yield_listings",
                "rightmove_details_filled",
            ],
            id="rightmove_email",
        ),
    ],
)
def test_names_the_live_deployment_relies_on(
    pipeline: AlertPipeline, groups: dict[str, str], check_names: list[str]
) -> None:
    """They are derived from the source, but the run history has them in full."""
    assert {
        _name(asset): asset.group_names_by_key[asset.key] for asset in pipeline.assets
    } == groups
    assert [asset.op.name for asset in pipeline.assets] == list(groups)
    assert [check.check_key.name for check in pipeline.checks] == check_names


def _zoopla_page() -> ZooplaListingFetchResult:
    fields: dict[str, Any] = dict.fromkeys(ZooplaListingDetail.model_fields) | {
        "listing_id": "1",
        "url": "https://www.zoopla.co.uk/for-sale/details/1/",
        "key_features": [],
        "image_urls": [],
        "floorplan_urls": [],
    }
    return ZooplaListingFetchResult(detail=ZooplaListingDetail(**fields))


def _rightmove_page() -> rightmove.models.PropertyDetailsFetchResult:
    return rightmove.models.PropertyDetailsFetchResult(
        details=rightmove.models.PropertyDetails.model_validate({
            "id": "1",
            "livingCosts": living_costs(),
        })
    )


@pytest.mark.parametrize(
    ("pipeline", "read", "unread", "cache_prefix"),
    [
        pytest.param(
            zoopla_pipeline,
            _zoopla_page(),
            ZooplaListingFetchResult(),
            "zoopla_",
            id="zoopla",
        ),
        pytest.param(
            rightmove_email_pipeline,
            _rightmove_page(),
            rightmove.models.PropertyDetailsFetchResult(),
            "",
            id="rightmove_email",
        ),
    ],
)
def test_only_listings_with_a_page_are_extracted(
    pipeline: AlertPipeline,
    read: object,
    unread: object,
    cache_prefix: str,
    tmp_path: Path,
) -> None:
    # Given  three matches: one with its page, one whose page could not be read and
    #        one that was never fetched. The page has nothing to send to Claude
    context = dg.build_asset_context()
    asset: Any = pipeline.extracted

    # When   their attributes are extracted
    result = asyncio.run(
        asset(
            context=context,
            cache=CacheResource(data_dir=str(tmp_path)),
            matched_ids=[
                MatchedProperty(property_id=i, commute_durations=[]) for i in (1, 2, 3)
            ],
            pages={"1": read, "2": unread},
        )
    )

    # Then   only the first counts as extracted
    assert list(result) == ["1"]
    assert context.get_output_metadata("result") == {
        "matched_count": 3,
        "extracted_count": 1,
    }
    # and the site's own cache files were used, under the names already deployed
    assert {p.name for p in tmp_path.glob("*.db")} == {
        f"{cache_prefix}floor_plan_cache.db",
        f"{cache_prefix}description_cache.db",
    }
