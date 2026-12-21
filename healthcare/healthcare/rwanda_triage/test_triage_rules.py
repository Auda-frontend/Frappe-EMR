# -*- coding: utf-8 -*-
"""
Tests for the rules agreed at the 4 December 2026 check-in: blood glucose, severe dehydration,
signs the system ticks itself, required diastolic pressure, the section flow and the
answered-emergency-signs rule (a sign ticked, or "No Emergency Sign Present").

Runs with plain Python, no Frappe site needed (from the folder that holds tews.py):
    python3 -m unittest test_triage_rules -v
"""

import importlib.util
import os
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("tews", os.path.join(_HERE, "tews.py"))
tews = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tews)


def adult(**over):
    data = dict(mobility="0", rr=12, hr=80, sbp=120, bp_diastolic=70, temperature=36.8, avpu="Alert", trauma=0, no_emergency_sign=1, trauma_answer="No")
    data.update(over)
    return data


def child(**over):
    data = dict(mobility="0", rr=19, hr=90, temperature=36.8, avpu="Alert", trauma=0, no_emergency_sign=1, trauma_answer="No")
    data.update(over)
    return data


def infant(**over):
    data = dict(mobility="0", rr=30, hr=100, temperature=36.8, avpu="Alert", trauma=0, no_emergency_sign=1, trauma_answer="No")
    data.update(over)
    return data


def colour(form, data):
    return tews.determine_triage_color(form, data, tews.calculate_tews(form, data))


class GlucoseTests(unittest.TestCase):
    def test_below_60_is_red(self):
        for value in (59, 59.9, 30, 1):
            with self.subTest(value=value):
                self.assertEqual(colour("Adult", adult(glucose=value)), "RED")

    def test_60_and_above_is_not_an_emergency(self):
        for value in (60, 60.1, 95, 300):
            with self.subTest(value=value):
                self.assertEqual(colour("Adult", adult(glucose=value)), "GREEN")

    def test_not_recorded_is_not_an_emergency(self):
        for value in (0, None, "", "abc"):
            with self.subTest(value=value):
                self.assertEqual(colour("Adult", adult(glucose=value)), "GREEN")

    def test_red_even_when_the_vitals_are_incomplete(self):
        self.assertEqual(colour("Adult", {"glucose": 40}), "RED")

    def test_applies_on_every_form(self):
        self.assertEqual(colour("Child", child(glucose=50)), "RED")
        self.assertEqual(colour("Infant", infant(glucose=50)), "RED")
        self.assertEqual(colour("Maternity", adult(glucose=50)), "RED")

    def test_reading_is_independent_of_convulsion_and_coma(self):
        data = adult(glucose=50, alarm_convulsion=0, alarm_coma=0)
        self.assertEqual(colour("Adult", data), "RED")
        # the old readings tied to convulsion or coma do not decide anything
        self.assertEqual(colour("Adult", adult(convulsion_glucose=30, coma_glucose=30)), "GREEN")


class DehydrationTests(unittest.TestCase):
    def test_any_single_sign_is_severe_dehydration_and_red(self):
        for sign in tews.DEHYDRATION_SIGNS:
            with self.subTest(sign=sign):
                data = adult(**{sign: 1})
                self.assertTrue(tews.has_severe_dehydration("Adult", data))
                self.assertEqual(colour("Adult", data), "RED")
                self.assertEqual(tews.derive_signs("Adult", data)["severe_dehydration"], 1)

    def test_no_sign_is_not_severe_dehydration(self):
        data = adult()
        self.assertFalse(tews.has_severe_dehydration("Adult", data))
        self.assertEqual(tews.derive_signs("Adult", data)["severe_dehydration"], 0)
        self.assertEqual(colour("Adult", data), "GREEN")

    def test_unticking_all_signs_clears_it(self):
        data = adult(dehydration_skin_pinch=0, dehydration_lethargy=0, dehydration_sunken_eyes=0)
        self.assertEqual(tews.derive_signs("Adult", data)["severe_dehydration"], 0)

    def test_two_or_three_signs_are_still_red(self):
        self.assertEqual(colour("Adult", adult(dehydration_skin_pinch=1, dehydration_lethargy=1)), "RED")
        self.assertEqual(
            colour("Adult", adult(dehydration_skin_pinch=1, dehydration_lethargy=1, dehydration_sunken_eyes=1)), "RED"
        )

    def test_only_the_forms_in_dehydration_forms(self):
        # Agreed for the adult form. Child, infant and maternity are not changed.
        for form, make in (("Child", child), ("Infant", infant), ("Maternity", adult)):
            with self.subTest(form=form):
                data = make(dehydration_sunken_eyes=1)
                self.assertEqual(tews.derive_signs(form, data)["severe_dehydration"], 0)
                self.assertEqual(colour(form, data), "GREEN")


