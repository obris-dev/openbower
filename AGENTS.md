# OpenBower, orientation for agents

**What this is.** OpenBower is an open-source, self-hostable prospecting
workspace: a spreadsheet for GTM work where AI research agents fill columns
with evidence-grounded answers, plus optional hosted signals behind an
OAuth seam. The open app runs standalone (CSV import + local models +
self-hosted search) at zero cost; the hosted signals service is the paid
layer. This repo is the PUBLIC one; the hosted auth and signals services
live in a separate private repo.

## Conventions

- uv workspace (Python 3.14, Django, ruff line-length 120, named exceptions
  over blanket catches, enum-as-source-of-truth); pnpm workspace (TypeScript,
  Next.js / React / Tailwind, strict tsc + eslint in CI) for `web/`.
- Settings resolve by environment: `DJANGO_ENV` selects
  `conf/settings/{local,test,cloud}.py`. UNSET REFUSES TO START with a
  one-line error naming the choices: a forgotten variable must never
  silently run permissive settings on a server nor greet a laptop with
  the deployed profile's missing-secret errors. `local` means the repo
  running on your own machine, whatever the packaging (a checkout of
  main or a pinned release), and seeds localhost defaults; `make local`
  and compose set it. `cloud` is the locked-down profile for a deployed
  instance, wherever it's hosted. `test` is what the suite and CI run
  under (no separate ci profile).
- Settings own env access: only `conf/settings/*` reads `os.environ`;
  everything else reads `settings.*`.
- Every wire shape the web consumes crosses through the schema package
  (Pydantic first, zod codegen); the web never hand-types an API response.
