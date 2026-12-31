# AI Continuity Guide — Pollis

> **What this is:** an auxiliary context-and-continuity document for the assistant that works with the Game Director (GD). It records collaboration constraints, working habits, the direction of execution and a dated snapshot of the repository, so a new session does not lose context or repeat resolved discussions.
>
> **What this is not:** it is **subordinate to `CLAUDE.md` and to the `design/` documents**. It is **not a source of gameplay rules**, not a task queue (`TASK.md` / `TASK_QUEUE.md`), and not a decision log (`CHANGELOG_DEV.md`). Whenever this guide mentions a mechanic, it only *points* to where the rule lives; the rule itself is whatever `CLAUDE.md`, the design document or an explicit GD decision says. If this guide ever disagrees with any of them, **they win and this guide must be corrected**.
>
> **Last reconciled:** 2026-12-31 (fourth extended autonomous mandate). The snapshot in §4 is dated; always recheck the live repository and open PRs before relying on it.

## 1. Order of authority and how to use this guide

**Since 2026-12-23 the GD fixed this hierarchy for decisions:** (1) the most recent explicit GD decision; (2) the original approved decisions recorded on GitHub; (3) approved technical specifications; (4) planning and queue; (5) existing code; (6) agent proposals. Code, green tests or an open PR never prove that a mechanic was approved: when code and design disagree, fix the code.

Order of authority of the documents (it follows `CLAUDE.md` §1; this guide sits **below all of it**):

1. `CLAUDE.md` (permanent development rules);
2. explicit, consolidated decisions of the GD;
3. `design/` documents in `FINAL — BOT TEST` state; then documents in `REVIEW` only when the requested work is explicitly about that document;
4. `CHANGELOG_DEV.md` (consolidated decisions and history);
5. `TASK.md` and `TASK_QUEUE.md` (work priority);
6. existing code, only where no design decision exists yet;
7. **this guide** — context only, never a tie-breaker for a rule.

At the start of a session:

1. Read `CLAUDE.md`, then `TASK.md`, then this guide.
2. Check the live GitHub state (`main`, open PRs, the files in question) instead of trusting the snapshot below.
3. Read the relevant `design/` documents before touching code.
4. Do not turn this guide into a duplicate tracker. Update it only when a durable collaboration decision or the execution direction changes, in a focused documentation change.

If documents conflict with each other (for example a document header and `TASK.md`), do not pick a side silently: record the conflict in `TASK.md` or `CHANGELOG_DEV.md` and let the GD decide (`CLAUDE.md` §1 and §13).

## 2. Collaboration decisions that persist

### 2.1 Bot Test scope is not reduced for implementation convenience

Everything designated for the first Bot Test stays in the first Bot Test, regardless of technical difficulty, dependencies or schedule pressure.

- A technical problem is work to solve, not permission to remove a feature.
- A dependency changes the order of execution, not the commitment.
- Do not relabel included work as `P2`, `FUTURO` or "out of scope". A feature missing from one PR is not outside the Bot Test; it stays assigned to an explicit later step.
- Only exclusions explicitly established for the whole first Bot Test remain excluded (today `13`, `15` and `16`, which are `FUTURO`; recheck `TASK.md`). A limitation of one implementation phase is not a global exclusion.

### 2.2 Resolved decisions are not reopened

Before asking a question or proposing a different rule, read the design and `CHANGELOG_DEV.md`. Do not ask the GD to decide what is already decided or specified. Preserve approved decisions even if implementation becomes awkward.

### 2.3 Progress means working, verified software

Batch related review, code, tests, documentation corrections and PR updates into one coherent delivery instead of cycling through micro-corrections. Report **real evidence only**: exact commands, results and skips. Never claim a test was run when it was only read; never hide a failure.

### 2.4 Decisions requested from the GD go at the end

Genuine questions are collected in a final section titled **"Decisões necessárias do Game Director"**: numbered, each with the precise question, why it matters, clear alternatives, the consequence of each and a recommendation. If none is needed, say so. Design decisions belong to the GD, never to the agent (`CLAUDE.md` §3); do not fill a design gap with a silent choice (`CLAUDE.md` §13). Do not introduce artificial limits automatically: first establish whether a risk is real or already prevented by existing rules, and present alternatives that preserve player freedom.

