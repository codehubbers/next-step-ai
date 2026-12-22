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


def test_profile_schema_is_published_for_the_web_app():
    schema = client.get("/openapi.json").json()

    assert "Profile" in schema["components"]["schemas"]
