# The web workspace, conventions for agents

The root AGENTS.md's rules apply throughout; these are the web
module's own, distilled from built code (each rule exists because its
violation shipped once and got caught).

## Contracts and data

- Every wire shape comes from `@bower/schema` (zod generated from the
  Pydantic contract). Enum OPTION LISTS derive from the generated
  schemas too (`AgentConfigSchema.shape.provider.options`), never
  hand-retyped: a value added or removed server-side must reach every
  consumer through the regen.
- Anything read from localStorage is wire data from a PAST app
  version: every field optional on read, enum values validated on
  entry, absence degrading, never crashing. Storage custody (key
  scheme, tolerant read, best-effort writes) lives in one manager
  module per feature, not inline in components.
- Client mirrors of server logic (a key derivation, a token grammar)
  live in ONE module with a comment naming the server home they
  mirror. One fact, one module: every grammar bug so far was two
  inline copies disagreeing.
- Keyset-paged endpoints are WALKED (to a stated bound) by dropdown
  consumers; silently truncating at one page reads as complete when it
  is not.

## Components and state

- A route's feature is a component FAMILY: the orchestrator holds form
  state and composition only; each concern (storage, an async
  lifecycle, a validation model, an actions bar) owns a module in the
  family directory. State lives with the component that owns the
  ritual (a confirm tier's open/closed belongs to the bar that renders
  it).
- Forms whose state initializes from client storage render CLIENT-ONLY
  (`ssr: false` wrapper): a render-time storage read under SSR is a
  hydration mismatch on every visit. Never read browser storage during
  a server-renderable render (the pre-paint scripts of LAYOUT.md rule
  7 are the one exception: they read it in the browser before
  hydration, never during a render). Use `next/dynamic` for this, never
  React.lazy + Suspense (which still SSRs the tree); dynamic's
  `loading` slot IS a Suspense fallback, and it renders a SKELETON
  holding the real layout's shape (same grid, same heights, pulse with
  `motion-reduce:animate-none`), never a blank beat.
