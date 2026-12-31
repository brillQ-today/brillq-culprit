# Does it name the step that people marked?

brillQ Culprit names the decisive step of a failed agent run. Here its answers are compared with marks made by people, and with the calls that a benchmark expects. The runs and the marks come from four research groups. brillQ ran the measurement, and `run.py` repeats it.

## Whose data

| Data | Runs used here | What is known about them | Licence |
|---|---|---|---|
| [Who&When](https://github.com/mingyin1/Agents_Failure_Attribution), Zhang et al., ICML 2025, [arXiv 2505.00212](https://arxiv.org/abs/2505.00212) | 90: the half that was not used to design the rules | three experts: the decisive step and its agent | MIT |
| [TRAIL](https://github.com/patronus-ai/trail-benchmark), Deshpande et al., 2025, [arXiv 2505.08638](https://arxiv.org/abs/2505.08638) | 144: every run with a marked error | four experts: every error, its kind and its impact | MIT |
| [tau-bench](https://github.com/sierra-research/tau-bench), Yao et al., 2024, [arXiv 2406.12045](https://arxiv.org/abs/2406.12045) | 600 airline runs of two models | the calls that solve the task, and whether it was solved | MIT |
| [tau2-bench](https://github.com/sierra-research/tau2-bench), Barres et al., 2025, [arXiv 2506.07982](https://arxiv.org/abs/2506.07982) | 800 airline runs of four models | the same | MIT |
| [AgentRx](https://github.com/microsoft/AgentRx), Barke et al., 2026, [arXiv 2602.02475](https://arxiv.org/abs/2602.02475) | 29: the customer service runs in a shop | the authors' annotators: the root cause | MIT |

The rules were written on other data: the first half of Who&When, and the shop runs of tau-bench and tau2-bench. No rule was written or tuned on TRAIL. No airline run was read before the rules were settled. AgentRx is no blind test: its labels were read while the rules for wrong decisions were written.

## How it was measured

- Who&When and AgentRx: the step (or agent) that Culprit names must be the marked one. One step off is a miss.
- TRAIL marks many errors in a run and no decisive one. So there are two questions. Does the named step have a marked error? Is it the earliest step with an error of the highest impact in that run?
- Airline: in 489 of the 701 failed runs the agent changed something that was not to be changed, and the call went through. The first such change is the one to be named.
- No model is called. The correct answer of the task, or the calls that solve it, are given only in the rows that say so.
- Simple rules answer on the same runs: the last step, the first step after the opening one, the first step with an error word in it, on Who&When the first step of the second agent, and on the airline runs the first and the last call that changed something. The table shows the best of them for each row. "Random" is any step of an agent.

## Results

Shares of runs, with 95% confidence intervals (Wilson).

| Runs | Culprit names | brillQ Culprit | Best simple rule | Random | Runs |
|---|---|---|---|---|---|
| Who&When, automatically built teams | the marked step, answer known | **49.2%** [37, 61] | 26.2%, error word | 12.1% | 65 |
| | the marked step | **41.5%** [30, 54] | 26.2%, error word | 12.1% | 65 |
| | the marked agent, answer known | **67.7%** [56, 78] | 58.5%, error word | 40.8% | 65 |
| | the marked agent | **60.0%** [48, 71] | 58.5%, error word | 40.8% | 65 |
| Who&When, Magentic-One | the marked step, answer known | **12.0%** [4, 30] | 16.0%, last step | 3.2% | 25 |
| | the marked step | **8.0%** [2, 25] | 16.0%, last step | 3.2% | 25 |
| | the marked agent, answer known | **60.0%** [41, 77] | 64.0%, second agent | 41.0% | 25 |
| | the marked agent | **52.0%** [34, 70] | 64.0%, second agent | 41.0% | 25 |
| TRAIL, research questions (GAIA) | a step with a marked error | **48.2%** [39, 57] | 35.1%, first step | 32.6% | 114 |
| | the earliest of the highest impact | **29.8%** [22, 39] | 14.9%, error word | 15.0% | 114 |
| TRAIL, coding tasks (SWE-bench) | a step with a marked error | **63.3%** [46, 78] | 83.3%, last step | 45.2% | 30 |
| | the earliest of the highest impact | **33.3%** [19, 51] | 26.7%, first step | 8.0% | 30 |
| Airline, tau-bench | the wrong change | **81.5%** [76, 86] | 83.3%, first change | 7.9% | 222 |
| Airline, tau2-bench | the wrong change | **83.1%** [78, 87] | 87.3%, first change | 8.3% | 267 |
| AgentRx, customer service | the root cause step | **37.9%** [23, 56] | 17.2%, error word | 4.2% | 29 |
| | the same, expected calls known | **41.4%** [26, 59] | 17.2%, error word | 4.2% | 29 |

- Four rows show a lead over the best simple rule that chance hardly explains (paired test): the marked step in automatically built teams (p = 0.003 with the answer known, 0.04 without) and both rows of research questions (p = 0.004 and 0.01).
- On tau2-bench the simple rule is better, and that is not chance either (p = 0.001). In the other rows the difference may be chance, in either direction.
- People do not fully agree. AgentRx marked 44 of the Magentic-One runs again. Both groups name the same step in 36% of them [24, 51] and the same agent in 61% [47, 74].

## Wrong decisions that work

An agent cancels the wrong reservation. The call succeeds, so no error word gives it away. Culprit names the wrong change in 82.4% of the 489 runs. Most of this is no finding but a habit of such runs: the first call that changes something is the wrong one in 85.5% of them. So the verdict reads "Possible cause".

It speaks of a decisive step when the log itself proves the mistake: a later call is refused because of what was done, the customer objects, a call asks for what is there already, or an agent offers more than the tools listed. In the shop of AgentRx that was so in 7 runs, and the verdict was right in 6. In the airline it was so in almost none.

With the expected calls known (`--expected-calls`), the comparison replaces the habit. On AgentRx that brings one run more. The annotators often marked an earlier sentence of the agent as the root cause, not the call that followed from it.

## How far to trust the verdict

Right answers, by the word that Culprit uses:

| Runs | "Decisive step" | "Possible cause" |
|---|---|---|
| TRAIL: a step with a marked error | 32 of 41 (78.0%) | 42 of 103 (40.8%) |
| Who&When, automatically built teams: the marked step | 12 of 24 | 15 of 41 |
| Who&When, Magentic-One: the marked step | 0 of 14 | 2 of 11 |
| AgentRx: the root cause | 6 of 7 | 5 of 22 |
| Airline: the wrong change | 0 of 19 | 403 of 470 |

- On TRAIL, in automatically built teams and on AgentRx the word means something. In browsing teams it does not. In the airline it misleads: there it mostly points at sentences with figures that no tool had given, not at the call.
- Whether the confidence is "high" or "medium" made no clear difference: on TRAIL 10 of 12 and 22 of 29.
- An agent that did its work is rarely accused. In the 699 solved airline runs Culprit speaks of a decisive step in 18, which is 2.6%.

## What it misses

- **What a browsing agent overlooked or misread.** On the Magentic-One runs a simple rule does as well or better. The log shows what the agent saw, not what it should have seen.
- **Causes that lie with the customer.** In 8 of the 29 AgentRx runs the customer caused the failure. Culprit never names a customer, so these count as misses.
- On research questions it has evidence at 41% of the steps with a marked error and at 20% of the others. It sees malformed calls (82 of 122) and problems with tools (30 of 46). It rarely sees ignored instructions (8 of 64) and made-up statements (13 of 41).
- On coding tasks the evidence says little: it is there at 38% of the steps with a marked error and at 31% of the others.
- In 76 of the 263 runs that people marked it finds nothing and says so.

## Limits

- The groups are small, and "the decisive step" is a judgement. The Who&When experts were unsure about 17% to 26% of their own marks.
- TRAIL marks every error, also small ones, and some of its runs may have ended well.
- The mark of an airline run is always a call that changes something. So the rule that names the first such call has an advantage, and a verdict about a sentence counts as a miss.
- The runs of Who&When and TRAIL were measured after each of three rounds of work on other data. The marked step in automatically built teams (answer known) was 43.1%, 47.7% and 49.2%. A step with a marked error was 53.5%, 50.0% and 48.2% on research questions, and 70.0%, 63.3% and 63.3% on coding tasks. The last round counts, not the best one.

## Repeat it

```bash
pip install -e .
python validation/run.py            # about a minute, downloads about 35 MB with git
python validation/run.py --check    # exits 1 when a figure differs from results.json
```

`results.json` holds every figure, with the commit of each source.
