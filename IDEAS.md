# Ideas

Additions and fixes not built yet. Most come from [FAILURE_MODES.md](FAILURE_MODES.md); the related entry is in brackets. Move an idea to "Decided against" rather than deleting it, so the reasoning stays.

## Reasoning control
- **Thinking budget with a forced end to reasoning.** When thinking reaches N tokens, stop and continue from the reasoning so far plus a sentence such as "Considering the limited time, I have to give the solution based on the thinking directly now." and then `</think>`. The model then knows why it's stopping and still answers. Sources: Qwen3 tech report ("thinking budget"), s1 paper ("budget forcing"). With Ollama this needs `/api/generate` with `raw: true` and the model's own prompt format (ChatML for qwen3). Not tested with Ollama yet. Belongs in the model layer. [Reasoning loops on a hard puzzle]
- **"Reasoning budget" setting** (off / 2k / 4k / 8k tokens). Also set `num_predict` as a hard safety cap and `num_ctx` explicitly, keeping `num_predict` below it so a long loop can't push the start of the conversation out. [Reasoning loops on a hard puzzle]
- **Loop detection.** If the last ~200 characters of the stream repeat 3 times, trigger the thinking budget early. [Reasoning loops on a hard puzzle]
- **`presence_penalty` 0–2** for qwen3. Qwen recommends it against endless repetition; it slightly hurts quality. [Reasoning loops on a hard puzzle]
- **Effort levels for gpt-oss.** Ollama accepts `think: "low" | "medium" | "high"` for gpt-oss only. The thinking setting could become a select for models that support it.
- Measure: accuracy and answer rate on a few cryptic clues against the budget. Possible chart for a post.

## Reply length
Long replies come in three kinds with different fixes: verbose (prompting), repetitive (sampling penalties, loop detection) and not stopping (stop-token or template bug in the harness). Check which before changing anything.
- **Measure first.** Pass `eval_count` (output tokens) and the timings from Ollama's final `done` line through `Done`. `stream()` currently ignores that line. This also starts the telemetry.
- **Experiment.** Run about 10 real prompts from session transcripts through these variants:
  1. baseline (current one-line system prompt)
  2. adjective ("be concise")
  3. numeric limit ("at most 3 sentences unless asked")
  4. 2–3 short example exchanges in the system prompt
  5. a fixed shape ("answer first, then at most 3 bullets")
  6. a hidden style reminder added to the latest user message
  7. a `num_predict` cap plus a budget stated in the prompt

  Score output tokens, how often replies get cut off, and quality (LLM judge).
- **Hard limits to try later:** stop sequences (e.g. `"\n\n"` for one-paragraph answers); two-pass (continue with "wrap up in one sentence", or a rewrite to N words); structured output with a JSON schema `maxLength` (not verified that Ollama enforces it; clashes with streaming Markdown and the `<tool>` format).

## Interrupting
- **Keep partial reasoning on Esc.** On `Cancelled`, save an assistant message whose visible text holds the partial reasoning and reply, e.g. `[Interrupted by the user. Reasoning so far: …]`. It has to be visible text: qwen3's template only shows thinking after the latest user message, so the model would never see it once the user asks a follow-up. Keep only the last few thousand characters so a long loop doesn't fill the context. [Reasoning loops on a hard puzzle]

## Tools
- **Tool errors that say what to do next.** E.g. "File not found. Use list_files to see what exists." instead of a raw `[Errno 2]` with an absolute path. Matches the existing `TODO` in `BasicLoopAgent.invoke` about structured errors. [Goes looking for an answer key when stuck]
- **System prompt: use tools only when the request needs them.** [Unprompted tool use on small talk] [Goes looking for an answer key when stuck]
- **File tools off by default, or confirm before writes.** `FileToolset` treats wherever `pyagi` was started as its root. [Unprompted tool use on small talk]
- **Tool toggles** for file tools, web search and the mock mail/calendar, read in `build_agent`. Real mail and calendar only behind approvals (M3).

## Models
- **Hide models that can't chat** (e.g. the `gpt2` models) in the model picker, using `capabilities` from Ollama's `/api/show`.
- **Grey out the thinking toggle** for models without the `thinking` capability, or that ignore `think: false`. [deepseek-r1 thinks even with thinking off]
- **A frontier model class** (a second `BaseModel.stream()`) for the M1 baseline.

## Memory and history (M2)
- **Session transcripts.** Append every user message and agent event to `~/.pyagi/sessions/<timestamp>.jsonl` (events are already JSON-ready via `dataclasses.asdict`). Needed to log real failures.
- **People tools over markdown files.** One file per person in `~/.pyagi/memory/people/`: frontmatter for the fields code needs (`birthday`, `relationship`, `budget`), free notes and `[[Name]]` links in the body. Tools: `find_people`, `get_person`, `save_person`, `add_note`, `upcoming_dates` (plain code, which gives M5 its trigger). Each note records where it came from (the user said it, or the agent inferred it), so a guess doesn't later read as settled fact.

## TUI
- **Cache the model list.** `Session.settings()` calls Ollama on every header refresh; a hung Ollama freezes the UI for up to 2 s.
- **Quitting during a slow model call** may wait until the request finishes, because the call runs in a thread that can't be stopped. Closing the stream on quit would fix it.

## Decided against
- **Hide thinking when the setting is off.** deepseek-r1 thinks regardless, and hiding it would only make the display disagree with what the model is doing. Prefer a model that can really turn thinking off. [deepseek-r1 thinks even with thinking off]
