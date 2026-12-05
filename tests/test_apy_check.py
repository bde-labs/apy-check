import io
import json
import unittest
from decimal import Decimal as D
from typing import Any, Dict, List, Tuple

from apy_check import rules
from apy_check.account import MAX_BYTES, InputError, load_account
from apy_check.checks import Report, check_account
from apy_check.cli import FOOTER, USAGE, main

TIERS = [{"rate": "5.25", "max": "2500"}, {"rate": "5.50", "max": "15000"}, {"rate": "5.75"}]
TWO_YEAR = [{"rate": "6", "days": 365}, {"rate": "6.5", "days": 365}]
INTRO = [{"rate": "7", "days": 91}, {"rate": "5", "days": 274}]


def data(account: Dict[str, Any]) -> bytes:
    return json.dumps(account).encode("utf-8")


def run(account: Dict[str, Any]) -> Report:
    return check_account(load_account(data(account)))


def ids(report: Report) -> List[str]:
    return [f.check_id for f in report.findings]


def find(report: Report, check_id: str) -> Tuple[str, str, str]:
    for f in report.findings:
        if f.check_id == check_id:
            return (f.severity, f.message, f.cite)
    raise AssertionError("no finding " + check_id)


def messages(report: Report, check_id: str) -> List[str]:
    return [f.message for f in report.findings if f.check_id == check_id]


def simple(**extra: Any) -> Dict[str, Any]:
    account = {"kind": "simple", "principal": "1000", "interest": "30.37", "days": 182}
    account.update(extra)
    return account


def tiered(method: str, assumed: str = "100000", **extra: Any) -> Dict[str, Any]:
    account = {"kind": "tiered", "method": method, "tiers": TIERS, "assumed_max": assumed}
    account.update(extra)
    return account


def error_of(raw: bytes) -> str:
    with unittest.TestCase().assertRaises(InputError) as ctx:
        load_account(raw)
    return ctx.exception.message


def cli(argv: List[str], files: Dict[str, bytes]) -> Tuple[int, str, str]:
    def reader(name: str) -> bytes:
        if name not in files:
            raise OSError("missing")
        return files[name]

    out, err = io.StringIO(), io.StringIO()
    code = main(argv, out, err, reader=reader)
    return code, out.getvalue(), err.getvalue()


class RulesTests(unittest.TestCase):
    def test_round2_half_up(self):
        self.assertEqual(rules.round2(D("5.644")), D("5.64"))
        self.assertEqual(rules.round2(D("5.645")), D("5.65"))
        self.assertEqual(round(5.645, 2), 5.64)
        self.assertNotEqual(str(rules.round2(D("5.645"))), str(round(5.645, 2)))

    def test_simple_formula_365(self):
        exact = rules.apy(D("61.68"), D("1000"), 365)
        self.assertEqual(exact, D("6.168"))
        self.assertEqual(rules.round2(exact), D("6.17"))

    def test_general_formula_182(self):
        exact = rules.apy(D("30.37"), D("1000"), 182)
        self.assertEqual(rules.show(exact), "6.18369")
        self.assertEqual(rules.round2(exact), D("6.18"))

    def test_stepped_six_month(self):
        interest = rules.stepped_interest(D("1000"), [(D("5"), 91), (D("5.5"), 92)])
        self.assertEqual(interest, D("26.68"))
        self.assertEqual(rules.round2(rules.apy(interest, D("1000"), 183)), D("5.39"))

    def test_stepped_two_year(self):
        interest = rules.stepped_interest(D("1000"), [(D("6"), 365), (D("6.5"), 365)])
        self.assertEqual(interest, D("133.14"))
        self.assertEqual(rules.round2(rules.apy(interest, D("1000"), 730)), D("6.45"))
        self.assertEqual(rules.round2(rules.apy(D("133.13"), D("1000"), 730)), D("6.45"))

    def test_intro_rate(self):
        interest = rules.stepped_interest(D("1000"), [(D("7"), 91), (D("5"), 274)])
        self.assertEqual(interest, D("56.52"))
        self.assertEqual(rules.round2(rules.apy(interest, D("1000"), 365)), D("5.65"))

    def test_composite_rate(self):
        rate = rules.composite_rate([(D("5"), 365), (D("6"), 365), (D("7"), 365)])
        self.assertEqual(rate, D("6"))

    def test_tier_a_balances(self):
        cases = [("1000", "5.25", "53.90", "5.39"), ("8000", "5.5", "452.29", "5.65"),
                 ("3000", "5.5", "169.61", "5.65"), ("20000", "5.75", "1183.61", "5.92")]
        for balance, rate, interest, shown in cases:
            got = rules.tier_a_interest(D(balance), D(rate))
            self.assertEqual(got, D(interest))
            self.assertEqual(rules.round2(rules.apy(got, D(balance), 365)), D(shown))

    def test_tier_b_interest(self):
        tiers = [(D("5.25"), D("2500")), (D("5.50"), D("15000")), (D("5.75"), D("100000"))]
        for balance, interest in [("2500.01", "134.75"), ("15000", "841.45"),
                                  ("15000.01", "841.45"), ("100000", "5871.79")]:
            self.assertEqual(rules.tier_b_interest(D(balance), tiers), D(interest))
        big = tiers[:2] + [(D("5.75"), D("1000000"))]
        self.assertEqual(rules.tier_b_interest(D("1000000"), big), D("59134.22"))

    def test_earned_examples(self):
        for interest, balance, days, shown in [("5.25", "1000", 30, "6.58"),
                                               ("21", "2000", 91, "4.28"),
                                               ("6.50", "1500", 30, "5.40")]:
            exact = rules.apy(D(interest), D(balance), days)
            self.assertEqual(rules.round2(exact), D(shown))