### 2.5 PRs, merges and history

- **Standing merge authorization (GD, 2026-12-23):** existing and future PRs may be merged when they are entirely aligned with approved design and meet the quality criteria: dependencies satisfied, relevant tests passed, integration validated, no known regression, consistent migrations, updated docs, and **no unauthorized gameplay decision inside the PR**. A PR that implements an unapproved mechanic stays open as a draft, marked "[AGUARDA GD: D-xx]".
- Full SQLite **and** PostgreSQL suites at every integration milestone. PostgreSQL catches what SQLite hides (row locks, outer joins, real concurrency).
- No rebase, no force push, and published commits are not altered. Bring a base branch in with a merge commit.
- No destructive operation on persistent data, no external release, and **no official Bot Test start** without specific authorization. `manage.py bot_rehearsal` is allowed: it uses a throwaway database.
- **Provisional decisions (GD, 2026-12-27).** A gap may be closed with a justified, configurable, reversible choice, recorded in `DECISOES_PROVISORIAS.md` (`PV-nn`). Provisional is **not** approved: never present it as final, and update its status only when the GD answers. A structural or irreversible gap still goes to `DECISOES_PENDENTES.md`.
- Pending GD decisions live in `DECISOES_PENDENTES.md`. Outside a mandate that allows provisional choices, an unspecified value stays `None` and the action is refused with `PARAM_UNSPECIFIED`; never invent a temporary number to unblock code.

## 3. Execution notes (technical; no gameplay rules)

