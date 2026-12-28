import pytest
from fastapi.testclient import TestClient

from nextstep_api.main import app

client = TestClient(app)

A_LEVELS = {
    "grading_system": "a_levels",
    "subjects": [
        {"subject": "Mathematics", "grade": "A*"},
        {"subject": "Physics", "grade": "A"},
        {"subject": "Chemistry", "grade": "B"},
    ],
}


def check(profile: dict):
    return client.post("/profile/check", json=profile)


def error_locations(response) -> list[tuple]:
    return [tuple(error["loc"]) for error in response.json()["detail"]]


def test_full_profile_comes_back_cleaned():
    response = check(
        {
            "grades": {
                "grading_system": "a_levels",
                "subjects": [
                    {"subject": "  Mathematics ", "grade": "a*"},
                    {"subject": "Physics", "grade": " b "},
                ],
            },
            "curriculum": "  Cambridge International  ",
            "test_scores": {"sat_total": 1350, "act_composite": None},
            "budget": {"yearly_amount": 25000, "currency": "USD"},
            "intended_major": "Computer Science ",
            "target_countries": ["us", " US", "gb"],
            "what_matters": "   ",
        }
    )

    assert response.status_code == 200
    assert response.json() == {
        "grades": {
            "grading_system": "a_levels",
            "subjects": [
                {"subject": "Mathematics", "grade": "A*"},
                {"subject": "Physics", "grade": "B"},
            ],
        },
        "curriculum": "Cambridge International",
        "test_scores": {"sat_total": 1350, "act_composite": None},
        "budget": {"yearly_amount": 25000, "currency": "USD"},
        "intended_major": "Computer Science",
        "target_countries": ["US", "GB"],
        "what_matters": None,
    }


def test_profile_without_test_scores_is_valid():
    response = check({"grades": A_LEVELS, "budget": {"yearly_amount": 30000}})

    assert response.status_code == 200
    assert response.json()["test_scores"] is None


def test_missing_budget_stays_unknown_not_zero():
    response = check({"grades": A_LEVELS})

    assert response.status_code == 200
    assert response.json()["budget"] is None


def test_budget_currency_defaults_to_usd():
    response = check({"grades": A_LEVELS, "budget": {"yearly_amount": 0}})

    assert response.status_code == 200
    assert response.json()["budget"] == {"yearly_amount": 0, "currency": "USD"}


@pytest.mark.parametrize(
    "grades",
    [
        {"grading_system": "us_gpa_4", "gpa": 3.7},
        {"grading_system": "percentage", "percentage": 88.5},
        A_LEVELS,
        {"grading_system": "ib", "subjects": [{"subject": "Biology HL", "grade": 6}]},
        {"grading_system": "ib", "total": 38},
        {"grading_system": "other", "grade": "A1", "note": "Pakistani Matric, out of 1100"},
    ],
)
def test_each_grading_system_is_kept_as_given(grades):
    response = check({"grades": grades})

    assert response.status_code == 200
    assert response.json()["grades"]["grading_system"] == grades["grading_system"]


@pytest.mark.parametrize(
    ("profile", "location"),
    [
        ({"grades": {"grading_system": "gcse", "grade": "9"}}, ("body", "grades")),
        ({}, ("body", "grades")),
        (
            {"grades": {"grading_system": "us_gpa_4", "gpa": 4.5}},
            ("body", "grades", "us_gpa_4", "gpa"),
        ),
        (
            {"grades": {"grading_system": "percentage", "percentage": 101}},
            ("body", "grades", "percentage", "percentage"),
        ),
        (
            {
                "grades": {
                    "grading_system": "a_levels",
                    "subjects": [{"subject": "Art", "grade": "F"}],
                }
            },
            ("body", "grades", "a_levels", "subjects", 0, "grade"),
        ),
        (
            {"grades": {"grading_system": "a_levels", "subjects": []}},
            ("body", "grades", "a_levels", "subjects"),
        ),
        (
            {"grades": {"grading_system": "ib", "subjects": [{"subject": "Maths", "grade": 8}]}},
            ("body", "grades", "ib", "subjects", 0, "grade"),
        ),
        ({"grades": {"grading_system": "ib"}}, ("body", "grades", "ib")),
        (
            {"grades": {"grading_system": "other", "grade": "A1"}},
            ("body", "grades", "other", "note"),
        ),
        (
            {"grades": A_LEVELS, "test_scores": {"sat_total": 1700}},
            ("body", "test_scores", "sat_total"),
        ),
        (
            {"grades": A_LEVELS, "test_scores": {"sat_total": 1355}},
            ("body", "test_scores", "sat_total"),
        ),
        (
            {"grades": A_LEVELS, "test_scores": {"act_composite": 37}},
            ("body", "test_scores", "act_composite"),
        ),
        (
            {"grades": A_LEVELS, "test_scores": {"ielts": 7.5}},
            ("body", "test_scores", "ielts"),
        ),
        (
            {"grades": A_LEVELS, "budget": {"yearly_amount": -1}},
            ("body", "budget", "yearly_amount"),
        ),
        (
            {"grades": A_LEVELS, "budget": {"yearly_amount": 20000, "currency": "EUR"}},
            ("body", "budget", "currency"),
        ),
        ({"grades": A_LEVELS, "target_countries": ["USA"]}, ("body", "target_countries", 0)),
        ({"grades": A_LEVELS, "budjet": {"yearly_amount": 1}}, ("body", "budjet")),
    ],
)
def test_bad_profile_gets_422_naming_the_field(profile, location):
    response = check(profile)

    assert response.status_code == 422
    assert location in error_locations(response)
    assert all(error["msg"] for error in response.json()["detail"])