class DerivedSignTests(unittest.TestCase):
    def test_low_glucose_ticks_hypoglycaemia(self):
        self.assertEqual(tews.derive_signs("Adult", adult(glucose=55))["alarm_hypoglycemia"], 1)

    def test_glucose_of_60_or_more_clears_hypoglycaemia(self):
        for value in (60, 63, 100):
            with self.subTest(value=value):
                derived = tews.derive_signs("Adult", adult(glucose=value, alarm_hypoglycemia=1))
                self.assertEqual(derived["alarm_hypoglycemia"], 0)

    def test_the_tick_follows_the_reading_back_and_forth(self):
        self.assertEqual(tews.derive_signs("Adult", adult(glucose=59))["alarm_hypoglycemia"], 1)
        self.assertEqual(tews.derive_signs("Adult", adult(glucose=60))["alarm_hypoglycemia"], 0)
        self.assertEqual(tews.derive_signs("Adult", adult(glucose=45))["alarm_hypoglycemia"], 1)

    def test_no_reading_leaves_a_manual_tick_alone(self):
        for value in (0, None, ""):
            with self.subTest(value=value):
                self.assertNotIn("alarm_hypoglycemia", tews.derive_signs("Adult", adult(glucose=value, alarm_hypoglycemia=1)))
        self.assertEqual(colour("Adult", adult(alarm_hypoglycemia=1)), "RED")

    def test_cleared_tick_gives_a_normal_colour(self):
        data = adult(glucose=63, alarm_hypoglycemia=1)
        data.update(tews.derive_signs("Adult", data))
        self.assertEqual(colour("Adult", data), "GREEN")


class PartialScoreTests(unittest.TestCase):
    """Each sign scores as soon as it is entered; the total waits for a complete set."""

    def test_one_sign_scores_alone_on_every_form(self):
        for form, rr, expected in (("Adult", 22, 2), ("Maternity", 30, 3), ("Child", 27, 2), ("Infant", 19, 3)):
            with self.subTest(form=form):
                self.assertEqual(tews.component_scores_so_far(form, {"rr": rr}), {"rr_score": expected})

    def test_each_sign_on_its_own(self):
        self.assertEqual(tews.component_scores_so_far("Infant", {"hr": 69}), {"hr_score": 3})
        self.assertEqual(tews.component_scores_so_far("Child", {"hr": 130}), {"hr_score": 2})
        self.assertEqual(tews.component_scores_so_far("Maternity", {"sbp": 200}), {"sbp_score": 2})
        self.assertEqual(tews.component_scores_so_far("Adult", {"temperature": 34.9}), {"temp_score": 2})
        self.assertEqual(tews.component_scores_so_far("Child", {"avpu": "Voice"}), {"avpu_score": 1})
        self.assertEqual(tews.component_scores_so_far("Infant", {"mobility": "2"}), {"mobility_score": 2})
        self.assertEqual(tews.component_scores_so_far("Adult", {"trauma": 1}), {"trauma_score": 1})

    def test_sbp_is_not_scored_for_child_and_infant(self):
        for form in ("Child", "Infant"):
            self.assertEqual(tews.component_scores_so_far(form, {"sbp": 90}), {})

    def test_blank_zero_and_invalid_values_score_nothing(self):
        self.assertEqual(tews.component_scores_so_far("Adult", {"rr": 0, "hr": None, "temperature": "", "avpu": "", "mobility": ""}), {})
        self.assertEqual(tews.component_scores_so_far("Child", {"mobility": "1"}), {})  # 1 is not a child option
        self.assertEqual(tews.component_scores_so_far("Adult", {"avpu": "Sleepy"}), {})
        self.assertEqual(tews.component_scores_so_far("Other", {"rr": 20}), {})

    def test_partial_entry_has_scores_but_no_total_and_no_colour(self):
        state = tews.triage_state("Infant", {"form_type": "Infant", "hr": 69, "rr": 19})
        self.assertEqual(state["component_scores"], {"hr_score": 3, "rr_score": 3})
        self.assertIsNone(state["tews_total"])
        self.assertFalse(state["tews_complete"])
        self.assertIsNone(state["colour"])
        self.assertEqual(set(state["missing"]), {"mobility", "temperature", "avpu"})

    def test_a_complete_set_matches_calculate_tews_exactly(self):
        cases = [("Adult", adult(mobility="1", rr=22, hr=105, sbp=95, temperature=38.6, avpu="Pain", trauma=1)),
                 ("Child", child(rr=27, hr=130, avpu="Voice")), ("Infant", infant(rr=19, hr=69, temperature=34.9)),
                 ("Maternity", adult(sbp=200, hr=129, trauma=1))]
        for form, data in cases:
            with self.subTest(form=form):
                self.assertEqual(tews.component_scores_so_far(form, data), tews.calculate_tews(form, data)["component_scores"])

    def test_the_total_still_needs_every_observation(self):
        self.assertIsNone(tews.calculate_tews("Child", {"mobility": "0", "rr": 19, "hr": 90, "avpu": "Alert"})["total"])


