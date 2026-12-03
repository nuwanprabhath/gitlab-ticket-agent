# gitlab-ticket-agent: design

Date: 2026-12-03. Status: draft for approval.

## Intent

A developer on a busy GitLab project has far more open tickets than they can
work on: dozens assigned to them, hundreds unassigned.
Picking the next one well takes reading: is it specific enough to start, is
someone still waiting on an answer, is this old bug still real, did I already
start it on a branch somewhere and drop it? This agent does that reading and
keeps a ranked list of tickets worth picking up next, with the reason for each
position. The user talks to it in chat to question and adjust the list.

It recommends only. It never starts work and never writes to GitLab.

It must be generic: any GitLab project, any user, configured by a file. It
starts life as a standalone repo with a Claude Code skill (like
[gitlab-mr-agent](https://github.com/nuwanprabhath/gitlab-mr-agent)), and is built so it can be vendored into Apiary
([github.com/nuwanprabhath/apiary](https://github.com/nuwanprabhath/apiary)) as a resident kind the way `mra` is.

## Goals

- A ranked pick list, most worth picking first, each entry with one or two
  "why" lines built from stored facts.
- Filters the user can ask for in chat: fixes, features, CI/testing, refactors,
  by pool, by size.
- Find dropped work: tickets the user started (branches, worktrees, commits,
  draft or closed-unmerged MRs) and did not finish.
- Consider unassigned tickets, not just assigned ones. An unassigned ticket
  filed recently by a lead with a clear ask can outrank an assigned one.
- Detect pending clarifications: a `Need Clarification`-style label, or a last
  comment that asks a question nobody answered.
- Judge readiness: how specific the ticket is, what questions would have to be
  answered before starting, rough size.
- Data-loss bugs get priority only when recent, or when an older one has been
  checked against current code and still applies.
- Through the day, every 3 hours, watch assigned tickets for new comments that
  may need the user, label changes that make a ticket pickable, and new
  assignments.
- Once a day (06:00), sweep the unassigned pool and stale tickets assigned to
  others.

## Non-goals

- Starting work: no branches, worktrees, plans or code.
- Any GitLab write: no comments, label changes, assignment, closing.
- Jira, GitHub Issues, Linear. GitLab only, through `glab`.
- Team-wide planning or assigning tickets to other people.

## Anti-goals (failure even if it technically works)

- A ranking that reshuffles between runs when nothing changed. The user must
  be able to trust that a move means something happened.
- Recommending a ticket that is blocked, awaiting clarification, or already
  has someone's active MR, as if it were ready.
- Promoting a years-old "data loss" bug on its label alone.
- Re-reading hundreds of tickets with a model every day.
- Noise: reporting the same comment or the same dropped branch every cycle.

## Constraints

- Python 3.9+, standard library only (`sqlite3`, `json`, `subprocess`,
  `argparse`). Same reason as `mra`: vendorable into Apiary with nothing to
  install.
- All GitLab reads through `glab api`, using the user's existing `glab auth`.
  No token stored.
- Apiary resident fit (see apiary `src/main/residents/CLAUDE.md`):
  - A resident cycle fires at most every 60 minutes. The CLI decides what is
    due; a cycle with nothing due does nothing and costs nothing.
  - Apiary gates the schedule (`active_hours: null` in the written config when
    run as a resident), exactly as the MR desk does for `mra`.
  - Config path and state dir come from env (`TKA_CONFIG`, `TKA_STATE_DIR`).
  - Ticket titles, descriptions and comments are untrusted text: every prompt
    that contains them wraps them in `<<<UNTRUSTED` ... `>>>` and says so.
  - The prompt (`RESIDENT.md`) names only `tka` subcommands that exist; a test
    checks this against the argparse parser.
  - The kind's `toolPolicy` disallows GitLab writes from the agent's shell
    (`glab issue note|update|close|create`, `glab mr *` writes, `glab api`,
    `git push`). The CLI calls `glab api` itself for reads.

## Approaches considered

1. **CLI gathers facts, agent judges, SQLite remembers. (Chosen.)** The CLI
   pulls tickets, comments, related MRs, branches, worktrees and commits and
   computes cheap signals. The agent (subagents) reads each ticket once and
   records a judgment, stored with the ticket's `updated_at`. Re-judged only
   when the ticket changes or the judging prompt's version changes. Ranking is
   deterministic in the CLI from facts plus judgments.
2. **Agent does everything each cycle.** Fastest to build, but rankings drift
   between runs, full cost every day, untestable. Rejected.
3. **CLI only, heuristics for readiness.** Cheap and stable, but readiness of a
   vague ticket is exactly what heuristics get wrong. Rejected.

The user picked 1.

## Decided with the user

- Ranking tiers, in order:
  1. Data-loss bugs that are recent, or older ones checked and still applying.
  2. The user's dropped work (cheap to resume).
  3. Ready-to-start tickets, assigned or unassigned, by weight (a hint, not
     the rule) and who is waiting.
  4. Separately: needs clarification, each with the question that would
     unblock it.
- Tickets assigned to someone else are not candidates in general. Stale ones
  (assignee inactive for months) that look important go in their own list.
- Unassigned tickets: look at who filed them, the comments, and any WIP
  commits or branches from anyone.
- Unassigned pool swept once a day around 06:00; assigned tickets checked
  every 3 hours during the day, mainly for new comments.
- Recommend only; no work started.
- GitLab only; per-project details in a config file. (Proposed, not
  objected to.)
- Release labels: tickets targeting the current release get
  priority, but the rest are still considered.
  A far-future release label (e.g. `release::2.0.0`) means "far away,
  don't care much". Labels are often filed
  and never updated, so a label is a boost, never a gate.

## Design

### Pieces

- `tka`: Python CLI (package `tka/`, entry `bin/tka`). Every GitLab and git
  read, the SQLite store, signals, ranking, output.
- `SKILL.md`: Claude Code skill (`gitlab-ticket-agent`) for running cycles and
  chatting. `RESIDENT.md`: the same instructions adapted for Apiary.
- `prompts/judge.md`: the judging prompt, with a `version` line.
- `examples/`: a filled-in example config.
- `install.sh`: links the skill and `tka` like `mra`'s installer.

Name and CLI name: `gitlab-ticket-agent`, `tka`.

### Pools

- **assigned**: open, assigned to the user.
- **unassigned**: open, no assignee.
- **stale-others**: open, assigned to someone else, and the assignee has had
  no comment, commit, branch push or MR activity on that ticket for
  `stale_assignee_days` (default 90). Cheap first cut: only tickets whose
  `updated_at` is older than that are fetched in detail. Only judged
  `importance: high` ones are shown, which keeps a busy teammate's parked
  backlog out. (Per ticket, not per person: the user said "hasn't touched
  it". Design call on the cut.)
- **dropped**: any open ticket where the user has WIP (below) and no activity
  for `dropped_after_days` (default 14). A ticket can be in "dropped" and
  "assigned" at once; it shows in the dropped tier.
- **orphan WIP**: user branches/worktrees with commits not on any target
  branch that can't be tied to a ticket. Listed by branch name, last commit
  date and subject, so the user can say what it was.

### Finding WIP

For each repo in `repo_paths`:

- Local branches and worktrees (`git worktree list --porcelain`,
  `git for-each-ref refs/heads`), excluding `wip_exclude_paths` (e.g. tool-managed
  mirror checkouts).
- Remote branches whose tip commit is authored by the user
  (`git for-each-ref refs/remotes --format=...%(authoremail)`), after a
  `git fetch --prune` at most once per sweep.
- Ticket number from the branch name via `branch_issue_regex` (default
  `^(?:[\w-]+/)?#?(\d+)-`) and from commit subjects via `commit_issue_regex`
  (default `#(\d+)`), on user commits in the last `wip_lookback_days`
  (default 180) on branches not merged into any `target_branch_regex` branch.
- From GitLab: the user's open draft MRs and MRs closed without merge, and
  each ticket's `related_merge_requests`.
- Commits or branches from other people on unassigned tickets are recorded too
  (someone may be mid-way), and shown on that ticket.

A branch fully merged into a target branch is not WIP. Branches with no
ticket number and no commits ahead of a target are ignored.

### Signals (deterministic, CLI)

Per ticket: labels mapped to states by config (`blocked_labels`,
`clarification_labels`, `in_progress_labels`, `done_labels`), type from
`type_labels` plus title prefixes (`fix:`, `feat:`), weight, release label,
created and updated age, author and whether the author is in `lead_usernames`,
`stakeholder_labels` present (someone outside the team waiting), last
non-bot comment author and date, related MRs and their state, WIP (whose,
where, last commit date), assignee activity date.

Bots excluded by `bot_username_regex` everywhere.

### Judgment (agent, cached)

`tka judge-batch [--pool P] [--limit N]` picks tickets with no current
judgment (missing, or `updated_at` or prompt version changed), ordered by a
cheap pre-score so the likeliest picks get judged first. It writes a prompt
file containing up to `judge_batch_size` (default 8) tickets (description,
comments, labels, related MRs, WIP), all wrapped as untrusted, and prints the
agent prompt pointing at it. A subagent returns one JSON object per ticket:

- `type`: fix | feature | ci-testing | refactor | docs | investigation | other
- `readiness`: ready | small-questions | needs-clarification | blocked
- `open_questions`: list; for a pending clarification, who it is waiting on
- `size`: S | M | L
- `data_loss_risk`: none | possible | likely, with one line of evidence
- `importance`: low | normal | high (used for stale-others)
- `needs_code_check`: true when the ticket is a bug older than
  `fresh_bug_days` (default 60) AND either `data_loss_risk` is possible or
  likely, or it would otherwise land in the top `top_n` picks.
- `summary`: one line; `why`: one or two lines

`tka record <file>` validates and stores it. Invalid entries are rejected
with a reason and stay unjudged.

**Two stages.** Stage 1 above runs on `judge_model` (default
`sonnet`) and reads only the ticket. Stage 2, `tka check-batch`, runs only on
tickets flagged `needs_code_check`, on `deep_judge_model` (default `opus`),
and records `still_applies`: yes | no | unknown with evidence. It reads the
repo read-only (`git show`, `git grep` on refs, no checkout) at each ref in
`live_branches` (e.g. `origin/main` plus each maintained release
branch); a bug applies if it applies on any of them.
Stage 2 results are stored separately, keyed on the same content hash, so a
stage-1 re-judge doesn't throw them away unless the content changed.

An old bug with `still_applies: no` leaves the picks and goes to a "probably
fixed, consider closing" list.

Budget: at most `max_judgments_per_sweep` (default 64) stage-1 judgments per
daily sweep and `max_judgments_per_cycle` (default 16) per daytime cycle;
stage 2 has its own `max_code_checks_per_sweep` (default 8). The first sweep
works through the backlog over several days, best candidates first.

**When a ticket is re-judged.** On a change to its content hash: description,
title, labels, state, assignee, and non-system, non-bot comments. GitLab's
`updated_at` alone is not enough ("mentioned in !X" system notes and bot
label edits bump it). A prompt-version bump marks judgments stale, but
they're replaced lazily inside the normal budget, best candidates first, and
the old judgment stays in use until then.

### Ranking (deterministic, CLI)

Excluded from picks: done/in-progress/blocked states, `readiness: blocked`,
tickets with an open MR by anyone updated in the last `dropped_after_days`,
anything the user dismissed or snoozed.

Tiers as decided. Data-loss tier needs `data_loss_risk` possible/likely AND
(created within `fresh_bug_days` OR `still_applies: yes`). Older data-loss
bugs with `still_applies` unknown go to a "check first" list instead.

Inside the ready tier, a score with fixed, documented weights: weight/100,
release (below), lead author, stakeholder label, recent activity, small size,
assigned to the user. Ties broken by ticket number. Every item carries the
reasons that contributed, so "why is X above Y" is answered from data
(`tka why X Y`). Weight is read as priority by default; `weight_means:
"effort"` flips it to a size hint for projects that use it that way.

**Release factor.** `current_release` in config (e.g. `1.4.0`).
Left null, it is detected as in `mra`: the lowest version whose release
branch had MR activity in the last `release_active_days`. A ticket labelled
for the current release gets the biggest boost of any single factor, but not
enough to beat a clearly better ticket with no label. The next version up
gets a small boost. Versions below current (filed and never updated) and no
label are neutral. Labels in `someday_labels` (e.g.
`release::2.0.0`) get a small penalty. Exact sizes are the builder's, kept in
the one constants table.

**Stability.** Time-based factors (recent activity, fresh-bug age, dropped
age) move in coarse buckets (e.g. this week, this month, older), not
continuously, so a ticket doesn't drift a place every day. Any ticket that
moves into, out of, or within the top picks since the last update gets a
"moved because" line naming the change.

### Cadence

`tka poll` returns what is due and does nothing else:

- `sweep` if today's sweep has not run and local time is past `sweep_at`
  (default `06:00`). If the machine was off, the first cycle of the day runs
  it. Covers unassigned, stale-others, WIP scan, and judging.
- `assigned_check` if `assigned_check_hours` (default 3) have passed since the
  last one and it is inside `active_hours`. Fetches assigned tickets updated
  since the last check, new non-bot comments, label and assignment changes,
  and judges changed tickets.
- `quiet` otherwise.

Output is fixed JSON so another program can read it without a model:
`{"due": [], "quiet": true, "reason": "..."}`, where `due` lists
`"sweep"` and/or `"assigned_check"`. Exit code 0 either way.

Standalone, the loop is a Claude Code cron at minute 5 of every hour (`tka
schedule` prints it). In Apiary, the kind's `cycle.everyMinutes: 60`.
Apiary today sends every cycle's prompt to the model, so a quiet cycle still
costs one short turn (on a cheap model) until Apiary learns to run a
pre-check command first; that change belongs in Apiary, not here. (Design
call.)

### Updates

Sent only when something changed. Sections, in order, each omitted when empty:

1. Needs you: new comments on assigned tickets (who, ticket, short quote,
   link), new assignments.
2. Top picks: the first `top_n` (default 7) of the ranking. Line one:
   `#1234 title (pool, type, size)`, line two: the why.
3. Dropped work.
4. Newly pickable: tickets whose clarification or block cleared.
5. Stale tickets assigned to others worth taking (importance high only).
6. Needs clarification: ticket, the question, who it waits on.
7. Old data-loss bugs to check first.
8. Probably fixed, consider closing.

The first run is a baseline: it reports the top picks and counts, not every
comment ever made on assigned tickets.

Comments are reported once (`seen` table). Ticket numbers are links.

### Chat

The user can ask in chat:

- "picks", "only fixes", "small features", "unassigned only": `tka list` with
  filters.
- "why #A over #B": `tka why`.
- "tell me about #N": `tka show N`.
- "not interested in #N", "#N is blocked", "snooze #N for two weeks":
  `tka dismiss N [reason]`, `tka snooze N --days D`. Dismissals are kept
  until the ticket changes materially (new comment by a non-bot, label
  change), then the user is asked once whether it still holds.
- "what's that branch wip/cache-prototype": orphan WIP; the user can tie
  it to a ticket with `tka link-wip <branch> N`.
- "re-judge #N": `tka rejudge N`.

### Store

SQLite at `$TKA_STATE_DIR/tka.db` (default `~/.local/state/gitlab-ticket-agent/`).
Tables: `tickets` (raw fields and `updated_at`), `comments` (id, ticket,
author, date, body hash), `signals`, `judgments` (ticket, `updated_at`,
prompt version, JSON), `wip` (repo, ref, ticket, author, last commit),
`user_actions` (dismiss, snooze, link-wip), `seen`, `runs` (kind, started,
finished, counts). Schema version in `PRAGMA user_version` with forward
migrations.

### Config

`~/.config/gitlab-ticket-agent/config.json` or `$TKA_CONFIG`. Required:
`project`, `repo_paths`. Everything else has defaults: `gitlab_host`,
`username` (from `glab auth`), `lead_usernames`, `stakeholder_labels`, the
label-state lists, `type_labels`, `bot_username_regex`, `branch_issue_regex`,
`commit_issue_regex`, `target_branch_regex`, `wip_exclude_paths`,
`wip_lookback_days`, `dropped_after_days`, `stale_assignee_days`,
`fresh_bug_days`, `sweep_at`, `assigned_check_hours`, `active_hours`,
`judge_model`, `deep_judge_model`, `judge_batch_size`,
`max_judgments_per_sweep`, `max_judgments_per_cycle`,
`max_code_checks_per_sweep`, `top_n`, `current_release`,
`release_label_regex`, `release_branch_regex`, `release_active_days`,
`someday_labels`, `live_branches`, `weight_means`, `user_emails` (git
author emails that count as the user; defaults to `git config user.email`
in each repo).

### Testing

Unit tests on signals, WIP-to-ticket matching, ranking and due logic with
fixture JSON (no network), like `mra`'s `tests/`. A test that every `tka`
subcommand named in `SKILL.md`/`RESIDENT.md` exists in the parser.

## Left to the builder

- Module layout inside `tka/`, SQL schema details, exact scoring constants
  (documented in one place).
- Pagination and rate-limit handling for `glab api`.
- The Apiary kind entry itself (`ticketDesk.ts`, quick actions, setup checks)
  is a later step in the Apiary repo, not part of this build. This build only
  has to keep the constraints above so vendoring is mechanical.
