"""Which listings each pipeline keeps, and what its email shows about them.

Every test states listings as site-neutral ``Case`` values and sends them through
the real assets of a pipeline, from the site's own data to the final matches.
The rules are the same for every site, so one test runs against all pipelines that
can meet a situation. The few that run against fewer say why.

Replaced by stubs: what comes from the network (alerts, pages, map tiles) and the
Anthropic extraction. No commute destination is configured, so that the commute
stage keeps everything without calling TfL.
"""

import html
import re
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from itertools import starmap
from pathlib import Path
from typing import Any
from unittest.mock import patch

import dagster as dg
import pytest
from shapely.geometry import box

import rightmove.models
from flathunt.anthropic_extraction import (
    ExtractedAttributes,
    ExtractedPropertyInfo,
    FloorPlanResult,
)
from flathunt.defs.notification import build_html_email
from flathunt.defs.resources import (
    CacheResource,
    QueriesResource,
    SearchCriteriaResource,
    TflResource,
)
from flathunt.defs.rightmove_email import (
    rightmove_email_candidate_properties,
    rightmove_email_matched_ids,
    rightmove_email_matched_properties,
    rightmove_enriched_properties,
)
from flathunt.defs.rightmove_search import (
    candidate_properties,
    matched_properties,
    matched_property_ids,
)
from flathunt.defs.zoopla import (
    zoopla_candidate_properties,
    zoopla_matched_ids,
    zoopla_matched_properties,
)
from flathunt.storage.notified_store import property_key
from rightmove.email_models import RightmoveProperty, RightmovePropertyAlert
from tests.rightmove.payloads import living_costs
from zoopla.models import (
    AlertType,
    ZooplaListingDetail,
    ZooplaListingFetchResult,
    ZooplaProperty,
    ZooplaPropertyAlert,
)

# A small area around 51.5, -0.1, in British National Grid metres.
_REACHABLE = box(531_000, 179_000, 533_000, 181_000)


@dataclass(frozen=True)
class Case:
    """One listing, described without reference to a site. ``None`` is unknown."""

    id: int
    price: int | None = 500_000
    photos: int | None = 5
    # On the advert page, and as the Rightmove card or map states it.
    floorplans: int = 1
    card_floorplans: int | None = None
    lat: float | None = 51.5
    lon: float | None = -0.1
    # Floor area in the form each site states it: Zoopla in square feet, the
    # Rightmove map as text, a Rightmove detail page in square metres.
    sqft: int | None = None
    map_size: str | None = None
    page_sqm: float | None = None
    beds: int | None = None
    baths: int | None = None
    # Stated on the Rightmove detail page only, next to what the map says.
    page_beds: int | None = None
    page_baths: int | None = None
    tenure: str | None = None
    lease_years: int | None = None
    council_tax_band: str | None = None
    delisted: bool = False
    page_fetched: bool = True
    extracted: ExtractedAttributes | None = None


@dataclass
class Outcome:
    """What one pipeline did with its listings."""

    candidates: list[int]
    final: list[int]
    keys: list[str]
    emails: dict[int, str]
    candidate_metadata: dict[str, Any]
    final_metadata: dict[str, Any] | None
    outputs: set[str] = field(default_factory=set)


def _stub(name: str, value: Any) -> dg.AssetsDefinition:
    @dg.asset(name=name)
    def stub() -> Any:
        return value

    return stub


def _fetch_result(case: Case) -> rightmove.models.PropertyDetailsFetchResult:
    if case.delisted or not case.page_fetched:
        return rightmove.models.PropertyDetailsFetchResult(is_delisted=case.delisted)
    page: dict[str, Any] = {
        "id": str(case.id),
        "livingCosts": living_costs(councilTaxBand=case.council_tax_band),
        "tenure": {
            "tenureType": case.tenure,
            "yearsRemainingOnLease": case.lease_years,
        },
        "bedrooms": case.page_beds,
        "bathrooms": case.page_baths,
        "floorplans": [{"url": f"https://fp/{i}.jpg"} for i in range(case.floorplans)],
    }
    if case.lat is not None and case.lon is not None:
        page["location"] = {"latitude": case.lat, "longitude": case.lon}
    if case.page_sqm is not None:
        page["sizings"] = [{"unit": "sqm", "minimumSize": case.page_sqm}]
    return rightmove.models.PropertyDetailsFetchResult(
        details=rightmove.models.PropertyDetails.model_validate(page)
    )


