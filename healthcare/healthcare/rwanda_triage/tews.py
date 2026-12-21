# -*- coding: utf-8 -*-
"""
Authoritative Rwanda TEWS scoring and triage categorisation.

Source: the Rwanda four-page triage PDF, as transcribed in "TEWS Scoring Tables:
Adult, Maternity, Child and Infant Triage" (19 Nov 2026).

Rulings confirmed on 19 Nov 2026:
  * A blank cell in a scoring table means that row has no band at that score.
    It does not mean "not recorded".
  * Temperature scores 2 below 35, 0 from 35 to 38.4, and 2 above 38.4 on
    every form.
  * Age 3 years belongs to Infant.
  * The consciousness row is called AVUP (the DocType field is still `avpu`).

Do not change thresholds without clinical approval.
"""

from datetime import date, datetime
from typing import Any

FORMS = ("Adult", "Child", "Infant", "Maternity")
ADULT_LIKE = ("Adult", "Maternity")  # same values, and both score SBP

# Age groups, in completed months on the arrival date.
INFANT_MAX_MONTHS = 36   # 0-3 years; exactly 3 years is Infant
CHILD_MAX_MONTHS = 144   # over 3 up to and including 12 years; over 12 is Adult

TEMP_LOW_BELOW = 35
TEMP_HIGH_ABOVE = 38.4
SPO2_RED_BELOW = 92

# Agreed at the 4 December 2026 check-in.
GLUCOSE_RED_BELOW = 60  # mg/dL. A blood glucose reading below this is an emergency (RED).
# Severe dehydration: any ONE of these signs is enough. It is an emergency (RED) on these forms.
DEHYDRATION_SIGNS = ("dehydration_skin_pinch", "dehydration_lethargy", "dehydration_sunken_eyes")
DEHYDRATION_FORMS = ("Adult",)

# Mobility is stored as its score. Adults/maternity: 0 walking, 1 with help or
# wheelchair, 2 stretcher or immobile. Child/infant: 0 normal for age, 2 unable
# to move as normal (there is no 1).
VALID_MOBILITY = {
    "Adult": (0, 1, 2),
    "Maternity": (0, 1, 2),
    "Child": (0, 2),
    "Infant": (0, 2),
}

# Each band list is ((upper_bound_exclusive, score), ...) in ascending order;
# a value at or above the last bound takes the fallback score.
# Written from the lower edge of each band so integer vitals leave no gaps.
ADULT_RR = (((9, 2), (15, 0), (21, 1), (30, 2)), 3)
ADULT_HR = (((41, 2), (51, 1), (101, 0), (111, 1), (130, 2)), 3)
ADULT_SBP = (((71, 3), (81, 2), (101, 1), (200, 0)), 2)

CHILD_RR = (((15, 3), (17, 2), (22, 0), (27, 1)), 2)
CHILD_HR = (((60, 3), (80, 2), (100, 0), (130, 1)), 2)

INFANT_RR = (((20, 3), (26, 2), (40, 0), (50, 1)), 2)
INFANT_HR = (((70, 3), (80, 2), (131, 0), (160, 1)), 2)

RR_BANDS = {
    "Adult": ADULT_RR, "Maternity": ADULT_RR,
    "Child": CHILD_RR, "Infant": INFANT_RR,
}
HR_BANDS = {
    "Adult": ADULT_HR, "Maternity": ADULT_HR,
    "Child": CHILD_HR, "Infant": INFANT_HR,
}

AVUP_SCORES = {
    "Alert": 0,
    "Voice": 1,
    "Reacts to Voice": 1,
    "React to Voice": 1,
    "Pain": 2,
    "Reacts to Pain": 2,
    "React to pain": 2,
    "Confused": 2,
    "Unresponsive": 3,
}


# Emergency signs from the age-specific forms.
BASE_EMERGENCY_FIELDS = (
    "alarm_not_breathing",
    "alarm_obstructed_breathing",
    "alarm_severe_resp_distress",
    "alarm_cardiac_arrest",
    "alarm_hemorrhage_uncontrolled",
    "alarm_stab_gunshot",
    "alarm_lethargic",
    "alarm_weak_fast_pulse",
    "alarm_cap_refill_3sec",
    "alarm_cold_hands",
    "alarm_convulsion",
    "alarm_coma",
    "alarm_hypoglycemia",
    "alarm_purpuric_rash",
    "alarm_burn_face_inhalation",
)

CHILD_INFANT_EMERGENCY_FIELDS = (
    "alarm_not_breathing_weak",
    "alarm_central_cyanosis",
    "alarm_pulse_low_absent",
)