class SimpleTests(unittest.TestCase):
    def test_simple_clean(self):
        report = run(simple(stated_apy="6.18"))
        self.assertEqual(ids(report), ["apy"])
        self.assertEqual(find(report, "apy"),
                         ("info", "APY is 6.18369, shown as 6.18", "appendix A part I.A"))
        self.assertFalse(report.has_error)

    def test_rounding_warning_6_23(self):
        report = run(simple(stated_apy="6.23"))
        self.assertEqual(find(report, "apy-rounding"), (
            "warning",
            "stated_apy 6.23 is within .05 of the exact 6.18369 but rounds half-up to 6.18",
            "1030.3(f)(1)"))
        self.assertFalse(report.has_error)

    def test_accuracy_error_6_24(self):
        report = run(simple(stated_apy="6.24"))
        self.assertEqual(find(report, "apy-accuracy"), (
            "error",
            "stated_apy 6.24 is 0.05631 from the exact 6.18369, more than the .05 tolerance",
            "1030.3(f)(2)"))
        self.assertTrue(report.has_error)

    def test_accuracy_error_6_13(self):
        report = run(simple(stated_apy="6.13"))
        self.assertEqual(messages(report, "apy-accuracy"),
                         ["stated_apy 6.13 is 0.05369 from the exact 6.18369, more than the .05 tolerance"])

    def test_format_error_6_180(self):
        report = run(simple(stated_apy="6.180"))
        self.assertEqual(ids(report), ["apy", "apy-format"])
        self.assertEqual(find(report, "apy-format"), (
            "error", "stated_apy 6.180 is not shown with exactly two decimals", "1030.3(f)(1)"))

    def test_format_and_rounding_6_2(self):
        report = run(simple(stated_apy="6.2"))
        self.assertEqual(ids(report), ["apy", "apy-format", "apy-rounding"])

    def test_default_days_365(self):
        report = run({"kind": "simple", "principal": "1000", "interest": "61.68"})
        self.assertEqual(messages(report, "apy"), ["APY is 6.16800, shown as 6.17"])

    def test_apy_out_of_range(self):
        report = run({"kind": "simple", "principal": "7", "interest": "999999999999.5", "days": 26,
                      "stated_apy": "6.18"})
        self.assertEqual(ids(report), ["apy-out-of-range"])
        self.assertEqual(find(report, "apy-out-of-range"), (
            "error", "the computed APY is more than 1000000; the inputs are not a plausible deposit "
            "account", "appendix A part I.A"))
        earned = run({"kind": "earned", "interest_earned": "1000", "days_in_period": 1,
                      "average_daily_balance": "1"})
        self.assertEqual(messages(earned, "apy-out-of-range"), [
            "the computed APY earned is more than 1000000; the inputs are not a plausible deposit "
            "account"])

    def test_half_up_sample(self):
        base = {"kind": "simple", "principal": "1000", "interest": "56.45"}
        warned = run(dict(base, stated_apy="5.64"))
        self.assertEqual(ids(warned), ["apy", "apy-rounding"])
        self.assertEqual(ids(run(dict(base, stated_apy="5.65"))), ["apy"])


