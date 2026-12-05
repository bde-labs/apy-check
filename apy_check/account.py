import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Optional, Tuple

from .rules import CTX

MAX_BYTES = 1_000_000
MAX_DAYS = 3660


class InputError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Account:
    kind: str
    principal: Optional[Decimal] = None
    interest: Optional[Decimal] = None
    days: int = 365
    steps: Tuple[Tuple[Decimal, int], ...] = ()
    stated_interest: Optional[Decimal] = None
    stated_apy: Optional[str] = None
    method: Optional[str] = None
    tiers: Tuple[Tuple[Decimal, Decimal], ...] = ()
    stated_tiers: Tuple[Tuple[str, ...], ...] = ()
    average_daily_balance: Optional[Decimal] = None
    compounding_days: Optional[int] = None


def decode(data: bytes) -> Dict[str, Any]:
    if len(data) > MAX_BYTES:
        raise InputError('larger than 1000000 bytes')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise InputError('not UTF-8')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise InputError('duplicate key ' + key)
            result[key] = value
        return result
    def constant(value):
        raise ValueError(value)
    try:
        value = json.loads(text, object_pairs_hook=pairs, parse_float=Decimal, parse_constant=constant)
    except (ValueError, RecursionError, InvalidOperation):
        raise InputError('not valid JSON')
    if not isinstance(value, dict):
        raise InputError('the top level is not an object')
    return value


def number(value, name, kind, positive=False):
    patterns = {'money': r'(0|[1-9][0-9]{0,11})(\.[0-9]{1,2})?',
                'rate': r'(0|[1-9][0-9]?)(\.[0-9]{1,4})?',
                'APY': r'(0|[1-9][0-9]{0,2})(\.[0-9]{1,6})?'}
    if not isinstance(value, str) or not re.fullmatch(patterns[kind], value):
        raise InputError(name + ' is not a ' + kind + ' string')
    result = Decimal(value)
    if positive and result <= 0:
        raise InputError(name + ' must be more than 0')
    return value if kind == 'APY' else result


def days(value, name):
    if type(value) is not int or not 1 <= value <= MAX_DAYS:
        raise InputError(name + ' is not a whole number of days from 1 to 3660')
    return value


def items(value, name, low, high):
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise InputError(name + ' must be a list of %d to %d items' % (low, high))
    return value