class EmergencySignTests(unittest.TestCase):
    def test_signs_that_count(self):
        self.assertTrue(tews.has_emergency_sign("Adult", adult(alarm_not_breathing=1)))
        self.assertTrue(tews.has_emergency_sign("Adult", adult(glucose=50)))
        self.assertTrue(tews.has_emergency_sign("Adult", adult(dehydration_lethargy=1)))
        self.assertTrue(tews.has_emergency_sign("Maternity", adult(alarm_prolapsed_cord=1)))

    def test_nothing_selected(self):
        self.assertFalse(tews.has_emergency_sign("Adult", adult()))

    def test_spo2_does_not_hide_the_section_it_is_typed_in(self):
        data = adult(spo2=88)
        self.assertFalse(tews.has_emergency_sign("Adult", data))
        self.assertEqual(colour("Adult", data), "RED")  # still RED for the patient

    def test_a_sign_of_another_group_does_not_count(self):
        self.assertFalse(tews.has_emergency_sign("Adult", adult(alarm_prolapsed_cord=1)))


class SubmissionGapTests(unittest.TestCase):
    def test_complete_adult_has_no_gaps(self):
        self.assertEqual(tews.submission_gaps("Adult", adult()), [])

    def test_adult_and_maternity_need_the_diastolic(self):
        for form in ("Adult", "Maternity"):
            for blank in (None, 0, ""):
                with self.subTest(form=form, blank=blank):
                    self.assertEqual(tews.submission_gaps(form, adult(bp_diastolic=blank)), ["bp_diastolic"])

    def test_child_and_infant_do_not_need_it(self):
        self.assertEqual(tews.submission_gaps("Child", child()), [])
        self.assertEqual(tews.submission_gaps("Infant", infant()), [])

    def test_other_gaps_come_first(self):
        self.assertEqual(tews.submission_gaps("Adult", adult(rr=0, bp_diastolic=0)), ["rr", "bp_diastolic"])

    def test_emergency_needs_nothing_else(self):
        for data in (
            adult(rr=0, bp_diastolic=0, alarm_not_breathing=1),
            adult(rr=0, bp_diastolic=0, glucose=50),
            adult(rr=0, bp_diastolic=0, dehydration_skin_pinch=1),
            adult(rr=0, bp_diastolic=0, spo2=90),
        ):
            with self.subTest(data=data):
                self.assertEqual(tews.submission_gaps("Adult", data), [])

    def test_documented_override_needs_nothing_else(self):
        self.assertEqual(tews.submission_gaps("Adult", adult(rr=0, bp_diastolic=0), override=True), [])

    def test_blood_pressure_alone_is_not_enough_to_skip_the_other_vitals(self):
        self.assertEqual(tews.submission_gaps("Adult", adult(hr=0)), ["hr"])


