# Does it name the step that people marked?

brillQ Culprit names the decisive step of a failed agent run. Here its answers are compared with marks made by people. The runs and the marks come from three research groups. brillQ ran the measurement, and `run.py` repeats it.

## Whose data

| Data | Runs used here | Marked by | Licence |
|---|---|---|---|
| [Who&When](https://github.com/mingyin1/Agents_Failure_Attribution), Zhang et al., ICML 2025, [arXiv 2505.00212](https://arxiv.org/abs/2505.00212) | 90: the half that was not used to design the rules | three experts: the decisive step and its agent | MIT |
| [TRAIL](https://github.com/patronus-ai/trail-benchmark), Deshpande et al., 2025, [arXiv 2505.08638](https://arxiv.org/abs/2505.08638) | 144: every run with a marked error | four experts: every error, its kind and its impact | MIT |
| [AgentRx](https://github.com/microsoft/AgentRx), Barke et al., 2026, [arXiv 2602.02475](https://arxiv.org/abs/2602.02475) | 29: the customer service runs | the authors' annotators: the root cause | MIT |

No rule was written or tuned on TRAIL or AgentRx.

## How it was measured

- Who&When and AgentRx: the step (or agent) that Culprit names must be the marked one. One step off is a miss.
- TRAIL marks many errors in a run and no decisive one. So there are two questions. Does the named step have a marked error? Is it the earliest step with an error of the highest impact in that run?
- No model is called. The correct answer of the task is given only in the rows that say so.
- Simple rules answer on the same runs: the last step, the first step after the opening one, the first step with an error word in it, and on Who&When the first step of the second agent. The table shows the best of them for each row. "Random" is any step of an agent.

## Results

Shares of runs, with 95% confidence intervals (Wilson).

| Runs | Culprit names | brillQ Culprit | Best simple rule | Random | Runs |
|---|---|---|---|---|---|
| Who&When, automatically built teams | the marked step, answer known | **47.7%** [36, 60] | 26.2%, error word | 12.1% | 65 |
| | the marked step | **41.5%** [30, 54] | 26.2%, error word | 12.1% | 65 |
| | the marked agent, answer known | **64.6%** [52, 75] | 58.5%, error word | 40.8% | 65 |
| Who&When, Magentic-One | the marked step, answer known | **12.0%** [4, 30] | 16.0%, last step | 3.2% | 25 |
| | the marked agent, answer known | **56.0%** [37, 73] | 64.0%, second agent | 41.0% | 25 |
| TRAIL, research questions (GAIA) | a step with a marked error | **50.0%** [41, 59] | 35.1%, first step | 32.6% | 114 |
| | the earliest of the highest impact | **30.7%** [23, 40] | 14.9%, error word | 15.0% | 114 |
| TRAIL, coding tasks (SWE-bench) | a step with a marked error | **63.3%** [46, 78] | 83.3%, last step | 45.2% | 30 |
| | the earliest of the highest impact | **33.3%** [19, 51] | 26.7%, first step | 8.0% | 30 |
| AgentRx, customer service | the root cause step | **3.4%** [1, 17] | 17.2%, error word | 4.2% | 29 |

- Four rows show a lead over the best simple rule that chance hardly explains (paired test): the marked step in automatically built teams (p = 0.004 with the answer known, 0.04 without) and both rows of research questions (p = 0.002 and 0.01). In the other six rows the difference may be chance, in either direction.
- People do not fully agree either. AgentRx marked 44 of the Magentic-One runs again. Both groups name the same step in 36% of them [24, 51] and the same agent in 61% [47, 74].

## What it misses

- **Wrong decisions that work.** A customer wants to cancel one garden hose, and the agent cancels the whole order (AgentRx, task 28). The call succeeds, so nothing in the log looks wrong. Culprit names the agent's first reply and calls it a guess. In 72 of the 263 runs it finds nothing and says so.
- **Tools that return nothing by design.** In 8 of the 29 customer service runs it blames a call to a tool named `think`, whose empty result is normal.
- On research questions it has evidence at 41% of the steps with a marked error and at 20% of the others. It sees malformed calls (82 of 122) and problems with tools (31 of 46). It rarely sees ignored instructions (8 of 64) and made-up statements (13 of 41).
- On coding tasks the evidence says little: it is there at 37% of the steps with a marked error and at 30% of the others.

## Limits

- The groups are small, and "the decisive step" is a judgement. The Who&When experts were unsure about 17% to 26% of their own marks.
- TRAIL marks every error, also small ones, and some of its runs may have ended well.
- In 8 of the 29 AgentRx runs the customer caused the failure. Culprit never names a customer, so these count as misses.
- Two rules were settled on the other half of Who&When after a first run on all the data: output that ends in `None` is not empty, and list numbers are not values. In that first run rows 1, 2, 3, 6, 7, 8 and 9 were 43.1%, 41.5%, 61.5%, 53.5%, 32.5%, 70.0% and 30.0%. The other rows were the same.

## Repeat it

```bash
pip install -e .
python validation/run.py            # about 10 seconds, downloads about 30 MB with git
python validation/run.py --check    # exits 1 when a figure differs from results.json
```

`results.json` holds every figure, with the commit of each source.