def test_error_messages_say_what_is_wrong():
    sat = check({"grades": A_LEVELS, "test_scores": {"sat_total": 1355}})
    ib = check({"grades": {"grading_system": "ib"}})

    assert "steps of 10" in sat.json()["detail"][0]["msg"]
    assert "total out of 45" in ib.json()["detail"][0]["msg"]


@pytest.mark.parametrize(
    ("raw_grades", "location"),
    [
        ('{"grading_system": "us_gpa_4", "gpa": NaN}', ("body", "grades", "us_gpa_4", "gpa")),
        ('{"grading_system": "us_gpa_4", "gpa": Infinity}', ("body", "grades", "us_gpa_4", "gpa")),
        (
            '{"grading_system": "percentage", "percentage": NaN}',
            ("body", "grades", "percentage", "percentage"),
        ),
        (
            '{"grading_system": "percentage", "percentage": -Infinity}',
            ("body", "grades", "percentage", "percentage"),
        ),
    ],
)
def test_nan_and_infinity_get_422_not_500(raw_grades, location):
    # Not valid JSON, but Python's parser accepts it, so a raw body can still carry it.
    response = client.post(
        "/profile/check",
        content='{"grades": ' + raw_grades + "}",
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert location in error_locations(response)
    assert "finite number" in response.json()["detail"][0]["msg"]
    assert response.json()["detail"][0]["input"] in ("nan", "inf", "-inf")


@pytest.mark.parametrize("value", [True, False, "3"])
@pytest.mark.parametrize(
    ("profile", "location"),
    [
        (
            lambda v: {"grades": {"grading_system": "us_gpa_4", "gpa": v}},
            ("body", "grades", "us_gpa_4", "gpa"),
        ),
        (
            lambda v: {"grades": {"grading_system": "percentage", "percentage": v}},
            ("body", "grades", "percentage", "percentage"),
        ),
        (
            lambda v: {
                "grades": {"grading_system": "ib", "subjects": [{"subject": "Maths", "grade": v}]}
            },
            ("body", "grades", "ib", "subjects", 0, "grade"),
        ),
        (
            lambda v: {"grades": {"grading_system": "ib", "total": v}},
            ("body", "grades", "ib", "total"),
        ),
        (
            lambda v: {"grades": A_LEVELS, "test_scores": {"sat_total": v}},
            ("body", "test_scores", "sat_total"),
        ),
        (
            lambda v: {"grades": A_LEVELS, "test_scores": {"act_composite": v}},
            ("body", "test_scores", "act_composite"),
        ),
        (
            lambda v: {"grades": A_LEVELS, "budget": {"yearly_amount": v}},
            ("body", "budget", "yearly_amount"),
        ),
    ],
)
def test_numbers_must_be_real_numbers(profile, location, value):
    response = check(profile(value))

    assert response.status_code == 422
    assert location in error_locations(response)


def test_whole_number_gpa_is_still_accepted():
    response = check({"grades": {"grading_system": "us_gpa_4", "gpa": 4}})

    assert response.status_code == 200
    assert response.json()["grades"]["gpa"] == 4.0


def test_uk_is_stored_as_gb_and_repeats_are_dropped_after_the_alias():
    response = check({"grades": A_LEVELS, "target_countries": ["uk", " UK ", "GB", "us"]})

    assert response.status_code == 200
    assert response.json()["target_countries"] == ["GB", "US"]


def test_countries_we_have_no_data_for_are_still_valid():
    # Coverage is matching's concern: a student may want countries the shortlist can't serve yet.
    response = check({"grades": A_LEVELS, "target_countries": ["CA", "AU", "DE", "PK"]})

    assert response.status_code == 200
    assert response.json()["target_countries"] == ["CA", "AU", "DE", "PK"]


@pytest.mark.parametrize("code", ["XX", "ZZ", "EU", "XK", "USA", "U"])
def test_codes_that_are_not_an_iso_country_get_422(code):
    response = check({"grades": A_LEVELS, "target_countries": ["US", code]})

    assert response.status_code == 422
    assert ("body", "target_countries", 1) in error_locations(response)
    assert "ISO 3166-1" in response.json()["detail"][0]["msg"]


def test_schema_still_publishes_the_two_letter_pattern():
    schema = client.get("/openapi.json").json()["components"]["schemas"]["Profile"]

    assert schema["properties"]["target_countries"]["items"]["pattern"] == "^[A-Z]{2}$"


def test_iso_list_has_every_assigned_code():
    from nextstep_api.countries import ALIASES, ISO_3166_ALPHA_2

    assert len(ISO_3166_ALPHA_2) == 249
    assert all(len(code) == 2 and code.isupper() for code in ISO_3166_ALPHA_2)
    assert all(target in ISO_3166_ALPHA_2 for target in ALIASES.values())
    assert not set(ALIASES) & ISO_3166_ALPHA_2


def test_profile_schema_is_published_for_the_web_app():
    schema = client.get("/openapi.json").json()

    assert "Profile" in schema["components"]["schemas"]
