// Centralized route registry for the OpenBower web app.
//
// Three namespaces, because this app is an OAuth client of a SEPARATE
// identity provider:
//   - `apiRoutes`  : the app backend's HTTP endpoints the browser calls.
//   - `authRoutes` : the IdP endpoints the browser calls directly (the
//                    login form posts here; the IdP serves no UI of its own).
//   - `webRoutes`  : Next.js frontend paths the browser navigates to.
//
// Two origins (the app and the IdP) and two version prefixes, so the two
// services can bump their API versions independently. A path change is a
// one-line edit here rather than a string hunt across components.

const API_VERSION = process.env.NEXT_PUBLIC_API_VERSION ?? "v1";
// The IdP's own version prefix, mirrored separately so the app and IdP
// prefixes are never assumed identical.
const AUTH_API_VERSION = process.env.NEXT_PUBLIC_AUTH_API_VERSION ?? "v1";

// App backend (relative to NEXT_PUBLIC_API_URL; see resolveApiBase).
export const apiRoutes = {
  auth: {
    // GET: starts the OAuth flow (a redirect to the IdP authorize URL).
    login: `/${API_VERSION}/auth/login`,
    // GET: the IdP redirect target; exchanges the code, sets the cookie.
    callback: `/${API_VERSION}/auth/callback`,
    // POST: revoke the app session; returns the IdP logout URL.
    logout: `/${API_VERSION}/auth/logout`,
    // GET: the signed-in user projection.
    me: `/${API_VERSION}/auth/me`,
    // GET the user's machine API keys / POST {name}: mint one (the token
    // rides the response once). Proxied to the identity service.
    apiKeys: `/${API_VERSION}/auth/api-keys`,
    // DELETE: revoke one key.
    apiKey: (id: string) => `/${API_VERSION}/auth/api-keys/${id}`,
  },
  telemetry: {
    // GET: whether this browser sends usage analytics, and as whom.
    config: `/${API_VERSION}/telemetry/config`,
  },
  agents: {
    // GET the roster / POST create.
    index: `/${API_VERSION}/agents`,
    // What THIS deploy can run (models + search availability).
    catalog: `/${API_VERSION}/agents/catalog`,
    // GET / PATCH / DELETE one agent.
    detail: (id: string) => `/${API_VERSION}/agents/${id}`,
  },
  webhooks: {
    // GET the roster / POST create (the create response carries the
    // signing secret once).
    index: `/${API_VERSION}/webhooks`,
    // POST a URL + headers before any destination exists: one ping, sent now,
    // stored nowhere; 200 with the attempt and the envelope as sent.
    probe: `/${API_VERSION}/webhooks/probe`,
    // GET / PATCH / DELETE one destination.
    detail: (id: string) => `/${API_VERSION}/webhooks/${id}`,
    // POST: one signed test delivery, sent now; 200 with the delivery.
    test: (id: string) => `/${API_VERSION}/webhooks/${id}/test`,
    // POST: a new signing secret, shown once (the create response's shape).
    rotate: (id: string) => `/${API_VERSION}/webhooks/${id}/rotate`,
    // GET: keyset deliveries by -id (?after=&limit=).
    deliveries: (id: string) => `/${API_VERSION}/webhooks/${id}/deliveries`,
  },
  runs: {
    // POST a drafted config + one hand-fed row; 202 + a preview run to poll.
    preview: `/${API_VERSION}/runs/preview`,
    // GET: one preview run by id (its result rides it once it finished).
    detail: (id: string) => `/${API_VERSION}/runs/${id}`,
    // POST: abandon an unclaimed preview run; a running or terminal run no-ops.
    cancel: (id: string) => `/${API_VERSION}/runs/${id}/cancel`,
  },
  // A signal: a sheet of kind log fed by a hosted signal's listener (the
  // code calls the sheet a log).
  signals: {
    // GET: keyset index (?after=), newest first. POST: create.
    index: `/${API_VERSION}/signals`,
    // GET / PATCH / DELETE: one, with its listener read live.
    detail: (id: string) => `/${API_VERSION}/signals/${id}`,
    // POST: a fresh sync key in place of a refused one; the signals resume.
    reconnect: `/${API_VERSION}/signals/reconnect`,
    // GET: the row schema a push to a custom signal is held to.
    ingest: (id: string) => `/${API_VERSION}/signals/${id}/ingest`,
    // GET: a custom signal's webhook URL, to copy any time (session only).
    webhook: (id: string) => `/${API_VERSION}/signals/${id}/webhook`,
    // POST: a new webhook URL; the old one stops at once.
    webhookRotate: (id: string) => `/${API_VERSION}/signals/${id}/webhook/rotate`,
  },
  // What creating a signal reads, passed through to the signals service.
  signalTypes: {
    // GET: every signal type, and the limits a setup is held to.
    index: `/${API_VERSION}/signal-types`,
    // GET: a type's recent events, newest first (?limit=).
    events: (type: string) => `/${API_VERSION}/signal-types/${encodeURIComponent(type)}/events`,
  },
  signalPreviews: {
    // POST: a setup tried on chosen events; 202 + a preview to poll.
    index: `/${API_VERSION}/signal-previews`,
    // GET: one preview. DELETE: cancel it (a finished one is left as it is).
    detail: (id: string) => `/${API_VERSION}/signal-previews/${id}`,
  },
  sheets: {
    // GET: keyset index (?after=), every kind. POST: create.
    index: `/${API_VERSION}/sheets`,
    // GET: the whole folder set. POST: create.
    folders: `/${API_VERSION}/sheets/folders`,
    // PATCH {label} / DELETE (sheets inside go loose).
    folder: (id: string) => `/${API_VERSION}/sheets/folders/${id}`,
    // POST multipart {file, label?}: a CSV becomes a sheet.
    import: `/${API_VERSION}/sheets/import`,
    // GET / PATCH {label} / DELETE.
    detail: (id: string) => `/${API_VERSION}/sheets/${id}`,
    // GET: keyset rows in sheet order (?after=<the page's next_cursor, verbatim>&limit=). POST: append rows.
    rows: (id: string) => `/${API_VERSION}/sheets/${id}/rows`,
    // PATCH {data}: a person's cell values on one row, replacing what is
    // there; 200 with the row. DELETE: the row, its cell states and its
    // webhook runs; 204.
    row: (id: string, rowId: string) => `/${API_VERSION}/sheets/${id}/rows/${rowId}`,
    // GET: what an agent cell's newest settled run made of it (answer,
    // confidence level, reason, sources); 404 for a cell no run settled.
    cell: (id: string, rowId: string, key: string) => `/${API_VERSION}/sheets/${id}/rows/${rowId}/cells/${key}`,
    // GET: the push schema (the columns a producer may send). POST {rows, request_id?}
    // with a machine API key: the webhook push; 202, rows land off the bus.
    ingest: (id: string) => `/${API_VERSION}/sheets/${id}/ingest`,
    // POST: append one blank column (no fill attached).
    columns: (id: string) => `/${API_VERSION}/sheets/${id}/columns`,
    // PATCH {keys}: reorder the sheet's columns (the whole order; the
    // server refuses anything that is not a permutation of what it
    // holds).
    columnOrder: (id: string) => `/${API_VERSION}/sheets/${id}/column-order`,
    column: (id: string, key: string) => `/${API_VERSION}/sheets/${id}/columns/${encodeURIComponent(key)}`,
    // POST {config | agent_id}: add an AI column set (no fill); 201 with the list detail.
    aiColumn: (id: string) => `/${API_VERSION}/sheets/${id}/columns/ai`,
    // POST: one sample digest to a destination, sent now; 200 with the delivery.
    columnWebhookTest: (id: string) => `/${API_VERSION}/sheets/${id}/columns/webhook/test`,
    // POST {label, destination_id, wait_keys, payload_keys, interval_seconds}: add a webhook column; 201 with the list detail.
    columnWebhook: (id: string) => `/${API_VERSION}/sheets/${id}/columns/webhook`,
    // POST: the envelope a test of this body would carry, rendered server-side, sent nowhere.
    columnWebhookPreview: (id: string) => `/${API_VERSION}/sheets/${id}/columns/webhook/preview`,
    // GET / PATCH one webhook column's config.
    columnWebhookConfig: (id: string, key: string) => `/${API_VERSION}/sheets/${id}/columns/${key}/webhook`,
    // POST {max_row_count?}: fill a column's rows never attempted (a NEW fill); 201 with the run.
    columnFill: (id: string, key: string) => `/${API_VERSION}/sheets/${id}/columns/${key}/fill`,
    // GET: the agent filling the column, a saved one too. PATCH AgentConfig: edit a
    // column-owned agent (409 agent_saved | agent_outputs_in_use, 400 model_unrunnable).
    columnAgent: (id: string, key: string) => `/${API_VERSION}/sheets/${id}/columns/${key}/agent`,
    // GET: keyset fill runs by -id (?after=), ALL states first-class.
    fills: (id: string) => `/${API_VERSION}/sheets/${id}/fills`,
    // POST: stop a live fill (an already-terminal run no-ops).
    fillCancel: (id: string, runId: string) => `/${API_VERSION}/sheets/${id}/fills/${runId}/cancel`,
  },
} as const;