- A moment on screen reads in the READER'S time zone: render it with
  `LocalTime` (`@bower/ui`, `TIME_FORMAT.DAY`, `MINUTE`, or `STAMP`, the
  minute with its year, for a moment that can fall in any year: a
  datetime cell, a log's Logged time), never a hand-pinned
  `toLocaleString`. The server cannot know the zone, so the server render
  and its hydration read in UTC (a time of day names it) and the browser
  renders the local reading straight after. The webhook
  delivery log keeps its own UTC-with-seconds format (`formatTime`):
  it is matched against a receiver's log, which reads in UTC.
- Every route group carries `error.tsx` (the house PageState + retry
  idiom, console.error keeping the digest) and `not-found.tsx`; a
  render crash must never reach Next's unstyled default.
- Values that only move together are ONE state object (the model
  address triple): make half-woven states unrepresentable instead of
  coordinating setters.
- Derive, don't duplicate: validity, extracted variables, and other
  computed facts are memos over source state, never parallel state.
- async/await over promise chains (the phase-3 ruling); an effect's
  async work goes in an inner function (the callback's return value is
  the cleanup); `Promise.all` for independent fetches. The one blessed
  `.then` is `dynamic(() => import(...).then(...))`.
- Poll loops carry a generation counter checked after EVERY await
  (including the first) and a hard, stated budget when the BROWSER is
  the run's supervisor; a DURABLE,
  worker-supervised run (a fill, the agent preview's test run, a signal's
  Test) polls open-ended instead, each poll a short bounded request;
  where the run carries a heartbeat, staleness is judged against it and
  rendered as a warning, never as failure (a signal's Test carries none:
  the signals service's own deadline ends it, so it renders no
  staleness); a superseded loop
  returns silently. Such a loop NEVER stops on transport failures: the
  fill runs server-side whatever this page can reach, so repeated
  failures back off toward a ceiling and surface the trouble,
  BOUNDED: past MAX_POLL_ERRORS consecutive failures the loop either
  surfaces persistent trouble and keeps supervising (the sheet) or
  releases its gesture (the agent preview with a toast, a signal's Test
  with a notice in its results; a pruned id can make either permanently
  unreadable), and a loop that quit silently
  while its copy promised updates would be the lie.
- A read whose enum the SERVER owns is tolerant on the client: the
  deployed bundle predates the next contract, and a strict enum turns
  one added member into a whole-page parse failure for every open tab.
  Widen the read, map the unknown member to the value that promises
  LEAST, and pin the mapping.
- Every fetch result goes through `ensureOk` (or an explicit rendered
  failure state); a swallowed non-ok is a silent dead feature.
- A table-shaped surface is the sheet grid family
  (`sheets/_components/sheet/grid`), never a `<table>`: fixed-width
  columns off a headless table model (`use-grid-table`, the ONE module
  that knows TanStack Table), rows placed by a virtualizer
  (`use-virtual-rows`, the one that knows TanStack Virtual), reorder
  by dnd-kit confined to the orchestrator and the header, and every
  other module a dumb cell or row taking a width. Column widths are a
  per-sheet localStorage sync AFTER mount (the storage-after-mount
  rule above), keyed by column key, validated on read, in a LAYOUT
  effect so a client navigation commits them before paint. A document
  load paints the server's HTML before any effect, and the root
  layout's pre-paint script covers it (`ColumnWidthsHeadScript`,
  LAYOUT.md rule 7): it finds the sheet in the URL and stamps the
  same entry on `<html>` as custom properties, and every cell's width
  is `var()` of its property with the model's width as fallback until
  the sync lands. The right-click
  menu rides `ContextMenu` in @bower/ui (Radix, for a menu that opens
  at the pointer; a button menu stays a Headless `Dropdown` unless it
  nests a submenu, which is `ActionMenu`, Radix too), one menu over the body reading the pressed cell off
  its `data-row-id` / `data-column-key` marks. A cell's write goes
  through PATCH row cells (one row) or PATCH rows (a pasted block, a
  cleared range): a person's paste replaces a value, a fill never does. Row selection is the SHEET's state (`use-row-selection`,
  over the pure `grid/lib/row-selection`): the gutter cell is the
  row's `Checkbox` (Headless UI, in @bower/ui; the number gives way to
  it on hover), the header's gutter is select all (every row of the
  sheet, loaded or not: the server takes "all but these"; on a log,
  the rows loaded from its period, by id, so a delete never reaches
  rows outside the period on screen), and the
  bar floating over the scroll region (`selection-bar`) holds the
  count, Deselect, Delete rows and the selection's confirm dialog.
  The right-click menu is one row's, or a cell range's when it opens
  inside one (below). Typing is the second write
  path through PATCH row cells: a focused cell a person writes opens
  its own editor (`grid/cell-editor`, a box over the cell that grows
  to show the whole value, up or left where the grid has no room below
  or right (`grid/lib/editor-placement`); the rename field's keys,
  Enter commits and stays, Escape cancels, Tab commits and moves, blur
  commits, plus Shift+Enter for a new line where the type takes one
  (text only, `cell-lines`; elsewhere it saves and a pasted block lands
  as one line); its expand icon moves the draft, unsaved, into the
  cell's details) on a printable key (typing replaces), Enter, F2 or a
  double-click (edit what it shows). An AI cell opens no editor in the
  grid: its answer is edited in its details, beside its reason, so
  Enter opens them and moves focus in, F2 opens their edit on what the
  cell shows, and a printable key opens it on that key. Enter or a
  double-click on a cell no person writes opens its details to read. The arrows move between cells and Tab between editable ones
  (`grid/lib/cell-navigation`, the one predicate with paste); Space
  opens the focused cell's details to read, focus staying on the
  cell. Shift+click or Shift+arrows stretch a cell RANGE from the
  focused cell, always its anchor (`grid/cell-range`,
  `grid/lib/cell-range`): Cmd+C copies it tab-separated, a cell holding
  a tab or a line break, or starting with a quote, quoted (a single
  cell's copy too, so a quote inside a value copies as itself); the
  writer, the reader and the paste's check for copied cells are one
  module, `grid/lib/cell-tsv`; Delete or Backspace clears every cell in it a single
  clear would (one many-row write); and Escape, a plain press, a plain
  arrow or focus landing on any other cell (Tab included) drops it; its
  keys act only from a cell inside it. A Shift+press anchors at the cell
  that has focus at that moment (none, focus being elsewhere, makes it
  a plain press), and the focused cell's row stays painted however far
  the range scrolls, a focus move re-rendering nothing. A PASTE of text that is not copied cells (no tab, no
  line break, no leading quote) is one value, written as it reads; copied cells (`grid/lib/cell-paste`) are
  laid out cell for cell from the focused cell, or a range's top-left,
  going right and down, in ONE many-row write
  (`PATCH /v1/sheets/{id}/rows`: one request, one transaction, and one
  toast, after it answers, for every cell it left undone: the ones the
  type skipped, the first one's reason named, and the ones the grid
  could not place; a sheet's many-row writes run in
  the order asked, each waiting for the one before it; a gesture over
  `MAX_ROWS_PER_CELLS_WRITE` rows is not sent, never split, and says
  so before anything moves); one value pasted over a range
  fills it; a blank field lands nowhere (a paste never clears); a cell
  landing past the loaded rows or columns, or in a column no person
  writes, is skipped and counted in that one toast; the block shows as the
  range. A right-click (or Shift+F10, the Menu key) inside a range opens
  its menu: Copy cells, Paste, Clear cells, and Delete rows for every row
  it spans, asked first. The CELL
  DETAILS panel (`sheet/cell-details`, LAYOUT.md rule 6) is the
  sheet's state, docked beside the scroll region: a press on an
  agent's cell opens it, a press on any other closes it, the arrows
  carry it along (focus staying on the grid), Space or View details
  (the right-click menu) opens it on any cell, and Escape or its own
  button closes it, focus back on the cell. Its pencil (Edit answer on
  an agent's cell, Edit value on a plain one, on any column a person
  writes, an empty cell included) opens what the cell shows in a box
  with the editor's keys: Enter saves, Shift+Enter is a new line where
  the type takes one, Escape leaves the edit; a blank edit saves
  nothing, and one saved unchanged over a value writes nothing. Use
  answer, in the panel, is the third write path through PATCH row
  cells: an unverified cell's unconfirmed answer written as the
  person's own value, as it reads or edited first with the pencil.
  An unsaved edit is the sheet's, held per cell beside the open cell,
  so a press elsewhere and back finds it; it lives only against the
  cell's version it was opened on (`cellVersion`: a value landing or a
  new answer retires it, the same text included), and a reload drops
  it. A CLEAR is the fourth, a blank
  value for the cell: Delete or Backspace on a focused cell (one per
  press, never a held key's repeats), Clear cell in the right-click
  menu, or an edit committed blank, all through the one
  `CellActions.clear`; Delete or Clear cells over a range is one
  many-row write of every clearable cell in it; every one of them asks the one
  `clearable` predicate
  (`grid/lib/cell-clear`): a column a person writes, something there to
  clear (a value, or an AI cell's record without one), and never a cell
  being filled, since the open run would land into it. An editor that
  unmounts without a gesture never clears, and whitespace alone is a
  clear when typed and nothing to paste. A TOGGLE is the fifth: a
  checkbox cell opens no editor (no key types into it, a double-click
  does nothing), and its box or Enter writes the other value, Enter only
  while the cell draws its box (`showingBox` in `grid/grid-cell`, the
  one answer the render reads too), so a key never writes to a cell
  showing a fill's state or an unconfirmed answer. Blank draws an empty
  box only where a person ticks it (`showsBox` in
  `grid/lib/cell-checkbox`); a value outside true and false reads as
  its text, and outside the grid a checkbox reads Yes or No
  (`(app)/_components/cell-checkbox`). A URL or email cell's link is
  its icon alone, so its text selects and edits like any cell's. The
  add-rows bar (`sheet/add-rows-bar`, "Add [10] more rows", a line
  under the grid once the end is loaded, not a row of it) is the one
  shipped surface that posts rows: blank ones, to be typed into, which
  arrive without a workflow trigger by the append's rule; the receipt
  carries the rows made, and focus lands on the first.

## Analytics

- Browser usage analytics is PostHog through `@bower/analytics`, mounted
  once per app in `providers.tsx` with its surface. A page sends only
  when its BUILD carries `NEXT_PUBLIC_POSTHOG_KEY` (`analyticsStart`).
  The repo carries no key: our hosted Workers set it in their Cloudflare
  build settings, and a self-hoster who wants browser analytics sets
  their own (DEPLOY.md). A self-hosted install's usage reaches us only
  through core's server-side telemetry.
- A person's actions are tracked by the SERVER (core's telemetry, after
  the write commits), never with `track` from the app. `track` is for
  what has no server of ours (`waitlist_signup` on the marketing site),
  named in `ANALYTICS_EVENT`, with kinds and flags only.
- The marketing site asks for consent; the app does not (its signed-in
  use is under its terms). `askConsent` follows the surface, like
  `maskText`, and `posthogOptions` turns it into PostHog's cookieless
  mode: a visit is counted without a cookie until Accept all, and after
  Essential only. The package's consent module is the one place an answer
  is read or written; a write goes through the client's `answerConsent`,
  which registers the surface again, since a change of answer resets the
  library. The banner and the footer's Cookie settings are its only
  callers, and both show only where the build asks.
- The app identifies a person by id, with their email on the person
  (the id the server's events use), and resets on sign-out. It masks
  text and attributes in everything PostHog captures (autocapture,
  and recordings or heatmaps when the project turns them on), since a
  person's cells, prompts and names are what it would read. On the marketing
  site, an element showing a person's own data carries
  `NO_CAPTURE_CLASS`.

## Errors, status, and copy

- Only a **400 or a 409** carries user copy and a classifiable code
  through the request funnel. 401 and 403 become `unauthenticated`
  (the login boundary, not a message); every OTHER status renders
  GENERIC_FAILURE with no code, its body being internals. So a server
  refusal that wants its `detail` rendered or its `error` branched on
  must answer 400 or 409: answering 422, or anything else, silently
  loses the copy it wrote and the code the client tests for.
- Every error message lands in one of THREE TIERS, by who can see the
  cause. (1) The server knows: it writes the copy and the client
  renders it VERBATIM (a run's `error`, every 400/409 `detail`
  through the request funnel). (2) The server knows the facts but not
  the surface: it ships STRUCTURED facts on the wire (searches[]
  flags, `truncated`, and `support_followup`, which is a NAMED
  FRAGMENT the client composes into its own sentences, not a finished
  message) and the client phrases them per surface; never whole
  messages on the wire beyond tier 1's own `detail`/`error` (they couple copy to
  backend deploys and forbid per-surface phrasing). (3) Only the
  client can see it (network loss, contract mismatch, its own poll
  budget, its own validation): the client owns the copy and keeps it GENERAL,
  claiming no knowledge it lacks. A message that hedges about the
  server or its operator is a tier-2/3 message claiming tier-1
  knowledge; compose the server fact (`support_followup`) instead.
- Two severities, from the theme's roles: `warning` (incomplete or
  degraded; nothing is wrong yet) and `danger` (the server refused, or
  this destroys something). NEVER palette classes (`red-600`,
  `amber-500`) at call sites: color utilities go through a role, the
  theme file is the one rebrand surface.
- A blocked action diagnoses per FIELD: the offending sections mark
  themselves (with their one-line cause beside the input), the view
  goes to the first gap, and a readiness checklist sits at the action.
  No compound toasts listing what the UI already knows individually.
  Marks derive live and self-clear; nothing shows before a first
  attempt.
- Copy speaks to the USER's next step, never the operator's: "check
  the server logs" is not an action a hosted user can take. When the
  fix is operational, compose the profile-owned `support_followup`
  fact (and render the clause only when the fact arrived); never
  hedge about an operator the client cannot identify, and never
  reference env files, internal jargon (doors, rosters), or
  code-level concepts in rendered copy. The ONE
  carve-out is a setup walkthrough whose purpose is configuring the
  deployment (the tools card's vendor steps, the picker's setup
  note): the operator's command (bower-admin) and config files are
  the actual knobs there. It renders only when the catalog's
  profile-owned `self_hosted` fact is true, so a hosted user never
  sees a step they cannot take, and the copy needs no hand-off.
- Copy names causes and next steps in active voice, never moods.
  Labels match the section titles they point at EXACTLY. Empty states
  are invitations with the concrete next step inline (no links to docs
  that do not exist).
- Destructive verbs get one confirm ritual everywhere (swap-in tier,
  focus lands on Cancel, consequence copy), shared, not re-derived per
  surface. The ritual never reflows the thing it confirms: a roster
  row's verb opens an ANCHORED PANEL (Popover, focus landing on Cancel)
  holding the stacked form, so the row keeps its shape (the agents and
  directory rows via their menu, the API keys row off its Revoke
  button); the inline form takes the destructive verb's own place in a
  bar (a page footer, the sheet toolbar's action slot) and the bar's
  other actions stay where they are. Four acts open `ConfirmDialog`,
  the one modal, holding the same form: a row's delete (or the rows a
  cell range spans), chosen from a menu that is gone when the question
  is asked (no slot); the
  selection's delete, whose verb sits in the floating pill (a slot too
  small for the form, floating over the very rows it names, so the two
  deletes ask the same way rather than one of them growing under the
  pointer); and a signal's delete, which waits on the signals service
  and can be refused there, so the question holds still until it
  answers (a popover closes on an outside click mid-request), and asks
  the same way wherever it is offered (a signal's row menu, its
  settings footer, a custom signal's page header, what is left of a gone
  one) rather than inline in
  one place and in a dialog in another; and a
  signal's Reconnect, which waits on the identity service for a fresh
  key, asked from its pill or banner. Polaris opens a modal for every such decision; the
  anchored panel keeps what the modal is for (one decision, nothing
  else moving) without the overlay.

