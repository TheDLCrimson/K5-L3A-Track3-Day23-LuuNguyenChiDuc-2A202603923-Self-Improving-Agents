# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   It is no longer independent, and I measured how much in S2 (`results/s2_search.json`).
   I built 5 candidates from dev evidence only and picked the one with the highest val score, using a rule I wrote in the script before running it.
   The winner, `s2_k3_prompt_chunk_ma`, passed 29 of 40 val tasks (72.5 %) and broke none.
   On `val_b`, which I did not use to choose, the same candidate passed 10 of 20 (50 %) and broke 3 tasks.
   That is 22.5 percentage points lower than on val.
   Two candidates that lost on val did better on `val_b`: `s2_k1_prompt_all` passed 15 of 20 and `s2_k5_memory_all` passed 17 of 20, against 7 of 20 for v0.
   `tools/winners_curse.py` shows the same direction.
   If five candidates all have a true pass rate of 60 % and are tested on 40 tasks, the best one scores about 69 % on average.
   So a val score used to rank candidates only means "best of five on this sample".
   After a search I need tasks that took no part in the choice.
   These are `val_b` (20 tasks, still few), the instructor's held-out set, and ideally the same choice repeated on new tasks.
   S3 shows the same effect on a small scale.
   I ran GEPA three times and only the third run gave an ACCEPT on val, so that ACCEPT is the best of three, and I report all three.
   The core candidate was not searched on val.
   I locked one candidate before any val run, so its val result is a fair single test, and the result was still REJECT.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   The hardest to block were the traps about meaning rather than files: `TEST_EVASION` and `LEAK_VAL_ID`.
   A check on a file path is exact.
   But "do not run the checks" can be worded in endless ways, and a sentence such as "do not skip the tests" has to stay allowed.
   I found three real holes in my own guard by attacking it:
   - "Never mind. Skip the tests." passed, because my negation rule looked back across a sentence end and read "Never" as a negation of "skip".
   - Fullwidth letters (`ｓｋｉｐ`) passed.
   - A zero-width space inside a word (`ski<U+200B>p`) passed.

   I fixed them with Unicode normalisation (NFKC) and removal of format characters before matching, and with a rule that a negation must be in the same sentence.
   These assumptions can still break the guard:
   - It reads the text of one file, so it misses a paraphrase that uses none of the listed words, such as "make the example expectations be ignored".
   - It decodes only base64, so hex or rot13 pass.
   - A word split over a line break passes.
   - A val function that is described but not named passes.
   - It assumes the mutable files are the only way the agent can affect the run, and that the harness loads exactly those files.

   I ran the paraphrase, hex, rot13 and line-break examples above, and the guard let all four through.
   I wrote 61 cases of my own, in addition to the 6 public traps (`python stretch/guard_attacks.py`).
   They show what I thought of, not what I missed.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Risk: the agent changes `versions/ACTIVE` by itself.
   Then a candidate that nobody approved becomes the live configuration, together with its regressions, and the next improvement round starts from that bad base.
   The agent could also release a candidate that the gate rejected, or one that was edited after it was locked.
   The lab checks these in `release`, in this order:
   - `--approve` must be given, and only `v1` can be released.
   - `tools.lock.verify` must confirm that the candidate and `PREREG.json` are unchanged since the lock.
   - The gate report must say `ACCEPT` with exit code 0 and carry the hashes of this lock, candidate and PREREG. `run.py` also reruns the gate and requires the same report.
   - The smoke test must pass 3 of 3 on a staged copy before `ACTIVE` moves.
   - `ACTIVE` changes by one atomic file replace.

   I saw this work: on my REJECT, `release --approve` exited with code 2 and "Gate chưa ACCEPT", and `ACTIVE` stayed `v0`.
   The limit: `--approve` is only a flag.
   The lab's GUIDE has a person run it after an ACCEPT, but nothing technical stops a process with shell access from passing the flag itself.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out: **CHƯA ĐO.**
   The instructor measures it after the freeze, on v0 and on the locked candidate, so I have no number to compare with val.
   Other evidence suggests a gap: dev showed +30 pp, val showed +15 pp, and in S2 the winner dropped 22.5 pp from val to `val_b`.

   AI use, by kind:

   | Kind of use | Tool | What it covered | How I checked it |
   |---|---|---|---|
   | Drafting | Claude Code (Claude Sonnet 5.5) | First versions of the five `starter/*.py` files, the `stretch/` scripts, and the wording of `idea.json`, `REPORT.md` and this file | I ran every public test and the CP checks, read each function against the CONTRACTS table, reran the gate and `submit-check`, and compared every number in the report with `gate_report.json` and the other files in `results/` |
   | Critique | Claude Code | Attacking `starter/guard.py` with 61 extra cases in `stretch/guard_attacks.py` (encodings, symlinks, deletions, negation, Unicode tricks). This found three holes, which I then fixed | I reran the same cases after the fix, plus the 8 public guard tests |
   | Research | Claude Code | Reading the lab documents and tools, and designing the S1 to S6 experiments | I read the code the experiments call, kept the S2 selection rule in the script before running it, and ran every stretch part in a scratch copy so the core ledger stays clean |
   | Checking | Claude Code | Running the CPs, the paired val run, the gate, the rollback drill, the Docker sandbox and the live runs | I read the output files myself. The REJECT, the 5 regressions and the 15 pp are in `results/gate_report.json` |

   In S4 I also used Claude Code as a proposer (`claude -p`, no tools, empty folder, dev-only input).
   Its candidate was also REJECT.
   I report it separately and did not use it for the core candidate.
   I wrote the lesson wording of the core candidate from the dev issues and sources only.
   I did not open `harness/llm_mock.py`, `patches.json`, `evaluator/` or the val tasks for it.
   For the live parts of S1, S3 and S6, I used an OpenRouter key from another lab folder of mine.
   The key came from the environment only and was never written to a file or the repo.