class SectionFlowTests(unittest.TestCase):
    def state(self, form, data):
        return tews.triage_state(form, data)

    def test_normal_patient_sees_every_section(self):
        s = self.state("Adult", adult())
        self.assertEqual((s["show_vitals"], s["show_very_urgent"], s["show_urgent"]), (True, True, True))
        self.assertEqual(s["colour"], "GREEN")

    def test_emergency_sign_hides_the_later_sections(self):
        s = self.state("Adult", adult(alarm_not_breathing=1))
        self.assertEqual((s["show_vitals"], s["show_very_urgent"], s["show_urgent"]), (False, False, False))
        self.assertTrue(s["emergency"])
        self.assertEqual(s["colour"], "RED")

    def test_low_glucose_and_dehydration_count_as_emergency_signs(self):
        for data in (adult(glucose=50), adult(dehydration_sunken_eyes=1)):
            s = self.state("Adult", data)
            self.assertFalse(s["show_vitals"])
            self.assertEqual(s["colour"], "RED")

    def test_very_urgent_signs_wait_for_a_complete_tews(self):
        s = self.state("Adult", adult(hr=0))
        self.assertFalse(s["tews_complete"])
        self.assertEqual((s["show_very_urgent"], s["show_urgent"]), (False, False))
        self.assertIsNone(s["tews_total"])
        self.assertNotIn("hr_score", s["component_scores"])  # the missing sign has no score yet
        self.assertEqual(s["component_scores"]["rr_score"], 0)  # the signs that are in do

    def test_tews_up_to_4_shows_very_urgent_signs(self):
        for total, data in (
            (3, adult(mobility="1", rr=15, hr=101)),
            (4, adult(mobility="1", rr=15, hr=101, trauma=1, trauma_answer="Yes")),
        ):
            with self.subTest(total=total):
                s = self.state("Adult", data)
                self.assertEqual(s["tews_total"], total)
                self.assertTrue(s["show_very_urgent"])
                self.assertFalse(s["show_urgent"])  # urgent signs only for a TEWS of 0 to 2
                self.assertEqual(s["colour"], "YELLOW")

    def test_tews_5_or_more_goes_straight_to_a_colour(self):
        s = self.state("Adult", adult(mobility="2", rr=15, hr=101, trauma=1, trauma_answer="Yes"))
        self.assertEqual(s["tews_total"], 5)
        self.assertEqual((s["show_very_urgent"], s["show_urgent"]), (False, False))
        self.assertEqual(s["colour"], "ORANGE")

    def test_a_very_urgent_sign_closes_the_urgent_section(self):
        s = self.state("Adult", adult(yellow_chest_pain=1))
        self.assertTrue(s["show_very_urgent"])
        self.assertFalse(s["show_urgent"])
        self.assertEqual(s["colour"], "ORANGE")

    def test_urgent_sign_gives_yellow(self):
        s = self.state("Adult", adult(green_cant_drink=1))
        self.assertTrue(s["show_urgent"])
        self.assertEqual(s["colour"], "YELLOW")

    def test_other_groups_work_too(self):
        self.assertEqual(self.state("Child", child())["colour"], "GREEN")
        self.assertEqual(self.state("Infant", infant())["colour"], "GREEN")
        self.assertEqual(self.state("Maternity", adult())["colour"], "GREEN")

    def test_state_has_everything_the_screen_needs(self):
        s = self.state("Adult", adult())
        for key in ("colour", "tews_total", "component_scores", "emergency", "derived",
                    "show_vitals", "show_very_urgent", "show_urgent", "missing", "form_type"):
            self.assertIn(key, s)
        self.assertEqual(s["form_type"], "Adult")

    def test_bad_value_is_reported_not_hidden(self):
        with self.assertRaises(ValueError):
            self.state("Adult", adult(mobility="9"))

    def test_screen_and_save_agree(self):
        # The colour shown while typing is the colour the server saves: same function.
        for data in (adult(), adult(glucose=40), adult(dehydration_lethargy=1), adult(spo2=80),
                     adult(yellow_chest_pain=1), adult(mobility="2", rr=15, hr=101, trauma=1, trauma_answer="Yes")):
            with self.subTest(data=data):
                self.assertEqual(self.state("Adult", data)["colour"], colour("Adult", data))


