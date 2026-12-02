# Adaptive LLM Router

[![Checks](https://github.com/mian-abd/Snr/actions/workflows/checkpoint.yml/badge.svg)](https://github.com/mian-abd/Snr/actions/workflows/checkpoint.yml)

Adaptive LLM Router sends each prompt to the language model that is good enough for it. It weighs each model's chance of answering correctly against its cost, its speed and how often it fails, according to what the user cares about most: best quality, lowest cost, fastest, or a balance. Every decision shows which model was picked and why.

It is my senior seminar project (CSC498, Fall 2026). The question behind it is simple: does a router that learns from measured outcomes beat simpler strategies, such as always using the strongest model, a rule of thumb, or a table of how well each model does on each kind of task?

- **Live site:** https://web-production-961deca9.up.railway.app (public mode: limited live calls, see [deploy](docs/deploy.md))
- **Final report:** [docs/report/final-report.md](docs/report/final-report.md), with Word and PDF copies in [docs/report](docs/report/)
- **Checkpoint 4 deck:** [docs/presentations/Adaptive_LLM_Router_Checkpoint_4.pptx](docs/presentations/Adaptive_LLM_Router_Checkpoint_4.pptx)
- **Full record:** [Checkpoint 4 progress](docs/checkpoint-4-progress.md), [Checkpoint 3 progress](docs/checkpoint-3-progress.md), [CONTEXT.md](CONTEXT.md)
- **Final code:** tag [`checkpoint-4`](https://github.com/mian-abd/Snr/tree/checkpoint-4)

## Results at a glance

The router was trained on 600 benchmark prompts, frozen on November 3, 2026, and then evaluated on 300 fresh prompts drawn afterwards (100 math, 100 knowledge questions, 100 coding tasks).

| On the 300 fresh prompts | Right answers | Billed cost | Median time |
| --- | ---: | ---: | ---: |
| Always the strongest model (Gemini 4 Argon) | 284 | $1.164 | 8.10 s |
| Always the cheapest paid model (Gemma 4 26B) | 268 | $0.035 | 2.03 s |
| Rule-based router (Checkpoint 2) | 276 | $0.393 | 2.77 s |
| **Router, best quality** | **282** | **$0.964** | 7.22 s |
| **Router, lowest cost** | **265** | **$0.0034** | 5.74 s |
| **Router, fastest** | **276** | $0.433 | 3.84 s |
| Router, fastest, without the live catalog check | 83 | $0.272 | 0.15 s |
| Oracle (best model chosen with hindsight) | 286 | $0.045 | 2.10 s |

- **Nearly the strongest model's accuracy for less.** Best quality got 282 right against 284, for 17% less money. Lowest cost got 265 right for a third of a cent.
- **No accuracy difference is significant** after the Holm correction. The prompt features tied a simple table of each model's success rate per task.
- **The live catalog check mattered most.** When a provider retired Mercury 3, the check kept the fastest setting at 276 right answers instead of 83, the only significant accuracy effect in the project.
- **More models moved the picks without a significant gain.** Adding three flagship and five budget models (17 in all) changed where the settings land, but no comparison survived the correction, and the expensive flagships were never chosen.

![Every model and the router on the 300 fresh prompts](docs/figures/final-model-landscape.png)

## How a decision is made

```mermaid
flowchart TD
    A["Prompt and priority<br/>best quality, lowest cost, fastest or balanced"] --> B["Infer the task group<br/>math, knowledge question or code"]
    B --> C{"Hard filters"}
    C -- "not served right now<br/>(live catalog check)" --> X["Left out, with the reason shown"]
    C -- "context too small<br/>or no API key" --> X
    C -- "eligible" --> D["Logistic regression predicts<br/>P(right answer) for each model"]
    D --> E["Score each model<br/>P(success) − cost weight × cost<br/>− time weight × time − reliability weight × failure rate"]
    E --> G["The highest score answers"]
    G --> H{"Did the call succeed?"}
    H -- "yes" --> I["Answer, time, tokens, billed cost<br/>and every model's score terms"]
    H -- "no, after one retry" --> J["The next-best model answers once"]
    J --> I
```

The weights for each priority were tuned on a validation split only. Expected cost and time are measured per model and per task group, then divided by the largest value among the eligible models. Previews show the whole decision without calling any model.

## How the evidence was built

```mermaid
flowchart LR
    S["Pinned, checksummed<br/>benchmark files<br/>GSM8K, MMLU-Pro,<br/>HumanEval+, MBPP+"] --> Q["600-prompt suite<br/>train 360 / validation 120 / test 120"]
    S --> R["300 fresh prompts<br/>drawn after the router was frozen"]
    Q --> M["9 models answer every prompt<br/>paid, free, anonymous and local"]
    R --> M
    M --> K["Generated code scored in a<br/>no-network Docker sandbox"]
    K --> C["Scored outcomes<br/>committed, no prompts or answers"]
    C --> T["Train and tune on validation<br/>router frozen Nov 3"]
    T --> E["Final evaluation, oracle,<br/>robustness, pool studies"]
    E --> O["Reports, figures, site<br/>and CSV / JSON exports"]
```

Every report, table and figure rebuilds byte for byte from the committed files, with no API key and no model calls ([how](#reproduce-the-numbers)).

## Where the prompts go

The router sends math to cheap models that are nearly as accurate, and keeps the strongest model for knowledge and code questions at the best-quality setting. With hindsight, the oracle shows how much of that money a cheaper model could have saved.

![Where each setting sends the 300 fresh prompts](docs/figures/final-routing-mix.png)

![What the router got wrong at each priority](docs/figures/final-routing-errors.png)

## When conditions change

The robustness tests replay the same 300 prompts while one condition changes: a price, a speed, a failure rate, or a model going away. They compare the router that is told about the change with the same router using its old estimates.

![Right answers when conditions change](docs/figures/final-robustness.png)

These tests found two design flaws: cost and time were scaled by the largest value among the available models, and reliability had no weight. A fix was tested next to the frozen router without changing it. It repairs both cases but over-corrects when the most expensive model's price rises, so the frozen router remains the evaluated system ([details](docs/checkpoint-4-progress.md#the-scoring-fix-tested)).

![The scoring fix under the scenarios it was built for](docs/figures/scoring-fix-robustness.png)

## Providers changed during the project

Models and prices changed five times in six weeks. The live catalog check, added after Mercury 3 was retired, now runs whenever the server starts: models that are no longer served are left out with the reason shown, and changed prices update the expected costs.

```mermaid
timeline
    title Checkpoints and provider changes, fall 2026
    Oct 1 : Checkpoint 1, two models and a GSM8K baseline
    Oct 22 : Checkpoint 2, rule-based router, priorities and dashboard
    Oct 23 : Gemma 4 26B price rise
    Nov 3 : Learned router frozen
    Nov 12 : Checkpoint 3, learned router and oracle : Mercury 3 retired
    Nov 13 : Gemma 4 26B cheaper, one DeepSeek V4 Flash host gone : 300 fresh prompts answered
    Nov 26 : Gemma 4 26B's pinned host stops serving it
    Dec 2 : Gemini 4 Argon and Carbon prices double
    Dec 3 : Checkpoint 4, final evaluation, robustness and public site
```

![Provider changes during the project](docs/figures/provider-changes-timeline.png)

## The models

Right answers on the 300 fresh prompts, the billed cost of all 300, and the median response time.

| Model | Pool | Access | Right (of 300) | Billed | Median time |
| --- | --- | --- | ---: | ---: | ---: |
| Gemini 4 Argon | frozen | paid | 284 | $1.164 | 8.10 s |
| GPT-6.1 Sol | flagship | paid | 284 | $0.497 | 2.57 s |
| Gemini 4 Carbon | flagship | paid | 284 | $2.158 | 11.44 s |
| Kimi K3.1 Pro | flagship | paid | 278 | $2.327 | 12.57 s |
| GPT-6 Luna | budget | paid | 274 | $0.046 | 2.72 s |
| Gemma 4 26B A4B | frozen | paid (host gone since Nov 26) | 268 | $0.035 | 2.03 s |
| Nemotron 3 Ultra 550B | frozen | free | 266 | $0 | 7.40 s |
| Muse Ember | budget | paid | 266 | $0.195 | 2.02 s |
| DeepSeek V4 Flash | frozen | paid | 262 | $0.072 | 2.95 s |
| MiMo-V2.6 Flash | budget | paid | 262 | $0.060 | 8.20 s |
| gpt-oss-120b | frozen | free, anonymous (OVHcloud) | 259 | $0 | 3.84 s |
| ERNIE 5.5 Flash | budget | free | 254 | $0 | 2.10 s |
| Qwen 3.8 27B | frozen | free, anonymous (OVHcloud) | 253 | $0 | 6.52 s |
| Llama 3.3 70B Instruct | frozen | free, anonymous (OVHcloud) | 247 | $0 | 10.54 s |
| Qwen 3.5 9B | frozen | local (Ollama on my laptop) | 242 | $0 | 6.91 s |
| Ministral 8B | budget | paid | 232 | $0.030 | 3.15 s |
| Mercury 3 | frozen | paid (retired Nov 12) | 0 | $0 | n/a |

The frozen router knows the nine "frozen" models. The flagship router (12 models) and the wide router (all 17) were fit with the same recipe for the [pool studies](docs/checkpoint-4-progress.md#flagship-models-2026-11-14). Exact model IDs, hosts and snapshot checksums are in the final report's Appendix A.

## The site

| Page | What it shows |
| --- | --- |
| **Router** | A prompt, a priority and advanced settings; the decision with its reason; every model's score split into its terms; a stress-test panel that changes one condition and shows the decision before and after; a live call |
| **Models** | A sortable leaderboard with live prices and availability, a page per model |
| **Compare** | Two or more models side by side |
| **Research** | Results with 95% intervals, paired tests, routing errors, robustness and priority explorers, the pool studies, the scoring fix, downloads |
| **Prompts** | Every prompt of both evaluation sets with every model's result and the router's picks |
| **FAQ** and **Lab** | Questions and answers, and the earlier rule-based tools kept as baselines |

**Ctrl K** searches every page, and the theme button switches between light and dark. An automated accessibility sweep of every page in both themes runs on every push and finds no serious or critical problems.

## Quick start

Prerequisites: Python 3.12 managed by [uv](https://docs.astral.sh/uv/), Node.js 24 and npm. Model calls need an OpenRouter API key; without one, previews and the free OVHcloud models still work. The local model needs [Ollama](https://ollama.com/).

```powershell
Copy-Item .env.example backend/.env
# Add your own OpenRouter key to backend/.env only. Never commit it.
./scripts/bootstrap.ps1
```

```powershell
./scripts/demo.ps1
```

Then open http://127.0.0.1:8000. For development with hot reload, run `./scripts/dev.ps1` and open http://localhost:5173.

```powershell
./scripts/check.ps1
```

The check script runs the backend lint, type checks and tests, the frontend tests, and a production build. Tests never call a live model.

## Reproduce the numbers

Run from the repository root with `uv run --project backend` in front of each command. None of them needs an API key or calls a model.

```text
python -m app.learned.final_eval              # final evaluation, oracle, errors, robustness
python -m app.learned.pool_study --study flagship
python -m app.learned.pool_study --study wide
python -m app.learned.scoring_fix             # the scoring fix study
python -m app.learned.plots                   # every figure in docs/figures
python -m app.learned.validate                # 36 checks on every committed file
python -m app.learned.export strategies --format csv --out strategies.csv
```

After `final_eval` and both `pool_study` runs, `git diff --stat data/` should be empty. Re-running the models costs money and needs keys: the runner estimates the cost from a smoke test first and spends only with `--confirm` (`python -m app.benchmarks.suite_runner --smoke 2`, then `--confirm`). Code answers are scored by `python -m app.benchmarks.code_scoring`, which needs Docker.

## Safety and privacy

- **Keys** live only in `backend/.env` locally and in host variables when deployed. They never reach the browser, the stored results, the exports or the Docker image, and CI scans every push for secrets.
- **Generated code** never runs on the host. EvalPlus scores it in a pinned Docker image with no network, capped memory, CPU and processes, and every Linux capability dropped.
- **Spending** is capped. Every paid run starts with a smoke-test estimate, spends only with a confirmation flag, and stops at a cap checked against actual spend plus calls in flight. Free tiers are paced under their daily limits.
- **Prompts** leave the computer only when you press Run, and the Router page names where a prompt would go and that route's data policy first. The public site never saves prompts.

## Repository map

| Path | Contents |
| --- | --- |
| `backend/app/registry/` | Model registry, eligibility filters, the live catalog check |
| `backend/app/providers/` | One adapter for every OpenAI-compatible provider, with retries |
| `backend/app/routing/` | The rule-based router and the multi-objective scoring |
| `backend/app/benchmarks/` | Suite and fresh-set builders, the runner, EvalPlus scoring |
| `backend/app/learned/` | Features, training, the serving router, evaluation, robustness, pool studies, the scoring fix, plots, export, validation |
| `frontend/src/` | The site (React 19, TypeScript, Vite) |
| `data/registry/`, `data/benchmarks/`, `data/learned/` | Dated model snapshots, the prompt sets, and every committed result and router file |
| `docs/` | Checkpoint records, the final report, figures, the data dictionary, deployment and demo guides |

## Checkpoint history

- **Checkpoint 1 (Oct 1):** two pinned models compared on the same prompt, a 24-cell GSM8K experiment, and a filterable model registry ([record](docs/checkpoint-1.md)).
- **Checkpoint 2 (Oct 22):** a transparent rule-based router with visible priorities, fixed baselines, a paid three-model pool, and a results dashboard ([record](docs/checkpoint-2.md)).
- **Checkpoint 3 (Nov 12):** the 600-prompt suite, nine models answering every prompt, the learned router compared with baselines on the held-out split, and the oracle ([record](docs/checkpoint-3-progress.md)).
- **Checkpoint 4 (Dec 3):** the final evaluation on 300 fresh prompts, the live catalog check, robustness tests, the flagship and wide pool studies, the scoring fix, the redesigned public site, and the final report ([record](docs/checkpoint-4-progress.md)).

Other guides: [live demo guide](docs/live-demo-guide.md), [deployment](docs/deploy.md), [data dictionary](docs/data-dictionary.md), [data provenance errata](docs/data-provenance-errata.md), [research basis](docs/research-basis.md).

## License

MIT