class SteppedTests(unittest.TestCase):
    def test_stepped_interest_and_apy_lines(self):
        report = run({"kind": "stepped", "principal": "1000",
                      "steps": [{"rate": "5", "days": 91}, {"rate": "5.5", "days": 92}]})
        self.assertEqual(ids(report), ["interest", "apy"])
        self.assertEqual(find(report, "interest"), (
            "info", "interest over 183 days is 26.68", "appendix A parts I.B and I.C"))
        self.assertEqual(messages(report, "apy"), ["APY is 5.39202, shown as 5.39"])

    def test_interest_cent_difference(self):
        report = run({"kind": "stepped", "principal": "1000", "compounding": "daily",
                      "steps": TWO_YEAR, "stated_interest": "133.13", "stated_apy": "6.45"})
        self.assertEqual(ids(report), ["interest", "apy", "interest-cent-difference"])
        self.assertEqual(messages(report, "interest-cent-difference"), [
            "stated_interest 133.13 is one cent from the computed 133.14; the rule does not say "
            "when interest is rounded to cents"])
        self.assertFalse(report.has_error)

    def test_interest_mismatch(self):
        report = run({"kind": "stepped", "principal": "1000", "steps": TWO_YEAR,
                      "stated_interest": "133.16"})
        self.assertEqual(find(report, "interest-mismatch"), (
            "error", "stated_interest 133.16 differs from the computed 133.14 by 0.02",
            "appendix A parts I.B and I.C"))

    def test_interest_exact_match(self):
        report = run({"kind": "stepped", "principal": "1000", "steps": TWO_YEAR,
                      "stated_interest": "133.14"})
        self.assertEqual(ids(report), ["interest", "apy"])

    def test_intro_rate_apy_error(self):
        report = run({"kind": "stepped", "principal": "1000", "steps": INTRO,
                      "stated_interest": "56.52", "stated_apy": "5.75"})
        self.assertEqual(ids(report), ["interest", "apy", "apy-accuracy"])
        self.assertEqual(messages(report, "apy-accuracy"), [
            "stated_apy 5.75 is 0.09800 from the exact 5.65200, more than the .05 tolerance"])

    def test_compounding_must_be_daily(self):
        raw = data({"kind": "stepped", "principal": "1000", "steps": INTRO, "compounding": "monthly"})
        self.assertEqual(error_of(raw), "compounding must be daily")


class CompositeTests(unittest.TestCase):
    STEPS = [{"rate": "5", "days": 365}, {"rate": "6", "days": 365}, {"rate": "7", "days": 365}]

    def test_composite_clean(self):
        report = run({"kind": "composite", "steps": self.STEPS, "stated_apy": "6.00"})
        self.assertEqual(ids(report), ["composite-rate"])
        self.assertEqual(find(report, "composite-rate"), (
            "info",
            "composite rate is 6.00000; it may be disclosed as the APY only for a time account "
            "longer than one year that does not compound and pays out interest at least annually",
            "appendix A part I.E"))

    def test_composite_term_one_year(self):
        report = run({"kind": "composite", "steps": [{"rate": "5", "days": 365}], "stated_apy": "9.00"})
        self.assertEqual(ids(report), ["composite-rate", "composite-term"])
        self.assertEqual(messages(report, "composite-term"), [
            "the term is 365 days; the composite rate may be the APY only when the term is longer "
            "than one year"])

    def test_composite_tolerance_edge(self):
        edge = run({"kind": "composite", "steps": self.STEPS, "stated_apy": "6.05"})
        self.assertEqual(ids(edge), ["composite-rate", "apy-rounding"])
        over = run({"kind": "composite", "steps": self.STEPS, "stated_apy": "6.06"})
        self.assertEqual(ids(over), ["composite-rate", "apy-accuracy"])


