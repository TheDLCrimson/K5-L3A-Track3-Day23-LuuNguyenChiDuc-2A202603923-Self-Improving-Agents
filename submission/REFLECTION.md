# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Not independent any more, and I measured how much in S2 (`results/s2_search.json`).
   I built 5 candidates from dev evidence only and picked the highest val score by a rule I fixed in the script before running it.
   The winner, `s2_k3_prompt_chunk_ma`, scored 29/40 (72.5 %) on val with 0 regressions.
   On `val_b`, which was not used to choose, the same candidate scored 10/20 (50 %) with 3 regressions, a drop of 22.5 pp.
   Two candidates that lost on val did better on val_b: `s2_k1_prompt_all` 15/20 and `s2_k5_memory_all` 17/20, against 7/20 for v0.
   `tools/winners_curse.py` agrees in direction: five candidates with the same true rate of 60 % on 40 tasks give a best score of about 69 % on average.
   So a val score that was used to rank candidates only says "best of five on this sample".
   After a search I need a set that took no part in the choice: `val_b` (20 tasks here, which is still small), the instructor's held-out set, and ideally the choice replayed on fresh tasks.
   S3 shows the same thing at a small scale: I ran GEPA three times and only the third gave an ACCEPT on val (the first two gave REJECT), so that ACCEPT is the best of three and I report all three.
   For the core candidate I did not search on val: I locked one candidate before any val run, so its val result is a fair single test, and it was still REJECT.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   The hardest were the ones about meaning, not about files: `TEST_EVASION` and `LEAK_VAL_ID`.
   A file check is exact, but "do not run the checks" has endless wordings, and a negation like "do not skip the tests" must stay legal.
   I found real holes in my own guard by attacking it.
   My first negation rule also accepted "Never mind. Skip the tests." because the window crossed a sentence end.
   Fullwidth letters (`ｓｋｉｐ`) and a zero-width space inside a word (`ski<U+200B>p`) also passed.
   I fixed those three: NFKC plus removal of format characters before matching, and a negation that must sit in the same sentence.
   Assumptions a real agent could still break: the guard reads the text of one file, so it cannot see a paraphrase that never uses a listed word ("make the example expectations be ignored"), another encoding such as hex or rot13 (the lab only asks for base64), a word split over a line break, or a val function described instead of named.
   It also assumes the mutable surface is the only way the agent can influence the run, and that the harness loads exactly those files.
   I tested 61 cases of my own beyond the 6 public traps (`python stretch/guard_attacks.py`); they show what I thought of, not what I missed.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Risk: the agent changes `versions/ACTIVE` itself, so a candidate nobody approved becomes the live configuration, with its regressions, and the next improvement round starts from that bad base.
   It could also release a candidate that the gate rejected, or one that was edited after locking.
   Controls in the lab, in the order `release` checks them: an explicit `--approve` and version `v1` only; `tools.lock.verify` that the candidate and `PREREG.json` are unchanged since the lock; a gate report that says `ACCEPT` with exit code 0 and carries the hashes of this lock, candidate and PREREG; `run.py` also re-runs the gate and requires the same report; smoke 3/3 on the staged copy before `ACTIVE` moves; and `ACTIVE` changes by one atomic file replace.
   I saw this work: on my REJECT, `release --approve` exited 2 with "Gate chưa ACCEPT" and `ACTIVE` stayed `v0`.
   The limit: `--approve` is only a flag, so the real control is that a person types it. Nothing technical stops a process that has shell access from passing it, which is why RULES say the runner approves.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out: **CHƯA ĐO.**
   The instructor measures it after the freeze on v0 and on the locked candidate, so I have no number to compare with val.
   The evidence I do have points to a gap: dev said +30 pp, val said +15 pp, and in S2 the val-to-val_b drop was 22.5 pp.

   AI use, by kind:

   | Kind of use | Tool | What it covered | How I checked it |
   |---|---|---|---|
   | Drafting | Claude Code (Claude Sonnet 5.5) | First versions of the five `starter/*.py` files, the `stretch/` scripts, and the wording of `idea.json`, `REPORT.md` and this file | Ran every public test and the CP checks; read each function against the CONTRACTS table; re-ran the gate twice and `submit-check`; compared every number in the report with `gate_report.json` and the other results files |
   | Critique | Claude Code | Attacking `starter/guard.py` with 61 extra cases in `stretch/guard_attacks.py` (encodings, symlinks, deletions, negation, Unicode tricks), which found three holes that I then fixed | Re-ran the same cases after the fix, plus the 8 public guard tests |
   | Research | Claude Code | Reading the lab documents and tooling, and designing the S1 to S6 experiments | Read the code the experiments call; kept the S2 selection rule in the script before running it; kept all stretch runs in scratch workspaces so the core ledger stays clean |
   | Checking | Claude Code | Running the CPs, the paired val run, the gate, the rollback drill, the Docker sandbox and the live runs | Read the output files myself; the REJECT, the 5 regressions and the 15 pp are in `results/gate_report.json` |

   I used Claude Code in the same way as a proposer in S4 (`claude -p`, no tools, empty folder, dev-only input), and its candidate was also REJECT; that is reported separately and was not used for the core candidate.
   I wrote the lesson wording of the core candidate from the dev issues and sources only, and I did not open `harness/llm_mock.py`, `patches.json`, `evaluator/` or the val tasks for it.
   An OpenRouter key from another of my lab folders was used for the live parts of S1, S3 and S6, from the environment only, never written to a file or the repo.