def _zoopla_fetch_result(case: Case) -> ZooplaListingFetchResult:
    if case.delisted or not case.page_fetched:
        return ZooplaListingFetchResult(is_delisted=case.delisted)
    return ZooplaListingFetchResult(detail=_zoopla_detail(case))


def _zoopla_detail(case: Case) -> ZooplaListingDetail:
    return ZooplaListingDetail(
        listing_id=str(case.id),
        url=f"https://www.zoopla.co.uk/for-sale/details/{case.id}/",
        price_gbp=case.price,
        price_qualifier=None,
        address=f"{case.id} Test Street",
        property_type="flat",
        bedrooms=case.beds,
        bathrooms=case.baths,
        receptions=None,
        floor_area_sqft=case.sqft,
        tenure=case.tenure,
        service_charge=None,
        council_tax_band=case.council_tax_band,
        ground_rent=None,
        ground_rent_review_date=None,
        chain_free=None,
        listing_condition=None,
        description=None,
        key_features=[],
        agent_name=None,
        agent_logo_url=None,
        image_urls=[f"https://img/{i}.jpg" for i in range(case.photos or 0)],
        floorplan_urls=[f"https://fp/{i}.jpg" for i in range(case.floorplans)],
        date_posted=None,
        latitude=case.lat,
        longitude=case.lon,
    )


def _zoopla_card(case: Case) -> ZooplaProperty:
    return ZooplaProperty(
        listing_id=str(case.id),
        url=f"https://www.zoopla.co.uk/for-sale/details/{case.id}/",
        image_url=None,
        price_gbp=case.price,
        price_text="",
        reduction_gbp=None,
        reduction_text=None,
        property_type=None,
        address=f"{case.id} Test Street",
        agent_logo_url=None,
        agent_phone=None,
    )


def _email_card(case: Case) -> RightmoveProperty:
    return RightmoveProperty(
        listing_id=str(case.id),
        url=f"https://www.rightmove.co.uk/properties/{case.id}",
        image_url=None,
        price_gbp=case.price,
        price_text="",
        price_qualifier=None,
        is_reduced=False,
        property_type=None,
        address=f"{case.id} Test Street",
        marketed_by=None,
        agent_phone=None,
        photo_count=case.photos,
        floorplan_count=case.card_floorplans,
    )


def _map_property(case: Case) -> rightmove.models.MapProperty:
    return rightmove.models.MapProperty.model_construct(
        id=case.id,
        display_address=f"{case.id} Test Street",
        location=rightmove.models.Location.model_construct(
            latitude=case.lat, longitude=case.lon
        ),
        price=None
        if case.price is None
        else rightmove.models.Price(amount=case.price, frequency="not specified"),
        number_of_images=case.photos,
        number_of_floorplans=case.card_floorplans,
        bedrooms=case.beds,
        bathrooms=case.baths,
        display_size=case.map_size,
        property_url=f"/properties/{case.id}#/?channel=RES_BUY",
    )


@dataclass(frozen=True)
class Pipeline:
    """The assets of one pipeline that filter listings, and stubs for the rest."""

    source: str
    assets: tuple[dg.AssetsDefinition, ...]
    stubs: Callable[[list[Case]], Mapping[str, Any]]
    candidates: str
    final: str


def _by_listing_id(cases: list[Case]) -> dict[str, ExtractedAttributes]:
    return {str(c.id): c.extracted for c in cases if c.extracted is not None}


_ZOOPLA = Pipeline(
    source="zoopla",
    assets=(zoopla_candidate_properties, zoopla_matched_ids, zoopla_matched_properties),
    stubs=lambda cases: {
        "zoopla_property_alerts": [
            ZooplaPropertyAlert(
                message_id="msg-1",
                subject="Alert",
                received_at=datetime(2026, 5, 24, 9, 0, 0),
                alert_type=AlertType.NEW_LISTING,
                properties=[_zoopla_card(c) for c in cases],
            )
        ],
        "zoopla_enriched_properties": {
            str(c.id): _zoopla_fetch_result(c) for c in cases
        },
        "zoopla_extracted_attributes": _by_listing_id(cases),
    },
    candidates="zoopla_candidate_properties",
    final="zoopla_matched_properties",
)
_RIGHTMOVE_EMAIL = Pipeline(
    source="rightmove",
    assets=(
        rightmove_enriched_properties,
        rightmove_email_candidate_properties,
        rightmove_email_matched_ids,
        rightmove_email_matched_properties,
    ),
    stubs=lambda cases: {
        "rightmove_property_alerts": [
            RightmovePropertyAlert(
                message_id="msg-1",
                subject="Alert",
                received_at=datetime(2026, 5, 24, 9, 0, 0),
                properties=[_email_card(c) for c in cases],
            )
        ],
        "rightmove_email_property_details": {
            str(c.id): _fetch_result(c) for c in cases
        },
        "rightmove_email_extracted_attributes": _by_listing_id(cases),
    },
    candidates="rightmove_email_candidate_properties",
    final="rightmove_email_matched_properties",
)
_RIGHTMOVE_SEARCH = Pipeline(
    source="rightmove",
    assets=(candidate_properties, matched_property_ids, matched_properties),
    stubs=lambda cases: {
        "rightmove_property_details": {c.id: _fetch_result(c) for c in cases},
        "extracted_attributes": _by_listing_id(cases),
    },
    candidates="candidate_properties",
    final="matched_properties",
)

