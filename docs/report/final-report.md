# Adaptive LLM Router: Final Report

**Mian Abdullah**
Senior Project Final Report, CSC498 Senior Seminar
Section: Maria Webb
December 3, 2026

## Contents

- [Abstract](#abstract)
- [1. Introduction](#1-introduction)
- [2. Background and related work](#2-background-and-related-work)
- [3. System design](#3-system-design)
- [4. Method](#4-method)
- [5. Results](#5-results)
- [6. Engineering and deployment](#6-engineering-and-deployment)
- [7. Limitations](#7-limitations)
- [8. Ethical considerations](#8-ethical-considerations)
- [9. What I learned and future work](#9-what-i-learned-and-future-work)
- [References](#references)
- [Appendix A: Exact model and benchmark versions](#appendix-a-exact-model-and-benchmark-versions)
- [Appendix B: Where everything is and how to reproduce it](#appendix-b-where-everything-is-and-how-to-reproduce-it)

## Abstract

Sending every request to one language model either wastes money on easy requests or loses accuracy on hard ones. I built Adaptive LLM Router, which chooses a model for each prompt. It removes models that fail a hard requirement or are no longer served, then scores each remaining model by a logistic-regression estimate of its chance of a right answer, minus weighted penalties for expected cost, response time and failure rate. The weights follow the user's priority: best quality, lowest cost, fastest, or balanced. I trained the router on 600 benchmark prompts (GSM8K, MMLU-Pro, HumanEval+ and MBPP+) answered by nine models, froze it on November 3, 2026, and evaluated it on 300 fresh prompts drawn afterwards. At best quality it got 282 of 300 right for $0.964, against 284 for $1.164 when every prompt goes to the strongest model: 17% cheaper, with no significant accuracy difference. At lowest cost it got 265 right for $0.0034. No accuracy difference against a baseline was significant after Holm correction, and a table of each model's success rate per task routed as well as the classifier. The largest effect came from a live catalog check: after a provider retired one model, it kept the fastest setting at 276 right answers instead of 83. Replay tests found two flaws in the scoring; I tested a fix but did not adopt it. All results are evidence for these benchmarks, models and dates only.

## 1. Introduction

### 1.1 The problem

Language models differ in what they are good at, what they cost, how fast they answer, and how reliably their providers serve them. A short arithmetic question does not need an expensive reasoning model. A hard coding task may fail on a small one. A router is a program that receives a request and decides which model should answer it. My proposal framed routing as a decision with several objectives at once, not as a single difficulty score, and asked when adaptive routing gives a meaningful advantage over a simpler strategy and when the simpler strategy is enough.

To answer it I needed models measured on the same prompts, routers of increasing complexity built from that evidence, and an evaluation fair enough that a null result would mean something. The project also produced a public web application in which a user types a prompt, picks a priority, sees why a model was chosen, and receives the answer.

### 1.2 What I promised for Checkpoint 4

Table 1 lists the proposal's four promises for the final checkpoint and where this report answers each.

**Table 1.** The four Checkpoint 4 promises and their status.

| Promise (proposal, Checkpoint 4) | Status | Where |
| --- | --- | --- |
| Demonstrate the final routing system, including the multi-objective router that balances answer quality, cost and response time according to the user's priority | Delivered: four priorities, custom weights, per-model score breakdown, live call; local and public site | Sections 3, 6.3 |
| Present the final held-out evaluation across coding, mathematics and general question answering on a fixed, manageable sample | Delivered: 300 fresh prompts drawn after the router was frozen, plus the original 120-prompt test split | Section 5.2 |
| Show an oracle comparison on the final evaluation set, with a few examples of better and worse model choices | Delivered: oracle gap, under- and over-routing per priority and task, worked examples | Section 5.3 |
| Demonstrate one robustness test by changing one routing condition, and the complete flow from prompt to routed response | Delivered: nine replay scenarios and a priority sweep on all prompts, a stress-test panel on the Router page, and a live routed call | Sections 5.4, 5.5, 6.3 |

### 1.3 Summary of findings

- **The router saves money for nearly the same accuracy:** 17% less than the strongest model at best quality, mostly by sending math to a cheaper model.
- **No accuracy difference against a baseline is significant.** Cost and time differences often are.
- **Prompt features added nothing measurable** over a per-task success-rate table.
- **Keeping the router's facts current mattered most.** Five provider changes happened between October 23 and December 2, and the live catalog check gave the only significant accuracy effect (+64.3 points at fastest).
- **Replay testing found two design flaws** in how cost, time and reliability are scored, which the held-out score could not show. A tested fix repairs them but over-corrects in one case.
- **More models moved the decisions without a significant gain.** The expensive flagships were never chosen.

## 2. Background and related work

**Learned routing.** RouteLLM learns to decide between a stronger and a weaker model from preference data (Ong et al.). FrugalGPT studies cascades that try cheaper models first and move to more expensive ones only when needed, to reduce inference cost (Chen, Zaharia, and Zou). My router differs from both: it chooses one model from a pool of several in a single step and makes the trade-off explicit through user-chosen weights.

**Whether routing beats simple baselines.** LLMRouterBench evaluates more than 400,000 examples from 21 datasets and 33 models across 10 routing methods (Li et al.). It finds that models are complementary, but also that many routing methods perform similarly, that several do not reliably beat a simple baseline, and that a large gap remains between practical routers and an oracle that already knows which model will succeed. I adopted its oracle-gap measure and its separation of data collection, evaluation and adaptation. RouterBench is a related benchmark for router evaluation that I used as a reference (withmartian).

**Difficulty is not the whole story.** RouteLMT argues that a routing decision should depend on the improvement a more expensive model is expected to bring over a cheaper one, not on prompt difficulty alone (Luo et al.). My router follows the same idea: it predicts success separately for each candidate and weighs it against that candidate's price.

**Commercial routers.** OpenRouter's Auto router classifies a request into a task type and uses the previous seven days of aggregate spending on that task, together with a cost tier, to choose candidates (OpenRouter, "Model Routing"). Microsoft Foundry's model router offers modes centered on cost, quality, or a balance (Microsoft, "How to Use Model Router"). Amazon Bedrock supports intelligent prompt routing within supported model families (Amazon Web Services). Because their choices depend on changing provider-side data, they cannot serve as reproducible baselines. I excluded dynamic identities such as `openrouter/auto` so that every stored output names the model that produced it.

**Benchmarks.** I used benchmarks with objective answers so that no model had to judge another: GSM8K for grade-school math word problems (Cobbe et al.), MMLU-Pro for ten-option questions across 14 subject areas (Wang et al.), and the EvalPlus versions of HumanEval and MBPP, which add many more tests per coding task and support execution-based scoring (Liu et al.).

## 3. System design

### 3.1 Overview

The system has a Python 3.12 backend built with FastAPI (FastAPI) and a frontend built with React 19.3 and TypeScript 5.9 (React Team; TypeScript Team) on Vite 7.3, served together from one container. The classifiers come from scikit-learn 1.9 (scikit-learn Developers), and the figures are drawn with Matplotlib (Matplotlib Development Team). The backend owns every credential and never sends one to the browser. Experiment data is stored as JSON and JSONL files, as the proposal planned, because the data is small and a database added nothing.

A routing decision has four steps. The router infers the prompt's task group (math, knowledge question, or code) from keyword signals unless the user picks one. It removes models that fail a hard requirement (Section 3.6). It scores the remaining models with the weights of the user's priority (Section 3.5) and calls the best one, with one retry and one fallback (Section 3.7). Finally it shows the answer, tokens, billed cost, time, and the score terms of every candidate.

### 3.2 Model registry and dated snapshots

Every model the router can use is described in a dated registry file: identity, family, provider, upstream model ID, context length, input and output price, access type (paid, free or local), data policy, and, for paid OpenRouter routes, the host the model is pinned to. Each file carries a SHA-256 checksum over its models, and metadata comes from OpenRouter's model listing (OpenRouter, "Models"). Paid OpenRouter routes are pinned to one host (or a fixed short list) with fallbacks disabled (OpenRouter, "Provider Routing"), and each result records the host that served it, so a provider cannot silently swap the model's hardware or price under an experiment. A price change produces a new dated snapshot, never an edit to an old one.

At Checkpoints 1 and 2 the backend reached OpenRouter through LiteLLM's OpenRouter integration (BerriAI). From Checkpoint 3 on, one adapter reaches every provider through its OpenAI-compatible API: OpenRouter (paid and free), OVHcloud AI Endpoints (free, anonymous), Google AI Studio and NVIDIA NIM (free with a key), and Ollama on my laptop (Ollama). It normalizes each call into a status (success, provider error, timeout, rate limited, invalid response, or model mismatch), tokens, end-to-end latency and cost, preferring the provider's reported cost to a price calculation. Since October 28, truncated and empty answers (recorded as invalid responses) keep their billed usage; before that fix they were recorded at $0.

### 3.3 The rule-based router (Checkpoint 2 baseline)

The Checkpoint 2 router is a hand-written policy and serves as the transparent baseline. It detects four signals: `math`, `code`, a long prompt (45 or more words), and many numbers (4 or more numeric values). In its balanced setting, used throughout this report, it sends a prompt with no signals to Gemma 4 26B, one or two to Mercury 3, and three or more to Gemini 4 Argon. Its thresholds were designed while looking at the 12 Checkpoint 1 questions, and the three-signal threshold was written before the paid matrix finished, so it was not tuned on that matrix's outcomes. If the preferred model fails a hard requirement, the next eligible model in ascending price order is chosen. On the 12-question Checkpoint 2 matrix the balanced rule matched always using Gemini 4 Argon (12 of 12) for about 45% less, evidence for that small setup only.

Its live route checks prices against its snapshot and refuses to run on any change. That caught a real price rise on October 23, and after Mercury 3's retirement it refused every live call, by design. In the replays, when Mercury 3 is gone the rule router falls back, as its code does, to the first eligible model in registry order (Gemma 4 26B).

### 3.4 The learned router

**Labels.** A prompt-model pair counts as a success when the call was served and the answer was correct: an exact numeric match for GSM8K, the correct letter for MMLU-Pro, or passing both the base and the extra EvalPlus tests for code. Failed calls count as failures.

**Features.** The classifier sees 59 features. Prompt features are the task group, logarithms of character, word, line, sentence and number counts, the number of answer options, code markers, and the rule router's signals and effort score. Model features are the model's identity, identity crossed with task group, price, free and local flags, median latency, expected output length, and the model's historical success rate on the task group, computed from training rows with the row's own prompt left out.

**Classifiers and selection.** I compared logistic regression (standardized inputs, regularization strength C from 0.001 to 10) with histogram gradient-boosted trees (depth 2 or 3, learning rate 0.05 or 0.1, 100 or 300 iterations), as the proposal planned. Each family's setting and the choice between families were made on validation log loss. Log loss is the average negative log-probability the classifier gave the true outcome; lower is better. The gap between training and validation log loss served as the overfitting check. Table 2 shows the result.

**Table 2.** Classifier selection on the validation split (120 prompts, 1,080 prompt-model rows).

| Predictor | Setting | Log loss | Brier score | ROC AUC | Train-to-validation gap |
| --- | --- | ---: | ---: | ---: | ---: |
| Logistic regression (selected) | C = 0.003 | 0.465 | 0.149 | 0.694 | 0.077 |
| Gradient-boosted trees | depth 2, rate 0.05, 100 iterations | 0.491 | 0.157 | 0.646 | 0.174 |
| Reference: model x task success rate | none | 0.454 | 0.146 | 0.697 | n/a |

Logistic regression beat the trees on every metric and overfit half as much. The reference row predicts each model's training success rate on the prompt's task group, with add-one smoothing and no prompt features. It did slightly better than both classifiers. I reported this when it appeared on October 28 rather than tuning the features until it went away, and it turned out to be the most durable finding of the project.

The selected model was refit on the training and validation splits (4,320 rows) and exported as plain numbers: feature names, scaling, coefficients, model history, and per-model, per-task estimates of cost, latency and failure rate. The serving code reads that file without scikit-learn, and training refuses to export unless the served probabilities match scikit-learn's to within 1e-9 on every held-out row.

### 3.5 Multi-objective scoring and tuned priorities

Each eligible model receives a score:

score = quality weight x P(success) - cost weight x normalized expected cost - latency weight x normalized expected latency - reliability weight x failure rate

P(success) comes from the classifier. Expected cost and latency are per model and per task group, measured on the training data. They are normalized by dividing by the largest value among the eligible models, so every candidate falls between 0 and 1 and price ratios between models are kept. The reliability term was the proposal's optional penalty for models that fail calls.

Each priority has a preset of weights, tuned on the validation split with the quality weight fixed at 1 (Table 3). Best quality takes the weights with the most right answers, then the lowest cost. Lowest cost and fastest take the cheapest and the fastest weights that still get at least 99 of 120 right, the validation score of always using the cheapest paid model. Balanced must get at least 105 right, halfway to the quality preset, and minimizes an equal-weight sum of accuracy shortfall, normalized cost and normalized median time. Balanced came out identical to fastest. The reliability weight was searched over 0 and 0.5, and 0 won for every priority. Users can override any preset with their own weights.

**Table 3.** Weight presets of the frozen router, tuned on the validation split.

| Priority | Cost weight | Latency weight | Reliability weight | Validation right (of 120) | Validation cost | Validation median time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Best quality | 0.05 | 0.02 | 0 | 110 | $0.443 | 5.1 s |
| Lowest cost | 1.0 | 0 | 0 | 100 | $0.004 | 11.6 s |
| Fastest | 0.05 | 1.0 | 0 | 106 | $0.124 | 1.8 s |
| Balanced | 0.05 | 1.0 | 0 | 106 | $0.124 | 1.8 s |

### 3.6 Hard requirements and the live catalog check

Three hard requirements are applied before scoring: the model must be served now, its context window must meet the user's minimum, and its API key must be configured on the server. The proposal also listed a tool-support requirement and an optional Zero Data Retention privacy requirement (OpenRouter, "Zero Data Retention"). I did not build either; Section 9.1 records this.

The live catalog check was added after Mercury 3's retirement. At startup the server asks each provider what it serves now: OpenRouter's public endpoints listing for each model (which gives every host and its price), the OVHcloud and Ollama model lists. The check takes at most 12 seconds; if it fails, the router uses the dated snapshot and says so. Only a positive answer that a model is no longer served removes it. When a price has changed, the model's expected cost is scaled to the live price at the prompt's token mix. The decision's explanation names the model the router would have chosen without the check. The check never changes the classifier or the weights, and without it the router behaves exactly as evaluated at Checkpoint 3.

### 3.7 Retries, fallback, and spend control

A live call is retried once after a timeout or rate limit. Since November 20, if the chosen model still fails, the next-best eligible model answers once and the page names both models. The benchmark runner runs each model in its own paced worker, retries a cell at most once, resumes where it stopped, keeps free OpenRouter calls under 950 a day (the account limit is 1,000), and enforces a spend cap against actual spend plus calls in flight. A paid run prints a cost estimate from a smoke test first and spends only with an explicit confirmation flag.

### 3.8 The web interface

The site has these pages:

- **Router:** prompt, priority and advanced settings (task, minimum context, custom weights); the decision with its predicted chance of success, expected cost and time, and reason; a notice naming where the prompt would be sent and that route's data policy; every model's score split into its four terms, with excluded models faded and the reason shown; a stress-test panel that changes one condition of one model and shows the decision before and after; and a switch to the two study pools.
- **Models:** a sortable leaderboard with live prices and availability, a page per model, and a side-by-side comparison.
- **Research:** results with 95% intervals, the paired tests, routing errors with examples, robustness and priority explorers, the pool studies, the scoring fix, and downloads.
- **Prompts:** every prompt of both evaluation sets with every model's outcome and the router's picks.
- **FAQ** and **Lab** (the earlier rule-based tools, kept as baselines).

Twelve result tables can be downloaded as CSV or JSON from the site or the command line. None contains model responses, request IDs or keys.

### 3.9 Code scoring in a locked-down container

Generated code never runs on the host. Each model's answers are written as an EvalPlus samples file and scored inside the `ganler/evalplus:v0.3.1` image, pinned by its SHA-256 digest, with no network, 8 GB of memory and no extra swap, 4 CPUs, at most 512 processes, no new privileges, and every Linux capability dropped. Because the container has no network, EvalPlus reads the same pinned, checksum-verified dataset files the prompt suite was built from, mounted read-only. A task passes only when both the base tests and the extra EvalPlus tests pass. Docker Desktop 4.97 ran on WSL 2 (Docker).

## 4. Method

### 4.1 Benchmarks and sampling

I built a 600-prompt suite from four pinned, checksum-verified sources (Table 4), with seed 2026. MMLU-Pro was stratified across its 14 categories. The 12 GSM8K questions used at Checkpoints 1 and 2 were excluded, because the rule router's thresholds were designed while looking at them. Each benchmark was split 60/20/20 into training, validation and test before any model answered, as the proposal required. Rebuilding the suite reproduces the same bytes.

**Table 4.** Benchmark sources and sample sizes.

| Benchmark (task group) | Source and version | Source rows | Suite: train / validation / test | Fresh final set |
| --- | --- | ---: | --- | ---: |
| GSM8K (math) | `openai/gsm8k` test split, commit `740312a` | 1,319 | 200: 120 / 40 / 40 | 100 |
| MMLU-Pro (knowledge questions) | `TIGER-Lab/MMLU-Pro` test split, commit `b189ec7` | 12,032 | 200: 120 / 40 / 40 | 100 |
| HumanEval+ (code) | EvalPlus release v0.1.10 | 164 | 100: 60 / 20 / 20 | 50 |
| MBPP+ (code) | EvalPlus release v0.2.0 | 378 | 100: 60 / 20 / 20 | 50 |

Prompts follow one versioned template set (`cp3-v2`). GSM8K uses the Checkpoint 1 template, which asks for a final numeric answer. MMLU-Pro is zero-shot chain of thought ending in "The answer is (X)", scored with the official extraction order restricted to the offered letters; a failed extraction counts as wrong. Code uses EvalPlus's chat instruction. Every call used temperature 0, a 180-second timeout, and output limits of 2,048 tokens for math and 4,096 for knowledge and code. A first attempt with lower limits was stopped after 7 minutes and $0.61 because models that reason by default ran out of tokens on ordinary questions. Every model was re-run under the new limits; raising them only for the failed cells would have biased the comparison.

### 4.2 The model pool

The frozen router knows nine models from eight families and four access paths (Table 5). The registry lists eleven: Gemma 4 31B (Google AI Studio) and DeepSeek V4.1 Flash (NVIDIA NIM) were free with a key, but their services were overloaded in every smoke test, in late October, on November 3, and in a final retry in November (at best 6 of 8 prompts answered; in the retry DeepSeek V4.1 Flash timed out on 15 of 16 attempts), so they never joined. The proposal planned five base models; the pool has nine because I added free, anonymous and local models alongside the paid ones. Qwen 3.5 9B runs on my laptop's RTX 5060 through Ollama with thinking disabled; every other model uses its provider's default reasoning.

**Table 5.** The nine models of the frozen router, with their results on the 600-prompt suite (answered October 27 and 28, 2026).

| Model | Access and host | Price in / out per million tokens | Math (200) | Knowledge (200) | Code (200) | Total (600) | Median time |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Gemini 4 Argon | paid, OpenRouter pinned to Google AI Studio | $2 / $10 | 193 | 185 | 185 | 563 | 5.4 s |
| Gemma 4 26B A4B | paid, OpenRouter pinned to NextBit | $0.0765 / $0.255 | 191 | 162 | 164 | 517 | 5.0 s |
| Nemotron 3 Ultra 550B | free, OpenRouter | $0 | 182 | 159 | 170 | 511 | 12.6 s |
| DeepSeek V4 Flash | paid, OpenRouter, three fp8 hosts | $0.14 / $0.28 | 182 | 158 | 168 | 508 | 5.2 s |
| gpt-oss-120b | free, OVHcloud anonymous | $0 | 191 | 154 | 150 | 495 | 16.2 s |
| Mercury 3 | paid, OpenRouter (Inception) | $0.10 / $0.35 | 183 | 160 | 151 | 494 | 1.3 s |
| Llama 3.3 70B Instruct | free, OVHcloud anonymous | $0 | 187 | 153 | 153 | 493 | 16.0 s |
| Qwen 3.5 9B | local, Ollama | $0 | 189 | 153 | 129 | 471 | 6.6 s |
| Qwen 3.8 27B | free, OVHcloud anonymous | $0 | 181 | 144 | 136 | 461 | 23.8 s |

Every failed call counts as wrong. Mercury 3 had 71 answers cut off at the token limit and DeepSeek V4 Flash 41. Qwen 3.8 27B had 56 timeouts from the anonymous endpoint (its 95th-percentile latency was 142 s against a 180 s limit) and 48 truncated answers, so its row measures its access path as much as the model.

### 4.3 Training, tuning, and the test split

Training used 360 prompts (3,240 prompt-model rows) and validation 120 prompts (1,080 rows). The classifier family, its regularization, and the weight presets were chosen on validation only. The 120-prompt test split (40 math, 40 knowledge, 40 code) was read once, after selection, tuning and refitting, for the Checkpoint 3 comparison, and nothing was changed afterwards. The router file was exported on November 3 and has not been retrained or retuned since. I call it the frozen router.

### 4.4 The fresh final held-out set

The test split was small and was measured in late October, before providers started changing. For the final evaluation I drew 300 new prompts with their own seed (20261119) from the same four sources: 100 GSM8K, 100 MMLU-Pro stratified across the 14 subjects, 50 HumanEval+ and 50 MBPP+. Every prompt of the 600-prompt suite and the 12 Checkpoint 1 questions were excluded; HumanEval+ had only 64 unused tasks. The file and its SHA-256 checksum were written before any model answered, and the set has its own split label so it can never enter training. The nine models answered it on November 13 and 14 with the same settings as the suite, for $1.27 of paid calls. Mercury 3 was called too: all 300 calls failed with HTTP 404, which is what the router would have faced without the catalog check.

The fresh prompts turned out somewhat easier for every model (always using Gemini 4 Argon: 94.7% against 93.3% on the test split; always using Gemma 4 26B: 89.3% against 85.8%), so I compare strategies within a set, never across sets.

### 4.5 Strategies compared

- **Always cheapest paid:** every prompt to Gemma 4 26B.
- **Always strongest:** every prompt to Gemini 4 Argon.
- **Rule router:** the Checkpoint 2 balanced policy (Section 3.3).
- **Learned router:** the frozen router at each of the four priorities.
- **Model x task reference:** the same scoring and weights, but with P(success) replaced by each model's training success rate on the prompt's task group. It isolates what the prompt features add.
- **Oracle:** for each priority, the model with the best observed outcome under the same scoring and weights, using what each model actually did in place of the estimates. It is not deployable; it shows how much room is left, as in LLMRouterBench.
- **No catalog check** (fresh set only): the learned and rule routers as they would have behaved without the live catalog check, still sending prompts to Mercury 3.

All strategies are replayed over the stored outcomes: each prompt is scored by the saved result of the model the strategy picked, so no model is called again and every strategy sees the same answers.

### 4.6 Metrics

For each strategy I report right answers and accuracy; billed cost (what providers charged; free and local models cost $0); cost per right answer; and median and 95th-percentile end-to-end time. Following the proposal, each wrong answer is **unavoidable** when no eligible model got the prompt right, and **under-routed** when a model the router expected to cost more was right. Each right answer is **over-routed** when a model the router expected to cost less was also right, and **dominated** when that cheaper model was also no slower on the actual call. **Regret** is the oracle's right answers minus the router's.

### 4.7 Statistics

Intervals are 95% percentile-bootstrap intervals: I resampled the prompts with replacement 10,000 times with a fixed seed, recomputed each statistic, and took the 2.5th and 97.5th percentiles. Every strategy uses the same resampled prompts, so differences have paired intervals. For accuracy differences I used McNemar's exact test, which looks only at the prompts where exactly one of two strategies is right and asks whether the split between them could plausibly be even. Because I asked several questions of each evaluation, I adjusted the p-values with Holm's method, which controls the chance of any false positive across the family. The questions were written in code before the final results were read: six on the test split and eight on the fresh set (Table 9).

### 4.8 Checks on the evaluation itself

The evaluation script stops unless it reproduces every Checkpoint 3 strategy result and the test log loss exactly. Every scored outcome (8,100 rows: nine models on 900 prompts) is committed as a table with no prompts, responses or request IDs, so a fresh copy of the repository rebuilds the reports byte for byte without the raw runs or any key. A validation command checks the checksums, row counts and recomputed results of every committed file (Section 6.1).

## 5. Results

### 5.1 The Checkpoint 3 test split (120 prompts)

Table 6 shows the frozen router on the original test split. At best quality it matched always using Gemini 4 Argon (112 right each) for 15% less (cost ratio 0.85, 95% CI 0.79 to 0.90), by sending the 40 math prompts to Gemma 4 26B. At lowest cost it matched always using Gemma 4 26B (103) for $0.0003 instead of $0.018 by using free models, but it was much slower (median 12.7 s, 95th percentile 88.1 s). The fastest setting was the quickest strategy apart from the oracle (median 2.09 s), mostly through Mercury 3, but got 102 right, three fewer than the rule router (not significant).

**Table 6.** Strategies on the original test split (120 prompts, answered in late October). Accuracy intervals are 95% bootstrap intervals.

| Strategy | Right | Accuracy (95% CI) | Billed cost | Median time | 95th pct. time |
| --- | ---: | --- | ---: | ---: | ---: |
| Always cheapest paid (Gemma 4 26B) | 103 | 85.8% (79.2 to 91.7) | $0.018 | 5.13 s | 16.5 s |
| Always strongest (Gemini 4 Argon) | 112 | 93.3% (88.3 to 97.5) | $0.493 | 5.12 s | 12.7 s |
| Rule router | 105 | 87.5% (81.7 to 93.3) | $0.186 | 3.53 s | 11.6 s |
| Learned router, best quality | 112 | 93.3% (88.3 to 97.5) | $0.421 | 5.36 s | 14.2 s |
| Learned router, lowest cost | 103 | 85.8% (79.2 to 91.7) | $0.0003 | 12.70 s | 88.1 s |
| Learned router, fastest (= balanced) | 102 | 85.0% (78.3 to 90.8) | $0.116 | 2.09 s | 9.8 s |
| Reference, best quality | 111 | 92.5% (87.5 to 96.7) | $0.420 | 6.48 s | 17.4 s |
| Reference, lowest cost | 104 | 86.7% (80.8 to 92.5) | $0 | 13.35 s | 88.1 s |
| Reference, fastest (= balanced) | 104 | 86.7% (80.0 to 92.5) | $0.127 | 2.56 s | 8.9 s |
| Oracle, best quality | 116 | 96.7% (93.3 to 99.2) | $0.017 | 4.22 s | 16.0 s |

The reference routed within one or two answers of the learned router at every priority, and its test log loss (0.434) was nearly the same as the router's (0.432). Within a task group the router sent almost every prompt to the same model: the exceptions were 1 code prompt at best quality, 2 knowledge questions at lowest cost, and 6 code prompts at fastest. The router's value on this split came from the multi-objective scoring over per-model, per-task estimates, not from the prompt features. None of the six paired comparisons was significant (every Holm-adjusted p = 1.00).

### 5.2 The final held-out evaluation (300 fresh prompts)

On the fresh prompts the router applied the live catalog of November 13: Mercury 3 excluded, Gemma 4 26B repriced to $0.0675 / $0.225 per million tokens. Table 7 shows how each model did and Table 8 how each strategy did.

**Table 7.** The nine models on the 300 fresh prompts (answered November 13 and 14, 2026). Failed calls count as wrong.

| Model | Right (of 300) | Math | Knowledge | Code | Failed calls | Median time | Billed cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini 4 Argon | 284 | 98 | 92 | 94 | 0 | 8.10 s | $1.164 |
| Gemma 4 26B A4B | 268 | 96 | 83 | 89 | 0 | 2.03 s | $0.035 |
| Nemotron 3 Ultra 550B (free) | 266 | 95 | 85 | 86 | 15 | 7.40 s | $0 |
| DeepSeek V4 Flash | 262 | 95 | 79 | 88 | 16 | 2.95 s | $0.072 |
| gpt-oss-120b | 259 | 96 | 82 | 81 | 0 | 3.84 s | $0 |
| Qwen 3.8 27B | 253 | 96 | 73 | 84 | 36 | 6.52 s | $0 |
| Llama 3.3 70B Instruct | 247 | 95 | 76 | 76 | 0 | 10.54 s | $0 |
| Qwen 3.5 9B (local) | 242 | 96 | 75 | 71 | 0 | 6.91 s | $0 |
| Mercury 3 (retired) | 0 | 0 | 0 | 0 | 300 | n/a | $0 |

**Table 8.** Strategies on the 300 fresh prompts. Accuracy intervals are 95% bootstrap intervals.

| Strategy | Right | Accuracy (95% CI) | Billed cost | Cost per right answer | Median time | 95th pct. time |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Always cheapest paid (Gemma 4 26B) | 268 | 89.3% (85.7 to 92.7) | $0.035 | $0.00013 | 2.03 s | 6.6 s |
| Always strongest (Gemini 4 Argon) | 284 | 94.7% (92.0 to 97.0) | $1.164 | $0.0041 | 8.10 s | 16.4 s |
| Rule router | 276 | 92.0% (88.7 to 95.0) | $0.393 | $0.0014 | 2.77 s | 13.3 s |
| Rule router, still calling Mercury 3 | 134 | 44.7% (39.0 to 50.3) | $0.377 | $0.0028 | 0.45 s | 13.0 s |
| Learned router, best quality | 282 | 94.0% (91.3 to 96.7) | $0.964 | $0.0034 | 7.22 s | 16.2 s |
| Learned router, lowest cost | 265 | 88.3% (84.7 to 92.0) | $0.0034 | $0.000013 | 5.74 s | 47.5 s |
| Learned router, fastest (= balanced) | 276 | 92.0% (88.7 to 95.0) | $0.433 | $0.0016 | 3.84 s | 13.2 s |
| Learned router, fastest, no catalog check | 83 | 27.7% (22.7 to 32.7) | $0.272 | $0.0033 | 0.15 s | 10.8 s |
| Reference, best quality | 282 | 94.0% (91.3 to 96.7) | $0.962 | $0.0034 | 7.37 s | 16.2 s |
| Reference, lowest cost | 267 | 89.0% (85.3 to 92.3) | $0 | $0 | 6.57 s | 48.7 s |
| Reference, fastest (= balanced) | 273 | 91.0% (87.7 to 94.0) | $0.323 | $0.0012 | 3.93 s | 13.0 s |
| Oracle, lowest cost | 282 | 94.0% (91.3 to 96.7) | $0 | $0 | 3.92 s | 20.2 s |
| Oracle, best quality | 286 | 95.3% (93.0 to 97.7) | $0.045 | $0.00016 | 2.10 s | 8.5 s |
| Oracle, fastest (= balanced) | 286 | 95.3% (93.0 to 97.7) | $0.077 | $0.00027 | 1.71 s | 7.4 s |

**Table 9.** The fixed paired questions on the fresh prompts. "Only one right" counts the prompts where exactly one of the two strategies was right; p-values are exact McNemar tests, Holm-adjusted across the eight questions. The two rows marked "balanced identical" each stand for two questions, because balanced chose exactly what fastest chose.

| Comparison | Right | Only one right | Accuracy difference, points (95% CI) | Cost ratio (95% CI) | Median time difference (95% CI) | Holm p |
| --- | --- | --- | --- | --- | --- | ---: |
| Best quality vs always strongest | 282 vs 284 | 0 vs 2 | -0.7 (-1.7 to 0.0) | 0.83 (0.78 to 0.87) | -0.88 s (-1.29 to -0.43) | 1.00 |
| Lowest cost vs always cheapest paid | 265 vs 268 | 6 vs 9 | -1.0 (-3.7 to +1.7) | 0.10 (0.06 to 0.14) | +3.71 s (+2.96 to +4.51) | 1.00 |
| Fastest vs rule router (balanced identical) | 276 vs 276 | 2 vs 2 | 0.0 (-1.3 to +1.3) | 1.10 (0.81 to 1.49) | +1.07 s (+0.53 to +1.72) | 1.00 |
| Best quality vs reference | 282 vs 282 | 0 vs 0 | 0.0 (0.0 to 0.0) | 1.00 (0.99 to 1.01) | -0.14 s (-0.28 to 0.00) | 1.00 |
| Lowest cost vs reference | 265 vs 267 | 1 vs 3 | -0.7 (-2.0 to +0.7) | n/a (reference is free) | -0.82 s (-1.59 to -0.30) | 1.00 |
| Fastest with vs without catalog check (balanced identical) | 276 vs 83 | 193 vs 0 | +64.3 (+59.0 to +69.7) | 1.59 (1.37 to 1.90) | +3.69 s (+3.04 to +4.37) | < 0.001 |

![Accuracy against billed cost on the 300 fresh prompts, overall and per task group](../figures/final-heldout-accuracy-cost.png)

*Figure 1. Accuracy against total billed cost on the 300 fresh prompts, for all prompts and for each task group. Blue circles are the learned router's settings; orange squares are the baselines.*

![Accuracy against median response time on the 300 fresh prompts](../figures/final-heldout-accuracy-latency.png)

*Figure 2. Accuracy against median response time on the same prompts and strategies as Figure 1.*

**Best quality saves money for nearly the same accuracy.** It got 282 right for $0.964, against 284 for $1.164 with always Gemini 4 Argon: 17% cheaper (95% CI 13% to 22%) and 0.88 s faster at the median. The saving came from math, which went to Gemma 4 26B (96 of 100 right, against Gemini's 98, for $0.0067 instead of $0.20); the two prompts it lost were math prompts that Gemma got wrong. Knowledge and code went almost entirely to Gemini 4 Argon.

**Lowest cost is almost free but slower.** It got 265 right for $0.0034 by sending math to gpt-oss-120b (96 of 100), code to Nemotron 3 Ultra (86 of 100), and knowledge questions to Nemotron (78) or Gemma 4 26B (22). That is 90% cheaper than always using Gemma 4 26B for three fewer right answers, not a significant difference. The price is time: 3.7 s slower at the median, with a 95th percentile of 47.5 s, because the free endpoints are slow.

**The fastest setting does not beat the rule router.** Both got 276 right, but the router was 1.07 s slower at the median and cost 1.10 times as much, because it sent 91 code prompts and 22 knowledge questions to the accurate but slow Gemini 4 Argon, where the rule router sent 54 and 9. On the test split it had been 1.45 s faster and 38% cheaper than the rule router, mostly through Mercury 3. With Mercury 3 gone, the fastest setting lost the model that had made it fast.

**The prompt features add nothing measurable.** The reference tied the router at best quality (282 against 282) and was two answers ahead at lowest cost (267 against 265, Holm p = 1.00). The classifier's log loss on the fresh prompts was 0.365 against the reference's 0.368 (ROC AUC 0.703 against 0.693): it still predicts well on prompts drawn after it was frozen, but only slightly better than a per-task table.

**The live catalog check is the largest effect measured.** Without it, the fastest and balanced settings would have sent 211 of 300 prompts to the retired Mercury 3 and got 83 right. With it they got 276: +64.3 points (95% CI +59.0 to +69.7, Holm p < 0.001), the only significant accuracy effect in the evaluation. The rule router, still calling Mercury 3, got 134.

### 5.3 Oracle gap and routing errors

**Table 10.** Routing errors against the oracle. Fresh prompts (300) above the rule; the test split (120) below it for comparison.

| Prompt set, priority | Wrong | Unavoidable | Under-routed | Over-routed | Of which dominated | Extra cost of over-routing | Oracle right | Regret |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fresh, lowest cost | 35 | 14 | 19 | 18 | 11 | $0.0026 | 282 | 17 |
| Fresh, best quality | 18 | 14 | 2 | 276 | 185 | $0.806 | 286 | 4 |
| Fresh, fastest (= balanced) | 24 | 14 | 8 | 275 | 147 | $0.400 | 286 | 10 |
| Test, lowest cost | 17 | 4 | 12 | 1 | 0 | $0.0001 | 113 | 10 |
| Test, best quality | 8 | 4 | 0 | 108 | 87 | $0.386 | 116 | 4 |
| Test, fastest (= balanced) | 18 | 4 | 10 | 99 | 27 | $0.084 | 116 | 14 |

Avoidable wrong answers are either under-routed or, in the remaining two cases per priority on the fresh set, wrong where only a model expected to cost no more was right.

**Over-routing is the router's main cost.** At best quality the router missed only 4 prompts that some model got right, but on 276 of 300 a model it expected to be cheaper was also right, which cost $0.806 extra, nearly all of it on knowledge ($0.53) and code ($0.27) questions sent to Gemini 4 Argon. The router cannot tell in advance which prompts a cheaper model will get right; with hindsight the oracle got 286 right for $0.045. At lowest cost the trade goes the other way: 18 over-routed prompts but 19 under-routed ones, where paying a little would have bought a right answer. Of its 35 wrong answers, 21 were avoidable, and 16 of those were knowledge and code questions given to the free Nemotron 3 Ultra.

Three examples from the fresh prompts show better and worse choices.

- **A worse choice (under-routing), `gsm8k-test-1019`.** A multi-step word problem about hotel guests checking in and out. At lowest cost the router predicted a 93% chance of success for gpt-oss-120b, and at best quality and fastest a 93% chance for Gemma 4 26B. Both answered wrong. Gemini 4 Argon, which the router expected to cost more, answered right for $0.00211 in 5.2 s. To the features the prompt looks like any other GSM8K prompt.
- **The same prompt at three priorities, `mmlu_pro-test-08726`.** A calculus question about the area of part of a helicoid. At best quality the router sent it to Gemini 4 Argon, right for $0.01702 in 19.2 s, although the free gpt-oss-120b was also right in 13.6 s (over-routed). At lowest cost it chose the free Nemotron 3 Ultra, right in 31.7 s; at fastest, Gemma 4 26B, right for $0.00029 in 5.2 s.
- **A better choice, `gsm8k-test-0230`.** A word problem about the total price of a fleet of cars. At best quality the router sent it to Gemma 4 26B, right for $0.00011 in 2.1 s; always using Gemini 4 Argon would have cost $0.00438 and taken 8.8 s for the same right answer. This is the typical case behind the 17% saving.

### 5.4 Robustness scenarios

The proposal promised tests that replay stored results while price, latency, reliability or user priorities change. Each scenario changes the **world** (what a call costs, how long it takes, or whether it fails; injected failures return an error after 2 s and are chosen by a fixed hash of model and prompt, so a larger outage contains a smaller one). Only the router that is **told** learns of the change, as the live catalog or call monitoring would tell it; the router with **old estimates** keeps its trained ones. Neither is retrained, and baselines follow the world but never adapt. On the fresh set, hypothetical changes come on top of the live catalog, and a test checks that the replay chooses exactly what the live router chooses.

**Table 11.** Robustness scenarios on the 300 fresh prompts: right answers and billed cost (median time for fastest), for the router told about the change / the router with old estimates. Balanced matches fastest in every scenario.

| Scenario | Kind | Best quality | Lowest cost | Fastest | Always strongest |
| --- | --- | --- | --- | --- | --- |
| Mercury 3 retired, Gemma 4 26B 11.8% cheaper | observed | 282, $0.96 / 282, $0.96 | 265, $0.0034 / 267, $0.0013 | 276, 3.84 s / 83, 0.15 s | 284, $1.16 |
| Gemma 4 26B costs 30x more | price | 282, $0.96 / 282, $1.16 | 267, $0 / 265, $0.101 | 275, 5.63 s / 276, 3.84 s | 284, $1.16 |
| Gemini 4 Argon costs 4x more | price | 282, $3.82 / 282, $3.84 | 265, $0.018 / 265, $0.0034 | 276, 3.80 s / 276, 3.84 s | 284, $4.66 |
| Gemini 4 Argon costs a quarter | price | 282, $0.24 / 282, $0.25 | 267, $0 / 265, $0.0034 | 276, 4.14 s / 276, 3.84 s | 284, $0.29 |
| Three free OVHcloud models 3x slower | latency | 282, $0.95 / 282, $0.96 | 265, $0.0034 / 265, $0.0034 | 282, 7.11 s / 276, 3.84 s | 284, $1.16 |
| Gemma 4 26B 3x slower | latency | 282, $0.96 / 282, $0.96 | 265, $0.0034 / 265, $0.0034 | 275, 5.63 s / 276, 7.16 s | 284, $1.16 |
| Four free remote models fail half their calls | reliability | 280, $0.96 / 280, $0.96 | 137, $0.0034 / 137, $0.0034 | 276, 3.84 s / 276, 3.84 s | 284, $1.16 |
| Same outage, reliability weight raised from 0 to 1 | reliability, priority | 282, $0.97 / 280, $0.96 | 268, $0.028 / 165, $0.018 | 276, 3.84 s / 276, 3.84 s | 284, $1.16 |
| Gemini 4 Argon fails 30% of calls, reliability weight 1 | reliability, priority | 265, $0.024 / 232, $0.61 | 265, $0.018 / 265, $0.018 | 268, 2.03 s / 251, 2.85 s | 203, $0.73 |

![Right answers under each robustness scenario, told versus old estimates](../figures/final-robustness.png)

*Figure 3. Right answers on the fresh prompts under each scenario, for the router told about the change (blue) and the same router with its old estimates (orange). The gray mark is always using the strongest model; the shaded row is the change that really happened.*

![Billed cost under each robustness scenario](../figures/final-robustness-cost.png)

*Figure 4. Billed cost for the same scenarios as Figure 3, on a log scale.*

The scenarios show four things, and the test split agrees with each.

1. **Retirement and price changes work.** Told that Mercury 3 was retired, the fastest setting keeps 276 right instead of 83 (110 instead of 29 on the test split). Told that Gemma 4 26B costs 30 times more, the lowest-cost setting stops using it (267 right for $0, against 265 for $0.101), and best quality saves $0.20 for the same 282.
2. **The most expensive model barely reacts to its own price.** Costs are divided by the highest expected cost among the available models, so when Gemini 4 Argon costs four times more its normalized cost stays at 1. Best quality keeps it (4 choices change) and pays $3.82. Every other model now looks cheaper, so the lowest-cost setting sends 100 prompts to Gemma 4 26B instead of 22 and spends five times as much.
3. **Time normalization has the same flaw.** Told that the three free OVHcloud models, the slowest in the pool, are three times slower, the fastest setting got slower: every other model's normalized time shrank, accuracy won, and 192 prompts went to Gemini 4 Argon instead of 113 (median 7.11 s instead of 3.84 s, $0.94 instead of $0.43, six more right).
4. **Reliability counts only with a weight.** The presets give reliability a weight of 0, so when the four free remote models fail half their calls the lowest-cost setting drops to 137 right whether told or not (48 of 120 on the test split). With the weight at 1, the told router moves to working models and gets 268, against 165 with old estimates.

On December 2 the live catalog check found Gemini 4 Argon and Gemini 4 Carbon listed at $4 / $20 per million tokens, double the snapshot price. The check repriced both automatically, and the demonstration's picks did not change. I did not replay the evaluation at the doubled price; the closest tested case is the fourfold scenario above.

### 5.5 Priority sweep

The proposal asked for robustness to user priorities as well. I held the quality weight at 1 and raised one other weight from 0 to 5, with the rest at 0 (Table 12, Figure 5).

**Table 12.** Priority sweep on the fresh prompts: right answers, billed cost, median time. Weights of 0.005 and 0.01 give the same result as 0 on both axes.

| Weight | Cost weight varied | Latency weight varied |
| ---: | --- | --- |
| 0 | 284, $1.164, 8.10 s | 284, $1.164, 8.10 s |
| 0.02 | 284, $1.106, 8.04 s | 284, $1.164, 8.10 s |
| 0.05 | 281, $0.938, 7.28 s | 284, $1.164, 8.10 s |
| 0.1 | 270, $0.335, 4.60 s | 284, $1.164, 8.10 s |
| 0.2 | 265, $0.018, 3.93 s | 284, $1.156, 8.09 s |
| 0.5 | 265, $0.018, 3.93 s | 282, $0.969, 7.28 s |
| 1 | 265, $0.0034, 5.74 s | 282, $0.969, 7.28 s |
| 2 | 267, $0, 6.57 s | 275, $0.384, 4.01 s |
| 5 | 267, $0, 6.57 s | 273, $0.323, 3.93 s |

![Accuracy against cost and against time as one weight rises](../figures/final-priority-sweep.png)

*Figure 5. Trading accuracy for cost (left, log scale) and for speed (right) on the fresh prompts, as the cost weight or the latency weight rises from 0 to 5.*

Most of the saving arrives by a cost weight of 0.2: from $1.16 to $0.018 for 19 fewer right answers. Most of the speed arrives by a latency weight of 2: from 8.1 s to 4.0 s for 9 fewer. The curve is not monotone: at a cost weight of 2 the router used only free models and got 267 right for $0, two more than at a weight of 1. Differences of two answers are within noise.

### 5.6 Pool studies: flagship and wide

On November 14 I ran four flagship models, each pinned to its maker's standard host, on all 900 prompts within a $25 cap, the account's remaining credit: GPT-6.1 Sol, Gemini 4 Carbon, Grok 4.7 and Kimi K3.1 Pro. Grok 4.7 was stopped after 375 prompts ($3.33): its reasoning ignored the 4,096-token limit on knowledge questions (one answer used 35,234 tokens and ten minutes), and finishing would have taken the total to about $28. A model needs every answer to join, so Grok is excluded.

On November 20 and 21, with $2.82 of credit left, I added five budget models for $1.00: GPT-6 Luna, MiMo-V2.6 Flash, Muse Ember, Ministral 8B, and the free ERNIE 5.5 Flash. ERNIE hit the free daily quota 16 prompts short; as decided in advance, it joined once those prompts ran on November 24, and no headline number changed.

Each study refit the Checkpoint 3 recipe unchanged on the frozen pool plus the added models: a flagship router (12 models) and a wide router (17 models). Logistic regression with C = 0.003 won both times, and both times the per-task reference predicted slightly better (validation log loss 0.425 against 0.433, and 0.432 against 0.440). The questions were fixed in code before the added models' results were read.

**Table 13.** The added models on the 300 fresh prompts and the 600-prompt suite.

| Model | Pool | Price in / out per M | Suite right (600) | Fresh right (300) | Math / knowledge / code | Fresh billed | Median time |
| --- | --- | --- | ---: | ---: | --- | ---: | ---: |
| GPT-6.1 Sol | flagship | $2 / $10 | 542 | 284 | 97 / 92 / 95 | $0.497 | 2.57 s |
| Gemini 4 Carbon | flagship | $2 / $10 | 551 | 284 | 97 / 91 / 96 | $2.158 | 11.44 s |
| Kimi K3.1 Pro | flagship | $2 / $10 | 530 | 278 | 97 / 85 / 96 | $2.327 | 12.57 s |
| GPT-6 Luna | budget | $0.10 / $0.50 | 529 | 274 | 96 / 87 / 91 | $0.046 | 2.72 s |
| Muse Ember | budget | $0.10 / $0.50 | 495 | 266 | 96 / 82 / 88 | $0.195 | 2.02 s |
| MiMo-V2.6 Flash | budget | $0.14 / $0.28 | 511 | 262 | 96 / 77 / 89 | $0.060 | 8.20 s |
| ERNIE 5.5 Flash | budget, free | $0 | 507 | 254 | 93 / 79 / 82 | $0 | 2.10 s |
| Ministral 8B | budget | $0.15 / $0.15 | 472 | 232 | 93 / 68 / 71 | $0.030 | 3.15 s |

**Table 14.** The three routers on the 300 fresh prompts: right answers, billed cost, median time.

| Setting | Frozen router (9 models) | Flagship router (12 models) | Wide router (17 models) |
| --- | --- | --- | --- |
| Best quality | 282, $0.96, 7.2 s | 283, $1.03, 7.1 s | 282, $0.97, 7.8 s |
| Lowest cost | 265, $0.0034, 5.7 s | 265, $0.018, 4.1 s | 270, $0.022, 3.2 s |
| Fastest | 276, $0.43, 3.8 s | 284, $0.50, 2.6 s | 278, $0.26, 2.3 s |
| Balanced | 276, $0.43, 3.8 s | 283, $0.40, 2.2 s | 278, $0.26, 2.3 s |
| Oracle, best quality | 286 | 289 | 291 |

**The flagships make the router faster, not more accurate.** GPT-6.1 Sol matched Gemini 4 Argon (284 of 300) for $0.50 instead of $1.16, at a 2.6 s median instead of 8.1 s. With it, the fastest setting sent 299 prompts to GPT-6.1 Sol and got 284 right instead of 276, 1.3 s quicker; balanced got 283. Both accuracy intervals exclude zero (+2.7 points, 95% CI +0.7 to +5.0; +2.3 points, +0.3 to +4.7), but after Holm correction across six questions the p-values are 0.23 and 0.33, so I do not count them as significant. Best quality got 283 for 7% more money.

**The expensive flagships are never chosen.** Gemini 4 Carbon cost 1.9 times as much as Gemini 4 Argon for the same 284, and Kimi K3.1 Pro got 278 for $2.33 at 12.6 s. No setting of any router picked either. The flagship router's best quality came within 0.3 points of always using Gemini 4 Carbon (the strongest added model by a rule fixed in advance) for 48% of its $2.16.

**More cheap models move the picks without a significant gain.** The wide router's lowest-cost setting got 270 right for $0.022, five more than the frozen router (raw p = 0.27, Holm p = 1.00), by sending 109 prompts, mostly knowledge questions, to GPT-6 Luna. Its fastest setting got 278 for $0.26, six fewer than the flagship router for $0.23 less, because it used GPT-6 Luna instead of GPT-6.1 Sol on knowledge questions. None of the wide study's eight questions is significant, and the per-task reference again tied the router at best quality in both studies.

The oracle rose from 286 to 289 to 291 as models were added, so the extra models add room the router does not use. Two caveats apply. The fresh prompts were read a second and third time here; nothing was tuned on them, but they are no longer untouched. And the flagship router's lowest-cost setting became dearer ($0.018 instead of $0.0034) because its validation tuning picked a reliability weight of 0.5, not because of the flagships, which it never uses.

### 5.7 The scoring fix, tested but not adopted

The robustness tests found two flaws in the frozen scoring: cost and time are divided by the largest available value, and reliability has no weight. I tested a fix as a separate variant with the same classifier, differing in two places:

- **Fixed references.** Cost and time are divided by the largest expected cost and time per task group in the frozen pool's own estimates, computed once: $0.00281 for code, $0.00196 for math and $0.00648 for knowledge; 44.9 s, 13.1 s and 34.1 s. A price rise of the most expensive model now raises its penalty.
- **A small default reliability weight.** Presets were re-tuned on the validation split with the frozen recipe, except that the reliability grid's 0 was replaced by a floor of 0.25, fixed before any result was read. Tuning chose 0.25 for lowest cost, fastest and balanced, and 0.5 for best quality; the lowest-cost preset also moved from cost 1.0 and latency 0 to cost 0.5 and latency 0.05.

Rerunning the recipe with the old normalization and grid reproduced the frozen presets exactly. Four questions with decision rules were fixed in code on November 26 before any result was read; p-values are exact McNemar tests, Holm-adjusted across 12 tests per evaluation (Table 15).

**Table 15.** The scoring fix's fixed questions and answers.

| Question (fixed November 26) | Fresh prompts (300) | Test split (120) | Answer |
| --- | --- | --- | --- |
| With nothing changed, the fixed scoring keeps accuracy at every priority | Fixed vs frozen: 264 vs 265 (lowest cost), 282 vs 282, 276 vs 276 (all Holm p = 1.00); lowest-cost spend $0.0176 vs $0.0034 | 105 vs 103, 112 vs 112, 104 vs 102 | Yes |
| Slowest three models 3x slower: the fastest setting gets faster when told | 3.84 s told and 3.84 s with old estimates (frozen: 7.11 s vs 3.84 s) | 2.56 s both ways (frozen: 3.17 s vs 2.09 s) | No: the harm is gone, but there is no gain |
| Most expensive model 4x pricier: lowest cost stops shifting spend, and best quality uses that model less | Lowest cost: 100 prompts to Gemma 4 26B both ways, $0.0176 both (frozen: 100 vs 22). Best quality: 0 prompts to Gemini 4 Argon when told vs 197; 265 right for $0.024 vs 282 for $3.84 (Holm p = 0.00017) | Best quality: 105 vs 112 right, $0.012 vs $1.68 (Holm p = 0.43) | Yes, at a cost in right answers |
| Free remote models fail 50%: lowest cost holds its accuracy when told, without a hand-raised weight | 268 told, 172 with old estimates, 264 with no outage (frozen: 137 and 137) | 103 told, 72 old, 105 with no outage (frozen: 48 and 48) | Yes |

![The scoring fix under the scenarios it was built for](../figures/scoring-fix-robustness.png)

*Figure 6. Frozen and fixed scoring under the four scenarios the fix was built for, on the fresh prompts: right answers (left) and median time or billed cost (right), told (blue) versus old estimates (orange).*

**Where it over-corrects.** When the most expensive model's price rises fourfold, the fixed best-quality setting stops using Gemini 4 Argon entirely and loses 17 right answers, a significant loss, to save $3.81; the fixed fastest setting drops from 276 to 268 right to save $1.63. That trade belongs to the user's cost weight, and with fixed references the default best-quality weight makes it too sharply. The fix also costs more when nothing changes: at lowest cost it spends five times as much ($0.0176 against $0.0034) for one fewer right answer, because its preset sends 100 knowledge prompts to Gemma 4 26B instead of 22.

I also replayed the second real provider change, Gemma 4 26B and Mercury 3 both unavailable. Told, both versions dropped the two models and kept their accuracy (fixed fastest 281 right, frozen 275). With old estimates both kept calling them, and at lowest cost the fixed version was hit harder (181 against 247) because its preset relies on Gemma 4 26B.

These scenarios were chosen after the flaws were found, so they show that the fix repairs those cases, not that it is better elsewhere, and the 0.25 floor is one value from a two-value grid. The fix is therefore a tested recommendation. The frozen router remains the evaluated system, and every number in Sections 5.1 to 5.6 is the frozen router's.

## 6. Engineering and deployment

### 6.1 Tests and validation

**Table 16.** Tests and checks at the end of the project.

| Check | Result | Where it runs |
| --- | --- | --- |
| Backend unit and integration tests (pytest), all offline with mocked providers | 149 pass | CI and the local check script |
| Lint and static types (ruff; mypy in strict mode) | Clean | CI |
| Data validation: checksums, row counts, unique cells, no stored response text, every report's model matrix recomputed from the cells, no key-like strings | 36 of 36 checks pass | CI |
| Frontend unit tests (Vitest) | 27 pass | CI |
| Browser accessibility and keyboard tests (Playwright with axe, Chrome): 10 pages and the search palette in two themes, plus 5 keyboard tests | 27 pass | CI accessibility job |
| Browser smoke tests on a fresh install with no key and no reports | 2 pass | Local |
| API schema drift check and secret scan (Gitleaks) | Pass | CI |

The backend tests cover the proposal's testing plan except for the hard requirements I did not build.

### 6.2 Provider changes during the project

Provider conditions changed five times in six weeks (Table 17), which is why dated snapshots and the live catalog check ended up mattering more than any classifier choice.

**Table 17.** Provider changes found during the project.

| Found | Change | How it was found | Effect |
| --- | --- | --- | --- |
| 2026-10-23 | OpenRouter raised Gemma 4 26B from $0.0765 / $0.255 to $0.09 / $0.30 per million tokens | Checkpoint 2 price check refused every paid call | New dated snapshot |
| 2026-11-12 | Mercury 3 retired (HTTP 404, no host serves it) | Live route failed | Led to the live catalog check; without it, fastest gets 83 of 300 |
| 2026-11-13 | Gemma 4 26B 11.8% cheaper on its pinned host ($0.0675 / $0.225); one of DeepSeek V4 Flash's three hosts stopped serving it | Live catalog check | Repriced automatically |
| 2026-11-26 | Gemma 4 26B A4B's pinned host (NextBit) stopped serving it | Live catalog check | Excluded automatically; the demonstration's picks changed |
| 2026-12-02 | Gemini 4 Argon and Gemini 4 Carbon listed at $4 / $20, up from $2 / $10 | Live catalog check | Repriced automatically; the demonstration's picks did not change |

The changes on November 12, November 26 and December 2 are the three that removed a model or doubled a price. The OpenRouter key also expired on November 12, and I replaced it the same day.

### 6.3 Public deployment

The site is deployed on Railway at https://web-production-961deca9.up.railway.app as one container built from the repository's Dockerfile, which serves the built site and the API. Because anyone with the link could otherwise spend my provider credit, the image starts in public mode:

- previews, research pages and downloads are unlimited;
- live model calls share 60 a day, with 6 per visitor, reset at 00:00 UTC;
- a call whose worst-case cost is above $0.02 is refused, and the preview still shows the decision;
- benchmark runs from the Lab are off, and prompts are never saved.

The image contains no secrets; the key is a host variable, and the deployment guide recommends a separate key with its own small credit limit. The local Qwen 3.5 9B model has no Ollama server on the host, so it shows as unavailable there. Until the host has an OpenRouter key, only the free models can be chosen there, and every pool and priority picks gpt-oss-120b. The complete flow promised for Checkpoint 4 (prompt, decision, real call, answer) runs locally: at fastest, the router chooses Qwen 3.5 9B, which answers through Ollama on my laptop for $0 without the prompt leaving the machine.

### 6.4 Accessibility and speed

An axe accessibility sweep of ten pages and the search palette, in light and dark themes, finds no serious or critical problems and runs in CI. Getting there took fixes to text contrast, chart labels, heading order and table headers, plus a "Skip to content" link, a visible focus ring, text tables behind the charts, and keyboard tests. Every page was checked at 1,440 and 390 pixels wide. The first page now transfers 292 KB instead of 398 KB because the bar-chart library loads only when a chart nears the screen.

### 6.5 The EvalPlus caching bug and the audit

When ERNIE 5.5 Flash's interrupted run was resumed on November 24, its 16 new code answers were first scored against the placeholder stubs of the earlier attempt. The cause: EvalPlus reuses an existing results file instead of evaluating again. The scorer now deletes that file before every evaluation, and a regression test covers it. An audit of all 66 EvalPlus results files against their answers found no other result affected.

### 6.6 Spend

**Table 18.** Recorded spend on model calls.

| Runs | Dates | Cap | Spend |
| --- | --- | --- | --- |
| Checkpoint 2 paid matrix (3 models, 12 GSM8K questions) | October 23 | $1 | about $0.023 (worst-case estimate $0.137) |
| 600-prompt suite, 9 models, with smoke tests and the stopped first attempt | October 27 and 28 | $15 | $3.32 recorded; at most $3.55 including truncated answers billed but recorded at $0 before the adapter fix |
| Fresh final set, 9 models | November 13 and 14 | $15 (the runner's default) | $1.27 |
| Flagships on 900 prompts, with smoke test (Grok 4.7 stopped) | November 14 | $25 | $18.34 recorded; $18.46 billed |
| Budget models: smoke test of 7 candidates, then 5 models on 900 prompts | November 20 and 21 | $0.80 (suite) and $0.45 (fresh set) | $0.015 (smoke test) and $1.00 |

The recorded amounts sum to about $24. Checkpoint 1 used only free models.

## 7. Limitations

**Benchmarks are not real traffic.** Within one benchmark, prompts look alike, which is the main reason the prompt features added nothing: the task group carries almost all the information, and a per-task table did as well. Real requests vary far more, and that is where prompt features could matter. I have no evidence either way.

**The benchmarks are at the ceiling for strong models.** Three models got 284 of 300, and 14 prompts were answered right by no model in the frozen pool. With so little room, 300 prompts cannot detect differences of one or two points, so most of my null results are absence of evidence, not evidence of absence.

**The router only knows models it was measured on.** Model identity is a feature, so a new model needs benchmark runs and a refit before the router can use it.

**The fresh prompts were reused.** After the main evaluation they were read again for the robustness scenarios, both pool studies and the scoring fix. Nothing was tuned on them, but each look makes them less of a clean held-out test.

**The scoring-fix scenarios were chosen after the flaws were found** (Section 5.7).

**One answer per cell.** Each prompt-model pair was answered once at temperature 0, so I did not measure how much answers or latencies vary between calls.

**Latency measures the access path, not only the model.** The free OVHcloud endpoints are anonymous and paced, and the local model ran with thinking disabled.

**Costs are dated.** Billed costs are at the prices of the day, and Gemini's price has since doubled. Expected costs for Mercury 3 and DeepSeek V4 Flash are slightly low because truncated answers were recorded at $0 before October 28.

**Live prompts get a guessed task group,** inferred from keyword signals unless the user picks one.

## 8. Ethical considerations

The proposal made five ethical commitments. This section reports how each was kept and where it fell short.

**Privacy.** The experiments sent only public benchmark questions to outside providers. Before anything is sent, the Router page names where the prompt would go and shows that route's data policy; NVIDIA's free endpoint, for example, logs prompts and may use them for training, while the local model sends nothing off my laptop. The public site never saves prompts. API keys stay on the backend, in an ignored environment file locally and in host variables when deployed, and never reach the browser, the stored results, the exports or the image. CI scans the repository history for secrets. I used only credentials issued to my own accounts. The free-provider list cited in the proposal has returned an error page since August 2026 (cheahjs), so I used an archived copy and checked each provider's terms in its own documentation. I did not build the optional Zero Data Retention requirement; showing each route's data policy informs the user but does not let them enforce a choice.

**Cost control.** Every paid run started with a smoke test to estimate cost, then ran under a hard cap checked against actual spend plus calls in flight (Table 18). When Grok 4.7's reasoning threatened the budget, I stopped it rather than raise the cap. Free OpenRouter calls stayed under 950 a day against a 1,000 limit, and the anonymous OVHcloud endpoints were paced at 1.8 requests a minute per model, under their limit of 2. The public deployment limits what strangers can spend.

**Sandboxing.** No model-generated code ran on the host. All of it ran in the pinned EvalPlus container described in Section 3.9, with the test data mounted read-only so an answer could not alter the tests.

**Transparency of decisions.** The router shows which model it chose, every candidate's score split into its terms, why excluded models were excluded, and which model it would have chosen without the catalog check. This does not make the logistic regression fully explainable, but it shows whether a decision was driven by quality, cost, time, reliability, or a hard requirement, as the proposal promised.

**Results as evidence for the tested environment.** I report every result with its prompt set, intervals and dates, report null results as null, and state the exact model and benchmark versions in Appendix A, as the proposal promised. No model here should be read as the best for tasks other than these four benchmarks, at these prices, on these dates. These practices follow the NIST AI Risk Management Framework's emphasis on transparency, privacy, reliability and risk management (National Institute of Standards and Technology).

## 9. What I learned and future work

### 9.1 Plan versus delivery

Beyond the four Checkpoint 4 promises (Table 1), Table 19 records where the project followed the proposal and where it changed.

**Table 19.** Proposal items that were delivered, changed, or not built.

| Proposal item | Outcome |
| --- | --- |
| About 600 prompts, 200 per task group, split 60/20/20 before the main runs | Delivered, plus a 300-prompt fresh set drawn after freezing |
| Five base models answering the same prompts | Changed: nine in the frozen router (eleven registered), and eight more in the pool studies |
| Logistic regression and gradient-boosted trees compared on validation | Delivered; logistic regression won all three times |
| Multi-objective score, with reliability added if enough failure data | Delivered; the tuned reliability weight was 0, which the robustness tests showed to be a flaw |
| Hard requirements for context length, tool support and optional Zero Data Retention | Context length delivered, plus availability and configured key; tool support and Zero Data Retention not built |
| OpenRouter Auto as a comparison | Not done: dynamic routers were excluded so every output names its model |
| Fixed-model baselines and a rule router | Delivered |
| Oracle, under- and over-routing, robustness to price, latency, reliability and priorities | Delivered |
| Dashboard with accuracy, total cost, cost per right answer, median and high-percentile latency, task filter, per-prompt decision and its factors | Delivered (Research, Router and Prompts pages) |
| Benchmark page that starts a run after showing an estimated cost | Partly: the Lab's GSM8K pilot shows the estimate and needs confirmation; the 900-prompt runs are command-line, with a smoke estimate and a confirmation flag |
| Export as CSV or JSON | Delivered: twelve tables |
| Tools: Python 3.14.7, FastAPI 0.141.1, scikit-learn 1.9.0, pandas 3.0.5, Matplotlib 3.11.1, Vite 8.1, Docker Desktop 4.90.0 | Changed: Python 3.12, FastAPI 0.142.2, scikit-learn 1.9.1, Matplotlib 3.11.2, no pandas, Vite 7.3.6, Docker Desktop 4.97; React 19.3 and TypeScript 5.9 as planned |

### 9.2 What I learned

**Simple baselines are hard to beat, and that is a result.** The proposal said that even if a simple heuristic performed almost as well as a learned router, the comparison would still answer a real question. It did: the prompt features never beat a per-task table, which matches LLMRouterBench's finding at a much smaller scale.

**Keeping the router's facts current mattered more than the classifier.** In six weeks a model was retired, a host disappeared, and prices rose, fell and doubled. The only significant accuracy effect I measured came from checking the live catalog, not from anything learned.

**A held-out score does not test a design.** The frozen router scored well on prompts it had never seen and still had two design flaws, which appeared only when I replayed what-if conditions.

**Fixing questions before reading results kept me honest.** Two flagship-study differences had intervals that excluded zero but did not survive the Holm correction. Because the questions and the correction were fixed in code first, I could not choose afterwards which results to believe.

**Budgets shape research.** Grok 4.7 spent ten minutes and 35,234 tokens on one answer, and its knowledge answers cost about six times what Gemini 4 Argon's token counts had predicted. The study I could afford was the one I ran.

### 9.3 Future work

The proposal listed five future enhancements. The results suggest how to approach each.

- **Learning from real feedback with a contextual bandit.** Since decisions here depended almost entirely on the task group, a bandit over (task group, model) cells is a cheap first step that would also track price and quality changes.
- **Routing between providers of the same model.** When Gemma 4 26B's pinned host stopped serving it, the router could only drop the model. Routing between hosts would let it try another host of the same model, where one exists, before falling back to another model.
- **Choosing the whole inference configuration.** Reasoning effort and output length drove both cost and failures (truncated answers, Grok's runaway reasoning), so they belong in the routing action.
- **Multi-turn conversations.** Not addressed; every prompt here was a single turn.
- **Discovering and calibrating new models automatically.** The pool-study pipeline is a manual version (register, smoke-test, run, refit, compare). A calibration set much smaller than 900 prompts would make it practical.

Beyond these, I would test the scoring fix on scenarios chosen in advance before adopting it, build the missing hard requirements, and evaluate on real, varied requests with enough prompts to detect differences of a few points.

### 9.4 Conclusion

Adaptive routing gave a real but modest advantage on these benchmarks: nearly the accuracy of the strongest model for less money, or nearly free answers at a small accuracy cost, with the trade-off set by the user. That advantage came from per-task estimates and an explicit scoring rule, not from reading the prompt. What made the biggest difference was keeping the router's knowledge of the providers current. The remaining gap to the oracle, mostly money spent on prompts a cheaper model could also have answered, needs prompt-level signal that these benchmarks do not provide.

## References

Amazon Web Services. "Understanding Intelligent Prompt Routing in Amazon Bedrock." *Amazon Bedrock User Guide*, https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-routing.html. Accessed 10 Sept. 2026.

BerriAI. "LiteLLM Documentation: OpenRouter Provider." *GitHub*, https://github.com/BerriAI/litellm-docs/blob/main/docs/providers/openrouter.md.

cheahjs. "Free LLM API Resources." *GitHub*, https://github.com/cheahjs/free-llm-api-resources. Accessed 10 Sept. 2026.

Chen, Lingjiao, Matei Zaharia, and James Zou. "FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance." *arXiv*, 2023, arXiv:2305.05176, https://arxiv.org/abs/2305.05176.

Cobbe, Karl, et al. "Training Verifiers to Solve Math Word Problems." *arXiv*, 2021, arXiv:2110.14168, https://arxiv.org/abs/2110.14168.

Docker. "Docker Desktop Release Notes." *Docker Docs*, https://docs.docker.com/desktop/release-notes/. Accessed 10 Sept. 2026.

FastAPI. "Release Notes." *FastAPI*, https://fastapi.tiangolo.com/release-notes/. Accessed 10 Sept. 2026.

Li, Hao, et al. "LLMRouterBench: A Massive Benchmark and Unified Framework for LLM Routing." *Findings of the Association for Computational Linguistics: ACL 2026*, 2026, pp. 37733-37754, https://aclanthology.org/2026.findings-acl.1881/.

Liu, Jiawei, et al. "Is Your Code Generated by ChatGPT Really Correct? Rigorous Evaluation of Large Language Models for Code Generation." *Advances in Neural Information Processing Systems*, 2023, https://openreview.net/forum?id=1qvx610Cu7.

Luo, Yingfeng, et al. "RouteLMT: Learned Sample Routing for Hybrid LLM Translation Deployment." *arXiv*, 2026, arXiv:2604.22520, https://arxiv.org/abs/2604.22520.

Matplotlib Development Team. "Matplotlib 3.11.1 Documentation." *Matplotlib*, https://matplotlib.org/stable/. Accessed 10 Sept. 2026.

Microsoft. "How to Use Model Router for Microsoft Foundry." *Microsoft Learn*, https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/model-router. Accessed 10 Sept. 2026.

National Institute of Standards and Technology. *Artificial Intelligence Risk Management Framework (AI RMF 1.0)*. NIST AI 100-1, 26 Jan. 2023, https://doi.org/10.6028/NIST.AI.100-1.

Ollama. "API Documentation." *Ollama*, https://docs.ollama.com/api. Accessed 10 Sept. 2026.

Ong, Isaac, et al. "RouteLLM: Learning to Route LLMs with Preference Data." *arXiv*, 2024, arXiv:2406.18665, https://arxiv.org/abs/2406.18665.

OpenRouter. "Model Routing Powered by Wisdom of the Market." *OpenRouter Blog*, 10 Aug. 2026, https://openrouter.ai/blog/announcements/introducing-the-new-auto-router/. Accessed 10 Sept. 2026.

OpenRouter. "Models." *OpenRouter Documentation*, https://openrouter.ai/docs/guides/overview/models. Accessed 10 Sept. 2026.

OpenRouter. "Provider Routing." *OpenRouter Documentation*, https://openrouter.ai/docs/guides/routing/provider-selection. Accessed 10 Sept. 2026.

OpenRouter. "Zero Data Retention." *OpenRouter Documentation*, https://openrouter.ai/docs/guides/features/zdr. Accessed 10 Sept. 2026.

React Team. "React 19.3." *React*, 9 Sept. 2026, https://react.dev/blog/2026/09/09/react-19-3. Accessed 10 Sept. 2026.

scikit-learn Developers. "Version 1.9." *scikit-learn Documentation*, https://scikit-learn.org/stable/whats_new/v1.9.html. Accessed 10 Sept. 2026.

TypeScript Team. "TypeScript 5.9." *TypeScript*, Microsoft, https://www.typescriptlang.org/docs/handbook/release-notes/typescript-5-9.html. Accessed 10 Sept. 2026.

Wang, Yubo, et al. "MMLU-Pro: A More Robust and Challenging Multi-Task Language Understanding Benchmark." *Advances in Neural Information Processing Systems*, 2024, arXiv:2406.01574, https://arxiv.org/abs/2406.01574.

withmartian. "RouterBench." *GitHub*, https://github.com/withmartian/routerbench.

## Appendix A: Exact model and benchmark versions

### A.1 Models

Prices are per million input / output tokens as recorded in each dated registry snapshot. "Upstream ID" is the identifier sent to the provider. Every OpenRouter paid route was pinned to the host shown, with fallbacks disabled.

**Table A1.** The frozen router's pool: snapshot `cp3-pool-2026-10-27` (metadata as of October 27, 2026).

| Model | Upstream ID | Provider and host | Context (tokens) | Price in / out | Status at the end of the project |
| --- | --- | --- | ---: | --- | --- |
| Gemini 4 Argon | `google/gemini-4-argon` | OpenRouter, Google AI Studio (standard tier) | 1,048,576 | $2 / $10 | Listed at $4 / $20 on 2026-12-02 |
| Gemma 4 26B A4B | `google/gemma-4-26b-a4b-it` | OpenRouter, NextBit (bf16) | 262,144 | $0.0765 / $0.255 | $0.0675 / $0.225 from 2026-11-13; unavailable from 2026-11-26 |
| Mercury 3 | `inception/mercury-3` | OpenRouter, Inception | 1,000,000 | $0.10 / $0.35 | Retired 2026-11-12 |
| DeepSeek V4 Flash | `deepseek/deepseek-v4-flash` | OpenRouter, Parasail, Crusoe or DeepInfra (fp8) | 1,048,576 | $0.14 / $0.28 | Crusoe stopped serving it by 2026-11-13 |
| Nemotron 3 Ultra 550B (free) | `nvidia/nemotron-3-ultra-550b-a55b:free` | OpenRouter free tier | 1,000,000 | $0 | Served |
| gpt-oss-120b | `gpt-oss-120b` | OVHcloud AI Endpoints, anonymous | 131,072 | $0 | Served |
| Llama 3.3 70B Instruct | `Meta-Llama-3_3-70B-Instruct` | OVHcloud AI Endpoints, anonymous | 131,072 | $0 | Served |
| Qwen 3.8 27B | `Qwen3.8-27B` | OVHcloud AI Endpoints, anonymous | 262,144 | $0 | Served |
| Qwen 3.5 9B (local) | `qwen3.5-9b-cp3` (Q4_K_M, thinking disabled) | Ollama on my laptop (RTX 5060) | 8,192 | $0 | Local only |
| Gemma 4 31B (not run in full) | `gemma-4-31b-it` | Google AI Studio free tier | 262,144 | $0 | Excluded: service overloaded |
| DeepSeek V4.1 Flash (not run in full) | `deepseek-ai/deepseek-v4.1-flash` | NVIDIA NIM | 1,000,000 | $0 | Excluded: timeouts |

**Table A2.** Models added in the pool studies: snapshots `flagship-pool-2026-11-14` and `budget-pool-2026-11-20`.

| Model | Upstream ID | Host on OpenRouter | Snapshot | Price in / out | Status |
| --- | --- | --- | --- | --- | --- |
| GPT-6.1 Sol | `openai/gpt-6.1-sol` | OpenAI | 2026-11-14 | $2 / $10 | Answered all 900 |
| Gemini 4 Carbon | `google/gemini-4-carbon` | Google AI Studio | 2026-11-14 | $2 / $10 | Answered all 900; listed at $4 / $20 on 2026-12-02 |
| Kimi K3.1 Pro | `moonshotai/kimi-k3.1-pro` | Moonshot AI (mxfp4) | 2026-11-14 | $2 / $10 | Answered all 900 |
| Grok 4.7 | `x-ai/grok-4.7` | xAI | 2026-11-14 | $2 / $6 | Stopped after 375 of 900 (budget) |
| GPT-6 Luna | `openai/gpt-6-luna` | OpenAI | 2026-11-20 | $0.10 / $0.50 | Answered all 900 |
| MiMo-V2.6 Flash | `xiaomi/mimo-v2.6-flash` | Xiaomi (fp8) | 2026-11-20 | $0.14 / $0.28 | Answered all 900 |
| Muse Ember | `meta/muse-ember` | Meta | 2026-11-20 | $0.10 / $0.50 | Answered all 900 |
| Ministral 8B | `mistralai/ministral-8b-2512` | Mistral (zero data retention route) | 2026-11-20 | $0.15 / $0.15 | Answered all 900 |
| ERNIE 5.5 Flash (free preview) | `baidu/ernie-5.5-flash-preview:free` | OpenRouter free tier | 2026-11-20 | $0 | Answered all 900 (last 16 on 2026-11-24) |
| Nemotron 3.5 Lightning (free) | `nvidia/nemotron-3.5-lightning:free` | OpenRouter free tier | 2026-11-20 | $0 | Smoke test only (free daily quota) |

Earlier pools: `openrouter-2026-09-30` (Checkpoint 1: the free routes of Gemma 4 26B A4B and Nemotron 3 Ultra 550B), and `openrouter-paid-2026-10-22` and `openrouter-paid-2026-10-23` (Checkpoint 2: Gemma 4 26B, Mercury 3, Gemini 4 Argon; the second differs only in Gemma's raised price).

Registry checksums (SHA-256 over the models):

- `cp3-pool-2026-10-27`: `07f96bec521437302e2f4af442dfd245d9b8e686df85879a10fa94760c4f74b9`
- `flagship-pool-2026-11-14`: `677e07def0689a39d8d6fc3a4a936a7237b5dde90ce484d28b30f8e5d403abeb`
- `budget-pool-2026-11-20`: `60bfe0d907b2c60378a60d1a46bda7b5bdf13756dc54315942eaf56d313d9832`
- Frozen router file `cp3-full-logistic_regression-C0.003`: `db7430a75379bde420f1d91b674576b94a5676b2ffbe95bd8581e28214e5ec71`

### A.2 Benchmarks

**Table A3.** Benchmark sources, pinned versions and checksums.

| Benchmark | Dataset and file | Revision | License | Source rows | Suite | Fresh set |
| --- | --- | --- | --- | ---: | ---: | ---: |
| GSM8K | `openai/gsm8k`, `main/test-00000-of-00001.parquet` | `740312add88f781978c0658806c59bc2815b9866` | MIT | 1,319 | 200 | 100 |
| MMLU-Pro | `TIGER-Lab/MMLU-Pro`, `data/test-00000-of-00001.parquet` | `b189ec765aa7ed75c8acfea42df31fdae71f97be` | MIT | 12,032 | 200 | 100 |
| HumanEval+ | EvalPlus release, `HumanEvalPlus.jsonl.gz` | v0.1.10 | Apache-2.0 | 164 | 100 | 50 |
| MBPP+ | EvalPlus release, `MbppPlus.jsonl.gz` | v0.2.0 | Apache-2.0 | 378 | 100 | 50 |

Source file checksums (SHA-256):

- GSM8K test file: `ee7b8da9e381df27b9e3f7758a159ab2bdaa4dbaa910546cbbc47e0cb44e4f59`
- MMLU-Pro test file: `0e24a191921c2f453518a537a8b2117bd137e7714d4ef1565e9ba06c1ecb9ad8`
- HumanEval+ v0.1.10: `272720b90ac375502c8ed23cd791c2a93dfb22a911641a494da74a426c09f101`
- MBPP+ v0.2.0: `af43697e8791c4c149bdfd6b489d8b5412507551ac20e28a439f650b8225db63`

Sample files:

- 600-prompt suite (`data/benchmarks/cp3_suite.jsonl`, seed 2026, split 60/20/20): `fbac0ccdc0611704ee7b01d0a236fa83ce0ec77fa1a834212b62de097dc25ca8`
- 300-prompt fresh set (`data/benchmarks/final_heldout.jsonl`, seed 20261119): `527d78fc523e8cbd1e7c31a26b0bb037a0ab9cb5f460b36bc88a3e05c22cb62c`
- Checkpoint 1 sample: 12 GSM8K test questions (seed 498, source indices 30, 263, 507, 509, 539, 756, 780, 851, 987, 1218, 1227, 1251). The revision and checksum recorded for it at Checkpoints 1 and 2 cannot be verified; the questions match the verified test file above exactly. The correction is recorded in `docs/data-provenance-errata.md`.

Prompt templates: version `cp3-v2`. Output limits: 2,048 tokens for math, 4,096 for knowledge and code. Temperature 0, timeout 180 s.

Code scoring image: `ganler/evalplus:v0.3.1@sha256:26b118098bef281fe8dfe999bf05f1d5b45374b4e6c00161ec0f30592aef4740` (the package inside reports version 0.4.0.dev2), run with `--network none --memory 8g --memory-swap 8g --cpus 4 --pids-limit 512 --security-opt no-new-privileges --cap-drop ALL`.

## Appendix B: Where everything is and how to reproduce it

### B.1 Repository map

**Table B1.** Where the main parts of the project are in the repository.

| Path | Contents |
| --- | --- |
| `backend/app/registry/` | Registry loading, eligibility filters, the live catalog check (`live_catalog.py`) |
| `backend/app/providers/` | The OpenAI-compatible adapter and retry handling |
| `backend/app/routing/` | The rule router and the multi-objective scoring (`multi_objective.py`) |
| `backend/app/benchmarks/` | Suite and fresh-set builders (`prepare_suite.py`, `prepare_final.py`), the runner (`suite_runner.py`), EvalPlus scoring (`code_scoring.py`) |
| `backend/app/learned/` | Features, training, the serving router, the final evaluation, robustness, pool studies, the scoring fix, plots, export, validation |
| `backend/tests/` | Backend tests |
| `frontend/src/`, `frontend/e2e/` | The site, its unit tests, and the browser tests |
| `data/registry/` | Dated model snapshots and the live catalog of 2026-11-13 |
| `data/benchmarks/` | The suite, the fresh set, and their metadata |
| `data/learned/` | Cell tables, router files, and every report (`final-evaluation.json`, `flagship-study.json`, `wide-study.json`, `scoring-fix-study.json`) |
| `docs/figures/` | The figures in this report (PNG and SVG) |
| `docs/` | Checkpoint records, the data dictionary, the provenance errata, the deployment and demo guides |

### B.2 Reproducing the main numbers

Run every command from the repository root with `uv run --project backend` in front. None needs an API key or calls a model. The two suite builders download the pinned source files and check their checksums; the other commands rebuild the reports byte for byte from the committed files.

```
python -m app.benchmarks.prepare_suite        # rebuild the 600-prompt suite
python -m app.benchmarks.prepare_final        # rebuild the 300-prompt fresh set
python -m app.learned.final_eval              # final evaluation, oracle, errors, robustness
python -m app.learned.pool_study --study flagship
python -m app.learned.pool_study --study wide
python -m app.learned.scoring_fix             # the scoring fix study
python -m app.learned.plots                   # every figure in docs/figures
python -m app.learned.validate                # the 36 data checks
python -m app.learned.export strategies --format csv --out strategies.csv
python -m pytest backend/tests                # the 149 backend tests
```

After `final_eval` and both `pool_study` runs, `git diff --stat data/` should be empty. Retraining the router (`python -m app.learned.train --run-id cp3-full`) needs the raw model responses, which are kept locally and not committed.

Re-running models costs money and needs keys. The runner estimates cost first and spends only with `--confirm`:

```
python -m app.benchmarks.suite_runner --smoke 2                 # cost estimate from a smoke test
python -m app.benchmarks.suite_runner --confirm --run-id cp3-full
python -m app.benchmarks.suite_runner --suite final --confirm
python -m app.benchmarks.code_scoring --suite final --run-id final-heldout   # needs Docker
python -m app.benchmarks.suite_runner --pool flagship --spend-cap N --confirm
```

To run the site locally, use `./scripts/demo.ps1` and open http://127.0.0.1:8000. `./scripts/check.ps1` runs the backend and frontend checks, and `python -m app.registry.live_catalog` prints the current live catalog status.
