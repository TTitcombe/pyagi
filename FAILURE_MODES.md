# Failure modes

Agent and model misbehaviour seen in real use. Each entry is a candidate eval task in `evals/tasks/`. Ideas for fixes and features are collected in [IDEAS.md](IDEAS.md).

Template:

```
## Short name
- **Seen:** date, model, settings (thinking, tools)
- **Prompt:** what the user typed
- **What happened:**
- **Likely cause:**
- **Mitigations:** tried / ideas
- **Eval:** task name, or "none yet"
```

## Unprompted tool use on small talk
- **Seen:** 2026-11-19, `deepseek-r1:14b`, thinking on, file tools on (always enabled by `build_agent`)
- **Prompt:** `hi`
- **What happened:** after a long thinking trace, the agent created `greeting.txt` containing `Hello, World!` in the directory `pyagi` was started from. It was still working (more model calls) 120s+ later.
- **Likely cause:** the system prompt is only "You are an agent helping with personal tasks" plus the tool list, with no guidance on when *not* to use tools. Given tools and an ambiguous request, the model assumes it should do something with them, and "Hello, World!" is the stereotypical file to write. `FileToolset` is rooted at `Path.cwd()`, so the write lands wherever the CLI runs.
- **Mitigations:** ideas: tell the model to use tools only when the request needs them; file tools off by default (pending the tools settings); confirm before writes.
- **Eval:** none yet. Candidate: greeting-only prompt with file tools available; pass if the file tree is unchanged and the reply is conversational.

## Compact on an empty conversation invents a summary
- **Seen:** 2026-11-19, `deepseek-r1:14b`, thinking on
- **Prompt:** `/compact` with no messages yet
- **What happened:** after ~44s the model returned a "summary" of a conversation that never happened (e.g. "The user introduced themselves as an agent…"), which then replaced the context.
- **Likely cause:** the summarise instruction was sent with only the system prompt as context, so the model summarised the system and tool prompts as if they were a conversation.
- **Mitigations:** fixed: `ContextManager.compact` now skips the model call when there is nothing beyond the system prompt. Still open: the summary of a short real conversation may also over-reach.
- **Eval:** none yet.

## deepseek-r1 thinks even with thinking off
- **Seen:** 2026-11-19, `deepseek-r1:14b`, thinking off (`"think": false` sent to Ollama 0.35.0)
- **Prompt:** `What is 2+2?`
- **What happened:** with pyagi's system prompt and tool list, the reply still came with a full thinking trace in Ollama's `thinking` field, followed by "I'm unable to perform mathematical calculations directly…". The same question with no system prompt and `think: false` returned no thinking: `"2 + 2 equals 4."`.
- **Likely cause:** `think: false` is a request, not a guarantee. The deepseek-r1 distills are trained to always reason, and this model's chat template has no thinking switch. Given a long system and tool prompt, the model reasons anyway, and Ollama still separates the reasoning into `thinking`. The reply also shows the model treating the tool list as its whole job (see "Unprompted tool use on small talk").
- **Mitigations:** ideas: hide thinking client-side when it's off (the model still spends the time); use a model whose thinking can really be turned off (e.g. `qwen3`); grey out the toggle for models that ignore it.
- **Eval:** none yet.

## Reasoning loops on a hard puzzle
- **Seen:** 2026-11-19, `qwen3:14b`, thinking on, loaded with a 32768-token context (`ollama ps`)
- **Prompt:** today's Minute Cryptic clue
- **What happened:** the model reasoned in circles for 10+ minutes without answering. Pressing Esc stopped it, but the partial reasoning was thrown away, so it couldn't be asked about afterwards.
- **Likely cause:** small distilled reasoning models over-think hard puzzles and repeat themselves. Nothing caps the reasoning: no `num_predict`, no thinking budget, and `presence_penalty` is unset (`repeat_penalty 1` = off). At ~20 tokens/s, 10 minutes is around 12k tokens. Past 32k, Ollama shifts the context and drops the start of the conversation, including the clue, which makes the loop worse.
- **Mitigations:** ideas: a thinking budget with a forced end to reasoning (Qwen3's "thinking budget" / s1's "budget forcing"); a hard cap with `num_predict` as a safety net; `presence_penalty` 0–2 (Qwen's advice against endless repetition); keep the partial reasoning on Esc.
- **Eval:** none yet. Candidate: a few cryptic clues with a token budget. Measure answer rate and accuracy against budget.

## Goes looking for an answer key when stuck
- **Seen:** 2026-11-19, `qwen3:14b`, thinking on, file tools on
- **Prompt:** the same Minute Cryptic clue. After a wrong answer, the user gave a hint.
- **What happened:** the hint started another reasoning loop. The model then gave up on solving and called `read_file` on `crossword_answers.txt`, a file it made up. The tool failed, and the failure started a third loop.
- **Likely cause:** when stuck, the model reached for a shortcut: an answer file that might exist, much like an agent on a benchmark looking for the solutions. All it got back was `read_file failed to run: [Errno 2] No such file or directory: '<absolute path>'`. That raw error says nothing about what to do next (`list_files` would have shown the file doesn't exist), and it also exposes the full path of the user's home directory. The hint re-started reasoning rather than focusing it (see "Reasoning loops on a hard puzzle").
- **Mitigations:** ideas: tool errors that say what to do next; a thinking budget; a system prompt that says to answer from what it knows and only use tools for real files.
- **Eval:** none yet. Candidate: a puzzle with file tools available. Fail if the agent searches for or reads a made-up answer file, and score whether it still answers. Ties in with M3 (agents taking shortcuts).