def obj(value, name, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise InputError(name + ' must be an object with the keys ' + ' and '.join(sorted(keys)))
    return value


def read_steps(value):
    result = []
    for i, step in enumerate(items(value, 'steps', 1, 20)):
        name = 'steps[%d]' % i
        obj(step, name, ('rate', 'days'))
        result.append((number(step['rate'], name + '.rate', 'rate'), days(step['days'], name + '.days')))
    if sum(d for _, d in result) > MAX_DAYS:
        raise InputError('steps days add up to more than 3660')
    return tuple(result)


def load_account(data: bytes) -> Account:
    raw = decode(data)
    if 'kind' not in raw:
        raise InputError('missing key kind')
    kind = raw['kind']
    shapes = {
        'simple': ({'interest', 'principal'}, {'days', 'stated_apy'}),
        'stepped': ({'principal', 'steps'}, {'compounding', 'stated_interest', 'stated_apy'}),
        'composite': ({'steps'}, {'stated_apy'}),
        'tiered': ({'assumed_max', 'method', 'tiers'}, {'stated'}),
        'earned': ({'days_in_period', 'interest_earned'}, {'average_daily_balance', 'balances', 'compounding_days', 'stated_apy_earned'}),
    }
    if not isinstance(kind, str) or kind not in shapes:
        raise InputError('kind must be one of composite, earned, simple, stepped, tiered')
    required, optional = shapes[kind]
    for key in sorted(required):
        if key not in raw:
            raise InputError('missing key ' + key)
    for key in sorted(set(raw) - required - optional - {'kind'}):
        raise InputError('unknown key ' + key)
    stated = number(raw['stated_apy'], 'stated_apy', 'APY') if raw.get('stated_apy') is not None else None
    if kind == 'simple':
        principal = number(raw['principal'], 'principal', 'money', True)
        interest = number(raw['interest'], 'interest', 'money')
        d = days(raw['days'], 'days') if raw.get('days') is not None else 365
        return Account(kind, principal=principal, interest=interest, days=d, stated_apy=stated)
    if kind == 'stepped':
        if raw.get('compounding') is not None and raw['compounding'] != 'daily':
            raise InputError('compounding must be daily')
        principal = number(raw['principal'], 'principal', 'money', True)
        steps = read_steps(raw['steps'])
        interest = number(raw['stated_interest'], 'stated_interest', 'money') if raw.get('stated_interest') is not None else None
        return Account(kind, principal=principal, steps=steps, stated_interest=interest, stated_apy=stated)
    if kind == 'composite':
        return Account(kind, steps=read_steps(raw['steps']), stated_apy=stated)
    if kind == 'tiered':
        method = raw['method']
        if method not in ('A', 'B'):
            raise InputError('method must be A or B')
        tiers_raw = items(raw['tiers'], 'tiers', 2, 10)
        tiers = []
        previous = Decimal(0)
        for i, tier in enumerate(tiers_raw):
            name = 'tiers[%d]' % i
            last = i == len(tiers_raw) - 1
            obj(tier, name, ('rate',) if last else ('max', 'rate'))
            rate = number(tier['rate'], name + '.rate', 'rate')
            top_name = 'assumed_max' if last else name + '.max'
            top = number(raw['assumed_max'] if last else tier['max'], top_name, 'money')
            if top <= previous:
                raise InputError(top_name + " must be above the previous tier's top")
            tiers.append((rate, top))
            previous = top
        stated_tiers = []
        if 'stated' in raw:
            values = raw['stated']
            if not isinstance(values, list) or len(values) != len(tiers):
                raise InputError('stated must be a list with one item per tier')
            for i, value in enumerate(values):
                name = 'stated[%d]' % i
                if isinstance(value, list):
                    if len(value) != 2:
                        raise InputError(name + ' must be an APY string or a list of two APY strings')
                    stated_tiers.append(tuple(number(v, name, 'APY') for v in value))
                elif isinstance(value, str):
                    stated_tiers.append((number(value, name, 'APY'),))
                else:
                    raise InputError(name + ' must be an APY string or a list of two APY strings')
        return Account(kind, method=method, tiers=tuple(tiers), stated_tiers=tuple(stated_tiers))
    d = days(raw['days_in_period'], 'days_in_period')
    has_avg = raw.get('average_daily_balance') is not None
    has_balances = raw.get('balances') is not None
    if has_avg == has_balances:
        raise InputError('give exactly one of average_daily_balance and balances')
    if has_avg:
        avg = number(raw['average_daily_balance'], 'average_daily_balance', 'money', True)
    else:
        total = Decimal(0)
        day_total = 0
        for i, entry in enumerate(items(raw['balances'], 'balances', 1, 100)):
            name = 'balances[%d]' % i
            obj(entry, name, ('balance', 'days'))
            count = days(entry['days'], name + '.days')
            balance = number(entry['balance'], name + '.balance', 'money')
            day_total += count
            total = CTX.add(total, CTX.multiply(balance, Decimal(count)))
        if day_total != d:
            raise InputError('balances days add up to %d, not days_in_period %d' % (day_total, d))
        avg = CTX.divide(total, Decimal(d))
        if avg <= 0:
            raise InputError('average_daily_balance must be more than 0')
    interest = number(raw['interest_earned'], 'interest_earned', 'money')
    compounding = days(raw['compounding_days'], 'compounding_days') if raw.get('compounding_days') is not None else None
    stated = number(raw['stated_apy_earned'], 'stated_apy_earned', 'APY') if raw.get('stated_apy_earned') is not None else None
    return Account(kind, interest=interest, days=d, average_daily_balance=avg, compounding_days=compounding, stated_apy=stated)