## Action verbs

The base is Shopify Polaris's "Actionable language" guidance (the
archived page: Shopify/polaris at 24ad69af64,
`polaris.shopify.com/content/content/actionable-language.mdx`), adopted
whole except where a rule below says otherwise. The point is one verb
per action across the product, so a person learns the vocabulary once.

- Buttons and menu actions lead with a verb and name the object:
  {verb} + {noun}, sentence case, no articles ("Add column", never
  "Add a column", never "New column"). The one-word exceptions: the
  shared closers (Save, Cancel, Close, Done), the confirm's own verb
  (Delete, Revoke, Rotate), and a lone verb whose object is the row or
  page it sits on (Edit, Rename, Delete in a row menu; Test, Retry in a
  footer). A tab or mode label is not an action ("New prompt" names a
  mode), so the verb rules do not reach it.
- **Create** makes something from nothing that then has its own
  identity: Create API key, Create agent, Create sheet, Create folder,
  Create signal, Create account. **Add** brings in something that already exists, or
  attaches a part to a parent: Add destination (the receiver exists
  before we know it), Add column, Add rows, Add AI column. "New",
  "Mint", "Generate", "Build" and "Make" are never the action verb.
- The verb holds through the flow: the button, the drawer title, its
  primary action and the empty state's invitation all say Create agent
  (never "your first agent"); a row's timestamp says Created or Revoked
  to match. A drawer or page that creates or adds names the result on
  its primary ("Add destination", "Create agent"), not Save: nothing is
  being kept for later. Save is for an edit of something that exists.
