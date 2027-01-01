"""Mapping rules: correct fields, per-field years, cost applicant types, no net price."""

from worker.scorecard import (
    ANY,
    DOMESTIC,
    FIELD_MAP,
    INTERNATIONAL,
    map_record,
    other_living_costs_off_campus_source_url,
    other_living_costs_source_url,
)

from .conftest import SAMPLE_PAYLOAD

BOOKS = "latest.cost.booksupply"
OTHER_EXP = "latest.cost.otherexpense.oncampus"
ROOM_BOARD = "latest.cost.roomboard.oncampus"
ROOM_BOARD_OFF = "latest.cost.roomboard.offcampus"
OTHER_EXP_OFF = "latest.cost.otherexpense.offcampus"


def test_maps_core_fields(sample_records):
    harvard = sample_records[0]
    assert harvard.unit_id == "166027"
    by_field = {v.field: v for v in harvard.values}
    assert by_field["admission_rate"].value == 0.034
    assert by_field["sat_math_75th_percentile"].value == 800.0
    assert by_field["tuition_and_fees"].value == 57261.0
    assert by_field["cost_of_attendance"].value == 86393.0
    assert by_field["housing"].value == 22130.0
    assert by_field["other_living_costs"].value == 6427.0  # 1000 books + 5427 other
    assert by_field["housing_off_campus"].value == 18000.0
    assert by_field["other_living_costs_off_campus"].value == 7000.0  # 1000 + 6000
    assert by_field["undergraduate_enrollment"].value == 9655.0
    assert by_field["completion_rate"].value == 0.98


def test_coordinates_come_from_location_not_school():
    """The API returns coordinates under location.*; school.lat/lon are empty."""
    harvard = map_record(SAMPLE_PAYLOAD["results"][0])
    assert harvard.latitude == 42.374471
    assert harvard.longitude == -71.118313


def test_each_value_carries_its_real_cohort_year(sample_records):
    """The latest view mixes cohorts; each field keeps its own year."""
    harvard = sample_records[0]
    by_field = {v.field: v for v in harvard.values}
    # Admissions and size: fall of the latest year.
    assert by_field["admission_rate"].academic_year == "2024"
    assert by_field["undergraduate_enrollment"].academic_year == "2024"
    # Cost of attendance: the latest academic year.
    assert by_field["cost_of_attendance"].academic_year == "2024-25"
    # Tuition and fees: the next academic year.
    assert by_field["tuition_and_fees"].academic_year == "2025-26"
    assert by_field["housing"].academic_year == "2025-26"
    assert by_field["other_living_costs"].academic_year == "2025-26"
    assert by_field["housing_off_campus"].academic_year == "2025-26"
    assert by_field["other_living_costs_off_campus"].academic_year == "2025-26"
    # Completion rate: the year its cohort started.
    assert by_field["completion_rate"].academic_year == "2019-20"


def test_domestic_only_cost_is_marked_domestic(sample_records):
    """Cost of attendance and in-state tuition cover domestic/Title IV students."""
    harvard = sample_records[0]
    tuition_rows = [v for v in harvard.values if v.field == "tuition_and_fees"]
    in_state = next(v for v in tuition_rows if v.applicant_type == DOMESTIC)
    cost = next(v for v in harvard.values if v.field == "cost_of_attendance")
    assert in_state.applicant_type == DOMESTIC
    assert cost.applicant_type == DOMESTIC


def test_out_of_state_tuition_is_the_international_price(sample_records):
    """Out-of-state is what international students pay; in-state is domestic."""
    harvard = sample_records[0]
    tuition_rows = [v for v in harvard.values if v.field == "tuition_and_fees"]
    assert {v.applicant_type for v in tuition_rows} == {INTERNATIONAL, DOMESTIC}


def test_net_price_is_never_ingested(sample_records):
    harvard = sample_records[0]
    for value in harvard.values:
        assert "net_price" not in value.field
        assert "avg_net_price" not in value.field


def test_field_map_contains_no_net_price():
    for api_field in FIELD_MAP:
        assert "net_price" not in api_field
        assert "avg_net_price" not in api_field


def test_missing_values_stay_unknown_not_zero(sample_records):
    college = sample_records[1]
    assert college.values == []  # no row, and certainly no zeros


def test_null_identity_fields_pass_through(sample_records):
    college = sample_records[1]
    assert college.city is None
    assert college.website is None
    assert college.latitude is None


def test_bare_website_is_normalized_to_https():
    """Many schools return a bare hostname; catalog.school requires a URL."""
    harvard = map_record(SAMPLE_PAYLOAD["results"][0])
    assert harvard.website == "https://www.harvard.edu"


def test_website_spaces_are_encoded():
    """Nine South University campuses have raw spaces; the check refuses one."""
    raw = dict(SAMPLE_PAYLOAD["results"][0])
    raw["school.school_url"] = (
        "www.southuniversity.edu/west-palm-beach#location=West Palm Beach, FL"
    )
    record = map_record(raw)
    assert record.website == (
        "https://www.southuniversity.edu/west-palm-beach#location=West%20Palm%20Beach,%20FL"
    )
    assert " " not in record.website