ZOOPLA = pytest.param(_ZOOPLA, id="zoopla")
RIGHTMOVE_EMAIL = pytest.param(_RIGHTMOVE_EMAIL, id="rightmove_email")
RIGHTMOVE_SEARCH = pytest.param(_RIGHTMOVE_SEARCH, id="rightmove_search")

all_pipelines = pytest.mark.parametrize(
    "pipeline", [ZOOPLA, RIGHTMOVE_EMAIL, RIGHTMOVE_SEARCH]
)
# Rightmove's search filters on price and area before a listing reaches us, and
# always states both, so these rules only apply to the email pipelines.
email_pipelines = pytest.mark.parametrize("pipeline", [ZOOPLA, RIGHTMOVE_EMAIL])
rightmove_pipelines = pytest.mark.parametrize(
    "pipeline", [RIGHTMOVE_EMAIL, RIGHTMOVE_SEARCH]
)


def _email_text(listing: Any) -> str:
    """Return the visible text of the listing's card in the notification email."""
    body = build_html_email([listing])
    card = body.split("<!-- Property cards -->")[1].split("<!-- Footer -->")[0]
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", card)).split())


def _run(
    pipeline: Pipeline,
    cases: list[Case],
    tmp_path: Path,
    *,
    unread_hold: float = 0,
    **criteria: Any,
) -> Outcome:
    """Run the pipeline once.

    ``unread_hold`` is how long, in seconds, a listing with an unreadable page is
    held back. By default it goes straight on, so that one run shows the rules.
    """

    async def fetch_tiles(  # ruff: ignore[unused-async]
        *_args: object,
        predicate: Callable[[rightmove.models.MapProperty], bool],
        **_kwargs: object,
    ) -> AsyncIterator[list[rightmove.models.MapProperty]]:
        yield [p for p in map(_map_property, cases) if predicate(p)]

    stubs = {"isochrone_intersection": [_REACHABLE], **pipeline.stubs(cases)}
    with (
        patch("flathunt.storage.parse_guard.UNREAD_HOLD", unread_hold),
        patch(
            "flathunt.defs.rightmove_search.candidates"
            ".fetch_properties_within_optimal_regions",
            new=fetch_tiles,
        ),
    ):
        result = dg.materialize(
            [*pipeline.assets, *starmap(_stub, stubs.items())],
            resources={
                "io_manager": dg.mem_io_manager,
                "fs_io_manager": dg.mem_io_manager,
                "cache": CacheResource(data_dir=str(tmp_path)),
                "queries": QueriesResource(queries=[]),
                "tfl_resource": TflResource(api_key="fake-api-key"),
                "search_criteria": SearchCriteriaResource(**{
                    "min_budget": 400_000,
                    "max_budget": 600_000,
                    "min_square_meters": 75.0,
                    "has_images": True,
                    "has_floorplans": True,
                    **criteria,
                }),
            },
        )

    metadata: dict[str, dict[str, Any]] = {}
    outputs: set[str] = set()
    for event in result.all_events:
        if event.is_step_materialization:
            record = event.step_materialization_data.materialization
            outputs.add(record.asset_key.to_user_string())
        elif event.event_type is dg.DagsterEventType.ASSET_OBSERVATION:
            record = event.asset_observation_data.asset_observation
        else:
            continue
        metadata[record.asset_key.to_user_string()] = {
            k: v.value for k, v in record.metadata.items()
        }

    def value(name: str) -> list[Any]:
        return result.output_for_node(name) if name in outputs else []

    final = value(pipeline.final)
    return Outcome(
        candidates=[c.id for c in value(pipeline.candidates)],
        final=[p.id for p in final],
        keys=[property_key(p) for p in final],
        emails={p.id: _email_text(p) for p in final},
        candidate_metadata=metadata[pipeline.candidates],
        final_metadata=metadata.get(pipeline.final),
        outputs=outputs,
    )


