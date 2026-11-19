# Failure modes

Agent and model misbehaviour seen in real use. Each entry is a candidate eval task in `evals/tasks/`.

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
