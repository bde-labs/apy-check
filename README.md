# apy-check

Offline Regulation DD appendix A check of stated APY on synthetic savings and CD files.

[![Checks](https://github.com/bde-labs/apy-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/apy-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own file
uvx --from git+https://github.com/bde-labs/apy-check apy-check path/to/account.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/apy-check
apy-check path/to/account.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/apy-check.git && cd apy-check
python3 -B -m apy_check samples/cd-six-month.json
```

The bundled sample exits 0:

```
samples/cd-six-month.json apy info: APY is 6.18369, shown as 6.18 (appendix A part I.A)
not checked: how the institution really compounds (daily, monthly or continuous), a daily rate of 1/360 (comment 7(a)(1)-2), 366-day leap years, bonuses and minimum-balance rules, advertising rules in 1030.8, the part II.B special formula, and the credit union rule in 12 CFR part 707
```

The command is `python3 -B -m apy_check [--json] FILE.json...`. No path, or an unknown flag, exits 2. Exit 1 when any file has an error. An info line does not change a 0 exit.

An offline checker for made-up savings, certificate of deposit (CD) and statement files. It recomputes the annual percentage yield (APY) by Regulation DD (12 CFR part 1030) appendix A and checks the stated APY against the rounding and accuracy rules in section 1030.3(f).

**Engineering demo on made-up numbers. Not financial or legal advice.** The regulation and the bank's own disclosure win. Credit unions follow a separate rule (12 CFR part 707), which this tool does not read.

## Run

    python3 -B -m apy_check [--json] FILE.json...
    bash check

Python 3.9 or later, standard library only. No network, no file writes.

## Input

One JSON object per file. Every amount, rate and stated APY is a string (`"1000"`, `"5.25"`, `"6.18"`); day counts are whole numbers from 1 to 3660. Rates are percent. Unknown keys are an input error.

| `kind` | Required | Optional |
|---|---|---|
| `simple` | `interest`, `principal` | `days` (default 365), `stated_apy` |
| `stepped` | `principal`, `steps` (list of `rate`, `days`) | `compounding` (`daily`), `stated_interest`, `stated_apy` |
| `composite` | `steps` | `stated_apy` |
| `tiered` | `method` (`A` or `B`), `tiers` (`rate` and `max`; the last tier has only `rate`), `assumed_max` | `stated` (one APY, or `[low, high]`, per tier) |
| `earned` | `interest_earned`, `days_in_period`, and one of `average_daily_balance` or `balances` (list of `balance`, `days`) | `compounding_days`, `stated_apy_earned` |

A variable-rate account with an introductory rate is a `stepped` file: the introductory rate for its period, then the current rate for the rest of 365 days.

## What it checks

- **APY formula.** `APY = 100 x ((1 + interest / principal) ^ (365 / days in term) - 1)`, with the real number of days in the term.
- **Stepped rates.** Interest compounds daily at rate / 365 through each step in order and is rounded to cents once at the end.
- **Composite rate.** For a time account longer than one year that does not compound and pays out interest at least annually, the day-weighted average rate may be disclosed as the APY.
- **Tiers.** Method A pays one rate on the whole balance: one APY per tier. Method B pays each rate only on the part of the balance inside its tier: every tier after the first needs a low and a high APY.
- **APY earned.** The same formula with the average daily balance and the days in the statement period.
- **Stated values.** A stated APY must have exactly two decimals, must be within .05 of the exact value, and should equal the exact value rounded half-up (5.645 shows as 5.65; Python's `round(5.645, 2)` gives 5.64).

## Choices this tool makes

- Interest is rounded to cents once, at the end of the term. The rule does not say when to round, so a one-cent difference is reported as info, not an error.
- The appendix prints its two-year stepped example with $133.13 of interest; rounding once gives $133.14. The APY is 6.45 either way.
- The appendix prints its September "APY earned" example without the `1 +` in the formula. The tool always uses the `1 +` form and says so when a file holds that example.
- Method A uses the top of each tier (or `assumed_max`) as the test balance. Method B uses the previous tier's top plus $0.01 for the low end.
- An APY above 1,000,000 is reported as an error and not compared.

## Not checked

How the institution really compounds (daily, monthly or continuous), a daily rate of 1/360, 366-day leap years, bonuses and minimum-balance rules, advertising rules in section 1030.8, the special APY-earned formula for statements sent more often than interest compounds (appendix A part II.B), and the credit union rule.

## Contributing

Bug reports and sanitized account fixtures are welcome. Open an [issue](https://github.com/bde-labs/apy-check/issues) or start a [discussion](https://github.com/bde-labs/apy-check/discussions). Run `bash check` from the repository root to verify all tests offline.