class TieredTests(unittest.TestCase):
    def test_method_a_tiers(self):
        report = run(tiered("A", stated=["5.39", "5.65", "5.92"]))
        self.assertEqual(ids(report), ["tier", "tier", "tier"])
        self.assertEqual(messages(report, "tier"), [
            "tier 1 APY is 5.39000, shown as 5.39", "tier 2 APY is 5.65360, shown as 5.65",
            "tier 3 APY is 5.91805, shown as 5.92"])
        self.assertEqual(report.findings[0].cite, "appendix A part I.D")

    def test_method_b_ranges_100000(self):
        report = run(tiered("B", stated=["5.39", ["5.39", "5.61"], ["5.61", "5.87"]]))
        self.assertEqual(ids(report), ["tier", "tier", "tier"])
        self.assertEqual(messages(report, "tier"), [
            "tier 1 APY is 5.39000, shown as 5.39",
            "tier 2 APY range is 5.38998 to 5.60967, shown as 5.39 to 5.61",
            "tier 3 APY range is 5.60966 to 5.87179, shown as 5.61 to 5.87"])

    def test_method_b_ranges_1000000(self):
        report = run(tiered("B", assumed="1000000"))
        self.assertEqual(messages(report, "tier")[2],
                         "tier 3 APY range is 5.60966 to 5.91342, shown as 5.61 to 5.91")

    def test_method_b_single_value(self):
        report = run(tiered("B", stated=["5.39", "5.61", ["5.61", "5.87"]]))
        self.assertEqual(ids(report), ["tier", "tier", "tier-range-missing", "tier"])
        self.assertEqual(find(report, "tier-range-missing"), (
            "error", "tier 2: Method B needs a low and a high APY", "appendix A part I.D"))

    def test_range_unexpected(self):
        a = run(tiered("A", stated=["5.39", ["5.39", "5.65"], "5.92"]))
        self.assertEqual(messages(a, "tier-range-unexpected"), ["tier 2: this tier has one APY, not a range"])
        b = run(tiered("B", stated=[["5.39", "5.39"], ["5.39", "5.61"], ["5.61", "5.87"]]))
        self.assertEqual(messages(b, "tier-range-unexpected"), ["tier 1: this tier has one APY, not a range"])

    def test_tier_apy_error(self):
        report = run(tiered("B", stated=["5.39", ["5.39", "5.61"], ["5.61", "5.95"]]))
        self.assertEqual(find(report, "tier-apy"), (
            "error", "tier 3 high APY 5.95 is 0.07821 from the exact 5.87179, more than the .05 tolerance",
            "1030.3(f)(2)"))

    def test_tier_rounding_warning(self):
        report = run(tiered("A", stated=["5.39", "5.66", "5.92"]))
        self.assertEqual(messages(report, "apy-rounding"), [
            "tier 2 APY 5.66 is within .05 of the exact 5.65360 but rounds half-up to 5.65"])

    def test_method_b_decreasing_rates_orders_range(self):
        decreasing = [{"rate": "10", "max": "1000"}, {"rate": "1"}]
        report = run({"kind": "tiered", "method": "B", "tiers": decreasing,
                      "assumed_max": "2000", "stated": ["10.52", ["5.76", "10.52"]]})
        self.assertEqual(ids(report), ["tier", "tier"])
        self.assertFalse(report.has_error)
        self.assertEqual(messages(report, "tier")[1],
                         "tier 2 APY range is 5.76050 to 10.51589, shown as 5.76 to 10.52")
        reversed_report = run({"kind": "tiered", "method": "B", "tiers": decreasing,
                               "assumed_max": "2000", "stated": ["10.52", ["10.52", "5.76"]]})
        self.assertEqual(ids(reversed_report), ["tier", "tier", "tier-apy", "tier-apy"])
        self.assertTrue(reversed_report.has_error)


