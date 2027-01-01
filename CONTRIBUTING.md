# Contributing to brillQ Culprit

Problems, ideas, measurements and pull requests are welcome, in English or Polish.

## Tell us something

- **Something is wrong?** [Open an issue](https://github.com/brillQ-today/brillq-culprit/issues/new/choose) with the smallest example that shows it. The steps around the mistake, with names and data replaced, are enough; say which step you consider decisive and why.
- **A security problem?** Not in an issue, please: [SECURITY.md](SECURITY.md) says how.
- **You measured it on your own data?** There is a form for that. Results that make us look bad are as useful as good ones.
- **A larger change?** Open an issue first, so that we agree on the direction before you spend time on it.

## Good places to start

- **Failed runs whose decisive step is ranked low**, with your view of what went wrong.
- **Logs of a framework that is read wrongly** (`trace.py`).
- **Marks that mistakes leave** and that no rule in `signals.py` or `decisions.py` looks for.

## Set up

You need Python 3.10 or newer and git.

```bash
git clone https://github.com/brillQ-today/brillq-culprit
cd brillq-culprit
python -m venv .venv
source .venv/bin/activate                    # on Windows: .venv\Scripts\activate
python -m pip install --upgrade pip          # dependency groups need pip 25.1 or newer
python -m pip install -e . --group dev
```

## Check your change

```bash
python -m pytest                             # about 5 seconds
ruff check .                                 # style
mypy --strict src                            # types
```

```bash
python -m coverage run -m pytest             # lines and branches that no test reaches
python -m coverage combine
python -m coverage report
```

GitHub runs the same checks for every pull request, on Linux with Python 3.10 to 3.15 and on Windows and macOS with Python 3.13, and runs the library [together with the nine others](https://github.com/brillQ-today/brillQ-today/tree/main/integration). The share of lines and branches that the tests run has to stay at 99% or more; the [coverage page](https://github.com/brillQ-today/brillq-culprit/tree/coverage) shows every file.

## What we look for

- **A test that fails without your change**, with data that you made up or that may be published.
- **No dependencies.** The library uses the standard library only. Tools for tests and style belong in the `dev` group of `pyproject.toml`.
- **Messages that a person can act on.** Wrong input gets one line that says what to do and exit code 2, not a traceback.
- **Honest figures.** A number in the README comes from a run that others can repeat, and it says on which data. When you change how evidence is found or ranked, `python validation/run.py` says that the blind runs are no blind test for your change, and the texts have to say so too.
- **Plain words** in names, messages and documents.

## Where things are

| | |
|---|---|
| [`attribute.py`](src/brillq_culprit/attribute.py) | The verdict: the three most probable causes, the responsible agent, and how sure that is |
| [`cli.py`](src/brillq_culprit/cli.py) | Command line: brillq-culprit analyze | bench |
| [`decisions.py`](src/brillq_culprit/decisions.py) | Evidence of wrong decisions that work, of calls that never ran, and the comparison with the expected calls |
| [`judge.py`](src/brillq_culprit/judge.py) | Model-judged attribution |
| [`ranking.py`](src/brillq_culprit/ranking.py) | The small statistical model: ten features of every step, weighed with `assets/ranking.json`, which `validation/train.py` learns |
| [`signals.py`](src/brillq_culprit/signals.py) | Evidence of failure in a trace |
| [`tools.py`](src/brillq_culprit/tools.py) | What a tool does, judged by its name, and what its result says |
| [`trace.py`](src/brillq_culprit/trace.py) | Traces of agent runs as a flat list of steps, read from chat logs (OpenAI, Anthropic, Gemini, LangChain, Pydantic AI, AutoGen and similar), OpenTelemetry GenAI spans or plain JSON lines |
| [`visual.py`](src/brillq_culprit/visual.py) | The picture and the report of a failed run: who did what, and the step after which it was lost |
| [`whowhen.py`](src/brillq_culprit/whowhen.py) | The Who&When benchmark (Zhang et al., ICML 2025): failure logs of multi-agent systems with the responsible agent and decisive step annotated by people |
| [`bench/`](bench) | the measurements behind the figures in the README |
| [`examples/`](examples) | the runs whose results and pictures the README shows; a test compares them with the output of the tool |
| [`validation/`](validation) | measurements on data made by others |
| [`skills/`](skills) | the skill that teaches coding agents to use the library |
| [`tests/`](tests) | the tests; `test_console.py` and `test_report.py` are the same in every brillQ library |
| `_console.py`, `_stage.py` | terminal output and drawing, the same files in all ten brillQ libraries: please open an issue before you change them |

## Licence of contributions

What you contribute is published under the [Apache License 2.0](LICENSE), like the rest of the project (section 5 of the licence). Please send only work that you may give under it.
