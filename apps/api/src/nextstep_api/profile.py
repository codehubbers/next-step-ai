"""The student profile: the contract between the conversation, the check screen and matching.

Issue #11. Once the gateway (#10) exists, the LLM fills this in from the student's own words; the
web app (#16) shows it for the student to check and correct before anything is computed; matching
(#12) and the cost model (#13) read it.

Rules this module keeps:

- Grades are stored exactly as the student gives them, with the system they belong to. Nothing is
  converted between systems: how to do that honestly is an open question in docs/roadmap.md, and
  the phase 1 matching rules don't use grades.
- Test scores and the budget are optional. Missing means unknown, never zero.
- The endpoint checks and cleans a profile and sends it back. It stores nothing and logs nothing
  from the request: in phase 1 the profile lives in the browser session, and students can be
  minors (docs/architecture.md, Personal data).
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from nextstep_api import countries


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _upper(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().upper()
    return value


def _country_alias(value: Any) -> Any:
    if isinstance(value, str):
        code = value.strip().upper()
        return countries.ALIASES.get(code, code)
    return value


def _known_country(code: str) -> str:
    if code not in countries.ISO_3166_ALPHA_2:
        raise ValueError(
            f"{code!r} isn't an ISO 3166-1 country code; use two letters, e.g. US or GB"
        )
    return code


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
OptionalShortText = Annotated[ShortText | None, BeforeValidator(_blank_to_none)]
OptionalLongText = Annotated[LongText | None, BeforeValidator(_blank_to_none)]
# Uppercased, aliases resolved (UK -> GB), then checked against ISO 3166-1, which also gives
# "USA" a clear message. The schema still publishes the two-letter pattern for the web app.
CountryCode = Annotated[
    str,
    BeforeValidator(_country_alias),
    AfterValidator(_known_country),
    WithJsonSchema({"type": "string", "pattern": "^[A-Z]{2}$"}),
]


class _Model(BaseModel):
    # Unknown fields are an error, so a misspelled field fails loudly instead of being dropped.
    # NaN and Infinity are rejected: ge/le don't catch NaN, and the response couldn't be sent.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


# Numeric fields are strict, so only real numbers pass: `true` is not 1 and "3.7" is not 3.7.


# Grades: one shape per grading system, chosen by `grading_system`.


class UsGpa(_Model):
    grading_system: Literal["us_gpa_4"]
    gpa: float = Field(ge=0, le=4, strict=True, description="Unweighted GPA on a 4.0 scale.")


class Percentage(_Model):
    grading_system: Literal["percentage"]
    percentage: float = Field(ge=0, le=100, strict=True)


class ALevelSubject(_Model):
    subject: ShortText
    grade: Annotated[Literal["A*", "A", "B", "C", "D", "E"], BeforeValidator(_upper)]


class ALevels(_Model):
    grading_system: Literal["a_levels"]
    subjects: list[ALevelSubject] = Field(min_length=1, max_length=10)


class IbSubject(_Model):
    subject: ShortText
    grade: int = Field(ge=1, le=7, strict=True)


class Ib(_Model):
    grading_system: Literal["ib"]
    subjects: list[IbSubject] = Field(default_factory=list, max_length=10)
    total: int | None = Field(
        default=None, ge=0, le=45, strict=True, description="Diploma total out of 45."
    )

    @model_validator(mode="after")
    def _needs_subjects_or_total(self) -> "Ib":
        if not self.subjects and self.total is None:
            raise ValueError("IB grades need subject grades, a total out of 45, or both")
        return self


class OtherGrades(_Model):
    grading_system: Literal["other"]
    grade: ShortText = Field(description="The grade as the student gives it.")
    note: LongText = Field(description="Which grading system it is, e.g. its name and scale.")


Grades = Annotated[
    UsGpa | Percentage | ALevels | Ib | OtherGrades,
    Field(discriminator="grading_system"),
]


class AdmissionTestScores(_Model):
    """Admission tests only. English tests (TOEFL, IELTS) are requirements, not scores here."""

    sat_total: int | None = Field(
        default=None,
        ge=400,
        le=1600,
        strict=True,
        description="SAT total: reading and writing plus math.",
    )
    act_composite: int | None = Field(default=None, ge=1, le=36, strict=True)

    @field_validator("sat_total")
    @classmethod
    def _sat_steps_of_ten(cls, value: int | None) -> int | None:
        if value is not None and value % 10:
            raise ValueError("SAT total scores go up in steps of 10")
        return value


class Budget(_Model):
    yearly_amount: int = Field(
        ge=0,
        strict=True,
        description="The most the student's family can pay per year, in `currency`.",
    )
    # Explicit so another currency is a later change, not a migration of every profile.
    currency: Literal["USD"] = "USD"


class Profile(_Model):
    grades: Grades
    curriculum: OptionalShortText = Field(
        default=None, description="For example Cambridge International or Pakistani FSc."
    )
    test_scores: AdmissionTestScores | None = Field(
        default=None, description="Optional: without a score, matching uses admission rate alone."
    )
    budget: Budget | None = Field(
        default=None, description="Optional: missing means unknown, never zero."
    )
    intended_major: OptionalShortText = None
    target_countries: list[CountryCode] = Field(
        default_factory=list,
        max_length=20,
        description=(
            "Where the student wants to study: ISO 3166-1 alpha-2 codes, e.g. US or GB "
            "(UK is accepted and stored as GB). Any assigned code is valid, covered or not."
        ),
    )
    what_matters: OptionalLongText = Field(
        default=None,
        description="The answer to: what matters to you beyond grades and cost? (ADR 0004)",
    )

    @field_validator("target_countries")
    @classmethod
    def _drop_repeated_countries(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


router = APIRouter(prefix="/profile", tags=["profile"])


@router.post("/check")
def check_profile(profile: Profile) -> Profile:
    """Check a profile and send it back cleaned, or explain what's wrong with a 422.

    Nothing is stored and nothing from the request is logged.
    """
    return profile
