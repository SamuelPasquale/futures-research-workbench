# Contributing

Issues and pull requests are welcome. Please follow the rules below.

## What not to include

- **Market data, or anything derived from it,** including test files, examples and screenshots of real charts. Use the synthetic generator
  instead. `scripts/scan_private.py` runs in CI and rejects large files.
- **Strategies claimed to be profitable.** The examples are only included to demonstrate the interface.
- **Presets with the rules of a real firm.** Users enter these themselves, with the date and source.
- **Credentials, account numbers or local paths.**

## What a change needs

- Tests are required. Both `pytest` and `python scripts/scan_private.py` must pass.
- Changes to the calculation of fills, costs or statistics must state which rule changed and why, and update the docstring that describes it.
- Output shown in the README or docs must come from an actual run of the code.
- New runtime dependencies should be avoided. The core only requires numpy and pandas.

## Reporting a wrong number

Reports of incorrect fills, statistics or account results are especially useful. Please include the smallest input that reproduces the
problem (synthetic bars with a seed, or a trade list written by hand) and the expected result.