- Every list endpoint pages by KEYSET cursor, never LIMIT OFFSET
  (unpaged is allowed only where a HARD CAP bounds the whole
  collection, stated at the cap's constant, as the agents roster's
  MAX_AGENTS does): order
  by `-id` with `?after=<last id>` (ULIDs are time-sortable AND
  monotonic within a process: `openbower_kernel.fields.new_ulid` mints
  off python-ulid's locked strict generator, so id order is insertion
  order even inside a bulk insert; helpers in the kernel), or by the fractional rank where the collection carries one (a
  sheet's rows, below). `next_cursor` comes from the last row of a
  full page.
- A sheet row's IDENTITY is its id and its ORDER is `rank`, a
  fractional STRING key (the same key orders a node on its path) (`openbower_kernel.ranks`, the sheet's vocabulary over
  the `fractional-indexing` package): a move writes ONE row,
  never a renumbering, and nothing stores a row number (a renderer
  counts the page). ONE way to page rows, sheet order: the sheet and
  the export keyset by `(rank, id)` off the opaque cursor the server
  hands back; a WALK (a
  fill, a backfill, a probe) pages the same way, off a
  `RowCursor` that names the last row walked AND its rank (the rank is
  the truth, so a keyset needs no row to exist; the client gets it as
  the opaque `next_cursor`, `rank.id`, and hands it straight back, so
  no page needs a lookup). A fill's consent
  is a SET (the rows that existed at the click, an id bound) and a
  COUNT (at most that many walked, in sheet order); a row moved out
  from under a walk is the next fill's, exactly like a row appended
  after the click, and one moved the other way is offered twice and
  dropped by the fill's row key. A rank is only ever compared, never
  interpreted; when moves deepen one past RANK_REBALANCE_LENGTH the
  `rerank` job re-spaces the sheet. Rank columns carry the C collation
  (byte order is the scheme's order). A LOG (a sheet of kind `log`) ranks
  each append BEFORE its first row, so its sheet order is arrival order,
  newest first, through the same one paging path; its rows never move
  (`move_row` refuses), and a time window on it is an id range (ids are
  time) filtered on every page. A log is a sheet in the ONE sheets index
  (home lists every sheet; folders hold and count every kind), and the
  UI and the API's paths call a listener and the log it fills a SIGNAL
  (`/v1/signals`; the hosted types a person sets one up from are
  `/v1/signal-types`, and a setup's trial `/v1/signal-previews`). HTTP
  and the wire say signal (views, route names, the contract's types, the
  web client); code below the HTTP layer keeps the sheet's name, a log
  (`LogService`, `SheetKind.LOG`). A signal's TYPE is `type` on the
  wire: a hosted type key (`funding`) or `custom`, read from its sources
  (each kind declares the type it gives, and every source of a signal
  names the same one) with no field of its own, and the create body's one
  discriminator. The signals service calls it `signal`, and its catalog's
  list `signals`: the shared schema models read those keys
  (`validation_alias`) and serve `type` and `types`, and only the client's
  payload builders (`listener_payload`, `preview_payload`) write `signal`.
  What feeds a log is its SOURCES
  (`signals.SignalSource`, one row per kind, its config typed by kind in
  `signals.sources`, with the polling state a polled kind keeps beside
  it). A HOSTED source is one listener on the signals service, and they
  live and die together through `/v1/signals` (`signals.operations.logs`):
  create mints the
  account's sync key first, then the listener, then the sheet and its
  source, undoing the listener if that write fails; delete removes the
  listener first and keeps everything local if it cannot. So the sheet
  service refuses a log's rename and delete (`SheetIsLog`, 409
  `log_route` at the sheet routes), and only `signals.services.logs.LogService` reaches
  its `rename_log` / `delete_log` (pinned); its base columns are
  `signals.log_columns`, filled from each match, and each row carries its
  match's id as its `external_id`, so a page read twice lands once. Its
  RUNS wait in arrival order instead,
  oldest first (`processors.base.queue_position` stamps a log's run with
  its row's id, a standard sheet's with its rank), so a backlog drains
  FIFO. The LOG POLLER (the `log-poller` service,
  `signals.operations.log_poller`) reads a log's polled sources: each is due at its
  own `next_poll_at`, served longest waiting first, and held by one
  poller through a compare-and-set lease that lapses if the poller dies,
  so any number run and a busy log never starves a quiet one; one that
  cannot fill (its key refused, or full) is parked, and a reconnect wakes
  the account's. One claim is one page: the matches after the source's
  cursor, read with the account's sync key, appended and the cursor moved
  by compare-and-set in ONE transaction, sheet first and source second
  (the order a delete takes), so a page lands once.
  A CUSTOM signal is a log whose one source is a WEBHOOK: created, by a
  signed-in person or an API key (a sender provisioning its own; a hosted
  signal's create needs a person's session), with the columns declared (each immutable, its values arriving with
  its rows), touching the signals service at no step, never polled, and
  filled by pushes to `POST /v1/signals/{id}/ingest` (its `GET` the
  pushable row schema), with an API key or a session, or to its WEBHOOK
  URL, `/v1/signals/{id}/ingest/{token}` (POST and the schema GET), with
  neither: the token is the credential
  (`signals.authentication.WebhookTokenAuthentication`, the route's only
  lane, over `signals.SourceToken`, stored as its hash (what a push is
  resolved by) and encrypted, so a signed-in person reads the URL again any
  time at `GET /v1/signals/{id}/webhook` (session only); minted at the
  create and replaced at each `POST /v1/signals/{id}/webhook/rotate`, one
  live per signal and the newest few revoked kept, a wrong one a 404), resolved
  in one read, and the push is the signal's creator's. Both push routes
  accept through one helper, with the sheets push endpoint's envelope and
  answers,
  through the same `sheets.ingest.accept.accept_push` and its refusal map
  (`sheets.ingest.refusals`), the rows marked as a signal's.
  A log's STATUS (active, reconnect, listener_gone, full, waiting) is
  derived on every read from what each source says and its row count,
  ranked in one declared order, never stored.
- No streaming or server-built file responses. Exports are built
  CLIENT-SIDE from the same paged JSON the views already serve (see the
  sheet CSV export), so the request path stays small, fast,
  bounded JSON. When a file outgrows the browser, the shape is an async
  job writing to a blob store plus a short-lived signed link (the worker
  + poll machinery), never a server-assembled response in between.
- Views stay thin; domain logic lives in services and pure tested modules.
- A function that YIELDS is named `iter_<what>`: the call site has to
  know it is lazy and single-pass, since consuming it twice silently
  yields nothing the second time.
- NO cascades: cross-model refs are id pointers, so the owning service
  deletes its own children in one transaction. A child model added
  without a line in its owner's delete is orphaned forever, invisible
  to every surface that filters by its parent. The one exception is a
  child that settles itself terminally when its parent is gone (an
  autofill run finds its row missing and ends as a ledger row, claimed
  by a picker that never goes through the parent), and an account-level
  singleton with no parent to be orphaned from (the preview node, and its
  preview runs, which own their input and are pruned by age). Both
  are named at the owner's delete, so a reader sees the choice rather
  than a gap.
- An extensible roster is a REGISTRY, never an enum: each member is
  a module that registers itself at its own bottom (register(...)),
  the roster is a directory walk in the app's AppConfig.ready(),
  register() validates all-or-nothing before mutating (collisions
  loud, re-registration idempotent), the wire Literal is held to the
  roster by a boot gate plus a parity pin, and any load-bearing
  ordering is a DECLARED field on the member's spec, never import
  order. Exemplars: agents tools, search providers, inference
  providers, and sheets node kinds, where the member IS a typed config
  class carrying its own kind (KIND, DISPLAY, identity()), so a consumer
  constructs an instance and works with it and the kind can never be
  mismatched with its values; a string-keyed lookup exists only for the
  genuinely dynamic read (a stored row whose kind is a column). Signals
  source kinds are the same shape (KIND, POLLED, the kind riding in the
  stored config), and every place a log's sources are walked is a SEAM
  each kind answers (signal_type, status, summary, tear_down, poll for a
  polled kind):
  each default raises and register() refuses a kind that leaves one
  unanswered, so a new kind decides every seam, a no-op included.
- Scheduled work is a crontab line per job (apps/core/crontab, run
  by supercronic in the compose cron service) driving a management
  command over an operation (the reclaim_node_runs command over
  NodeRunFlow.reclaim_stale_processing and abandon_orphans). Jobs run independently, so every command there must be safe
  to MISS and safe to DOUBLE: a pure age or idempotent judgement,
  never a lock. A queue that should drain as it fills is a SERVICE, not
  a schedule (the `jobs` runner, the log poller): a loop with a
  heartbeat its healthcheck reads, claims by compare-and-set so any
  number can run, and `--once` for one pass. The kernel's `Daemon`
  (`openbower_kernel.daemon`) is that loop, and a new worker runs on it:
  the operation does ONE unit per `step()` and says whether it did work,
  the command is plumbing (the log poller is the exemplar).
- BACKGROUND work a request must not do (a sheet-sized walk, a file
  build) is a Job: a row in the `jobs` app's one table, a kind = a
  typed payload class (`JobKind[Progress]`, typed by its own cursor)
  with a `run(job, progress)` that does ONE bounded slice and hands
  back where it stopped, registered from the owning app's `jobs`
  package; `JobService(account_id=).enqueue(kind, user_id=)` for a job a user asked for,
  `enqueue_system(...)` for one nobody did (its user is NULL, never a
  sentinel). The
  `jobs` compose service works them within seconds (a loop like the
  provisioners); every transition is a compare-and-set on the job's
  status, `attempts` counts unexpected exits only, and every slice is
  idempotent because a reclaimed job re-walks its last one. A kind
  waiting on something outside the job raises `JobWaiting` as its
  slice's last act (parked until it asked to be woken, no attempt
  spent); a stop from outside (a
  user's cancel, a worker failing the job) goes through
  `JobService.Global.stop`, which runs the kind's `on_stop` then flips the
  status, and the runner's own transitions are predicated on
  PROCESSING so a stopped job is never resurrected. A job is never a
  NodeRun (a run is one node applied to one row) and a request never
  walks a sheet: admission decides and queues. A FILL is a job of kind
  `fill` (sheets/jobs/fill.py): the consent is its payload, the walk
  its first slices, the wait for its runs the rest; `fill_run_id` on a
  run or a cell is the job's id, and a fill reads its agent's config
  LIVE (no snapshot, no fingerprint). An agent's columns are ONE unit
  (one run answers them together and records them together), and on
  every occasion an agent owes a row only if some column of its has no
  cell record: a row attempted once, whatever came of it, is re-asked
  only by the user's own gesture, while a record in some columns alone
  is a hand's work and the run fills the rest around it: asked only for
  the columns the row holds no value in, and told the values already
  there as facts its answers must agree with. (A webhook
  owes a row once its barrier completes after its
  newest run; a failed cell never completes, so a barrier over it stays
  shut for that row until the user re-asks it.) A stopped or failed
  fill is simply over: a new fill (Fill all remaining, Fill next N) runs
  the rows it never reached, since those are the ones never attempted.
  An AI column autofills every row that arrives holding something from
  its create on, whether or not a fill ran or was refused (a row that
  arrives blank waits for a fill), while its sheet's `autofill` is on.
  An agent's output set is fixed while its columns are on a sheet (the
  agent save refuses a change), so a fill never adds a column: the
  create makes them all.
- Which rows a node owes a run to, and how one of its runs EXECUTES,
  is the node kind's PROCESSOR (sheets/processors, handed out by
  `processor_for` on the node's kind): `NodeProcessor.enqueue_runs(
  target_sheet, rows, scope, now)`, the scope a typed `FillScope`
  naming the OCCASION (manual | autofill | backfill, never the door it
  came through) as the judging call's own argument (a processor is the
  node; an executor never carries an occasion), for the walkers, which
  page rows and hand them over knowing no kind and no column (a kind
  implements `_enqueue_runs`; the public call first loads, in one read, the
  row fields the kind declares in `REQUIRED_ROW_FIELDS` that a caller left
  out, so no judgement pays a query per row for a field it was not handed);
  `_process_run(task, flow)` for a kind whose runs are claimed one at a
  time off the topic, or `_process_batch(flow, now)` for a kind that
  claims and settles a node's due runs together, for the dispatchers
  (the node-run consumer, the deferred flush), which claim or iterate
  and hand over knowing no kind. A kind overrides exactly one of the
  two; the other keeps its raising default. The dispatchers call the
  public `process_run` / `process_batch`, which run the kind's half and
  then the ADVANCE every kind owes the workflow once a run reaches
  DONE on a row (services/workflow_reactions.py: the workflow moves
  one step for that row), so no kind can forget it. The workflow's
  other reaction, TRIGGER (rows arrived: each entry action judges them), runs for EVERY row that enters a sheet
  holding something while the sheet's `autofill` is on (a row that arrives blank, the add-rows control's, is
  created and counted but not offered: an entry agent has nothing to read, and a fill offers it once it does): rows
  enter through one
  operation (sheets/operations/append_rows.py: the sheet service's
  primitive, then the trigger, one transaction), which every door (a
  push, a person, an import, a snapshot) calls, and a pin holds that
  nothing else in production calls the primitive. Every caller names
  where its rows come from (`source`, a `RowSource`): a LOG takes rows
  from a SIGNAL only (any of its sources: a hosted listener's matches, a
  custom signal's pushes), a standard sheet from anything but a signal, each kind's set
  declared in `APPENDS_FROM` (`SheetNotAppendable` otherwise; the push checks
  before the bus). A row naming an `external_id` the sheet already
  holds (a sender's own id for it, pushed in an envelope) is skipped
  under the sheet lock the append holds, and not counted; the partial
  unique `sheet_row_external_id_uniq` backstops it. A sheet whose
  `autofill` is off (a flag on every kind,
  switched through `PATCH /v1/sheets`) takes its rows without the
  trigger, whichever door brought them; the operation reads the flag
  under the sheet lock the append holds, so no door decides it. Off stops
  ARRIVALS only: a person's fill still advances, and switching it back on
  queues nothing for the rows that arrived meanwhile. The flag is not the
  AUTOFILL occasion (a `FillScope`): that names how a run was started (rows
  arrived, or a barrier ahead cleared), so a run downstream of a person's
  fill still rides it on a sheet whose autofill is off. The sheet's switch
  is the MASTER: a column-level auto-run, when one exists, only narrows it
  (a column starts on arrival when the sheet AND the column say so), so the
  sheet's read stays in the append and a column's joins the trigger's
  per-entry judgement.
  The node config classes in sheets/nodes stay what a node IS at rest.
  Two of those kinds are HEAD-OF-PATH MARKERS, and every workflow path
  starts with exactly one of them: `entry` (the path is fed by nothing,
  so an arrival starts it) and `wait_until` (the path is fed by the
  paths its config names, so its barrier starts it). A marker never
  runs: it has no processor, and a reaction skips it and offers the node
  behind it, or stops and says so when it finds one behind work.
  The workflow service is the one writer holding that invariant, and it
  is what makes "which paths does an arrival start" one indexed read
  rather than a walk of the workflow's nodes. A path's HEAD is its
  marker and nothing else; every other node is an ACTION, and the
  action right behind an entry marker is an ENTRY ACTION: what an
  arrival starts, and the only place a user's fill starts (the sheet's
  `SheetDetail.entry_action_ids`). A column downstream of a barrier is
  reached by the workflow and refuses a fill of its own
  (`fill_column_downstream`).
- How a column's CELLS change is the cell layer (sheets/cells.py), and
  every change but a clear lands as a `CellWrite` (the state a cell
  means to record, the value it lands where blank, the tools behind
  it): a
  node kind's run reaction (`NodeProcessor.on_run_landed`, one write
  per column the node fills); a person's typed value is a `TypedWrite`
  (the row cells PATCH for one row, the rows PATCH for many at once (a
  pasted block, a cleared range), both through ONE operation,
  `sheets/operations/set_cells.py`: the ONE write that replaces a value
  already there, one transaction per gesture with every named row
  locked first in id order, refused on an IMMUTABLE column, whose
  values arrive with the row: `immutable` is a flag on any column,
  beside its `type` (the data) and its `kind` (who fills it); a value
  that does not fit the type refuses the one-row write rather than
  being flagged, and is skipped and reported by the many-row one, its
  row's other cells landing; it owes the workflow the
  COMPLETE reaction, barriers only, never the next node, which runs
  when the person asks). A CLEAR is the other half of that PATCH: a
  blank value empties its cell, the value off the row and the cell's
  record deleted (`SheetService.clear_cells`, many rows in a fixed
  number of statements, in the same transaction as the request's
  writes and the landing's lock order), so the cell
  reads as never attempted and a fill reaches it again. A clear starts
  nothing: a cleared cell downstream of a barrier waits for a fill path
  of its own, a run already open for the cell still lands into it
  (write-if-blank), so a cell being filled is not offered a clear, and
  a webhook send queued over it is closed unsent at its window, then
  queued afresh once the cell completes again. Only a workflow
  column's cells are recorded (`WorkflowColumn`), so rows alone never carry one. Writes
  are in-memory intents until `SheetService.land_row` / `land_rows`
  persists them, kind-blind: values onto the row write-if-blank (a
  person's own write is the one that replaces, and one that lands the
  value already there is unchanged) through the column's type, then
  one ledger record per write in ONE
  upsert, FILLED and TYPE_MISMATCH derived from what the row reported
  and every other state the write's own. A record also carries what its
  writer said about the cell (`detail`: an agent's confidence, its
  reason and, on an UNVERIFIED cell, the answer the floor dropped),
  never a value: nothing that reads row data sees it, every upsert
  restates it, and the cell details are read off the record, never off
  the run that wrote it. Processors never touch a row
  or a cell record; the landing never branches on a node kind.
- An additive NOT NULL column is a STOP-THE-WORLD deploy, a three-step
  (add nullable, deploy the code that writes it, backfill then set NOT
  NULL), or a column with `db_default` beside `default` (the same
  literal). A plain `default` is dropped after Django adds the column,
  so any process still running the old code inserts NULL and fails
  until it restarts; `db_default` keeps the default in the database, so
  an insert that names no value still lands (`Sheet.kind` is the
  precedent).
- Unreleased migration chains are COLLAPSED, not accumulated: while
  nothing is released, an app ships one `0001_initial` expressing the end
  state (a chain that records the path, a model created then renamed then
  dropped, is noise to a fresh install). Migration files freeze their
  state values as literals, never app enums, so a rename cannot break a
  fresh migrate. A collapse resets local DBs, so before choosing it,
  confirm the data regenerates: it does today, and it will not always.
- First-pass design rules, learned the hard way:
  - Buy the commodity, own the doctrine: before writing infrastructure,
    ask whether it is product or plumbing an ecosystem already
    maintains (inference runs on pydantic-ai; we own custody, scope,
    grounding, and diagnosis).
  - Use a framework's intended seams. Wrapping objects after
    construction, or state whose writer is not visible in a signature,
    means the idiomatic channel was missed.
  - Typed at construction, one shape end to end: contract models in,
    typed result objects out; no bare dicts or mutable out-params
    across boundaries.
  - No fallbacks on guesses: failure is signal. A blank result with its
    diagnosis attached beats a rescue path that hides what the user
    should see. Delete any branch whose trigger cannot distinguish the
    cases it claims to handle.
  - One path, one guard, one constructor: a second code path needs a
    distinct input, not a distinct fear.
  - Two-tier errors: config errors raise loudly up front (they fail
    every row identically); per-row hazards degrade quietly WITH their
    diagnosis attached.
  - Every empty result carries its why by construction (diagnostics
    ride the result type), and UI copy names causes and next steps.
  - Bounds are named constants, binary for invented numbers, clamping
    (not rejecting) authored input at metered boundaries.
- Web: route groups own their guard and chrome in `layout.tsx`; a
  route's pieces live in its `_components/` leaf, and a component FAMILY
  gets a directory with an index (single files stay flat). Shared hooks
  graduate to a package when a second consumer exists. Route files stay
  thin compositions. UI primitives live in `@bower/ui` (drawers and
  inline editing; the one modal is the confirm dialog, for a
  destructive act with no slot of its own to confirm in, or one that
  waits on another service's answer).
  Navigation is two-tier: in-app transitions use Link / router.push;
  crossing the auth boundary or any origin (login, logout, the OAuth
  redirect dance) uses window.location, where the full document load is
  required or is itself the point (state reset after the session
  changes).
- House writing rules: no em dashes and no `--` in drafted copy or comments
  (commas or parentheses instead); `|` as the separator in UI copy, never
  middle dots.
- A design doc that doubles as a PR body IS the spec: it changes in
  the same commit as the behavior it describes, and a drift pass
  (phantom fields, superseded defaults, stale numbers, claims with no
  code behind them) is part of done for any change it covers.
- Reversed decisions are marked RULED with what they reversed and
  why, and the superseded passage is REWRITTEN to the new truth,
  never left standing to contradict it; the decision history lives in
  the design doc ONLY (its inline RULED markers). Code comments never carry
  RULED markers, reversal narratives, or proto references: a
  public-repo reader cannot open the design doc, so a shipped comment
  keeps only the constraint half of any ruling.
- Comments state constraints and tradeoffs the code cannot show,
  only: never where a decision came from, what the next line does, or
  why a change was correct.
- No sibling-repo or private-org names in OSS-shipped files (docs,
  comments, code); CLAUDE.md and other non-shipped tooling files are
  exempt.
- Examples are vertical-neutral everywhere (comments, placeholders, docs,
  prompts, test fixtures): `acme.com` / `example.io`, generic industries,
  varied roles. No niche-specific example data in shipped files.
- Branch names `<type>/<kebab-slug>` (`make hooks` installs the check; CI
  enforces).
- A PR delivers end-to-end user-facing value wherever possible: one
  focused value chain per PR, with its tests, docs, and any infra it
  needs riding along, rather than horizontal scaffolding split from the
  feature it serves. Never put assistant session links in commits, PRs,
  or code.
- Commit and push only when asked. Agents prepare changes; the human
  decides when they enter history.
- Users connect their OWN API keys for AI and data providers. Whatever a
  paid provider returns through a user's key is licensed to that user and
  stays in that user's instance: never pool it into a shared or hosted
  store, never expose it to other users, never build a feature that
  depends on passing it along (paid providers' licenses forbid
  redistribution, and this rule is what keeps the product safe to
  open-source). The hosted signals are a separate thing entirely: they
  are built from sources licensed to their operator, never from anything
  a user's key returned.
- A background job never holds a person's session. A job that calls a
  hosted service as an account holds that service's key for the account,
  kept by the app that talks to the service; today that is the signals
  feed's (`signals.SignalsSyncKey`): an API key with signals:read, minted
  only through a person's session (`SyncKeyService.ensure`, `reconnect`),
  encrypted at rest, one per account, read through `KeySignalsClient`.
  No identity-service call runs inside a transaction (a call can spend
  the session's refresh token): a replacement mints, swaps the row in one
  compare-and-set, then revokes the old key, and only when that person
  minted it (the service revokes an owner's keys alone; another member's
  is reported as left live). A key the service refuses is
  `SignalsKeyRejected`, naming the key; its caller marks THAT key
  (`mark_rejected(key_id)`), never a retry, and the key serves again only
  once a person's `reconnect`, or `ensure` on their next feed, replaces
  it.
- Telemetry (`apps/core/telemetry`, promised in `apps/core/TELEMETRY.md`)
  is sent by the SERVER through `TelemetryService.Global`, whose two
  senders never raise: the deployment's own events (`capture_as`, inline
  from one-off commands: the daily heartbeat from every deployment, the
  install events from a self-hosted one only) and a person's actions
  (`track`, via `telemetry.actions.track_action` on a view's success
  path, sent on commit to the background queue). Its other methods (the
  row, the mode, the day claim) raise a database error like any query. An event carries counts,
  kinds, flags and the version, never content (a value, a prompt, a
  name, a URL, a model or source name); each action's keys are declared
  once in `telemetry/events.py` (the sender drops any other), the
  heartbeat's are pinned by `HeartbeatProps`, and a new event or key lands in TELEMETRY.md in
  the same change. Hosted (`SELF_HOSTED` False) names the person (id,
  email on the person); self-hosted sends only `anonymous_user_id`'s
  keyed hash and the install's id. No key ships in the code (the
  setting has no default, unset sends nothing): `bower-admin install`
  and `upgrade` write the self-hosted project's into `apps/core/.env`
  (`ensure_telemetry_key`, never over an operator's line), and the
  hosted deployment's comes from its configmap.
  Nothing without a key or with DO_NOT_TRACK; a self-hosted install also
  stops when turned off.