// IdP endpoints (relative to NEXT_PUBLIC_AUTH_URL; see resolveAuthBase).
export const authRoutes = {
  // POST: mint the IdP session (the web login form posts credentials here).
  login: `/${AUTH_API_VERSION}/auth/login`,
  // POST: create the account + mint the session (the signup form posts here).
  signup: `/${AUTH_API_VERSION}/auth/signup`,
  // GET (a full navigation): start a sign-in through an upstream
  // provider; the IdP does the round trip and resumes `next`. At the
  // IdP's root like its other navigation targets, not under the API
  // version: the matching callback is registered at the providers.
  socialStart: (provider: string) => `/social/${provider}/start`,
} as const;

const SHEET_PREFIX = "/sheets";
const SIGNAL_PREFIX = "/signals";
const SETTINGS_PREFIX = "/settings";

// Next.js frontend paths the browser navigates to programmatically.
export const webRoutes = {
  // Home IS the sheets index: every sheet, a signal's among them.
  home: "/",
  sheets: "/",
  // The detail prefix: nav highlighting matches on it, sheet() builds on it.
  sheetPrefix: SHEET_PREFIX,
  sheet: (id: string) => `${SHEET_PREFIX}/${id}`,
  // The signals a person set up; a signal's id is its sheet's.
  signals: SIGNAL_PREFIX,
  signalNew: `${SIGNAL_PREFIX}/new`,
  // Create a signal of one type: a hosted type's key, or custom.
  signalNewOf: (type: string) => `${SIGNAL_PREFIX}/new/${encodeURIComponent(type)}`,
  signal: (id: string) => `${SIGNAL_PREFIX}/${id}`,
  agents: "/agents",
  agentNew: "/agents/new",
  agent: (id: string) => `/agents/${id}`,
  // The account area: a hub of sections, reached from the user menu.
  settingsPrefix: SETTINGS_PREFIX,
  settings: SETTINGS_PREFIX,
  settingsAccount: `${SETTINGS_PREFIX}/account`,
  settingsWebhooks: `${SETTINGS_PREFIX}/webhooks`,
  settingsWebhook: (id: string) => `${SETTINGS_PREFIX}/webhooks/${id}`,
  settingsApiKeys: `${SETTINGS_PREFIX}/api-keys`,
  login: "/login",
  signup: "/signup",
} as const;

