# Does it find the step that people marked?

brillQ Culprit reads the log of a failed agent run and names the three most probable causes, the most probable one first. Here its answers are compared with marks that other people set. brillQ ran the measurement, and `run.py` repeats it.

On 457 failed runs that were kept closed until the rules and the weights were settled, the marked step comes first in **21.4%** and is among the three in **48.4%**. Three steps drawn by chance hold it in 21.9%. The aim of this research is 80% among the three. No collection reaches it.

What kind of work the run is about decides most of it. In customer service, coding and research, which also occur among the runs for learning, the marked step is among the three in 67.1% of 307 runs. In a game and a web shop, which do not occur there, it is in 10.0% of 150 runs, and that is no better than chance.

## Whose data

| Data | Runs, and what they are used for | Who set the marks |
|---|---|---|
| [TrajErrBench](https://github.com/THU-KEG/TrajDebug), Qi et al., Findings of EMNLP 2026, [arXiv 2608.06346](https://arxiv.org/abs/2608.06346) | **blind test:** 221 customer service runs of an airline, 37 coding runs<br>learning: 179 customer service runs of a shop, 49 coding runs | three people for every run, and two of them had to agree; they saw the proposals of three language models and what the benchmark found wrong |
| [AgentErrorBench](https://github.com/ulab-uiuc/AgentDebug), Zhu et al., 2025, [arXiv 2509.25370](https://arxiv.org/abs/2509.25370), as it is published with TrajErrBench | **blind test:** 49 research questions (GAIA), 100 runs of a household game (ALFWorld), 50 of a web shop (WebShop) | the authors' annotators |
| [Who&When](https://github.com/mingyin1/Agents_Failure_Attribution), Zhang et al., ICML 2025, [arXiv 2505.00212](https://arxiv.org/abs/2505.00212) | rules and learning: 94<br>known: the other 90 | three experts |
| [AgentRx](https://github.com/microsoft/AgentRx), Barke et al., 2026, [arXiv 2602.02475](https://arxiv.org/abs/2602.02475) | known: 29 customer service runs of a shop | the authors' annotators |
| [TRAIL](https://github.com/patronus-ai/trail-benchmark), Deshpande et al., 2025, [arXiv 2505.08638](https://arxiv.org/abs/2505.08638) | known: 144, every run with a marked error | four experts: every error, its kind and its impact |
| [tau-bench](https://github.com/sierra-research/tau-bench), Yao et al., 2024, [arXiv 2406.12045](https://arxiv.org/abs/2406.12045), and [tau2-bench](https://github.com/sierra-research/tau2-bench), Barres et al., 2025, [arXiv 2506.07982](https://arxiv.org/abs/2506.07982) | rules and learning: 379 runs of a shop<br>known: 1,400 airline runs of six models | the benchmark: it knows the calls that solve a task, and so the first wrong change |

The repositories are published under the MIT licence. In the one of TrajErrBench it covers the code and the marks, and the texts of the runs stay under the terms of their sources. The library contains nothing of them, except ten weights that were learned from the runs for learning.

**Blind** means: nobody read these runs, and no rule and no weight was chosen with them. Until the measurement only a script opened them, to check the form of the files. The fingerprint of rules and weights was written into `run.py` first (`FROZEN`). Each measurement compares it, and says so when the rules are others.

After the measurement the rules were corrected once, for logs of a kind that no collection here has: teams whose calls change something, changes that a guard held back, and logs without the texts of the agents. The reason was a run of our own and not one of the measured runs. The code was also made faster for very long logs. Every figure on this page stayed the same to the last digit (`CORRECTED` in `run.py`).

**Known** runs taught no weight, but they are no blind test. The 90 runs of Who&When were measured several times while the rules grew, and other ways of ranking were tried on them, which found up to 63 of the 90. The labels of AgentRx were read while rules were written, and most of its customers also occur among the runs for learning. TRAIL and the airline runs were measured before the weights were learned.

## How it is measured

- A step is one message of an agent, or one span of a model, with the calls in it. Only the marked step counts. One step off is a miss.
- Counted is how often the marked step comes first, how often it is among the first three, and the mean of 1 / its place in the ranking.
- No language model is called. The right answer of a task, or the calls that solve it, are given only in the rows that say so.
- Simple rules rank the same steps: the last ones, the first ones after the opening one, those with an error word, the longest ones. The tables show the best of them for every cell. "Chance" is what a ranking drawn by lot can expect.
- The intervals are 95% confidence intervals (Wilson). Several runs on one task are often alike. Then the interval is that of fewer runs.
- Three guesses are easy when a run has six steps, and hard when it has sixty. So every table says how many steps of agents the runs have.

## Results on the blind runs

| Runs | Number | Steps: median (range) | The marked step comes first | It is among the three | Mean of 1 / place | Best simple rule: first | Best simple rule: three | Chance: first / three |
|---|---|---|---|---|---|---|---|---|
| Customer service of an airline | 221 | 13 (3 to 39) | **31.7%** [24, 40] | **72.4%** [63, 80] | 0.55 | 48.9%, longest | 70.1%, longest | 8.7% / 26.2% |
| Coding | 37 | 58 (28 to 89) | **27.0%** [15, 43] | **56.8%** [39, 73] | 0.45 | 18.9%, longest | 43.2%, longest | 1.9% / 5.8% |
| Research questions (GAIA) | 49 | 12 (1 to 30) | **28.6%** [16, 45] | **51.0%** [37, 65] | 0.46 | 30.6%, error word | 55.1%, first steps | 22.3% / 44.5% |
| A household game (ALFWorld) | 100 | 30 (30 to 30) | **3.0%** [1, 8] | **9.0%** [5, 16] | 0.13 | 10.0%, last steps | 21.0%, first steps | 3.3% / 10.0% |
| A web shop (WebShop) | 50 | 30 (4 to 30) | **2.0%** [0, 10] | **12.0%** [5, 25] | 0.14 | 14.0%, last steps | 28.0%, first steps | 5.4% / 16.1% |
| All | 457 | 19 (1 to 89) | **21.4%** [17, 27] | **48.4%** [41, 56] | 0.39 | 28.0%, longest | 45.1%, longest | 8.1% / 21.9% |

- **It helps where agents write:** to customers, and about code. There the three causes hold the marked step far more often than chance does.
- **A simple rule comes close.** The three longest steps do nearly as well on these runs, and the difference may be chance (p = 0.49 in the airline, 0.18 in coding, 0.082 on all runs).
- **In first place the longest step is better in the airline** (p < 0.001). People often mark the message in which an agent settles on the wrong thing, and Culprit often names the call that follows. In 62.0% of these runs its first cause is at most two steps away from the mark.
- **On research questions it is no better than simple rules,** and hardly better than chance.
- **On one-line actions it is of no use.** In the game and the web shop together the marked step is among the three in 10.0% of 150 runs. Chance reaches 12.0%, and the first three steps 23.3%.

Why not simply take the longest steps? That rule holds for some runs only. In the airline runs for which the benchmark knows the wrong change, the three longest steps hold it in 42.3% (tau-bench) and 14.6% (tau2-bench), and the three causes of Culprit in 93.7% and 80.1%. On AgentRx it is 10.3% against 37.9%.

## How far to trust the probabilities

Every cause comes with the probability that the run was lost there. Here is what Culprit said about the blind runs, on average, next to what was true.

| The first cause | Said | True | | One of the three | Said | True |
|---|---|---|---|---|---|---|
| it says less than 25% | 11% | 13% of 241 | | it says less than 50% | 22% | 21% of 209 |
| it says 25% to 50% | 35% | 29% of 171 | | it says 50% to 75% | 64% | 67% of 150 |
| it says 50% or more | 66% | 36% of 45 | | it says 75% or more | 86% | 78% of 98 |
| all | 26% | 21% of 457 | | all | 49% | 48% of 457 |

- For the three causes together the probability holds. For the first cause alone it holds below 50%. **Above 50% it is too sure.**
- On runs for learning that were left out in turn, a first cause above 50% was right in 53% to 57% where 62% was said, and three causes above 75% in 82% where 84% was said.

The words "Decisive step" stand where the probability is 50% or more and the log shows evidence at that step. Everything else is a "Possible cause".

| Runs | "Decisive step" is right | "Possible cause" is right |
|---|---|---|
| Blind runs: the marked step | 7 of 17 | 91 of 440 |
| Who&When, automatically built teams: the marked step | 13 of 16 | 13 of 49 |
| AgentRx: the root cause | 2 of 2 | 7 of 27 |
| TRAIL: a step with a marked error | 23 of 27 | 40 of 117 |

That the words need evidence, and not the probability alone, was decided with the blind runs in view. So the first row is no blind figure. The ranking and the probabilities do not depend on it.

## Results on the known runs

| Runs | Number | Steps: median (range) | The marked step comes first | It is among the three | Best simple rule: first | Best simple rule: three | Chance: first / three |
|---|---|---|---|---|---|---|---|
| Who&When, automatically built teams | 65 | 6 (4 to 10) | **40.0%** [29, 52] | **73.8%** [62, 83] | 29.2%, longest | 69.2%, longest | 16.5% / 49.5% |
| the same, right answer known | | | **46.2%** [35, 58] | **75.4%** [64, 84] | | | |
| Who&When, Magentic-One | 25 | 32 (8 to 129) | **20.0%** [9, 39] | **44.0%** [27, 63] | 28.0%, longest | 40.0%, longest | 3.4% / 10.2% |
| the same, right answer known | | | **20.0%** [9, 39] | **44.0%** [27, 63] | | | |
| AgentRx | 29 | 17 (9 to 30) | **31.0%** [15, 53] | **37.9%** [21, 58] | 17.2%, error word | 20.7%, error word | 4.2% / 12.7% |
| the same, expected calls known | | | **41.4%** [24, 61] | **41.4%** [24, 61] | | | |

- In the 90 runs of Who&When the marked step comes first in 31 and is among the three in 59. With the right answer known it is 35 and 60.
- The agent that people marked is named in 60.0% of the automatically built teams [48, 71] and in 64.0% of the Magentic-One runs [45, 80]. The best simple rules name it in 58.5% and 64.0%.
- In 8 of the 29 AgentRx runs the customer caused the failure. Culprit never names a customer, so these count as misses.

## Next to language models and to AgentRx

The method of AgentRx ends with the judgement of a language model, so it cannot be run without one. The authors of TrajErrBench ran it, and others, on the same collections (Tables 1 and 10 of their paper). They count the exact step in first place, as it is done here.

| The marked step comes first | Airline* | Coding* | Research questions | Game | Web shop | Mean | Tokens for one run |
|---|---|---|---|---|---|---|---|
| brillQ Culprit, without a language model | 31.7% | 27.0% | 28.6% | 3.0% | 2.0% | 18.4% | none |
| AgentRx, with Qwen3-235B | 36.3% | 5.8% | 26.5% | 8.0% | 18.0% | 18.9% | 218,862 |
| A language model that is asked directly, the lowest and the highest of seven | 41.5% to 52.5% | 7.0% to 17.4% | 20.4% to 34.7% | 9.0% to 19.0% | 14.0% to 32.0% | 19.5% to 30.3% | 34,530 |
| TrajDebug, the best method in the paper | 52.8% | 24.4% | 38.8% | 26.0% | 26.0% | 33.6% | 1,382,243 |

\* Not the same runs. The paper counts all 400 customer service runs, airline and shop, and all 86 coding runs. Here it is the part of them that no weight was learned from. The other three columns are the same 199 runs. The paper gives no figures for the first three places.

**A good language model finds the step more often.** Culprit is level with AgentRx on average, better in coding, and worse in the game and the web shop. It costs nothing and sends nothing anywhere. A model judge can be added to Culprit, and is not part of this measurement.

## Wrong decisions that work

An agent cancels the wrong reservation. The call succeeds, so no error word gives it away. In 489 of the 701 failed airline runs the agent changed something that was not to be changed. The first such change is the one to be named.

| Runs | Number | Steps: median (range) | It comes first | It is among the three | The calls that changed something: first / three |
|---|---|---|---|---|---|
| tau-bench | 222 | 14 (4 to 30) | **77.5%** [64, 87] | **93.7%** [85, 98] | 83.3% / 97.7% |
| tau2-bench | 267 | 13 (5 to 52) | **53.6%** [43, 64] | **80.1%** [69, 88] | 87.3% / 99.3% |
| Both | 489 | | **64.4%** | **86.3%** | 85.5% / 98.6% |

**The simple rule is better here, and that is no chance** (p < 0.05 in every cell). It has an advantage: the mark of such a run is always a call that changes something. Culprit also looks at the words before the call, where people would put the mark. If you know that your agent made a wrong change, look at its changes first, or give Culprit the expected calls (`--expected-calls`).

An agent that did its work is rarely accused. Of the 699 solved airline runs Culprit speaks of a "Decisive step" in 21, which is 3.0%. But it takes for granted that the run failed: it always names three causes, so do not use it to find out whether a run failed.

## TRAIL

TRAIL marks many errors in a run and no decisive one. So there are two questions. Does the step have a marked error? Is it the earliest step with an error of the highest impact in that run?

| Runs | Question | The first cause | Best simple rule | One of the three | Best simple rule | Chance: first / three |
|---|---|---|---|---|---|---|
| Research questions (GAIA), 114 | a marked error | **44.7%** [36, 54] | 35.1%, first steps | **71.9%** [63, 79] | 89.5%, error word | 32.6% / 73.5% |
| | the earliest of the highest impact | **29.8%** [22, 39] | 14.9%, error word | **62.3%** [53, 71] | 71.1%, error word | 15.0% / 45.0% |
| Coding tasks (SWE-bench), 30 | a marked error | **40.0%** [25, 58] | 83.3%, last steps | **73.3%** [56, 86] | 96.7%, last steps | 45.2% / 80.3% |
| | the earliest of the highest impact | **16.7%** [7, 34] | 26.7%, first steps | **33.3%** [19, 51] | 53.3%, first steps | 8.0% / 23.9% |

On research questions the first cause is the earliest serious error twice as often as with the best simple rule (p = 0.014). For the three causes together, and in these coding runs, simple rules do better.

## What it sees, and what it misses

How often a kind of evidence stands at the marked step, among the blind and the known runs that show it somewhere:

| Evidence | At the marked step | | Evidence | At the marked step |
|---|---|---|---|---|
| a failed call | 43 of 133 | | a repeated action | 1 of 43 |
| values from nowhere | 32 of 79 | | a failure taken for a success | 5 of 27 |
| an assumption | 21 of 68 | | a report of no progress | 4 of 20 |
| an empty result | 6 of 62 | | the user objects | 2 of 8 |
| "I cannot access ..." | 14 of 59 | | a later call is refused, or a wrong count | 5 of 6 |

- **Evidence is a lead, not a proof.** Many failed calls do no harm. Repetition and empty results follow from a mistake more often than they are one.
- **More than half of the blind runs show no evidence at all** (238 of 457). Then Culprit says so and ranks the usual places.
- **The weights know mostly one thing:** long contributions carry the decisions. That is why it is of no use where every action is one line.
- **What an agent overlooked or misread is missed.** The log shows what it saw, not what it should have seen. Of the errors marked in the research runs of TRAIL, Culprit has evidence for malformed calls (82 of 122) and problems with tools (32 of 46), and rarely for ignored instructions (9 of 64).
- **Calls that were requested and never ran do not occur in these runs,** and neither does a change that an agent claims and never made. For these there are only the small runs in [`tests/`](../tests).

## Limits

- "The decisive step" is a judgement. AgentRx marked 44 of the Magentic-One runs again: both groups name the same step in 36.4% of them, the same agent in 61.4%, and steps at most two apart in 54.5%.
- The people who marked TrajErrBench saw the proposals of language models. Their marks may lean towards what such models find.
- The blind runs are not foreign in every respect. The airline tasks are those of tau2-bench, and runs of other agents on them were measured before. 26 of the 49 research runs are on questions of GAIA that also occur among the runs for learning, put to other agents. On the 23 others the marked step comes first in 7 and is among the three in 11, about as often.
- Teams whose calls change something, and logs without the texts of the agents, do not occur in these runs. How well it does there is not measured.
- Whether the runs of other fields behave like one of these five groups, nobody knows. Measure it on runs of your own before you rely on it.
- TRAIL marks every error, also small ones, and some of its runs may have ended well.

## Repeat it

```bash
pip install -e .
python validation/run.py            # two to six minutes, downloads about 50 MB with git, needs 400 MB of disk
python validation/run.py --check    # exits 1 when a figure differs from results.json

pip install -r validation/requirements.txt
python validation/train.py --check  # learns the weights again in half a minute, downloads about 8 MB more, exits 1 when they differ
```

`results.json` holds every figure, with the commit of each source. [`marked.py`](marked.py) says which run is used for what. [`train.py`](train.py) learns the ten weights: a conditional logit over the steps of a run, kept small by a ridge, from 322 runs marked by people and 379 marked by a benchmark, which count a tenth each. When the runs on a tenth of the tasks are left out in turn, the marked step comes first in 41% of them and is among the three in 68% to 69%. When a whole collection is left out, it is 40% and 66%.
