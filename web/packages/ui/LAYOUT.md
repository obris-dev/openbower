# Layout rules

Hard-won CSS rules for every component in this package and every screen
that composes them. Violations are the top source of broken-on-mobile
reports; review against this list before adding a component.

1. **min-w-0 discipline.** Flex and grid items default to
   `min-width: auto` and refuse to shrink below their content: any
   truncate, any nowrap line, and any native control (input, select) in a
   flex/grid context needs `min-w-0` on the item (and sometimes the
   ancestor chain) before clipping can work.
2. **User content wraps with `[overflow-wrap:anywhere]`,** not
   `break-words`: `break-word` doesn't reduce intrinsic min-content
   width, so a whitespace-free token (a long URL) still forces the box
   wide and line-clamps never engage.
3. **Mobile-first rows.** A table-like row stacks on phones: the identity
   block flexes (title over a subtext line), metadata columns are
   `sm:`-and-up, actions stay pinned and reachable. Never let fixed-width
   columns push actions off the card edge.
4. **Native selects get `appearance-none` and our own chevron** with real
   right padding; background-styled native selects draw their caret
   nearly flush to the edge.
5. **`|` is the separator** in UI copy (never middle dots), and it only
   appears inside short non-wrapping segments.
6. **Drawers and inline editing, not modals.** Pinned header/footer,
   scrollable body; footer buttons submit body forms via the `form`
   attribute. The one modal is `ConfirmDialog`, for four acts and no
   other: a row's delete (or the rows a cell range spans), chosen from
   a menu that is gone when the question is asked, so it has no slot
   to confirm in; the
   selection's delete, whose verb sits in the floating selection
   pill, a slot too small to hold a question, a consequence and two
   answers, and one that floats over the rows it names, so growing it
   under the pointer at the moment of the decision is worse than an
   overlay; and a signal's delete, which waits on another service and
   can be refused there, so the question must hold still until it
   answers, asked the same way from a signal's row menu and from its
   settings page (a footer slot included); and a signal's Reconnect, which waits on the identity
   service and can be refused there too, asked from a status pill or a
   banner with no room for the question. Every other confirm swaps in
   where its verb was. A surface for READING beside live content is a
   docked panel, not a drawer: the sheet's cell details sit beside the
   grid's scroll region (the grid narrows, nothing dims, no focus
   trap), follow the selected cell, and close on their own button or
   Escape; below `sm` the panel covers its content, which has no room
   for both. Its one edit, of what the cell shows (a value, an
   unconfirmed answer, or nothing yet), swaps a box in where it was
   read; it is not a form surface.
7. **Pre-paint state via blocking scripts.** Anything the server can't
   know (theme, collapsed chrome) is stamped on `<html>` by a blocking
   inline script first in `<body>` and rendered from CSS keyed on that
   attribute; lazy `useState` cannot beat SSR to the first paint. A value CSS cannot enumerate (a width
   per column) is stamped as custom properties instead
   (`StoredWidthsHeadScript`), and the markup reads each with `var()`
   and its default as the fallback until state has it. Every such
   script renders from the ROOT LAYOUT and finds its entity in the
   URL: a script a page renders is inserted by React on a client
   navigation and never runs, so a page-rendered one covers document
   loads only, and the state's own read (a layout effect) is what
   covers client renders.
8. **Behavioral components ride Headless UI** (menus, dialogs, switches,
   comboboxes); hand-rolled focus/keyboard handling is a bug factory.
   Two menus ride Radix, each for what Headless UI's Menu cannot do:
   `ContextMenu`, which opens at the pointer rather than from a button,
   and `ActionMenu`, a button menu that nests a submenu. A flat button
   menu stays a `Dropdown`.
9. **Errors have three tiers; pick by attachment, not preference.**
   (a) Field-level validation lives at its field (a mismatch hint, an
   invalid email), often live: `FieldError`, id-linked to the input's
   `aria-describedby`. (b) A submission failure not attributable
   to one field (invalid credentials, rate limited) is a FORM-LEVEL
   banner (`ErrorMessage`), persisting until the next attempt: the
   standard error-summary pattern every serious login form uses. It
   sits at the TOP of the form, except where the form's action is
   PINNED (a drawer footer, a page footer): there it leads that pinned
   block, which is where the eye enters it. The banner's job is to be
   read at the moment the attempt failed, and a pinned action is what
   the user is looking at and what they will press again; a banner at
   the top of a scrolled form is off screen at exactly that moment,
   which is the failure mode the rule exists to prevent. One banner
   either way, never both. (c) Toasts (`useToast`) are the UI's handle
   for an operation's error (a fill failed, a save bounced), and that
   includes a refused write from an in-place edit, even one with its
   own Save: a grid cell's editor, the details panel's edit. The draft stays where it was typed for another try. Tiers
   (a) and (b) are for a form proper (sign-in, a drawer's settings);
   never banner tier c.