function resolveOrigin(fromEnv: string | undefined, devFallback: string, varName: string): string {
  const trimmed = fromEnv?.replace(/\/$/, "");
  if (trimmed) return trimmed;
  if (process.env.NODE_ENV === "production") {
    throw new Error(`${varName} is required in production. Set it at build time to the service origin.`);
  }
  return devFallback;
}

/** The app backend's IDENTITY: the origin the BROWSER dials. Throws in
 * prod if unset. Every value handed to a browser (a redirect Location,
 * an href, a serialized prop) comes from here. */
export function resolveApiBase(): string {
  return resolveOrigin(process.env.NEXT_PUBLIC_API_URL, "http://localhost:8002", "NEXT_PUBLIC_API_URL");
}

/** TRANSPORT for fetches this PROCESS makes, which is a different fact
 * from the identity above: a container's localhost is itself, so compose
 * supplies API_INTERNAL_URL as the sibling-service route. Server-only and
 * runtime-read; absent, it collapses to the identity, so host runs and
 * hosted deploys configure nothing.
 *
 * Never hand this to a browser: `core:8002` is a compose service name
 * that resolves nowhere outside the network. That is why the two bases
 * are separate functions and the fetch funnel is the only caller (the
 * same split auth_client/idp_urls.py draws server-side). */
function resolveApiInternalBase(): string {
  if (typeof window === "undefined") {
    const internal = process.env.API_INTERNAL_URL?.replace(/\/$/, "");
    if (internal) return internal;
  }
  return resolveApiBase();
}

/** IdP origin (no trailing slash). Throws in prod if unset. No internal
 * twin on purpose: nothing server-side here calls the IdP (the browser
 * navigates to it, and Django owns the server-to-server calls through
 * its own OPENBOWER_AUTH_INTERNAL_URL). */
export function resolveAuthBase(): string {
  return resolveOrigin(process.env.NEXT_PUBLIC_AUTH_URL, "http://localhost:8001", "NEXT_PUBLIC_AUTH_URL");
}

/** Join the app's IDENTITY base with an `apiRoutes` path (absolute URLs
 * pass through). For URLs the browser will follow. */
export function buildApiUrl(path: string): string {
  return path.startsWith("http") ? path : `${resolveApiBase()}${path}`;
}

/** Join the TRANSPORT base with an `apiRoutes` path. For the fetch
 * funnel only (see resolveApiInternalBase). */
export function buildApiFetchUrl(path: string): string {
  return path.startsWith("http") ? path : `${resolveApiInternalBase()}${path}`;
}

/** Join the IdP base with an `authRoutes` path (absolute URLs pass through). */
export function buildAuthUrl(path: string): string {
  return path.startsWith("http") ? path : `${resolveAuthBase()}${path}`;
}

/**
 * Append `?next=<path>` to a web route for carrying the IdP authorize `next`
 * when cross-linking login <-> signup. Returns the path unchanged if `next`
 * is empty.
 */
export function withNext(path: string, next: string | null | undefined): string {
  if (!next) return path;
  const sep = path.includes("?") ? "&" : "?";
  return `${path}${sep}next=${encodeURIComponent(next)}`;
}