MATERNITY_EMERGENCY_FIELDS = (
    "alarm_prolapsed_cord",
    "alarm_no_fetal_movement",
    "alarm_bandel_ring",
    "alarm_abnormal_ctg",
    "alarm_stab_gunshot_maternity",
    "alarm_imminent_birth",
)


# Very urgent signs: positive finding routes to ORANGE
# when TEWS is in the 0-4 pathway.
VERY_URGENT_FIELDS = {
    "Adult": (
        "yellow_focal_neuro", "yellow_altered_mental",
        "yellow_chest_pain", "yellow_poisoning",
        "yellow_coughing_blood", "yellow_diabetic_high",
        "yellow_aggression", "yellow_acute_sob",
        "yellow_severe_pain", "yellow_burn_20_urgent",
        "yellow_fracture_open", "yellow_threatened_limb",
        "yellow_eye_injury", "yellow_large_joint_disloc",
        "yellow_severe_mechanism", "yellow_abdominal_trauma",
    ),
    "Child": (
        "yellow_focal_neuro", "yellow_altered_mental",
        "yellow_chest_pain", "yellow_poisoning",
        "yellow_coughing_blood", "yellow_diabetic_high",
        "yellow_aggression", "yellow_acute_sob",
        "yellow_severe_pain", "yellow_burn_20_urgent",
        "yellow_fracture_open", "yellow_threatened_limb",
        "yellow_eye_injury", "yellow_large_joint_disloc",
        "yellow_severe_mechanism", "yellow_abdominal_trauma",
    ),
    "Infant": (
        "yellow_more_sleep", "yellow_focal_neuro",
        "yellow_inconsolable_cry", "yellow_floppy_irritable",
        "yellow_chest_pain", "yellow_poisoning",
        "yellow_tiny_baby", "yellow_burn_10_urgent",
        "yellow_fracture_open", "yellow_threatened_limb",
        "yellow_eye_injury", "yellow_large_joint_disloc",
        "yellow_severe_mechanism",
    ),
    "Maternity": (
        "yellow_multipara_active_labour",
        "yellow_uterine_contraction", "yellow_rom",
        "yellow_decreased_fetal_movements",
        "yellow_bleeding_spotting", "yellow_preterm_labour",
        "yellow_contraction_planned_cs", "yellow_preeclampsia",
        "yellow_altered_mental", "yellow_burn_20_urgent",
        "yellow_poisoning", "yellow_fracture_open",
        "yellow_large_joint_disloc", "yellow_major_trauma",
        "yellow_coughing_blood",
        "yellow_abdominal_trauma_severe_pain",
    ),
}


# Urgent signs: positive finding routes to YELLOW
# when TEWS is 0-2 and there are no very urgent signs.
URGENT_FIELDS = {
    "Adult": (
        "green_cant_drink", "green_very_pale",
        "green_resp_distress", "green_diabetic_high",
        "green_malnutrition", "green_moderate_pain",
        "green_disloc_finger_toe", "green_fracture_closed",
        "green_burn_no_urgency",
    ),
    "Child": (
        "green_cant_drink", "green_very_pale",
        "green_resp_distress", "green_diabetic_high",
        "green_malnutrition", "green_moderate_pain",
        "green_disloc_finger_toe", "green_fracture_closed",
        "green_burn_no_urgency",
    ),
    "Infant": (
        "green_pitting_oedema", "green_cant_drink",
        "green_severe_pallor", "green_resp_distress",
        "green_known_diabetes", "green_malnutrition",
        "green_diarrhea_vomiting", "green_disloc_finger_toe",
        "green_fracture_closed", "green_burn_no_urgency",
        "green_moderate_pain",
    ),
    "Maternity": (
        "green_active_labor", "green_miscarriage",
        "green_malpresentation", "green_planned_cs_multiple",
        "green_rom_above_6hr", "green_cant_drink",
        "green_known_diabetes", "green_malnutrition",
        "green_fracture_closed_moderate_pain",
        "green_burn_no_urgency",
    ),
}


# --------------------------------------------------------------------------
# Reading values
# --------------------------------------------------------------------------

def _value(data: Any, fieldname: str):
    # Works for a plain dict and for a Frappe Document.
    return data.get(fieldname)


