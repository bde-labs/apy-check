from decimal import Context, Decimal, ROUND_HALF_UP
from typing import List, Tuple

CTX = Context(prec=40, rounding=ROUND_HALF_UP)
CENT = Decimal('0.01')
TOLERANCE = Decimal('0.05')


def round2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP, context=CTX)


def show(value: Decimal) -> str:
    return str(value.quantize(Decimal('0.00001'), rounding=ROUND_HALF_UP, context=CTX))


def apy(interest: Decimal, principal: Decimal, days: int) -> Decimal:
    base = CTX.add(Decimal(1), CTX.divide(interest, principal))
    return CTX.multiply(Decimal(100), CTX.subtract(CTX.power(base, CTX.divide(Decimal(365), Decimal(days))), Decimal(1)))


def growth(rate: Decimal, days: int) -> Decimal:
    return CTX.power(CTX.add(Decimal(1), CTX.divide(rate, Decimal(36500))), Decimal(days))


def stepped_interest(principal: Decimal, steps: List[Tuple[Decimal, int]]) -> Decimal:
    balance = principal
    for rate, days in steps:
        balance = CTX.multiply(balance, growth(rate, days))
    return round2(CTX.subtract(balance, principal))


def composite_rate(steps: List[Tuple[Decimal, int]]) -> Decimal:
    total = Decimal(0)
    for rate, days in steps:
        total = CTX.add(total, CTX.multiply(rate, Decimal(days)))
    return CTX.divide(total, Decimal(sum(days for _, days in steps)))


def tier_a_interest(balance: Decimal, rate: Decimal) -> Decimal:
    return round2(CTX.multiply(balance, CTX.subtract(growth(rate, 365), Decimal(1))))


def tier_b_interest(balance: Decimal, tiers: List[Tuple[Decimal, Decimal]]) -> Decimal:
    total = floor = Decimal(0)
    for rate, cap in tiers:
        if balance <= floor:
            break
        amount = CTX.subtract(min(balance, cap), floor)
        total = CTX.add(total, CTX.multiply(amount, CTX.subtract(growth(rate, 365), Decimal(1))))
        floor = cap
    return round2(total)
