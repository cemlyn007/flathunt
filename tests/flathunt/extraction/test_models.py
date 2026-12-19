"""How Claude's answers are read and reconciled."""

import pytest

from flathunt.extraction.models import (
    ExtractedAttributes,
    ExtractedPropertyInfo,
    FloorPlanExtraction,
    FloorPlanResult,
)
from flathunt.listings.size import SQFT_TO_SQM


class TestFloorPlanExtractionModel:
    def test_is_empty_all_none(self):
        e = FloorPlanExtraction(total=None, breakdown=None, units=None)
        assert e.is_empty() is True

    def test_is_empty_false_with_total(self):
        e = FloorPlanExtraction(total=93.0, breakdown=None, units="sq m")
        assert e.is_empty() is False

    def test_is_empty_false_with_breakdown(self):
        e = FloorPlanExtraction(total=None, breakdown=[45.0, 47.0], units="sq m")
        assert e.is_empty() is False

    def test_get_total_sqm_empty(self):
        e = FloorPlanExtraction(total=None, breakdown=None, units=None)
        assert e.get_total_sqm() is None

    def test_get_breakdown_csv_empty(self):
        e = FloorPlanExtraction(total=None, breakdown=None, units=None)
        assert e.get_breakdown_csv() is None

    def test_breakdown_only_sqm_returns_max(self):
        e = FloorPlanExtraction(total=None, breakdown=[45.0, 47.0, 33.0], units="sq m")
        assert e.get_total_sqm() == 47.0
        assert e.get_breakdown_csv() == "45.0,47.0,33.0"

    def test_breakdown_only_sqft_converts_to_sqm(self):
        e = FloorPlanExtraction(total=None, breakdown=[500.0], units="sq ft")
        total_sqm = e.get_total_sqm()
        assert total_sqm is not None and abs(total_sqm - 46.45152) < 0.01

    def test_breakdown_only_no_units_returns_none(self):
        e = FloorPlanExtraction(total=None, breakdown=[45.0, 47.0], units=None)
        assert e.get_total_sqm() is None

    def test_get_total_sqm_sqft(self):
        e = FloorPlanExtraction(total=1000.0, units="sq ft")
        assert e.get_total_sqm() == pytest.approx(1000.0 * SQFT_TO_SQM)


class TestDomainModels:
    def test_floor_plan_result_defaults_to_none(self):
        r = FloorPlanResult()
        assert r.total_sqm is None and r.breakdown_csv is None

    def test_extracted_property_info_has_beds_and_baths(self):
        info = ExtractedPropertyInfo(bedrooms=2, bathrooms=1)
        assert info.bedrooms == 2 and info.bathrooms == 1
        assert info.tenure_type is None
        assert info.years_remaining_on_lease is None

    def test_extracted_attributes_bundles_both(self):
        attrs = ExtractedAttributes(
            floor_plan=FloorPlanResult(total_sqm=59.0),
            description=ExtractedPropertyInfo(council_tax_band="C"),
        )
        assert attrs.floor_plan is not None
        assert attrs.floor_plan.total_sqm == 59.0
        assert attrs.description is not None
        assert attrs.description.council_tax_band == "C"


class TestIsBelowGround:
    @pytest.mark.parametrize(
        "fp_signal,desc_signal,expected",
        [
            (True, True, True),
            (True, None, True),
            (None, True, True),
            (False, False, False),
            (False, None, False),
            (None, False, False),
            (None, None, None),
            (True, False, None),
            (False, True, None),
        ],
    )
    def test_reconcile(self, fp_signal, desc_signal, expected):
        attrs = ExtractedAttributes(
            floor_plan=FloorPlanResult(below_ground=fp_signal),
            description=ExtractedPropertyInfo(below_ground=desc_signal),
        )
        assert attrs.is_below_ground() is expected

    def test_reconcile_missing_sources(self):
        assert ExtractedAttributes().is_below_ground() is None

    def test_reconcile_only_floor_plan(self):
        attrs = ExtractedAttributes(floor_plan=FloorPlanResult(below_ground=True))
        assert attrs.is_below_ground() is True

    def test_reconcile_only_description(self):
        attrs = ExtractedAttributes(
            description=ExtractedPropertyInfo(below_ground=False)
        )
        assert attrs.is_below_ground() is False