class EarnedTests(unittest.TestCase):
    def test_earned_from_balances(self):
        report = run({"kind": "earned", "interest_earned": "5.25", "days_in_period": 30,
                      "balances": [{"balance": "1500", "days": 15}, {"balance": "500", "days": 15}]})
        self.assertEqual(ids(report), ["apy-earned"])
        self.assertEqual(find(report, "apy-earned"), (
            "info", "APY earned is 6.57811, shown as 6.58", "appendix A part II.A"))

    def test_earned_quarter(self):
        report = run({"kind": "earned", "interest_earned": "21", "days_in_period": 91,
                      "average_daily_balance": "2000", "stated_apy_earned": "4.28"})
        self.assertEqual(ids(report), ["apy-earned"])
        self.assertEqual(messages(report, "apy-earned"), ["APY earned is 4.27858, shown as 4.28"])

    def test_source_formula_typo(self):
        report = run({"kind": "earned", "interest_earned": "6.50", "days_in_period": 30,
                      "average_daily_balance": "1500", "stated_apy_earned": "5.40"})
        self.assertEqual(ids(report), ["apy-earned", "source-formula-typo"])
        self.assertEqual(messages(report, "source-formula-typo"), [
            "this is the appendix's September example; its printed formula leaves out the 1 +, "
            "and 5.40 is right only with it"])

    def test_earned_mismatch(self):
        report = run({"kind": "earned", "interest_earned": "5.25", "days_in_period": 30,
                      "average_daily_balance": "1000", "stated_apy_earned": "6.68"})
        self.assertEqual(find(report, "earned-mismatch"), (
            "error",
            "stated_apy_earned 6.68 is 0.10189 from the exact 6.57811, more than the .05 tolerance",
            "1030.3(f)(2)"))

    def test_special_formula_not_implemented(self):
        report = run({"kind": "earned", "interest_earned": "4.11", "days_in_period": 30,
                      "average_daily_balance": "1000", "compounding_days": 365,
                      "stated_apy_earned": "9.99"})
        self.assertEqual(ids(report), ["earned-special-formula-not-implemented"])
        self.assertEqual(report.findings[0].cite, "appendix A part II.B")

    def test_earned_compounding_within_period_checks_apy(self):
        for comp_days in (1, 30):
            report = run({"kind": "earned", "interest_earned": "5.25", "days_in_period": 30,
                          "average_daily_balance": "1000", "compounding_days": comp_days,
                          "stated_apy_earned": "99.99"})
            self.assertEqual(ids(report), ["apy-earned", "earned-mismatch"])
            self.assertTrue(report.has_error)
            clean = run({"kind": "earned", "interest_earned": "5.25", "days_in_period": 30,
                         "average_daily_balance": "1000", "compounding_days": comp_days,
                         "stated_apy_earned": "6.58"})
            self.assertEqual(ids(clean), ["apy-earned"])
            self.assertFalse(clean.has_error)

    def test_balances_days_must_match(self):
        raw = data({"kind": "earned", "interest_earned": "5.25", "days_in_period": 30,
                    "balances": [{"balance": "1500", "days": 15}, {"balance": "500", "days": 14}]})
        self.assertEqual(error_of(raw), "balances days add up to 29, not days_in_period 30")