def _floor_plan(
    sqm: float | None = None, below_ground: bool | None = None
) -> ExtractedAttributes:
    return ExtractedAttributes(
        floor_plan=FloorPlanResult(total_sqm=sqm, below_ground=below_ground)
    )


# ---------------------------------------------------------------------------
# Rules every pipeline shares
# ---------------------------------------------------------------------------


@all_pipelines
def test_unknown_values_never_reject(pipeline: Pipeline, tmp_path: Path) -> None:
    """Nothing is known beyond what makes it a listing with photos."""
    outcome = _run(
        pipeline, [Case(1), Case(2, extracted=ExtractedAttributes())], tmp_path
    )

    assert outcome.candidates == [1, 2]
    assert outcome.final == [1, 2]
    assert outcome.keys == [f"{pipeline.source}:1", f"{pipeline.source}:2"]


@all_pipelines
def test_needs_three_photos_when_images_are_required(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    cases = [Case(1, photos=0), Case(2, photos=2), Case(3, photos=3)]

    assert _run(pipeline, cases, tmp_path).candidates == [3]
    assert _run(pipeline, cases, tmp_path, has_images=False).candidates == [1, 2, 3]


@all_pipelines
def test_needs_a_floor_plan_when_floor_plans_are_required(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    """What the advert page shows decides, not what the card or map says."""
    cases = [
        Case(1, floorplans=0),
        Case(2, floorplans=0, card_floorplans=1),
        Case(3, floorplans=1),
        Case(4, floorplans=2, card_floorplans=1),
    ]

    assert _run(pipeline, cases, tmp_path).final == [3, 4]
    kept = _run(pipeline, cases, tmp_path, has_floorplans=False)
    assert kept.final == [1, 2, 3, 4]


@all_pipelines
def test_stated_size_is_filtered_before_extraction(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    """A stated size equal to the minimum passes; 800 sq ft is 74 sq m."""
    cases = [
        Case(1, sqft=800, map_size="800 sq. ft.", page_sqm=74),
        Case(2, sqft=808, map_size="75 sqm", page_sqm=75),
        Case(3, sqft=1_200, map_size="1,200 sq. ft.", page_sqm=111),
    ]

    assert _run(pipeline, cases, tmp_path).candidates == [2, 3]


@all_pipelines
def test_extracted_size_is_filtered_at_the_end(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    outcome = _run(
        pipeline,
        [
            Case(1, extracted=_floor_plan(74.9)),
            Case(2, extracted=_floor_plan(75)),
            Case(3, extracted=_floor_plan(None)),
        ],
        tmp_path,
    )

    assert outcome.candidates == [1, 2, 3]
    assert outcome.final == [2, 3]


@all_pipelines
def test_stated_size_beats_extracted_size(pipeline: Pipeline, tmp_path: Path) -> None:
    case = Case(
        1,
        sqft=1_000,
        map_size="1,000 sq. ft.",
        page_sqm=92.9,
        extracted=_floor_plan(40),
    )
    outcome = _run(pipeline, [case], tmp_path)

    assert outcome.final == [1]
    assert "93 sqm" in outcome.emails[1]


@all_pipelines
def test_sizes_are_compared_exactly_and_shown_to_the_nearest_metre(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    """803 sq ft is 74.6 sq m and 814 sq ft is 75.6, however the site states it."""
    stated = [
        Case(1, sqft=803, map_size="803 sq. ft.", page_sqm=74.6),
        Case(2, sqft=814, map_size="814 sq. ft.", page_sqm=75.6),
    ]
    extracted = [
        Case(3, extracted=_floor_plan(74.6)),
        Case(4, extracted=_floor_plan(75.6)),
    ]
    outcome = _run(pipeline, stated + extracted, tmp_path)

    assert outcome.final == [2, 4]
    assert "76 sqm" in outcome.emails[2]
    assert "76 sqm" in outcome.emails[4]

    fractional = _run(pipeline, stated, tmp_path, min_square_meters=75.5)
    assert fractional.final == [2]


@rightmove_pipelines
def test_rightmove_page_supplies_size_beds_and_baths(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    cases = [Case(1, page_sqm=74.6), Case(2, page_sqm=80, page_beds=2, page_baths=1)]
    outcome = _run(pipeline, cases, tmp_path)

    assert outcome.final == [2]
    assert "2 bed" in outcome.emails[2]
    assert "1 bath" in outcome.emails[2]


@all_pipelines
def test_below_ground_is_excluded_unless_disabled_or_disputed(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    disputed = ExtractedAttributes(
        floor_plan=FloorPlanResult(below_ground=True),
        description=ExtractedPropertyInfo(below_ground=False),
    )
    cases = [
        Case(1, extracted=_floor_plan(below_ground=True)),
        Case(2, extracted=_floor_plan(below_ground=False)),
        Case(3, extracted=disputed),
    ]

    assert _run(pipeline, cases, tmp_path).final == [2, 3]
    kept = _run(pipeline, cases, tmp_path, exclude_below_ground=False)
    assert kept.final == [1, 2, 3]


@all_pipelines
def test_extraction_fills_gaps_but_never_overrides(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    info = ExtractedAttributes(
        description=ExtractedPropertyInfo(
            bedrooms=8, bathrooms=9, tenure_type="FREEHOLD", council_tax_band="H"
        )
    )
    stated = Case(
        1,
        beds=2,
        baths=1,
        page_beds=2,
        page_baths=1,
        tenure="LEASEHOLD",
        council_tax_band="C",
        extracted=info,
    )
    emails = _run(pipeline, [stated, Case(2, extracted=info)], tmp_path).emails

    assert "2 bed" in emails[1]
    assert "1 bath" in emails[1]
    assert "Band C" in emails[1]
    assert "LEASEHOLD" in emails[1]
    assert "8 bed" in emails[2]
    assert "9 bath" in emails[2]
    assert "Band H" in emails[2]
    assert "FREEHOLD" in emails[2]


@all_pipelines
def test_email_shows_address_and_price(pipeline: Pipeline, tmp_path: Path) -> None:
    [text] = _run(pipeline, [Case(7, price=512_345)], tmp_path).emails.values()

    assert text.startswith("7 Test Street £512,345 ")
    assert "could not be read" not in text


@email_pipelines
def test_price_must_be_within_budget(pipeline: Pipeline, tmp_path: Path) -> None:
    """Both ends of the budget pass, and so does an unknown price."""
    outcome = _run(
        pipeline,
        [
            Case(1, price=399_999),
            Case(2, price=400_000),
            Case(3, price=600_000),
            Case(4, price=600_001),
            Case(5, price=None),
        ],
        tmp_path,
    )

    assert outcome.final == [2, 3, 5]


@email_pipelines
def test_must_be_inside_the_reachable_area(pipeline: Pipeline, tmp_path: Path) -> None:
    """A listing without coordinates is kept."""
    outcome = _run(
        pipeline, [Case(1), Case(2, lat=55.0), Case(3, lat=None, lon=None)], tmp_path
    )

    assert outcome.candidates == [1, 3]


@all_pipelines
def test_unreadable_page_leaves_a_listing_with_unknown_values(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    """Nothing the page would have shown can reject it, and the email still goes out."""
    unread = Case(1, price=512_345, floorplans=0, page_sqm=9, page_fetched=False)
    outcome = _run(pipeline, [unread], tmp_path)

    assert outcome.final == [1]
    assert outcome.keys == [f"{pipeline.source}:1"]
    assert outcome.emails[1].startswith("1 Test Street £512,345 ")
    assert "Advert page could not be read" in outcome.emails[1]


@email_pipelines
def test_unreadable_page_is_still_held_to_the_budget(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    cases = [
        Case(1, price=600_001, page_fetched=False),
        Case(2, price=None, page_fetched=False),
    ]

    assert _run(pipeline, cases, tmp_path).final == [2]


# The search has no alert email to queue again, and the map result already states
# most of what the rules need.
@email_pipelines
def test_unreadable_page_is_tried_again_before_the_listing_is_emailed(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    # Given  a run in which one of two pages could not be read
    unread = Case(1, page_fetched=False)
    first = _run(pipeline, [unread, Case(2)], tmp_path, unread_hold=3600)

    # Then   only the other listing goes on
    assert first.final == [2]
    assert first.candidate_metadata["candidate_count"] == 2
    assert first.candidate_metadata["held_back_count"] == 1

    # When   the page can be read by a later run, the listing is judged on it
    read = _run(pipeline, [Case(1, floorplans=0)], tmp_path, unread_hold=3600)
    assert read.final == []
    assert _run(pipeline, [Case(1)], tmp_path, unread_hold=3600).final == [1]

    # When   it still cannot be read, the listing goes on once the wait is over
    waiting = _run(pipeline, [unread], tmp_path, unread_hold=3600)
    assert pipeline.candidates not in waiting.outputs
    assert waiting.candidate_metadata["held_back_count"] == 1
    assert _run(pipeline, [unread], tmp_path, unread_hold=0).final == [1]


# A Zoopla alert email states neither photos nor floor plans.
@rightmove_pipelines
def test_card_and_map_counts_are_used_when_the_page_is_unreadable(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    cases = [
        Case(1, card_floorplans=0, page_fetched=False),
        Case(2, card_floorplans=1, page_fetched=False),
        Case(3, photos=2, page_fetched=False),
        Case(4, photos=None, page_fetched=False),
    ]

    assert _run(pipeline, cases, tmp_path).final == [2, 4]


@all_pipelines
def test_confirmed_delisted_is_excluded(pipeline: Pipeline, tmp_path: Path) -> None:
    """It is dropped at once, not held back to try its page again."""
    outcome = _run(
        pipeline, [Case(1, delisted=True), Case(2)], tmp_path, unread_hold=3600
    )

    assert outcome.final == [2]
    assert outcome.candidate_metadata.get("held_back_count", 0) == 0


def test_rightmove_search_does_not_check_the_price_itself(tmp_path: Path) -> None:
    """Rightmove applies the budget, and knows the period a rent is stated for."""
    assert _run(_RIGHTMOVE_SEARCH, [Case(1, price=450)], tmp_path).final == [1]


# ---------------------------------------------------------------------------
# Metadata and skipping
# ---------------------------------------------------------------------------

_ONE_FAILURE_PER_FILTER = [
    Case(1, delisted=True),
    Case(2, price=1),
    Case(3, floorplans=0, card_floorplans=0),
    Case(4, photos=0),
    Case(5, lat=55.0),
    Case(6, sqft=100, map_size="100 sq. ft.", page_sqm=9),
    Case(7, extracted=_floor_plan(10)),
    Case(8),
]


@email_pipelines
def test_email_pipeline_metadata(pipeline: Pipeline, tmp_path: Path) -> None:
    outcome = _run(pipeline, _ONE_FAILURE_PER_FILTER, tmp_path)

    assert outcome.candidate_metadata == {
        "total_count": 8,
        "after_delisted": 7,
        "after_price": 6,
        "after_floorplans": 5,
        "after_photos": 4,
        "after_isochrone": 3,
        "after_size": 2,
        "candidate_count": 2,
        "held_back_count": 0,
    }
    # Each asset keeps its own names for the matches before and after the filter.
    names = {
        "zoopla": ("total_count", "matched_count"),
        "rightmove": ("matched_count", "final_count"),
    }
    assert outcome.final_metadata == dict(
        zip(names[pipeline.source], (2, 1), strict=True)
    )


def test_rightmove_search_metadata(tmp_path: Path) -> None:
    outcome = _run(_RIGHTMOVE_SEARCH, _ONE_FAILURE_PER_FILTER, tmp_path)

    assert outcome.candidates == [1, 2, 5, 7, 8]
    assert outcome.candidate_metadata == {"property_count": 5}
    assert outcome.final_metadata == {"matched_count": 5, "final_count": 3}


@all_pipelines
def test_no_candidates_skips_the_rest(pipeline: Pipeline, tmp_path: Path) -> None:
    """The candidate asset still reports its counts, as an observation."""
    outcome = _run(pipeline, [Case(1, photos=1)], tmp_path)

    assert pipeline.candidates not in outcome.outputs
    assert pipeline.final not in outcome.outputs
    assert 0 in outcome.candidate_metadata.values()
    assert outcome.final_metadata is None


@all_pipelines
def test_no_final_match_reports_counts_without_output(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    outcome = _run(pipeline, [Case(1, extracted=_floor_plan(10))], tmp_path)

    assert pipeline.candidates in outcome.outputs
    assert pipeline.final not in outcome.outputs
    assert outcome.final_metadata is not None
    assert 0 in outcome.final_metadata.values()