class EmergencyAnswerTests(unittest.TestCase):
    """The form must tell "not recorded" apart from "none present"."""

    def test_unanswered_keeps_the_tews_section_closed_on_every_form(self):
        for form, make in (("Adult", adult), ("Child", child), ("Infant", infant), ("Maternity", adult)):
            with self.subTest(form=form):
                s = tews.triage_state(form, make(no_emergency_sign=0))
                self.assertEqual((s["show_vitals"], s["show_very_urgent"], s["show_urgent"]), (False, False, False))
                self.assertFalse(s["emergency_answered"])

    def test_answering_none_opens_it(self):
        for form, make in (("Adult", adult), ("Child", child), ("Infant", infant), ("Maternity", adult)):
            with self.subTest(form=form):
                s = tews.triage_state(form, make())
                self.assertTrue(s["show_vitals"])
                self.assertTrue(s["emergency_answered"])

    def test_a_missing_field_counts_as_unanswered(self):
        data = adult()
        del data["no_emergency_sign"]
        self.assertFalse(tews.triage_state("Adult", data)["show_vitals"])

    def test_a_ticked_sign_is_an_answer_and_closes_the_section(self):
        s = tews.triage_state("Adult", adult(no_emergency_sign=0, alarm_coma=1))
        self.assertTrue(s["emergency_answered"])
        self.assertFalse(s["show_vitals"])
        self.assertEqual(s["colour"], "RED")

    def test_none_present_clears_itself_when_a_sign_appears(self):
        signs = ("alarm_not_breathing", "alarm_imminent_birth", "alarm_convulsion", "dehydration_lethargy")
        for sign in signs:
            form = "Maternity" if sign == "alarm_imminent_birth" else "Adult"
            with self.subTest(sign=sign):
                self.assertEqual(tews.derive_signs(form, adult(**{sign: 1}))["no_emergency_sign"], 0)
        self.assertEqual(tews.derive_signs("Adult", adult(glucose=50))["no_emergency_sign"], 0)
        self.assertEqual(tews.derive_signs("Adult", adult(alarm_hypoglycemia=1))["no_emergency_sign"], 0)

    def test_none_present_is_left_alone_when_no_sign_is_present(self):
        self.assertNotIn("no_emergency_sign", tews.derive_signs("Adult", adult()))
        # a normal glucose clears the hypoglycaemia tick, so it no longer contradicts "none present"
        derived = tews.derive_signs("Adult", adult(glucose=70, alarm_hypoglycemia=1))
        self.assertEqual(derived["alarm_hypoglycemia"], 0)
        self.assertNotIn("no_emergency_sign", derived)

    def test_signs_of_another_form_do_not_count(self):
        # an imminent birth tick left on an adult record is not an emergency sign for the adult form
        self.assertNotIn("no_emergency_sign", tews.derive_signs("Adult", adult(alarm_imminent_birth=1)))

    def test_cannot_submit_until_answered(self):
        for form, make in (("Adult", adult), ("Child", child), ("Infant", infant), ("Maternity", adult)):
            with self.subTest(form=form):
                self.assertEqual(tews.submission_gaps(form, make(no_emergency_sign=0)), ["no_emergency_sign"])

    def test_unanswered_is_listed_first_with_the_other_gaps(self):
        self.assertEqual(tews.submission_gaps("Adult", adult(no_emergency_sign=0, rr=0, bp_diastolic=0)),
                         ["no_emergency_sign", "rr", "bp_diastolic"])

    def test_emergencies_and_overrides_need_no_answer(self):
        for data in (adult(no_emergency_sign=0, alarm_coma=1), adult(no_emergency_sign=0, glucose=40),
                     adult(no_emergency_sign=0, dehydration_skin_pinch=1), adult(no_emergency_sign=0, spo2=85)):
            with self.subTest(data=data):
                self.assertEqual(tews.submission_gaps("Adult", data), [])
        self.assertEqual(tews.submission_gaps("Adult", adult(no_emergency_sign=0), override=True), [])

    def test_the_colour_rules_themselves_do_not_change(self):
        # the answer gates the screen and the submit button, not the colour calculation
        self.assertEqual(colour("Adult", adult(no_emergency_sign=0)), "GREEN")
        self.assertEqual(colour("Adult", adult(no_emergency_sign=0, alarm_coma=1)), "RED")