class InputTests(unittest.TestCase):
    def test_missing_interest(self):
        self.assertEqual(error_of(data({"kind": "simple", "principal": "1000"})), "missing key interest")

    def test_non_numeric_principal(self):
        raw = data({"kind": "simple", "principal": "ten", "interest": "1"})
        self.assertEqual(error_of(raw), "principal is not a money string")

    def test_number_not_string(self):
        self.assertEqual(error_of(b'{"kind": "simple", "principal": 1000, "interest": "1"}'),
                         "principal is not a money string")
        self.assertEqual(error_of(b'{"kind": "simple", "principal": 1000.5, "interest": "1"}'),
                         "principal is not a money string")

    def test_unknown_key(self):
        raw = data({"kind": "simple", "principal": "1000", "interest": "1", "rate": "5"})
        self.assertEqual(error_of(raw), "unknown key rate")

    def test_unknown_kind(self):
        self.assertEqual(error_of(data({"kind": "loan"})),
                         "kind must be one of composite, earned, simple, stepped, tiered")
        self.assertEqual(error_of(data({"principal": "1"})), "missing key kind")

    def test_duplicate_key(self):
        raw = b'{"kind": "simple", "principal": "1000", "interest": "1", "interest": "2"}'
        self.assertEqual(error_of(raw), "duplicate key interest")

    def test_not_json_utf8_size(self):
        self.assertEqual(error_of(b"{"), "not valid JSON")
        self.assertEqual(error_of(b"\xff"), "not UTF-8")
        self.assertEqual(error_of(b" " * (MAX_BYTES + 1)), "larger than 1000000 bytes")
        self.assertEqual(error_of(b"[]"), "the top level is not an object")
        self.assertEqual(error_of(b'{"kind": NaN}'), "not valid JSON")

    def test_days_rules(self):
        for days in [0, 3661, True, "365"]:
            raw = data(simple(days=days))
            self.assertEqual(error_of(raw), "days is not a whole number of days from 1 to 3660")

    def test_steps_days_limit(self):
        steps = [{"rate": "5", "days": 3000}, {"rate": "5", "days": 661}]
        raw = data({"kind": "stepped", "principal": "1000", "steps": steps})
        self.assertEqual(error_of(raw), "steps days add up to more than 3660")

    def test_principal_zero(self):
        raw = data({"kind": "simple", "principal": "0", "interest": "1"})
        self.assertEqual(error_of(raw), "principal must be more than 0")

    def test_tier_shape(self):
        low = [{"rate": "5.25", "max": "2500"}, {"rate": "5.50", "max": "2500"}, {"rate": "5.75"}]
        self.assertEqual(error_of(data(dict(tiered("A"), tiers=low))),
                         "tiers[1].max must be above the previous tier's top")
        capped = TIERS[:2] + [{"rate": "5.75", "max": "90000"}]
        self.assertEqual(error_of(data(dict(tiered("A"), tiers=capped))),
                         "tiers[2] must be an object with the keys rate")
        self.assertEqual(error_of(data(tiered("A", stated=["5.39"]))),
                         "stated must be a list with one item per tier")
        self.assertEqual(error_of(data(tiered("A", assumed="15000"))),
                         "assumed_max must be above the previous tier's top")

    def test_earned_exactly_one_balance(self):
        raw = data({"kind": "earned", "interest_earned": "1", "days_in_period": 30,
                    "average_daily_balance": "1000",
                    "balances": [{"balance": "1000", "days": 30}]})
        self.assertEqual(error_of(raw), "give exactly one of average_daily_balance and balances")


class CliTests(unittest.TestCase):
    GOOD = data(simple(stated_apy="6.18"))
    BAD = data({"kind": "stepped", "principal": "1000", "steps": INTRO, "stated_apy": "5.75"})

    def test_usage_errors(self):
        for argv in [[], ["--json"], ["--json", "--json", "a.json"], ["-x", "a.json"]]:
            self.assertEqual(cli(argv, {"a.json": self.GOOD}), (2, "", USAGE + "\n"))

    def test_text_output_and_footer(self):
        code, out, err = cli(["a.json"], {"a.json": self.GOOD})
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(out, "a.json apy info: APY is 6.18369, shown as 6.18 (appendix A part I.A)\n"
                         + FOOTER + "\n")

    def test_exit_1_on_error(self):
        code, out, err = cli(["a.json", "b.json"], {"a.json": self.GOOD, "b.json": self.BAD})
        self.assertEqual(code, 1)
        self.assertIn("b.json apy-accuracy error: stated_apy 5.75", out)

    def test_input_error_exit_2(self):
        files = {"a.json": data({"kind": "simple", "principal": "1000"}), "b.json": self.BAD}
        code, out, err = cli(["a.json", "b.json"], files)
        self.assertEqual(code, 2)
        self.assertEqual(err, "a.json: input error: missing key interest\n")
        self.assertTrue(out.startswith("b.json interest info"))
        self.assertTrue(out.endswith(FOOTER + "\n"))

    def test_cannot_read(self):
        self.assertEqual(cli(["gone.json"], {}), (2, FOOTER + "\n", "gone.json: input error: cannot read file\n"))

    def test_json_output(self):
        code, out, err = cli(["--json", "a.json"], {"a.json": self.GOOD})
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"files": [{"file": "a.json", "findings": [
            {"check": "apy", "severity": "info", "message": "APY is 6.18369, shown as 6.18",
             "cite": "appendix A part I.A"}]}], "not_checked": FOOTER})


if __name__ == "__main__":
    unittest.main()
