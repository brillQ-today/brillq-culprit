# Security of brillQ Culprit

brillQ Culprit reads the logs of failed runs, which hold text from web pages, tools and models. A security problem here is a log that does more than being read.

## Report a vulnerability

Please do not open a public issue for it. Write to [hello@brillq.today](mailto:hello@brillq.today?subject=Security%20of%20brillq-culprit), or use **Report a vulnerability** on the [security page](https://github.com/brillQ-today/brillq-culprit/security) where GitHub shows that button.

A good report names the commit or version you used, the smallest input that shows the problem (made-up data, please), what happens, and what an attacker gains by it.

We aim to answer within five working days, to say whether we can repeat the problem and what happens next. The correction comes with a test that fails without it, and with your name in the changelog if you want it there. The date of publication is agreed with you.

## Versions we look after

The `main` branch and the latest release.

## What counts as a vulnerability

- a log that makes the tool run code, read another file or connect to anything;
- text of a log that is active in a report, the Markdown output or the terminal.

In every brillQ library also: a report page that runs a script or loads something, a report written over a file that is not an earlier report, input that reaches the terminal as a control sequence, and a small input that keeps the tool busy without end or fills the memory.

## What it touches

| | |
|---|---|
| Network | none of its own; with a judge, the log goes to the function that you name, and from there to your model |
| Files | reads the logs, the file with expected calls and the benchmark folder you name; writes the report you ask for (never over a file that is not an earlier report) |
| Programs | none; `--judge module:function` imports the module that you name, also from the current folder, so use it only in folders whose code you trust |
| Environment | `NO_COLOR`, `FORCE_COLOR`, `CLICOLOR_FORCE` and `TERM` for the colours, `BRILLQ_DEBUG` to show full errors |
| Data run as code | never: no `eval`, `exec` or `pickle` |
| Other packages | none at run time |

## Known limits

These follow from how the library works. They are not vulnerabilities, and the [README](README.md) has more of them; ideas for narrowing them are welcome as ordinary [issues](https://github.com/brillQ-today/brillq-culprit/issues).

- **A log can be written to mislead.** An agent, or a page that it read, can plant text that moves the blame. Let a person look before anything happens because of a verdict.
- **With a judge, the log is part of the judge's prompt**, and instructions in the log can reach the model.
- **Reports quote the log.** Treat them as confidential as the log itself.

## Where the code comes from

Install brillQ Culprit from [this repository](https://github.com/brillQ-today/brillq-culprit). Releases on PyPI are built here, by the [release workflow](.github/workflows/release.yml), and PyPI names this repository as the publisher of each file. A package called `brillq-culprit` that does not show this, or that lies in another place, is not ours.
