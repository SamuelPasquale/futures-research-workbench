# Contributing

Issues and pull requests are welcome. A few rules keep the project useful and safe to publish.

## What does not go in

- **Market data, or anything derived from it.** Not as test fixtures, not as examples, not as screenshots of real
  charts. Tests and examples use the synthetic generator. `scripts/scan_private.py` runs in CI and rejects large files.
- **Strategies claimed to make money.** The examples are textbook illustrations of the interface.
- **A firm's rules as built-in presets.** Rule sets are data the user enters, with the date and the page they read.
- **Credentials, account numbers, local paths.**

## What a change needs

- Tests. `pytest` must pass, and so must `python scripts/scan_private.py`.
- If it touches how fills, costs or statistics are computed: say what rule changed and why in the pull request, and
  update the docstring that states the rule. The fill rules are part of the interface.
- Output shown in the README or docs must come from a real run of the code.
- No new runtime dependencies without a good reason. The core needs only numpy and pandas.

## Reporting a wrong number

A wrong fill, statistic or account outcome is the most useful report there is. Include the smallest input that shows
it (synthetic bars with a seed, or a hand-written trade list) and what you expected.
