from dataclasses import dataclass, field
from decimal import Decimal
from typing import List

from .account import Account
from .rules import CENT, CTX, TOLERANCE, apy, composite_rate, round2, show, stepped_interest, tier_a_interest, tier_b_interest

MAX_APY = Decimal(1000000)
A = 'appendix A part I.A'
BC = 'appendix A parts I.B and I.C'
D = 'appendix A part I.D'
E = 'appendix A part I.E'
II_A = 'appendix A part II.A'
II_B = 'appendix A part II.B'
ROUNDING = '1030.3(f)(1)'
ACCURACY = '1030.3(f)(2)'


@dataclass(frozen=True)
class Finding:
    check_id: str
    severity: str
    message: str
    cite: str


@dataclass
class Report:
    findings: List[Finding] = field(default_factory=list)

    @property
    def has_error(self):
        return any(f.severity == 'error' for f in self.findings)

    def add(self, check_id, severity, message, cite):
        self.findings.append(Finding(check_id, severity, message, cite))


def compare(report, what, stated: str, exact, mismatch_id):
    value = Decimal(stated)
    if '.' not in stated or len(stated.split('.')[1]) != 2:
        report.add('apy-format', 'error', f'{what} {stated} is not shown with exactly two decimals', ROUNDING)
    diff = CTX.abs(CTX.subtract(value, exact))
    if diff > TOLERANCE:
        report.add(mismatch_id, 'error', f'{what} {stated} is {show(diff)} from the exact {show(exact)}, more than the .05 tolerance', ACCURACY)
    elif value != round2(exact):
        report.add('apy-rounding', 'warning', f'{what} {stated} is within .05 of the exact {show(exact)} but rounds half-up to {round2(exact)}', ROUNDING)


def result(report, check_id, label, exact, cite):
    if exact > MAX_APY:
        report.add('apy-out-of-range', 'error', f'the computed {label} is more than 1000000; the inputs are not a plausible deposit account', cite)
        return False
    report.add(check_id, 'info', f'{label} is {show(exact)}, shown as {round2(exact)}', cite)
    return True


def check_account(account: Account) -> Report:
    report = Report()
    if account.kind == 'simple':
        exact = apy(account.interest, account.principal, account.days)
        if result(report, 'apy', 'APY', exact, A) and account.stated_apy is not None:
            compare(report, 'stated_apy', account.stated_apy, exact, 'apy-accuracy')
    elif account.kind == 'stepped':
        total = sum(d for _, d in account.steps)
        interest = stepped_interest(account.principal, account.steps)
        report.add('interest', 'info', f'interest over {total} days is {interest}', BC)
        exact = apy(interest, account.principal, total)
        in_range = result(report, 'apy', 'APY', exact, BC)
        if account.stated_interest is not None:
            diff = CTX.abs(CTX.subtract(account.stated_interest, interest))
            if diff > CENT:
                report.add('interest-mismatch', 'error', f'stated_interest {account.stated_interest} differs from the computed {interest} by {diff}', BC)
            elif diff == CENT:
                report.add('interest-cent-difference', 'info', f'stated_interest {account.stated_interest} is one cent from the computed {interest}; the rule does not say when interest is rounded to cents', BC)
        if in_range and account.stated_apy is not None:
            compare(report, 'stated_apy', account.stated_apy, exact, 'apy-accuracy')
    elif account.kind == 'composite':
        rate = composite_rate(account.steps)
        report.add('composite-rate', 'info', f'composite rate is {show(rate)}; it may be disclosed as the APY only for a time account longer than one year that does not compound and pays out interest at least annually', E)
        total = sum(d for _, d in account.steps)
        if total <= 365:
            report.add('composite-term', 'error', f'the term is {total} days; the composite rate may be the APY only when the term is longer than one year', E)
        elif account.stated_apy is not None:
            compare(report, 'stated_apy', account.stated_apy, rate, 'apy-accuracy')
    elif account.kind == 'tiered':
        floor = Decimal(0)
        for i, (rate, top) in enumerate(account.tiers):
            n = i + 1
            ranged = account.method == 'B' and i > 0
            interest = tier_a_interest(top, rate) if account.method == 'A' else tier_b_interest(top, account.tiers)
            exact = apy(interest, top, 365)
            if ranged:
                balance = CTX.add(floor, CENT)
                start = apy(tier_b_interest(balance, account.tiers), balance, 365)
                low, high = (start, exact) if start <= exact else (exact, start)
                report.add('tier', 'info', f'tier {n} APY range is {show(low)} to {show(high)}, shown as {round2(low)} to {round2(high)}', D)
            else:
                result(report, 'tier', f'tier {n} APY', exact, D)
            if account.stated_tiers:
                values = account.stated_tiers[i]
                if ranged and len(values) == 1:
                    report.add('tier-range-missing', 'error', f'tier {n}: Method B needs a low and a high APY', D)
                elif not ranged and len(values) == 2:
                    report.add('tier-range-unexpected', 'error', f'tier {n}: this tier has one APY, not a range', D)
                elif ranged:
                    compare(report, f'tier {n} low APY', values[0], low, 'tier-apy')
                    compare(report, f'tier {n} high APY', values[1], high, 'tier-apy')
                else:
                    compare(report, f'tier {n} APY', values[0], exact, 'tier-apy')
            floor = top
    elif account.kind == 'earned':
        if account.compounding_days is not None and account.days < account.compounding_days:
            report.add('earned-special-formula-not-implemented', 'info', 'statements sent more often than interest compounds use the part II.B formula, which this tool does not model; no APY earned is computed', II_B)
        else:
            exact = apy(account.interest, account.average_daily_balance, account.days)
            if result(report, 'apy-earned', 'APY earned', exact, II_A):
                if (account.interest, account.average_daily_balance, account.days) == (Decimal('6.50'), Decimal('1500'), 30):
                    report.add('source-formula-typo', 'info', "this is the appendix's September example; its printed formula leaves out the 1 +, and 5.40 is right only with it", II_A)
                if account.stated_apy is not None:
                    compare(report, 'stated_apy_earned', account.stated_apy, exact, 'earned-mismatch')
    return report