def test_raw_payload_fixture_is_valid():
    assert SAMPLE_PAYLOAD["metadata"]["total"] == 2


def test_living_costs_are_applicant_type_any(sample_records):
    """Room and board and other living costs aren't residency-priced (ADR 0007)."""
    harvard = sample_records[0]
    for field in (
        "housing",
        "other_living_costs",
        "housing_off_campus",
        "other_living_costs_off_campus",
    ):
        rows = [v for v in harvard.values if v.field == field]
        assert len(rows) == 1
        assert rows[0].applicant_type == ANY


def test_no_off_campus_fallback():
    """On-campus fields (#45): off-campus figures never fill a missing on-campus part."""
    raw = dict(SAMPLE_PAYLOAD["results"][0])
    raw.pop(ROOM_BOARD)  # off-campus roomboard is present in conftest's payload
    record = map_record(raw)
    by_field = {v.field: v for v in record.values}
    assert "housing" not in by_field
    assert by_field["other_living_costs"].value == 6427.0  # books + otherexpense.oncampus intact
    # The off-campus value is stored under its own field, never in `housing` (#47).
    assert by_field["housing_off_campus"].value == 18000.0


def test_other_living_costs_is_never_a_partial_sum():
    for missing in (BOOKS, OTHER_EXP):
        raw = dict(SAMPLE_PAYLOAD["results"][0])
        raw[missing] = None
        record = map_record(raw)
        by_field = {v.field: v for v in record.values}
        assert "other_living_costs" not in by_field
        assert "housing" in by_field  # housing itself is complete
    # A boolean is not a numeric amount.
    raw = dict(SAMPLE_PAYLOAD["results"][0])
    raw[BOOKS] = True
    assert "other_living_costs" not in {v.field for v in map_record(raw).values}


def test_only_off_campus_figures_map_to_separate_off_campus_fields():
    """Commuter-style school (#47): off-campus pair maps, on-campus fields stay absent."""
    raw = {
        "id": 999999,
        "school.name": "Off Campus Only",
        ROOM_BOARD: None,
        OTHER_EXP: None,
        BOOKS: 1500,
        ROOM_BOARD_OFF: 14000,
        OTHER_EXP_OFF: 4000,
    }
    by_field = {v.field: v for v in map_record(raw).values}
    assert "housing" not in by_field
    assert "other_living_costs" not in by_field
    assert by_field["housing_off_campus"].value == 14000.0
    assert by_field["other_living_costs_off_campus"].value == 5500.0


def test_other_living_costs_off_campus_is_never_a_partial_sum():
    for missing in (BOOKS, OTHER_EXP_OFF):
        raw = dict(SAMPLE_PAYLOAD["results"][0])
        raw[missing] = None
        by_field = {v.field: v for v in map_record(raw).values}
        assert "other_living_costs_off_campus" not in by_field
    # `housing_off_campus` is complete on its own and is still mapped when books are missing.
    raw = dict(SAMPLE_PAYLOAD["results"][0])
    raw[BOOKS] = None
    by_field = {v.field: v for v in map_record(raw).values}
    assert by_field["housing_off_campus"].value == 18000.0


def test_other_living_costs_source_url_points_to_both_fields():
    record = map_record(SAMPLE_PAYLOAD["results"][0])
    by_field = {v.field: v for v in record.values}
    url = by_field["other_living_costs"].source_url
    assert url is not None and " " not in url and "api_key" not in url
    assert url.startswith("https://api.data.gov/ed/collegescorecard/v1/schools?")
    assert "id=166027" in url
    assert BOOKS in url and OTHER_EXP in url
    assert by_field["housing"].source_url is None
    assert other_living_costs_source_url("https://example.test/api/", "42") == (
        "https://example.test/api/schools?id=42"
        "&fields=id,latest.cost.booksupply,latest.cost.otherexpense.oncampus"
    )


def test_off_campus_living_sum_source_url_points_to_both_fields():
    record = map_record(SAMPLE_PAYLOAD["results"][0])
    by_field = {v.field: v for v in record.values}
    url = by_field["other_living_costs_off_campus"].source_url
    assert url is not None and " " not in url and "api_key" not in url
    assert url.startswith("https://api.data.gov/ed/collegescorecard/v1/schools?")
    assert "id=166027" in url
    assert BOOKS in url and OTHER_EXP_OFF in url
    assert OTHER_EXP not in url  # on-campus expense is not an input to the off-campus sum
    assert by_field["housing_off_campus"].source_url is None
    assert other_living_costs_off_campus_source_url("https://example.test/api/", "42") == (
        "https://example.test/api/schools?id=42"
        "&fields=id,latest.cost.booksupply,latest.cost.otherexpense.offcampus"
    )