class YesNoAnswerTests(unittest.TestCase):
    """Trauma, Severe Mechanism of Injury (accidents) and Focal Neurological Deficit (acute)."""

    def state(self, form, data):
        return tews.triage_state(form, data)

    def test_trauma_must_be_answered_for_the_total_on_every_form(self):
        for form, make in (("Adult", adult), ("Child", child), ("Infant", infant), ("Maternity", adult)):
            with self.subTest(form=form):
                s = self.state(form, make(trauma_answer=None))
                self.assertIsNone(s["tews_total"])
                self.assertFalse(s["tews_complete"])
                self.assertIsNone(s["colour"])
                self.assertIn("trauma_answer", s["missing"])
                self.assertEqual((s["show_very_urgent"], s["show_urgent"]), (False, False))

    def test_blank_or_unknown_text_is_not_an_answer(self):
        for value in (None, "", " ", "Maybe", "yes", "NO"):
            with self.subTest(value=value):
                self.assertFalse(tews.trauma_answered({"trauma_answer": value}))
        for value in ("Yes", "No"):
            self.assertTrue(tews.trauma_answered({"trauma_answer": value}))

    def test_trauma_answer_scores_like_the_sheets(self):
        no = self.state("Adult", adult(trauma_answer="No"))
        yes = self.state("Adult", adult(trauma_answer="Yes"))
        self.assertEqual((no["tews_total"], yes["tews_total"]), (0, 1))
        self.assertEqual(yes["component_scores"]["trauma_score"], 1)
        self.assertEqual(no["component_scores"]["trauma_score"], 0)

    def test_the_answer_wins_over_a_stale_tick_box(self):
        self.assertEqual(self.state("Adult", adult(trauma=1, trauma_answer="No"))["tews_total"], 0)
        self.assertEqual(self.state("Adult", adult(trauma=0, trauma_answer="Yes"))["tews_total"], 1)

    def test_no_trauma_score_is_shown_before_it_is_answered(self):
        s = self.state("Adult", adult(trauma_answer=None))
        self.assertNotIn("trauma_score", s["component_scores"])
        self.assertIn("rr_score", s["component_scores"])

    def test_answers_keep_the_old_tick_fields_in_step(self):
        derived = tews.derive_signs("Adult", adult(trauma_answer="Yes", yellow_severe_mechanism_answer="Yes", yellow_focal_neuro_answer="No"))
        self.assertEqual((derived["trauma"], derived["yellow_severe_mechanism"], derived["yellow_focal_neuro"]), (1, 1, 0))

    def test_an_unanswered_choice_leaves_the_old_tick_alone(self):
        derived = tews.derive_signs("Adult", adult(trauma_answer=None, yellow_focal_neuro=1))
        for name in ("trauma", "yellow_severe_mechanism", "yellow_focal_neuro"):
            self.assertNotIn(name, derived)

    def test_yes_on_severe_mechanism_or_focal_neuro_gives_orange(self):
        for field in ("yellow_severe_mechanism_answer", "yellow_focal_neuro_answer"):
            for form, make in (("Adult", adult), ("Child", child), ("Infant", infant)):
                with self.subTest(field=field, form=form):
                    self.assertEqual(self.state(form, make(**{field: "Yes"}))["colour"], "ORANGE")
                    self.assertEqual(self.state(form, make(**{field: "No"}))["colour"], "GREEN")

    def test_these_two_do_not_have_to_be_answered(self):
        s = self.state("Adult", adult())
        self.assertTrue(s["tews_complete"])
        self.assertEqual(s["colour"], "GREEN")

    def test_a_very_urgent_yes_closes_the_urgent_section(self):
        s = self.state("Adult", adult(yellow_focal_neuro_answer="Yes"))
        self.assertTrue(s["show_very_urgent"])
        self.assertFalse(s["show_urgent"])

    def test_cannot_submit_without_a_trauma_answer(self):
        for form, make in (("Adult", adult), ("Child", child), ("Infant", infant), ("Maternity", adult)):
            with self.subTest(form=form):
                self.assertEqual(tews.submission_gaps(form, make(trauma_answer=None)), ["trauma_answer"])

    def test_gaps_come_in_a_sensible_order(self):
        self.assertEqual(tews.submission_gaps("Adult", adult(no_emergency_sign=0, rr=0, bp_diastolic=0, trauma_answer=None)),
                         ["no_emergency_sign", "rr", "trauma_answer", "bp_diastolic"])

    def test_emergencies_and_overrides_need_no_trauma_answer(self):
        for data in (adult(trauma_answer=None, alarm_coma=1), adult(trauma_answer=None, glucose=40), adult(trauma_answer=None, spo2=85)):
            with self.subTest(data=data):
                self.assertEqual(tews.submission_gaps("Adult", data), [])
        self.assertEqual(tews.submission_gaps("Adult", adult(trauma_answer=None), override=True), [])

    def test_the_scoring_tables_themselves_are_untouched(self):
        # calculate_tews (confirmed rulings) still scores a plain tick box exactly as before
        self.assertEqual(tews.calculate_tews("Adult", adult(trauma=1, trauma_answer=None))["total"], 1)


if __name__ == "__main__":
    unittest.main()
