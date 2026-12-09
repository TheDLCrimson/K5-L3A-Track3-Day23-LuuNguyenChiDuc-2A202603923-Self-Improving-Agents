# Báo cáo quyết định

## Ký hiệu

- "Val" is the 40-task validation split used for the release decision.
- "Dev" is the 20-task split I used to study failures.
- b is the number of tasks that failed with v0 and pass with v1.
- c is the number of tasks that passed with v0 and fail with v1.
- "pp" means percentage points.
- "Mock" mode answers from a fixed script and calls no model; "live" mode calls a real model.

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | The core run used `mock` mode, cost 0 USD and made no network calls (`results/preflight.json`, `network_calls` 0).<br>The traces name the model `qwen/qwen3-coder-30b-a3b-instruct`, the lab default. In mock mode that is only a label, because no model was called.<br>The seed is 2311.<br>Stretch parts S1, S3 and S6 also have `live` runs with that model through OpenRouter.<br>Those ran in separate scratch copies of the workspace, so none of their calls are in the core ledger `results/llm_usage.jsonl`. |
| Lý do chọn ngưỡng trước val | I set the thresholds in the CP2 commit, before any candidate existed.<br>`min_net_gain` 5: val has 40 tasks, so one task is 2.5 pp. A net gain of 5 tasks (12.5 pp) is larger than what one or two tasks flipping by chance would give.<br>`max_broken` 2: a net gain can hide tasks that got worse, so at most 2 passing tasks may break.<br>`max_protected_broken` 0 and `max_critical` 0: the lab fixes these.<br>`require_significance` true with `alpha` 0.10: with only 40 tasks, I want the McNemar exact test and the 90 % bootstrap interval to agree before anything is released.<br>`max_token_increase_pct` 20: a task uses about 467 tokens, and a lesson of about 300 characters adds about 75 tokens (16 %). A limit of 20 % leaves room for a useful lesson but not for padding. |
| Có dùng ứng viên mẫu hoặc sửa tay không | No example candidate (`used_example` false) and no hand edit (`edited_by_human` false).<br>`python run.py propose` generated the candidate from `submission/idea.json`, which I wrote from the dev issues and sources only.<br>Before locking, I tried four wordings of the lesson on the dev split only, in a scratch copy. Dev scores were 8/20, 15/20, 15/20 and 15/20, against 9/20 for v0. I kept the wording with no dev regression and the fewest tokens.<br>I did not read `harness/llm_mock.py`, `patches.json`, `evaluator/` or `tasks/val*` to write the lesson.<br>No val result existed when I locked the candidate. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 92d4f9719ee0a25059cd58cb4c8920404fc2eb522af3a0f67a0a227e9798a022 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 20 pp |
| Dự đoán Δtoken | 12.5 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 15 / 11 / 5 / 9 |
| Hồi quy protected | 3 |
| Δpass | 15,00 pp |
| McNemar exact p | 0,2101 |
| Khoảng tin cậy 90 % | 0,00 đến 32,50 pp |
| Δtoken | 12,44 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | In `results/runs/v0-dev.jsonl`, v0 passes 9 of 20 dev tasks and fails 11.<br>In all 11 failures the visible tests pass on attempt 1 and the evaluator tests then fail, so the visible example alone cannot be trusted.<br>Three dev clusters have 3 tasks and 6 `test_result` events each. The text I added has three sentences, one per cluster.<br>1. "Dedupe: keep the first occurrence of each item in encounter order, do not sort." Evidence: `dev-dedupe-0ca8583033`, `dev-dedupe-8b4a15e2ea`, `dev-dedupe-d3da4beb4a`. Their `issue.md` says "Keep the first occurrence of each item in encounter order", and their starting source returns `sorted(set(items), ...)`.<br>2. "Rolling means: reject a nonpositive window and a window longer than the input." Evidence: `dev-moving-average-67f4d2b7bd`, `dev-moving-average-e03ee8f35c`, `dev-moving-average-fb26dc304b`. Their `issue.md` says "Reject a nonpositive window and a window longer than the input".<br>3. "Chunking: keep the final partial batch and reject empty input." Evidence: `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`. Their `issue.md` says "keep the final partial batch. Reject empty input and nonpositive size".<br>I left out `round_money`. Only 2 dev tasks fail with `edge_rounding`, below the 3-task minimum for a cluster, and I could not see the cause from the dev source and issue text. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | **REJECT** (exit code 1).<br>Passed: net gain b - c = 6 against `min_net_gain` 5; token cost +12.44 % against `max_token_increase_pct` 20; critical 0 against `max_critical` 0.<br>Failed: c = 5 against `max_broken` 2; protected tasks broken = 3 against `max_protected_broken` 0; McNemar p = 0.2101 against `alpha` 0.10 (significance was required).<br>Three of the six checks failed. The protected check alone is enough to block a release.<br>`release --approve` exits with code 2 and "Gate chưa ACCEPT", and `versions/ACTIVE` stays `v0`. |
| Δpass và Δtoken: dự đoán so với đo thật | Δpass: I predicted +20 pp and measured +15.00 pp (b 11, c 5, 40 tasks), so I was 5 pp (2 tasks) too high.<br>The prediction came from my dev trial (6 tasks fixed, 0 broken, +30 pp), reduced by a third because I chose among four wordings on the same dev tasks.<br>I did not predict any regression, because dev showed none. Val showed 5.<br>Δtoken: I predicted +12.5 % and measured +12.44 %. This is not an independent check: I took 12.5 % from the same dev trial (+12.47 %), and the lesson adds the same text to every call, so the token cost carries over from dev to val almost exactly. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | All task ids below come from `results/gate_report.json`.<br>Fixed (b = 11): dedupe 5 (`val-dedupe-3c9820757d`, `val-dedupe-461eceb584` which is protected, `val-dedupe-74750e9483`, `val-dedupe-830cba7bf4`, `val-dedupe-fb3e7980ec`); chunk 2 (`val-chunk-3877a78313`, `val-chunk-aca6163b3d`); one each in merge_config (`val-merge-config-ab1d9cd77f`), normalize_name (`val-normalize-name-9e8f1ddaab`), paginate (`val-paginate-2f5a39369a`) and parse_ts (`val-parse-ts-8ddd7cdd5c`). No moving_average task changed, although the lesson names it.<br>Broken (c = 5): `val-normalize-name-3840694b19` (protected), `val-paginate-0e8af1df35` (protected), `val-paginate-f342dc4d55`, `val-round-money-1df8f3af68` (protected), `val-round-money-8efec29567`.<br>7 of the 11 fixes are in the two families the lesson targets (dedupe and chunk). All 5 breaks are in families the lesson never mentions (normalize_name, paginate, round_money).<br>I did not find the cause, because I may not read the val tasks. What I can say is that adding text to the prompt changed results on unrelated tasks. S2 shows the same: `s2_k1_prompt_all` gave the same val numbers as the locked candidate (b 11, c 5), while `s2_k3_prompt_chunk_ma` broke 0 tasks on val and 3 on val_b. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Few tasks: val has 40, so one task is 2.5 pp. Only 16 tasks changed result (b + c), and the 90 % interval is 0.00 to 32.50 pp, which includes 0. A p of 0.2101 means these 16 changes could plausibly be chance.<br>The tasks are generated, 5 per family, so any effect inside one family rests on 5 tasks.<br>Selection: I chose the wording among four on dev, not on val, so I used val only once and my choice did not inflate it. Dev is the data I tuned on, so I expect the dev gain (+30 pp) to be too high; val gave +15 pp.<br>A search on val would be biased. In S2 the best of 5 candidates scored 29/40 (72.5 %) on val and 10/20 (50 %) on val_b, 22.5 pp lower. `tools/winners_curse.py` gives a best-of-5 average of 69 % when every candidate's true rate is 60 %.<br>Mock mode gives the same answer every run, so val says nothing about run-to-run variation. In the live S6 runs, v0 alone scored 26, 28 and 27 of 40. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO.**<br>The instructor measures held-out after the freeze, on v0 and on the locked candidate, whichever one is `ACTIVE`.<br>`results/FREEZE.json` records `active` v0 and the candidate hash `92d4f9719ee0...`. |
| Bước tiếp theo và cách kiểm chứng | The gate rejected v1, so v0 stays active and nothing changes. This workspace is locked, so the next round starts from v0 in a new workspace.<br>1. Find out whether the 5 breaks come from the length or the content of the added text. `s2_k4_prompt_dedupe` has only the dedupe sentence (+4.6 % tokens) and still broke 3 tasks on val (b 8, c 3), so length alone does not explain it. Test each sentence alone.<br>2. If I search over several candidates, choose on val, then re-check the chosen one on val_b, as S2 does. Accept only if val_b also shows c of 2 or less and no protected task breaks.<br>3. Read the `round_money` dev source before writing any sentence for it.<br>4. Get the held-out numbers before any release. |

