---
title: "Bug Time Machine: tracing an autonomous bug-forensics agent with Sentry"
published: false
tags: devchallenge, sentrychallenge
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

![Bug Time Machine cover](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/cover.png)

## What I Built

**Bug Time Machine** is an autonomous failure-investigation and digital-forensics platform. You hand it an incident - a repo, a known-working revision, a known-failing revision, and a stack of logs - and an agent works the case end to end:

1. **git_archaeologist** walks the commit range between the working and failing revision,
2. **log_detective** fingerprints the error events in the uploaded logs,
3. **change_correlator** scores every changed function against the failure sites,
4. a **LangGraph** investigator graph turns that into ranked hypotheses with confidence scores and *contradicting* evidence (correlation is never sold as causation),
5. the **Reproduction Lab** verifies a hypothesis by actually re-running it against the checkout.

Who it's for: on-call engineers who know *something* broke between two revisions and want a suspect list with receipts in under a minute, not a grep session.

**Model and harness:** `qwen2.5:1.5b` (open weight) served by **Ollama** on localhost, driven by a **LangGraph** state graph on a **FastAPI** backend with a **React/TypeScript** frontend. Everything runs locally - no cloud LLM, no hosted inference bill.

## Demo

[Watch the 38-second demo](https://github.com/Senthil455/Bug-Time-Machine/blob/main/docs/media/bug-time-machine-demo.mp4) - recorded from the real UI, no edits: create an incident from the sample repo, start the investigation, watch the live timeline, then tour hypotheses, the reproduction lab and the report.

![Starting an investigation and watching it run](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/demo-preview.gif)

![Dashboard](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/01-dashboard.png)

![Recording the incident](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/02-new-incident.png)

![Investigation running](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/04-investigation-running.png)

![Completed investigation with a top suspect](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/05-investigation-complete.png)

## Code

Public repo: **[github.com/Senthil455/Bug-Time-Machine](https://github.com/Senthil455/Bug-Time-Machine)** - backend, frontend, tests, benchmarks, Docker Compose and the sample incident dataset.

## How I Traced My Agent with Sentry

The instrumentation lives in one module, `backend/app/tracing/sentry.py`, and every span goes through it:

```python
attributes = {
    "sentry.op": "gen_ai.chat",           # Sentry 3.x has no op= kwarg
    "gen_ai.operation.name": "chat",
    "gen_ai.provider.name": provider,
    "gen_ai.model.name": model,           # what the Models view groups by
    "gen_ai.request.model": model,
}
with sentry_sdk.start_span(name=f"chat {model}", attributes=attributes) as span:
    ...
    span.set_attribute("gen_ai.usage.input_tokens", input_tokens)
    span.set_attribute("gen_ai.usage.output_tokens", output_tokens)
```

- **Model calls** -> `gen_ai.chat` spans named `chat qwen2.5:1.5b`, opened around each `client.chat()` call in `llm/`, with `gen_ai.usage.input_tokens` / `output_tokens` / `total_tokens` recorded from the provider response.
- **Tool calls** -> `gen_ai.execute_tool` spans named `execute_tool git_archaeologist`, `execute_tool log_detective`, `execute_tool change_correlator`, opened by a `ctx.tool()` context manager at each call site in `agent/nodes.py`.
- **The agent itself** -> the SDK's automatic LangGraph integration supplies `invoke_agent LangGraph`, so the whole run nests under one `investigation.run` span.
- **Conversation grouping** -> `set_conversation_id(investigation_id)` puts the id on the scope for the duration of the run; the SDK stamps `gen_ai.conversation.id` on every `gen_ai.*` span it closes, which is what Sentry's Conversations view groups by.
- Everything else in the trace (FastAPI request, SQLAlchemy queries, git subprocesses) is automatic, so the 55-100 spans per run tell the whole story from HTTP entry to hypothesis insert.

Where to look in Sentry: **Dashboards -> AI Agents** (Overview / Models / Tools), the **AI Spans** tab of a trace, and the **Conversations** view.

## What the Traces Showed

### 1. Performance: latency, tokens, cost

Three full investigations ran against the sample incident and all three completed. Numbers below are read straight out of Sentry's span dataset:

| Run | Trace | Spans | Wall time | `gen_ai.chat` calls | Input tokens | Output tokens |
| --- | --- | --- | --- | --- | --- | --- |
| A (recorded demo) | `5fdaf0ff7a544086aac20a5d6a7ed5ec` | 55 | 16.8 s | 2 (8.9 s + 4.5 s) | 1,160 | 405 |
| B | `5e2dc261d3dc44a5b41b1ff47df8d6c5` | 96 | 19.6 s | 2 (11.3 s + 3.9 s) | 1,117 | 376 |
| C | `31d747cfeba54e5c9263f1887cc107a2` | 100+ | 21.0 s | 2 (12.8 s + 4.2 s) | 1,100 | 398 |

- **Latency:** 16.8-21.0 s end-to-end, of which **~78% is model time** (13.4 s of 16.8 s in run A). The second chat call is consistently ~3x faster than the first - the planner prompt is the expensive one.
- **Tokens:** ~1.1 k input + ~0.4 k output per investigation (~1.5 k total). Across all six model calls: **3,377 in / 1,179 out = 4,556 tokens**.
- **Cost:** **$0.00** - the model runs on local Ollama. The same runs on a hosted 1.5B-class model would cost a fraction of a cent; the point of the trace is that you can now *see* the token meter instead of guessing.
- **Tools:** in run A, `change_correlator` took 1.89 s, `git_archaeologist` 1.47 s, and `log_detective` 5 ms - the waterfall makes it obvious where the non-model time goes.

### 2. What went wrong

**Tracing bugs (found because the spans were missing or wrong):**

1. **Nothing was traced at all.** `sentry_sdk.init()` in SDK 3.x *rejects* the kwargs I had copied from older docs - `profiles_sample_rate`, `enable_tracing`, `send_default_pii`, `enable_logs` - and raised on startup, so the app came up with zero tracing.
2. **The 3.x span API has no `op=` or `description=`.** `start_span()` takes `name=` and `attributes=` only, so the op has to travel as a `sentry.op` attribute or Sentry doesn't classify the span as GenAI.
3. **The model showed up as "unknown model."** Sentry's Models / Agent-Tracing views group by `gen_ai.model.name`; I was only setting `gen_ai.request.model`, so every dashboard row was unusable.
4. **Conversations didn't group.** The id has to be on the *scope* before the span closes - the SDK stamps `gen_ai.conversation.id` at span end, so setting it too late (or not clearing it between runs) silently merged investigations.

**Agent behaviour the traces exposed:**

5. The **planner call dominates latency** (11.3 s of 19.6 s in run B), and input tokens grow ~65% between the first and second call as the state accumulates.
6. **`log_detective` finished in 5 ms** - it had almost nothing to do in that run, which is visible only because it has its own span.

### 3. How I fixed it

- Rewrote `init_sentry()` against the **SDK 3.x signature**: only accepted kwargs, `traces_sample_rate` instead of `enable_tracing`, `before_send` scrubbing instead of `send_default_pii`, `_experiments` for the rest - plus a `_NullSpan` fallback so a missing DSN degrades to local logging instead of crashing.
- Moved the op into `attributes={"sentry.op": ...}` and named spans the way Sentry expects (`chat {model}`, `execute_tool {tool}`).
- Added `gen_ai.model.name` to every chat span -> the Models view now shows real rows for `qwen2.5:1.5b` with latency and token columns.
- Made conversation ids run-scoped: `set_conversation_id()` / `remove_conversation_id()` around each investigation, so Conversations maps 1:1 to an investigation.
- On the agent side: bounded attribute payloads (long prompts are truncated before they hit Sentry), JSON-only responses, and a single synthesizer pass - the planner's prompt is now the only place we pay the 11 s cost.

## Traces and Screenshots

All screenshots below are from the live Sentry org (`student-7qi` / `bug-time-machine`), captured from the running app - nothing staged.

**Trace of the recorded run** - 55 spans, 16.80 s, from `POST /api/v1/investigations/{id}/start` down to the individual `git` subprocesses. `investigation.run` and the automatic `gen_ai.invoke_agent LangGraph` span both read 16.80 s, with the three forensic tools nested underneath:

![Trace waterfall with gen_ai spans](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/sentry-01-trace-waterfall.png)

[Open this trace in Sentry](https://student-7qi.sentry.io/explore/traces/trace/5fdaf0ff7a544086aac20a5d6a7ed5ec/)

**AI Spans view (the `Agent Activity` tab)** - this is the panel the challenge asks for: `LLM Calls 2 / Errors 0 / Tokens 1.5K / Cost n/a`, the used tools (`change_correlator`, `git_archaeologist`, `log_detective`), and each `gen_ai.chat` span with its model, duration and `441 in + 172 out = 613 total` token split. Note the system prompt visible in the Input tab - quoted evidence is explicitly *not* treated as instructions.

![Agent activity with LLM calls, tokens and model](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/sentry-02-trace-agent-activity.png)

**Dashboards -> AI Agents -> Overview** - six model calls, 4,556 tokens, nine tool calls split evenly across the three tools:

![AI Agents Overview dashboard](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/sentry-04-ai-agents-overview.png)

**AI Agents -> Model Details** - this is where the `gen_ai.model.name` fix paid off: one row for `qwen2.5:1.5b`, 6 requests, 0 errors, avg 7.60 s, P95 12.77 s, 3.3K input / 1.1K output tokens, and **Estimated Cost: no data** because the model runs on local Ollama.

![AI Agents Model Details with token breakdown](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/sentry-05-ai-model-details.png)

**AI Agents -> Tool Details** - per-tool call counts and durations:

![AI Agents Tool Details](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/sentry-06-ai-tool-details.png)

**The verification error with an in-app stack frame** (`BUG-TIME-MACHINE-1`) - `send_verification_error.py:25 in main`, marked **In App**, with the source lines rendered:

![Issue with in-app stack frame](https://raw.githubusercontent.com/Senthil455/Bug-Time-Machine/main/docs/media/sentry-03-issue-stack-trace.png)

[Open issue BUG-TIME-MACHINE-1](https://student-7qi.sentry.io/issues/7917476901/)

## Bonus

- **Conversations view** maps one conversation to one investigation via `gen_ai.conversation.id`, so you can diff two runs of the same incident side by side.
- **Wasted tokens:** ~65% of input tokens are re-sent context on the second call - the trace is what made us bound the evidence payload.
- **Broken tool calls:** every tool span records `success` and duration, so a tool that returns instantly with nothing (run A's `log_detective`) is a smell you can spot per-run rather than after the fact.