- **Delete** destroys an object (Delete sheet, Delete agent, Delete
  column, Delete destination); **Remove** takes a part away from a
  parent and leaves it existing elsewhere. **Revoke** is a key's own
  verb. **Clear** empties a cell and leaves the cell (Clear cell, Clear
  cells over a range), with no confirm: the cells stay, only their
  values go, and a range is picked by hand before it is cleared. The confirm ritual asks a {verb} +
  {noun} question ("Revoke this key?"), says the consequence in one
  line, and offers Cancel beside the one-word verb.
- **Save** persists an edit of something that already exists, alone
  inside a drawer ("Save"), with a noun only where the context is gone.
  **Done** closes a drawer whose choices apply as unsaved changes to the
  page behind it (a deferred save). **Close** dismisses something the
  person only had to read: a one-time token or secret reveal, a
  walkthrough. **Cancel** backs out of changes and discards them.
- **Edit** changes a field's input; **Manage** opens a surface where
  several actions are possible. **Change** replaces an option without
  editing it; **Switch** moves between accounts, modes or locations.
- **View** goes to a page or reveals detail (View details); **see** is
  for prose only. **Select** picks from a short, defined list; **Choose**
  is for open-ended or weighty decisions.
- **Export** converts data out of the product (Export CSV); **Download**
  copies a file as is. **Import** converts data in (Import CSV);
  **Upload** copies a file in as is.