- **Shared paths.** Humans and Bots use the same Action Registry and validation path (`CLAUDE.md` §5.4). No privileged route for Bots.
- **Monetary values** are integer centavos; transfers move existing money (`CLAUDE.md` §5.2). An unspecified design value is `NULL`, never `0`, and whoever consumes it refuses with `UNSPECIFIED_DESIGN_VALUE`.
- **Explainability.** Composite formulas return the value plus a structured breakdown (`CLAUDE.md` §6).
- **Lazy catch-up trap (lesson from Auto-consumption).** Access hooks run inside `players.services._catch_up()`; a hook must not call a public service that re-enters `sync_player()`. Reuse the business rule on the already-locked player and test the non-recursion explicitly. The rule of Auto-consumption itself lives in `design/04` §16 and is integrated (PR #14).
- **Test clock.** `core.clock.use_clock` stores the clock in a `ContextVar`, so threads must run in a copy of the caller's context. See PR #35 (§4); until it is integrated, tests that cross 30-day budget periods in threads can depend on today's real date.
- **Design 25 is binding where the GD approved it.** `design/25-Insolvencia-Recuperacao-Falencia-REVIEW.md` (PR #34) stays in `REVIEW` for integration details, but its explicitly approved decisions (administrative capacity, financial states, wage protection, creditor priority, bankruptcy, liquidation, ownership transfer, cumulative cooldown; F1–F10) are binding and are not reopened. Its open points are listed in its §25.8 and must be proposed to the GD before the affected parts are implemented. Do not build temporary mechanisms that conflict with it (audit findings A-01 and A-06 wait for it).
- **Locking protocol.** Lock order is player → company → (stock / work) → ledger; PostgreSQL guarantees (`SELECT … FOR UPDATE`) are tested on PostgreSQL, because SQLite serializes writes differently and some tests are PostgreSQL-only.

## 4. Repository snapshot (2026-12-31, fourth autonomous mandate)

This is a **dated snapshot**, not a substitute for checking GitHub live.

Every system planned for the first Bot Test is implemented: economy (companies, dynamic prices, orders, subsidy, public debt), health, education (public and private), politics (including provisional government and inactivity), legislation, public works with materials, military (actions, combat, command, supply), properties, contracts, rankings, world history, bots and the player UI. Many numbers and some rules are **provisional**: `DECISOES_PROVISORIAS.md` explains each, `manage.py provisional_values` lists the numbers.

**Implemented but off:** property tax and the public health campaign (PV-42, PV-44); rehearsals turn them on with `--experiment`. Rent renewal with a legal limit, player messages and commercial tenants are on, under provisional rules (PV-43, PV-45, PV-46).

**Experimental keys** (`core/experimental.py`) are only for rehearsals: `schools.phase_days`, `schools.learning_model`.

**Latest evidence (2026-12-31):** `docs/simulacoes/2026-12-30-ensaios.md`. The price spirals and collapses reported before 2026-12-30 came mostly from Bot defects, not from the rules: do not use those reports for balancing. With the corrected Bots nothing collapses from 40 to 1,000 Bots, and what remains is an income problem that shows up after about day 100 (E-01 and E-02 in `DECISOES_PENDENTES.md`). Judge a rule change by 200-day runs: cutting productivity looked best at 45 days and caused a systemic crisis at 200.

**Reading a rehearsal.** `bots/assessment.py` decides days, crisis type, sustainability, public costs and run integrity. "No technical error" is never "sustainable". Reports from before 2026-12-27 counted the collapse day one too high. `manage.py economy_report FOLDER` explains where money went. When comparing laws, pin them with `"_pinned": 1`, or the Bots' own Chamber will change them mid-run. An injury from a militia fight also counts as hospitalised: check `malnutrition_total` before calling it a food crisis.

**Long rehearsals.** `bot_rehearsal --keep FOLDER` and `bot_resume FOLDER --days N`; resuming gives the same result as running straight through. When a run collapses, look at what the Bots did first: every collapse seen in this mandate traced back to a behaviour bug.

**Performance traps.** `core.readscope.steady` memoises only reads no action changes midway; do not mark anything a Work, Study or Leisure can change. `core.prepared` uses server-side `PREPARE` on PostgreSQL, so a transaction-level pooler does not work.

**Evidence.** `docs/relatorios/` (session reports), `docs/simulacoes/` (rehearsals, benchmarks), `docs/auditoria/` (conformity matrix), `docs/mandatos/` (the GD's mandates, verbatim).

## 5. Execution direction (strategy, not a second queue)

1. Apply the GD's answers to `DECISOES_PROVISORIAS.md`: approve (move the text into the design document), change (one parameter, named in "Onde muda") or reject.
2. Then `DECISOES_PENDENTES.md`, section A.
3. Only after that, the definitive economic balancing, with several seeds per configuration.
4. Repeat the capacity benchmark on the chosen machine, and ask for authorization to start the Bot Test.

## 6. Standard loop for a task

1. Read `CLAUDE.md`, the relevant `design/` sections, dependencies and recorded GD decisions before coding.
2. Implement in small, verifiable steps, with tests for normal path, limits, permissions, invalid states, economic effects, state transitions, idempotency and time cycles (`CLAUDE.md` §10), including concurrency tests where relevant.
3. Run relevant tests and, when appropriate, the full suite on PostgreSQL and SQLite; report exact commands, results and skips.
4. Update `TASK.md`, `TASK_QUEUE.md` and `CHANGELOG_DEV.md` truthfully, with real commits and PR links.
5. Merge when the criteria of section 2.5 are met; otherwise leave the PR open and say why. Deliver one consolidated report ending with the decisions section (2.4).

## 7. Practical environment notes

- Tests: `SECRET_KEY=dev python -B manage.py test … --noinput`; SQLite with `DATABASE_URL` unset; PostgreSQL with `DATABASE_URL=postgres://…` and `POLIS_EXPECT_DB=postgresql`. Never run two PostgreSQL suites against the same cluster at once.
- GitHub via REST (`gh api`): comments, base retargeting and merges are API calls; merging follows section 2.5.
- Commits end with the `Co-Authored-By` and `Claude-Session` lines; PR descriptions end with the generated-with line and the session URL.

## 8. Handoff template

Adapt to the live state before using:

> Read `CLAUDE.md`, `TASK.md`, `DECISOES_PENDENTES.md` and `AI_CONTINUITY_GUIDE.md`, then check the live repository. Continue from section 5. Do not force push or rewrite published history; do not reduce Bot Test scope; do not reopen approved decisions; do not invent mechanics or values. Report real evidence, and put genuine questions at the end.