def _number(data: Any, fieldname: str):
    value = _value(data, fieldname)
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _measurement(data: Any, fieldname: str):
    """
    A measured vital sign, or None when it has not been recorded.

    Frappe stores an unset Int/Float field as 0, and a living patient cannot
    have a respiratory rate, heart rate, blood pressure, temperature or SpO2 of
    0 (cardiac arrest is an emergency sign). So 0 or less means "not recorded".
    This is about input fields only; it has nothing to do with blank cells in
    the scoring tables.
    """
    number = _number(data, fieldname)
    if number is None or number <= 0:
        return None
    return number


def _has_choice(data: Any, fieldname: str):
    value = _value(data, fieldname)
    return value is not None and str(value).strip() != ""


def _checked(data: Any, fields):
    return any(bool(_value(data, fieldname)) for fieldname in fields)


def _band_score(value: float, bands):
    limits, fallback = bands
    for upper_exclusive, score in limits:
        if value < upper_exclusive:
            return score
    return fallback


def _temperature_score(temperature: float):
    if temperature < TEMP_LOW_BELOW or temperature > TEMP_HIGH_ABOVE:
        return 2
    return 0


def _age_emergency_fields(form_type):
    fields = list(BASE_EMERGENCY_FIELDS)

    if form_type in ("Child", "Infant"):
        fields.extend(CHILD_INFANT_EMERGENCY_FIELDS)
    elif form_type == "Maternity":
        fields.extend(MATERNITY_EMERGENCY_FIELDS)

    return tuple(fields)


# --------------------------------------------------------------------------
# Patient group from age
# --------------------------------------------------------------------------

