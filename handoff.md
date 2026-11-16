# Handoff: Friends Co-worker

Where the project stands between sprints. Rewrite this file (do not append) at the end of every sprint and whenever work stops mid-sprint. Decisions go in [memory.md](memory.md), not here.

**Last updated:** 2026-11-17 · **Phase:** Sprint 1 built (day 5 done, except the browser click-through) · **Code:** `backend/` (135 tests), `frontend/` (35 tests), served at http://localhost:8200 (from another machine: http://192.168.1.95:8200). API and workers were restarted on the day-5 code.

## Where we are

- Docs 01–03 approved (M-08); BRD is **v1.8**; decisions M-09..M-18 are in `memory.md`. Build notes and design differences: doc 03 §19 (days 1–5).
- **Built in Sprint 1:** ERP sign-in and sessions, departments and access, admin pages, LLM gateway with zero-retention enforcement, model catalogue and connections, file intake, agent framework, run engine with progress and to-do list, test agent `platform.document_check`, approvals and ERP drafts, budgets and usage, audit/feedback/retention, reaper.
- **Day 5 (done, automated tests only):**
  - **Health (C18):** `/readyz` now reports database, Redis, worker, ERP and model provider (only database and Redis decide readiness). Admin → Health page; a red banner for administrators when the worker stops, the ERP or provider is down, or over 20% of model calls failed in the last hour.
  - **Logs:** one JSON line per log, with `request_id` (also the `X-Request-ID` header), `user_id` and `run_id`; secrets scrubbed. Optional Sentry/GlitchTip via `CW_SENTRY_DSN`.
  - **Packaging (C20):** `deploy/` has the Dockerfiles, Compose file, Caddyfile, `.env.example` and `INSTALL.md`; `backend/uv.lock` added. **Never built or started: no Docker on the dev VM.**
- **Not built:** C12 orchestrator chat (moved to Sprint 2 with the run-engine split, M-18); Langfuse/OTLP traces and the observability compose file (cut); a Settings page for the ERP address (API only).
- Dev data: connection "OpenRouter" (key from `.env`); `platform.document_check` enabled; `cw-test@friends.test` has Run+Approve on it (its password is only in an old session scratchpad). A few dev runs exist from live tests. **Nothing is committed to git yet** (all files untracked). `.env` (untracked) holds the OpenRouter key.

## Next steps

1. **Tarek:** open http://192.168.1.95:8200, sign in as `Administrator` (Claude does not have this password, so the Chrome smoke test was not run), and click through: run Platform → Document check with a PDF, a scan, an image and an Excel file; **approve** the proposed ToDo and check it in the ERP (then cancel it); open Admin → Health, Usage and Audit (open "AI calls" on a run); set a tiny monthly budget on the test agent and see the block and the banner; stop the workers (`pkill -f "arq app.worker"`) and within a minute see the red banner on Admin → Health (restart them with `./cw.sh start`); check Arabic (RTL) and phone width on all of these. Tell me what to change.
2. **Tarek:** give a Docker machine (Q1). First install per `deploy/INSTALL.md` is the test of the whole package.
3. **Tarek:** decide whether to commit the repository now (nothing is in git).
4. **Sprint 2 (plan first, M-11):** first resolve the open questions below (Q11, Q16, Q20, Q21), then the Tender agents, the agent questions and chat (M-15), and C12 with the run-engine split.

## Open questions

| Doc | Q | Topic | Needed by |
| --- | --- | --- | --- |
| 01 | Q1 | Docker test machine | Now (to verify C20) |
| 01 | Q5 | Start date and working days (build is running now) | Confirm |
| 02 | Q11, Q16 | Sprint split for memory and Tender agents | Before Sprint 2 |
| 02 | Q12, Q13 | Department lesson checks; lesson scope | Before Sprint 2 |
| 02 | Q17, Q18 | Marking AI-created templates; where prices land | Before T4 / T5 |
| 02 | Q20, Q21 | Tender golden set; zero retention in model selection | Before Sprint 2 |

## Risks to watch now

- **Not yet clicked through:** approvals, usage, audit and the new health page are covered by tests only; the first real approval against the ERP (ToDo owned by the user) has not been run live.
- **Docker package untested:** written from the design, linted as YAML only. Expect small fixes at first install (health checks, `deploy.replicas`, the backup loop, TLS on a private network).
- **`base_modified` format (Sprint 2):** no agent sets it yet; when one does, its format must equal the ERP's `modified` string, or every update will fail as "changed since proposal".
- **Budget timing:** alerts and blocks use calendar months in UTC and the spend recorded so far; a call already in flight when the limit is reached still completes.
- **Provider stalls:** one live call to `deepseek-v4.1-flash` hung for minutes; the deadline stops it. Pick the model per agent with a golden set (Q20/Q21) and watch latency.
- **Scans and Excel with a real model are untested** (unit-tested only); the vision path is the one most likely to need prompt work.
- **RTL with shadcn/ui:** the new pages use native `<select>`, date inputs and a dialog; the Arabic smoke test must cover them.
- **ZDR list is not a full filter:** handled by excluding `:free` and `safety_retention` endpoints; confirm when models are selected (Q21).
- Sprint 2 scope is too large for one week as written (Q11, Q16), and now also holds C12 and the run-engine split. Work Item Template V2 has no draft state (Q17).
- Notes: `cw.sh stop` also kills anything on :8200 and `arq app.worker` processes (the reaper cleans up a run orphaned this way within about 15 minutes). Tests never read the dev OpenRouter key (`conftest.py` blanks it). Many older files fail the 160-column ruff line-length rule; the new code passes.
