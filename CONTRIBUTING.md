# Contributing

Issues and pull requests are welcome. There are a few rules, mostly so that nothing ends up in here that should not be public.

## What not to include

- **Market data, or anything derived from it.** This includes test files, examples and screenshots of real charts. Please use the
  synthetic generator for tests and examples. `scripts/scan_private.py` runs in CI and will reject large files.
- **Strategies that are supposed to make money.** The examples are only there to show how the interface works.
- **Built-in presets with a real firm's rules.** Users enter those themselves, with the date and the page where they read them.
- **Credentials, account numbers or local paths.**

## What a change needs

- Please include tests. Both `pytest` and `python scripts/scan_private.py` need to pass.
- If you change how fills, costs or statistics are calculated, explain in the pull request which rule changed and why, and update
  the docstring that describes it. Other people's results depend on those rules.
- Any output shown in the README or the docs has to come from actually running the code.
- Please don't add a new runtime dependency unless there is a good reason for it. The core only needs numpy and pandas.

## Reporting a wrong number

If you find a wrong fill, statistic or account result, I would really like to hear about it. Please include the smallest input that
shows the problem (synthetic bars with a seed, or a trade list written by hand) and what you expected to see instead.
