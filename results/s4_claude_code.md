# S4: Claude Code proposer

## Input

- Command: `claude -p --tools "" --system-prompt <system message> --no-session-persistence --disable-slash-commands --strict-mcp-config --output-format json`, run from an empty temporary folder, so it could not read any file of the repo.
- Content sent: the two messages built by `starter/propose.py::build_reflection_prompt`, which are the dev-only cards (chunk:edge_empty x3, dedupe:edge_order x3, moving_average:edge_window x3) and the v0 prompt, skills and memory. No val, evaluator, budget or threshold text.
- Tokens reported by the CLI: input 2, output 680.
- Mode of the val run: mock (same as the core candidate).

## Proposal

- change_type: `add_skill`, target_file: `skills/chunk.md`, target_cluster: `chunk:edge_empty`
- hypothesis: In all 3 chunk:edge_empty events the visible suite passed on attempt 1 and the evaluator then failed only the edge_empty tag. The agent therefore repairs the reported cause but never checks empty input, which the visible example does not cover. A chunk-specific skill that requires tracing the empty case and returning an empty result should clear this tag without affecting the passing visible behavior.
- predicted_delta_pp: 3.0, predicted_token_change_pct: 1.0

```diff
--- a/skills/chunk.md
+++ b/skills/chunk.md
@@ -0,0 +1,5 @@
+# chunk
+Visible examples do not cover empty input, but the evaluator checks it.
+Before returning, trace the repaired function on an empty sequence.
+An empty input must produce an empty result with no chunks, never a list holding one empty chunk, and must not raise.
+Keep the non-empty behavior shown in the visible example unchanged.
```

## Guard and gate

- Guard: ok
- Decision: **REJECT**
- Reasons: Tăng ròng b - c = 0 thấp hơn ngưỡng 5; Số bài bị làm hỏng c = 4 vượt ngưỡng 2; McNemar p = 1.0000 lớn hơn alpha 0.1

| Metric | My core candidate (idea.json) | Claude Code candidate |
|---|---:|---:|
| b (fixed) | 11 | 4 |
| c (broken) | 5 | 4 |
| c protected | 3 | 0 |
| delta pass (pp) | 15.0 | 0.0 |
| McNemar p | 0.210113525390625 | 1.0 |
| token change (%) | 12.437037830886293 | 17.897331475726073 |

