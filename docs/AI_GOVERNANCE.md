# AI governance

What the language-model features may do, what stops them from doing more, and what has and has not been tested. The statistical credit models are covered in [MODEL_CARD.md](MODEL_CARD.md).

## 1. Principles

1. **Optional.** Every workflow works with no language model. Without one, answers and memos are composed by fixed rules from the same evidence.
2. **It phrases; it does not calculate.** Figures come from tested services. The model receives them as evidence and may only copy them.
3. **Read-only.** The model has no tool that changes data, approves anything or moves money. A request for a tool that was not offered is refused and recorded.
4. **Checked by code, not by another model.** The verifier is deterministic.
5. **People decide.** Generated text is a draft. Submission needs an analyst, and approval needs a second person who did not work on it.
6. **Labelled.** Every output states whether fixed rules or a named model produced it.

## 2. How an answer is made

```
question
  → recognise topic and company          (rules)
  → select evidence E1…En                (deterministic services)
  → write claims with a type and citation (fixed rules, or the model)
  → verify each claim                    (deterministic)
  → show claims, evidence, warnings and what is missing
```

Claim types: observed, calculated, model, inference, hypothesis, recommendation, missing. A model does not decide what counts as observed: a factual claim takes the least direct kind among the records it cites. The copilot answers up to three topics in one question. The topics are exposure, records and protection, connections, contagion, debt outside the schedule, covenants, change over a year, scenarios, missing information, reasons for an alert and what to ask next. For the whole book it also covers digital assets.

## 3. What the verifier checks

| Check | Result if it fails |
|---|---|
| A factual claim cites evidence that exists | uncited or invalid citation, **blocks** |
| Each figure matches cited evidence in value, **sign** and **unit** | unsupported, **blocks** |
| The figure is in the item cited, not only in another one | mis-cited, **blocks** for factual claims, warns for inferences |
| Dates and quarters appear in the evidence | unsupported, **blocks** |
| Organisation names appear in the evidence | unknown name, **blocks** |
| "May", "suggests" and similar are not typed as fact | mislabelled, **blocks** |
| "Rose" is not used where the cited pair fell | contradiction, **blocks** |
| Known conflicts between sources are mentioned | listed as an omission |

A blocked memo can be submitted only with a written justification, which goes into the audit log. In the demonstration run, all 47 figures and all 49 claims of the memo were verified.

**What it cannot check.** Meaning. A model can cite a correct figure and still describe it badly, for example "in the fourth quarter" for "over four quarters". That is why a person reviews.

## 4. Untrusted text

Fund reports, filings and uploads may contain text that looks like instructions. Before evidence reaches a model, control characters are removed, instruction-like patterns are neutralised and reported, and the content is placed in a delimited block that the model is told never to obey. The stronger protection is structural: even a manipulated model has no write tools, and its figures are still verified.

`backend/tests/test_ai_safety.py` and `test_verifier.py` cover invented figures, wrong signs and units, injected instructions, conflicting and old evidence, unknown names, attempts to call write tools, remote addresses and unavailable models.

## 5. Where data goes

| Provider | Where it runs | Status |
|---|---|---|
| None (default) | — | Tested |
| Ollama | This computer. Only loopback addresses are accepted unless `UC_ALLOW_REMOTE_AI=true` | v0.3: two copilot questions with `qwen3:1.7b` on a CPU, 104 s and 66 s, all 13 statements passed the checks. Memos and investigation summaries were last run with a real model in v0.2 ([results](../CHANGELOG.md)). Everything else is covered by automated tests with a stand-in model |
| Anthropic, OpenAI-compatible | The provider's servers. Set by environment variables on a server; not offered in the desktop app | Code exists, **not tested against live services** |

No model weights are bundled. No provider is required. Keys are read from the environment and never sent to the browser or written to logs.

## 6. Roles and records

* Only an administrator can change AI settings.
* Questions, drafts, verification results, submissions, justifications and decisions are written to the audit log.
* Each memo version keeps its evidence, its verification and what produced it.

## 7. Before real use

* Measure answer quality on your own questions, with reviewers who know the cases.
* Decide which data classes may reach a model, and where it may run.
* Test prompt injection with your own document types.
* Define who owns the evidence rules, and how changes to them are approved.
