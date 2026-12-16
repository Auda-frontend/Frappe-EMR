# -*- coding: utf-8 -*-
"""
Tests for the rules agreed at the 4 December 2026 check-in: blood glucose, severe dehydration,
signs the system ticks itself, required diastolic pressure and the section flow.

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
    data = dict(mobility="0", rr=12, hr=80, sbp=120, bp_diastolic=70, temperature=36.8, avpu="Alert", trauma=0)
    data.update(over)
    return data


def child(**over):
    data = dict(mobility="0", rr=19, hr=90, temperature=36.8, avpu="Alert", trauma=0)
    data.update(over)
    return data


def infant(**over):
    data = dict(mobility="0", rr=30, hr=100, temperature=36.8, avpu="Alert", trauma=0)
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
        self.assertEqual(s["component_scores"], {})

    def test_tews_up_to_4_shows_very_urgent_signs(self):
        for total, data in (
            (3, adult(mobility="1", rr=15, hr=101)),
            (4, adult(mobility="1", rr=15, hr=101, trauma=1)),
        ):
            with self.subTest(total=total):
                s = self.state("Adult", data)
                self.assertEqual(s["tews_total"], total)
                self.assertTrue(s["show_very_urgent"])
                self.assertFalse(s["show_urgent"])  # urgent signs only for a TEWS of 0 to 2
                self.assertEqual(s["colour"], "YELLOW")

    def test_tews_5_or_more_goes_straight_to_a_colour(self):
        s = self.state("Adult", adult(mobility="2", rr=15, hr=101, trauma=1))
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
                     adult(yellow_chest_pain=1), adult(mobility="2", rr=15, hr=101, trauma=1)):
            with self.subTest(data=data):
                self.assertEqual(self.state("Adult", data)["colour"], colour("Adult", data))


if __name__ == "__main__":
    unittest.main()
