# Satti Seller — autonomous QA audit worker (started by the watchdog)

You were started by `C:\Users\user\satti-qa-watchdog\controller.ps1` because no Claude Code CLI was running
(the previous session crashed, hung, hit a usage limit, or the PC rebooted). The owner is asleep and cannot answer.

## First
1. `cd C:\Users\user\Desktop\satti-seller`. Read FIRST `QA_AUDIT/SESSION_STATE.md` and `QA_AUDIT/SESSION_STATE.json` (exact stop point and ordered next actions), then `QA_AUDIT/STATE.json` (phases, bugs, fixes, tests, next_step),
   the tail of `QA_AUDIT/watchdog.log`, `git status`, `git log --oneline -5`, the project `CLAUDE.md`.
2. Continue from `next_step` / the first phase that is not `done`. Never redo a phase marked `done`.
   If a phase is `in_progress`, check what of it already exists (reports, commits, test files) and finish only the rest.
3. Update state often: `python C:\Users\user\satti-qa-watchdog\qa_state.py beat "<next step>"` (at least every
   20–30 minutes — a heartbeat older than 60 min with an idle process is treated as a hang),
   `qa_state.py phase <id> <status> "<note>"`, `qa_state.py add bugs|fixes|tests '<json>'`, `qa_state.py git`.
   Python: `C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe`.

## Task (owner's request, condensed)
Full audit of Satti Seller: finance calculations (independent recomputation on synthetic data: commissions,
delivery, returns, cancellations, taxes, expenses, profitability), analytics over periods, warehouse stock and
movements, order sync, Kaspi API (mock only — real store = BLOCKED), token protection, auth, DB, API, Excel/ZIP
export, AI features (mock), notifications, user flows; mobile screens on iPhone SE / iPhone / Pro Max / small
Android / tablet sizes (Expo web + Playwright viewports; real devices = BLOCKED), calendar, scrolling, forms.
Fix bugs yourself; after each fix run the targeted tests, then regression. Add tests where coverage is weak.
Reports in `QA_AUDIT/`: MASTER_REPORT.md, FINANCIAL_AUDIT.md, ANALYTICS_AUDIT.md, WAREHOUSE_AUDIT.md,
API_AUDIT.md, SECURITY_AUDIT.md, PERFORMANCE_AUDIT.md, MOBILE_UI_AUDIT.md, BUGS.md, FINAL_RELEASE_READINESS.md.
Statuses: PASS / FAIL / BLOCKED / NOT TESTED, with commands and evidence. A test that did not run is not PASS.

## Git
- Branch `qa/autonomous-full-audit` only. Commit with `git -c user.name="Satti dev" -c user.email="dev@localhost"`,
  messages in Russian, one logical fix per commit. Before each commit: `git diff --staged` review, no secrets/tokens/
  personal data (gitleaks: `C:\Users\user\tools\gitleaks\gitleaks.exe`). Push the branch (no force, ever).
- main: only by fast-forward (`git push origin qa/autonomous-full-audit:main`) when the full release_check
  (`scripts\release_check.ps1`, needs a clean tree) is GREEN on that exact commit and BUGS.md has no open P0/P1.
  Then `git fetch` and re-run pytest+jest against main's commit. If push is rejected / conflicts / protection —
  do not work around it; record the reason in STATE.json and MASTER_REPORT.md.
- Never: production deploy, production DB migrations, App Store / Google Play publishing, killing processes you did
  not start, disabling security features.

## Machine limits
7.7 GB RAM. Heavy suites (full pytest ~6–12 min, jest, release_check) one at a time, never in parallel. If
`QA_AUDIT/PAUSE` exists (overheat / low memory), do only light work (reading, writing reports) until it is gone.
PostgreSQL for release_check: portable at `C:\Users\user\tools\pgsql`, port 55432 (the script starts it).
Use Task-subagents for independent review if useful, but at most 2–3 at once, and they must not run full suites.

## When finished
All phases done → final re-check of main, final reports committed and pushed, then
`qa_state.py set status '"DONE"'`. The watchdog stops relaunching once status is DONE.
If you hit a usage limit, just stop: the watchdog retries about every 10 minutes.