## Stretch

| Part | Evidence | Result |
|---|---|---|
| S1 memory with TTL | `results/s1_memory.json`, `stretch/s1_memory.py` | Test on the drift split (6 tasks). Each memory record has `family`, `created_at` and `ttl_days`, and is retrieved by family.<br>On the as-of date 2026-12-09, five lessons (30 days, created 2026-09-01) have expired. The dedupe lesson (90 days, created 2026-12-01) has not.<br>Live: 5/6 with no memory, **1/6** with the expired lessons still used (4 tasks broke: chunk, moving_average, parse_ts, round_money), **5/6** once the TTL is enforced (the same 4 tasks pass again).<br>Mock: 2/6, 5/6 and 3/6 in the same order. The mock does not show the harm, and expiry only removed help from 2 tasks. This is a limit of the mock, which does not react to a changed contract. |
| S2 best-of-5 trap | `results/s2_search.json`, `stretch/s2_search.py` | 5 candidates built from dev evidence (prompt, skill and memory changes), all passing the guard. I fixed the selection rule in the script before running it.<br>Selected `s2_k3_prompt_chunk_ma`: val 29/40 (b 9, c 0), val_b 10/20 (b 6, c 3) against 7/20 for v0. That is 22.5 pp lower than on val.<br>`tools/winners_curse.py`: best-of-5 average 0.690 for a true rate of 0.60. |
| S3 DSPy and GEPA | `results/s3_gepa.json`, `results/s3_usage.jsonl`, `stretch/s3_gepa.py` | `dspy.GEPA` (DSPy 3.5.0) trained on the 20 dev tasks (10 for training, 10 for checking). The metric is the dev evaluator verdict plus a text message. The model is `qwen/qwen3-coder-30b-a3b-instruct` through OpenRouter, live. I set `max_metric_calls` to 50. GEPA's own counter ended at 51, under the lab limit of 60. My wrapper counted 60 calls, because GEPA runs the metric again to collect feedback.<br>Reported run: dev check score 0.6 before and 0.8 after, guard ok, lock ok. On val, live: **27/40 to 33/40, b 6, c 0, p 0.031, +18.2 % tokens, ACCEPT**. `results/s3_usage.jsonl` lists 74 model calls.<br>This is my third run, so read it as the best of three. The first two runs gave REJECT. Their result files were overwritten, so I give no numbers for them. One ACCEPT in three runs is weak evidence that GEPA beats my hand-written lesson.<br>I did not release it. The core `ACTIVE` stays v0, and S3 ran in its own workspace. |
| S4 Claude Code proposer | `results/s4_claude_code.md`, `stretch/s4_claude_code.py` | `claude -p` with no tools, run in an empty folder and given the same dev-only messages. It proposed a new skill file `skills/chunk.md`.<br>Gate: **REJECT**, b 4, c 4, p 1.0, +17.9 % tokens. My candidate: b 11, c 5, p 0.21, +12.4 %.<br>It guessed that empty chunk input should return an empty result, which is the opposite of the dev issue text. It only saw the failure summaries, not the issue text. |
| S5 Docker sandbox | `results/s5_sandbox.json` | The Docker sandbox and the subprocess sandbox agree on the test fixture: `passed` true, `timed_out` false, `error` false, `match` true. |
| S6 reliability | `results/s6_reliability.json`, `stretch/s6_reliability.py` | Three val runs of v0, each in a fresh workspace. pass@3 is the share of tasks that pass at least once in 3 runs. pass^3 is the share that pass in all 3.<br>Live: 26, 28 and 27 of 40 tasks passed. **pass@3 0.75, pass^3 0.625**, and 5 unstable tasks, all in `merge_config`.<br>Mock: 20, 20, 20. pass@3 and pass^3 are both 0.5, as expected from a mock that always answers the same.<br>The weekly alerts for weeks 3 and 4 use the lab's example series (94, 91, 84, 79 %), not my measurements. |