def _to_date(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def age_in_months(date_of_birth, on_date=None):
    """Completed months between the date of birth and on_date (default today)."""
    dob = _to_date(date_of_birth)
    if dob is None:
        return None

    on = _to_date(on_date) or date.today()
    if dob > on:
        raise ValueError("Date of birth is after the arrival date.")

    months = (on.year - dob.year) * 12 + (on.month - dob.month)
    if on.day < dob.day:
        months -= 1
    return months


def detect_form_type(date_of_birth, is_maternity, on_date=None):
    """
    Maternity for a maternity patient of any age, otherwise by age:
    Infant up to and including 3 years, Child up to and including 12 years,
    Adult over 12 years.
    """
    if is_maternity:
        return "Maternity"

    months = age_in_months(date_of_birth, on_date)
    if months is None:
        raise ValueError("Date of birth is required to choose the triage form.")

    if months <= INFANT_MAX_MONTHS:
        return "Infant"
    if months <= CHILD_MAX_MONTHS:
        return "Child"
    return "Adult"


# --------------------------------------------------------------------------
# TEWS
# --------------------------------------------------------------------------

def calculate_tews(form_type: str, data: Any):
    """
    Return component scores and total.

    `total` is None when a required observation has not been recorded. A
    recorded value is always scored; a missing one is never treated as zero.
    SBP is scored on the adult and maternity forms only.
    """

    if form_type not in FORMS:
        raise ValueError(f"Unsupported form type: {form_type}")

    adult_like = form_type in ADULT_LIKE

    missing = []
    if not _has_choice(data, "mobility"):
        missing.append("mobility")
    if _measurement(data, "rr") is None:
        missing.append("rr")
    if _measurement(data, "hr") is None:
        missing.append("hr")
    if adult_like and _measurement(data, "sbp") is None:
        missing.append("sbp")
    if _measurement(data, "temperature") is None:
        missing.append("temperature")
    if not _has_choice(data, "avpu"):
        missing.append("avpu")

    avup = _value(data, "avpu")
    if "avpu" not in missing and avup not in AVUP_SCORES:
        missing.append("avpu")

    if missing:
        return {
            "complete": False,
            "missing_fields": missing,
            "component_scores": {},
            "total": None,
        }

    mobility = _number(data, "mobility")
    if mobility not in VALID_MOBILITY[form_type]:
        allowed = ", ".join(str(v) for v in VALID_MOBILITY[form_type])
        raise ValueError(
            f"{form_type} mobility must be one of {allowed}."
        )

    scores = {
        "mobility_score": int(mobility),
        "rr_score": _band_score(_measurement(data, "rr"), RR_BANDS[form_type]),
        "hr_score": _band_score(_measurement(data, "hr"), HR_BANDS[form_type]),
    }

    if adult_like:
        scores["sbp_score"] = _band_score(_measurement(data, "sbp"), ADULT_SBP)

    scores["temp_score"] = _temperature_score(_measurement(data, "temperature"))
    scores["avpu_score"] = AVUP_SCORES[avup]
    scores["trauma_score"] = 1 if bool(_value(data, "trauma")) else 0

    return {
        "complete": True,
        "missing_fields": [],
        "component_scores": scores,
        "total": sum(scores.values()),
    }


def component_scores_so_far(form_type: str, data: Any):
    """Score of each sign that has been entered, even when the others are still missing.

    The TEWS total is only given when every required observation is in (see calculate_tews), but
    each sign's own score shows as soon as that sign is filled. A complete set gives exactly the
    scores calculate_tews gives.
    """
    if form_type not in FORMS:
        return {}

    try:
        result = calculate_tews(form_type, data)
    except ValueError:
        result = None
    if result and result.get("complete"):
        return dict(result["component_scores"])

    scores = {}
    mobility = _number(data, "mobility")
    if mobility is not None and mobility in VALID_MOBILITY[form_type]:
        scores["mobility_score"] = int(mobility)
    rr = _measurement(data, "rr")
    if rr is not None:
        scores["rr_score"] = _band_score(rr, RR_BANDS[form_type])
    hr = _measurement(data, "hr")
    if hr is not None:
        scores["hr_score"] = _band_score(hr, HR_BANDS[form_type])
    sbp = _measurement(data, "sbp")
    if form_type in ADULT_LIKE and sbp is not None:
        scores["sbp_score"] = _band_score(sbp, ADULT_SBP)
    temperature = _measurement(data, "temperature")
    if temperature is not None:
        scores["temp_score"] = _temperature_score(temperature)
    avup = _value(data, "avpu")
    if _has_choice(data, "avpu") and avup in AVUP_SCORES:
        scores["avpu_score"] = AVUP_SCORES[avup]
    if bool(_value(data, "trauma")):
        scores["trauma_score"] = 1
    return scores


def determine_triage_color(form_type: str, data: Any, tews_result: dict):
    """
    Apply the emergency, TEWS and danger-sign decision pathway.
    """

    if form_type not in VERY_URGENT_FIELDS:
        raise ValueError(f"Unsupported form type: {form_type}")

    # Emergency alarm signs take precedence over the score.
    if _checked(data, _age_emergency_fields(form_type)):
        return "RED"

    spo2 = _measurement(data, "spo2")
    if spo2 is not None and spo2 < SPO2_RED_BELOW:
        return "RED"

    if has_low_glucose(data) or has_severe_dehydration(form_type, data):
        return "RED"

    if not tews_result or not tews_result.get("complete"):
        return None

    total = tews_result["total"]

    if total >= 7:
        return "RED"

    if total >= 5:
        return "ORANGE"

    if _checked(data, VERY_URGENT_FIELDS[form_type]):
        return "ORANGE"

    if total >= 3:
        return "YELLOW"

    if _checked(data, URGENT_FIELDS[form_type]):
        return "YELLOW"

    return "GREEN"


# --------------------------------------------------------------------------
# Glucose, severe dehydration, signs the system ticks itself, and the section flow
# (agreed at the 4 December 2026 check-in)
# --------------------------------------------------------------------------

def has_low_glucose(data: Any):
    """A blood glucose reading below 60 mg/dL. Blank or 0 means not recorded."""
    glucose = _measurement(data, "glucose")
    return glucose is not None and glucose < GLUCOSE_RED_BELOW


def has_severe_dehydration(form_type: str, data: Any):
    """Any one dehydration sign selects severe dehydration (on the forms in DEHYDRATION_FORMS)."""
    return form_type in DEHYDRATION_FORMS and _checked(data, DEHYDRATION_SIGNS)


# Yes/No answers (agreed at the 4 December 2026 check-in). The choice field is what the nurse sees;
# the old tick field next to it is kept in step so everything that reads it keeps working.
YES_NO_ANSWERS = {
    "trauma_answer": "trauma",
    "yellow_severe_mechanism_answer": "yellow_severe_mechanism",
    "yellow_focal_neuro_answer": "yellow_focal_neuro",
}


def _answer(data: Any, answer_field: str):
    """'Yes', 'No' or None (not answered)."""
    value = str(_value(data, answer_field) or "").strip()
    return value if value in ("Yes", "No") else None


def trauma_answered(data: Any):
    return _answer(data, "trauma_answer") is not None


class _WithAnswers:
    """The form as the rules should read it: an answered Yes/No overrides its tick field."""

    def __init__(self, data):
        self._data = data

    def get(self, key, default=None):
        for answer_field, tick_field in YES_NO_ANSWERS.items():
            if key == tick_field:
                answer = _answer(self._data, answer_field)
                if answer is not None:
                    return 1 if answer == "Yes" else 0
        return self._data.get(key, default)


def calculate_tews_answered(form_type: str, data: Any):
    """calculate_tews, but the total also waits until Trauma is answered Yes or No."""
    result = calculate_tews(form_type, _WithAnswers(data))
    if result.get("complete") and not trauma_answered(data):
        return {"complete": False, "missing_fields": ["trauma_answer"], "component_scores": {}, "total": None}
    return result


def has_emergency_sign(form_type: str, data: Any):
    """An emergency sign, a glucose below 60 or severe dehydration. SpO2 is left out on purpose:
    it is typed in the TEWS section, which must not disappear while the nurse is typing it."""
    return (
        _checked(data, _age_emergency_fields(form_type))
        or has_low_glucose(data)
        or has_severe_dehydration(form_type, data)
    )


def derive_signs(form_type: str, data: Any):
    """Signs the system ticks by itself, as {fieldname: value} to store.

    severe_dehydration follows the three dehydration signs. When a glucose reading is recorded
    the hypoglycaemia sign follows it both ways: below 60 ticks it, 60 or more clears it.
    With no reading recorded the sign is left as the nurse set it.
    """
    derived = {"severe_dehydration": 1 if has_severe_dehydration(form_type, data) else 0}
    if _measurement(data, "glucose") is not None:
        derived["alarm_hypoglycemia"] = 1 if has_low_glucose(data) else 0

    # "No emergency sign present" can never stand beside a sign that is present: it clears itself.
    other_signs = [f for f in _age_emergency_fields(form_type) if f != "alarm_hypoglycemia"]
    hypoglycaemia = derived.get("alarm_hypoglycemia", 1 if bool(_value(data, "alarm_hypoglycemia")) else 0)
    if _checked(data, other_signs) or hypoglycaemia or has_low_glucose(data) or has_severe_dehydration(form_type, data):
        derived["no_emergency_sign"] = 0

    for answer_field, tick_field in YES_NO_ANSWERS.items():
        answer = _answer(data, answer_field)
        if answer is not None:
            derived[tick_field] = 1 if answer == "Yes" else 0
    return derived


def submission_gaps(form_type: str, data: Any, override: bool = False):
    """Observations still missing before the assessment can be submitted ([] = nothing missing).

    An emergency sign, SpO2 under 92 or a documented manual override already gives a colour,
    so nothing else is required then. Adult and maternity also need the diastolic pressure.
    """
    if override or has_emergency_sign(form_type, data):
        return []
    spo2 = _measurement(data, "spo2")
    if spo2 is not None and spo2 < SPO2_RED_BELOW:
        return []

    # The emergency signs must have been answered: a sign ticked (handled above) or "none present".
    gaps = [] if _checked(data, ("no_emergency_sign",)) else ["no_emergency_sign"]
    gaps += list(calculate_tews(form_type, data).get("missing_fields", []))
    if not trauma_answered(data):
        gaps.append("trauma_answer")
    if form_type in ADULT_LIKE and _measurement(data, "bp_diastolic") is None:
        gaps.append("bp_diastolic")
    return gaps


def triage_state(form_type: str, data: Any):
    """Everything the screen needs while the nurse types, from the same rules as the server.

    Section flow: the TEWS section is shown while no emergency sign is selected; the very urgent
    signs once the TEWS is complete and is 0 to 4; the urgent signs when the TEWS is 0 to 2 and no
    very urgent sign is selected.
    """
    raw = data
    data = _WithAnswers(raw)  # an answered Yes/No counts, even before the tick field has caught up
    result = calculate_tews_answered(form_type, raw)
    colour = determine_triage_color(form_type, data, result)

    emergency = has_emergency_sign(form_type, data)
    complete = bool(result.get("complete"))
    total = result.get("total")

    answered_none = _checked(data, ("no_emergency_sign",))
    show_vitals = answered_none and not emergency  # the TEWS section opens once the emergency signs are answered
    show_very_urgent = show_vitals and complete and total <= 4
    very_urgent_selected = _checked(data, VERY_URGENT_FIELDS[form_type])
    show_urgent = show_very_urgent and total <= 2 and not very_urgent_selected

    return {
        "form_type": form_type,
        "colour": colour,
        "tews_total": total,
        "tews_complete": complete,
        "missing": result.get("missing_fields", []),
        "component_scores": {
            name: score for name, score in component_scores_so_far(form_type, data).items()
            if name != "trauma_score" or trauma_answered(raw)
        },
        "emergency": emergency,
        "emergency_answered": emergency or answered_none,
        "derived": derive_signs(form_type, raw),
        "show_vitals": show_vitals,
        "show_very_urgent": show_very_urgent,
        "show_urgent": show_urgent,
    }
