# Test coverage of brillQ Culprit

**99.8% of all lines and branches are run by the tests**: 2,429 of 2,431 lines and 843 of 846 branches.

- Commit: [`327fe99`](https://github.com/brillQ-today/brillq-culprit/commit/327fe99e73a20572d6dbb27d7f61a52c65b696f2)
- Test run: [number 53325993014](https://github.com/brillQ-today/brillq-culprit/actions/runs/53325993014)
- 8 runs counted together: Linux with Python 3.10 to 3.15 · Windows with Python 3.13 · macOS with Python 3.13

| File | Covered | Lines | Branches | Not reached |
|---|--:|--:|--:|---|
| [`brillq_culprit/cli.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/cli.py) | 98.9% | 134 of 135 | 45 of 46 | [92-93](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/cli.py#L92-L93) |
| [`brillq_culprit/decisions.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/decisions.py) | 99.5% | 261 of 262 | 137 of 138 | [152](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/decisions.py#L152), [155](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/decisions.py#L155) |
| [`brillq_culprit/trace.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/trace.py) | 99.9% | 543 of 543 | 217 of 218 | [566](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/trace.py#L566) |
| [`brillq_culprit/__init__.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/__init__.py) | 100.0% | 7 of 7 | 0 of 0 |  |
| [`brillq_culprit/__main__.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/__main__.py) | 100.0% | 4 of 4 | 2 of 2 |  |
| [`brillq_culprit/_console.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/_console.py) | 100.0% | 243 of 243 | 68 of 68 |  |
| [`brillq_culprit/_stage.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/_stage.py) | 100.0% | 254 of 254 | 68 of 68 |  |
| [`brillq_culprit/attribute.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/attribute.py) | 100.0% | 86 of 86 | 26 of 26 |  |
| [`brillq_culprit/demo.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/demo.py) | 100.0% | 36 of 36 | 4 of 4 |  |
| [`brillq_culprit/judge.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/judge.py) | 100.0% | 149 of 149 | 44 of 44 |  |
| [`brillq_culprit/ranking.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/ranking.py) | 100.0% | 93 of 93 | 18 of 18 |  |
| [`brillq_culprit/signals.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/signals.py) | 100.0% | 252 of 252 | 102 of 102 |  |
| [`brillq_culprit/tools.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/tools.py) | 100.0% | 172 of 172 | 50 of 50 |  |
| [`brillq_culprit/visual.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/visual.py) | 100.0% | 117 of 117 | 42 of 42 |  |
| [`brillq_culprit/whowhen.py`](https://github.com/brillQ-today/brillq-culprit/blob/327fe99e73a20572d6dbb27d7f61a52c65b696f2/src/brillq_culprit/whowhen.py) | 100.0% | 78 of 78 | 20 of 20 |  |

A branch is each way that a condition or a loop can go. The page is written by the [test workflow](https://github.com/brillQ-today/brillq-culprit/actions/workflows/ci.yml) after every push to `main`. The same measurement on your machine:

```bash
git clone https://github.com/brillQ-today/brillq-culprit && cd brillq-culprit
python -m pip install -e . --group test
python -m coverage run -m pytest
python -m coverage combine
python -m coverage report
```
