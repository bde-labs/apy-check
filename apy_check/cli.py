import json
import sys

from .account import InputError, MAX_BYTES, load_account
from .checks import check_account

USAGE = 'usage: python3 -B -m apy_check [--json] FILE.json...'
FOOTER = 'not checked: how the institution really compounds (daily, monthly or continuous), a daily rate of 1/360 (comment 7(a)(1)-2), 366-day leap years, bonuses and minimum-balance rules, advertising rules in 1030.8, the part II.B special formula, and the credit union rule in 12 CFR part 707'


def read_file(path):
    with open(path, 'rb') as source:
        return source.read(MAX_BYTES + 1)


def render(name, report):
    return ''.join(f'{name} {f.check_id} {f.severity}: {f.message} ({f.cite})\n' for f in report.findings)


def to_json(name, report):
    return {'file': name, 'findings': [{'check': f.check_id, 'severity': f.severity, 'message': f.message, 'cite': f.cite} for f in report.findings]}


def main(argv, stdout, stderr, reader=read_file):
    json_mode = False
    files = []
    for arg in argv:
        if arg == '--json' and not json_mode:
            json_mode = True
        elif arg.startswith('-'):
            stderr.write(USAGE + '\n')
            return 2
        else:
            files.append(arg)
    if not files:
        stderr.write(USAGE + '\n')
        return 2
    results = []
    status = 0
    for name in files:
        try:
            report = check_account(load_account(reader(name)))
        except OSError:
            stderr.write(f'{name}: input error: cannot read file\n')
            status = 2
            continue
        except InputError as exc:
            stderr.write(f'{name}: input error: {exc.message}\n')
            status = 2
            continue
        if report.has_error and status == 0:
            status = 1
        if json_mode:
            results.append(to_json(name, report))
        else:
            stdout.write(render(name, report))
    if json_mode:
        stdout.write(json.dumps({'files': results, 'not_checked': FOOTER}, indent=2, sort_keys=True) + '\n')
    else:
        stdout.write(FOOTER + '\n')
    return status


def main_cli() -> int:
    return main(sys.argv[1:], sys.stdout, sys.stderr)