- Links say where they go in a {verb} + {noun} phrase or link the key
  words of a sentence, never "here" or "click here", never a whole
  sentence. No directional language ("above", "on the right"): put the
  action beside the thing it acts on.
- Where this product departs from Polaris: it says Sign in and Sign
  out (Polaris has no rule, and the hub's screens say Sign in), `|`
  separates facts in a line, and the house writing rules in the root
  AGENTS.md (no em dashes, no middots) win over Polaris's punctuation.

## Accessibility and platform

- The primitives carry the floor: `aria-invalid` rides `invalid`,
  a setting that applies at once is the Switch primitive (role=switch
  from Headless UI; press-style buttons use `aria-pressed`), while a
  pick a later verb acts on and a cell's true-or-false value are the
  Checkbox, navigation landmarks
  are real (`nav` +
  list for breadcrumbs), and focus management uses `autoFocus` on
  fresh mounts; ref-and-querySelector focus is reserved for
  IMPERATIVE gestures outside a mount (the readiness goToSection
  jump, a popover tier swap), never as a render-effect substitute for
  autoFocus. Every pointer
  path has a keyboard path.
- `@bower/ui` stays router-free (no next/link, no navigation APIs;
  the theme provider's next-themes dependency is the one deliberate
  framework tie): navigation-aware components live in the app's
  shared `_components` (in-app links that look like actions go
  through LinkButton; Button's own `href` form is a full-document
  anchor, for boundary crossings only).
- External links: `target="_blank"` pairs with `rel="noreferrer"`. No
  `dangerouslySetInnerHTML`, except the pre-paint scripts `@bower/ui`
  itself ships (LAYOUT.md requires them; that closed set is the whole
  carve-out). An `href` renders only for values whose
  declared TYPE is url AND whose shape is one.

## Tests

- PURE modules (grammars, derivations, validation models) get node
  tests beside them in app code (`*.test.ts`); packages keep theirs
  in a `tests/` directory (the @bower/api precedent). Both run in the
  `node --test` lane (`make test-web`).
- A leaf's internals graduate to `(app)/_components/` the moment a
  SECOND route composes them, as a family with an index. The agent
  config editor (prompt, model, outputs, tools, and their grammars)
  lived inside the agents builder while the builder was its only
  consumer; the sheet's AI drawer composes the same config, and until
  the move that drawer reached four levels up into a leaf whose index
  exported one component. A leaf's index is what the rest of the app
  may reach for, so a second consumer importing past it is the signal
  to move, not to widen the index.
- A component family whose pure modules outgrow a handful puts them in
  a `lib/` leaf, tests included, leaving the family's own directory to
  its components, its hook, and its index. The split is not about
  tidying tests: a family like the agent builder was nine components
  against fourteen files that render nothing, which is a feature
  directory wearing a component directory's name. `lib/` is what a
  reader can call without a renderer, so it is exactly the half that
  carries tests, and pairing each module with its test stays worth
  reading once the components are not interleaved with them. React
  hooks are NOT lib: they need a renderer, so they sit with the
  components they serve.
- Components are covered by strict tsc + eslint + click-through until a
  component-test lane earns its keep; logic that wants a component test
  should usually be extracted to a pure module instead.
- Never gate a command chain on a piped or echoed exit code: the check
  that is allowed to fail silently will.
