"use client";

import { useState } from "react";
import { FlaskConical, X } from "lucide-react";
import { Button, Input, Label, LocalTime, Spinner, TIME_FORMAT, useToast } from "@bower/ui";
import {
  fetchSheetRows,
  TEST_KEY_MAX_LENGTH,
  TEST_ROW_MAX_KEYS,
  TEST_VALUE_MAX_LENGTH,
  type AgentOutput,
  type CellRunResult,
  type SheetSummary,
} from "@bower/api";

import { ensureOk } from "@/lib/ensure-ok";
import { cellCheckbox } from "../../../_components/cell-checkbox";
import { cellHref, cellLinkIsExternal } from "../../../_components/cell-link";
import { cellMoment } from "../../../_components/cell-moment";
import { CompactSelect } from "../../../_components/compact-select";
import { sheetsTruncatedNote } from "../../../_components/agent-config/copy";
import { outputKey } from "../../../_components/agent-config";
import { AGENT_TOOLS } from "../../../_components/agent-config/tools-meta";

/** One search's diagnosis line: what it returned or why it did not,
 * how many tries the seam made, the provider that served it, and which
 * tool asked (a reader must be able to tell whose call refused). */
function describeSearch(search: NonNullable<CellRunResult["tool_calls"]>[number]): string {
  // An unknown tool renders its own wire key, never a guessed label.
  const tool = search.tool === "find_contacts" ? "contacts" : search.tool === "web_search" ? "web" : search.tool;
  const via = search.provider ? ` via ${search.provider}` : "";
  if (search.status === "open") {
    // The discard is the degraded-provider tell: served results the
    // tool refused as off-scope, distinct from an honest dry query.
    const dropped = search.discarded > 0 ? `, ${search.discarded} off-scope discarded` : "";
    return `${search.hits} hits${dropped} (${tool}${via})`;
  }
  if (search.status === "rate_limited") return `rate limited after ${search.attempts} tries (${tool}${via})`;
  if (search.status === "unreachable") return `unreachable (${tool}${via})`;
  if (search.status === "not_configured") return `not set up (${tool})`;
  // The sheet's unknown-code policy, restated: a raw server code is
  // not user copy.
  return `reported a problem this page can't name (${tool}${via})`;
}

/** The test preview's INPUTS AND RESULTS: hand-fed values for the
 * prompt's {{tokens}}, every one removable (removal strips the token,
 * the chip-toggle semantics), the cells a run would write, the
 * searches with each query's diagnosis, and the evidence the model
 * saw. The tokens are the ONLY inputs: every tool derives its context
 * from the rendered prompt (use-time interpretation; no magic row
 * keys). The Test ACTION lives in the pinned footer with the other
 * primary verbs. */
export function TestPreview({
  inputKeys,
  sheets,
  sheetsLoading = false,
  sheetsTruncated = false,
  testRow,
  onTestRow,
  result,
  busy,
  stale,
  sourceSheetId,
  onSourceSheet,
  onRemoveKey,
  toolsOn,
  outputs,
  supportFollowup,
}: {
  inputKeys: string[];
  sheets: SheetSummary[];
  sheetsLoading?: boolean;
  sheetsTruncated?: boolean;
  testRow: Record<string, string>;
  onTestRow: (next: Record<string, string>) => void;
  result: CellRunResult | null;
  busy: boolean;
  // The heartbeat-quiet warning while a run is still live: a WARNING
  // fact, never presented as failure (the loop ends on terminal
  // status; quiet may just mean queued).
  stale: boolean;
  sourceSheetId: string;
  onSourceSheet: (id: string) => void;
  onRemoveKey: (key: string) => void;
  toolsOn: boolean;
  outputs: AgentOutput[];
  supportFollowup?: string;
}) {
  const toast = useToast();
  const [borrowing, setBorrowing] = useState(false);

  async function fillFromSheet() {
    if (!sourceSheetId || borrowing) return;
    setBorrowing(true);
    const res = await fetchSheetRows(sourceSheetId, { limit: 1 });
    setBorrowing(false);
    if (!ensureOk(res, toast)) return;
    const first = res.data.items[0];
    if (!first) {
      toast.error("That sheet has no rows to borrow.");
      return;
    }
    // Only the RENDERED inputs: copying every column would stash
    // invisible values that outlive their fields. The contract types
    // row values as strings; no re-coercion.
    const next = { ...testRow };
    for (const key of inputKeys) {
      const value = first.data[key];
      // Clamped at the preview bound so the FIELD shows exactly what a
      // test will run: a borrowed sheet cell can be far wider than
      // the wire's row bound, and sending it whole would refuse the
      // whole test.
      if (value !== undefined) next[key] = value.slice(0, TEST_VALUE_MAX_LENGTH);
    }
    onTestRow(next);
  }

  const sourceSheet = sheets.find((l) => l.id === sourceSheetId) ?? null;
  // Normalized once: a localStorage DRAFT can hold a result from before
  // this field existed, so absence must degrade, never crash.
  const searches = result?.tool_calls ?? [];
  const failedSearches = searches.filter((s) => s.status && s.status !== "open").length;
  const rateLimited = searches.filter((s) => s.status === "rate_limited").length;
  // The run's own tool statuses answer what zero searches cannot: a
  // door that never opened issues no query, so only this map can say
  // WHICH story an empty run is.
  const notConfigured = AGENT_TOOLS.filter((t) => result?.tools?.[t.key] === "not_configured").map((t) => t.label);
  const totalHits = searches.reduce((acc, s) => acc + s.hits, 0);
  const totalDiscarded = searches.reduce((acc, s) => acc + (s.discarded ?? 0), 0);
  const emptyCells = result !== null && Object.keys(result.cells ?? {}).length === 0;
  // Rendering follows the DECLARED type through the SAME cell-link
  // module the sheet renders with: a value must not link here and sit
  // flat there (or vice versa).
  const typeByKey = new Map(outputs.map((o) => [outputKey(o), o.type]));

  return (
    <div className="space-y-3 rounded-lg border border-hairline p-4">
      <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-faint">
        <FlaskConical aria-hidden className="h-3.5 w-3.5" />
        Test on one row
      </p>
      {inputKeys.length === 0 ? (
        <p className="text-xs text-muted">
          Reference a column in the prompt (type {"{{domain}}"}) to feed test values.
        </p>
      ) : (
        <>
          {inputKeys.some((key) => key.length > TEST_KEY_MAX_LENGTH) && (
            // Judged on ALL inputs (an over-long variable is
            // unrunnable whether or not it is filled yet); the payload
            // drops what the server would refuse, and silence would
            // leave an undiagnosed blank variable.
            <p className="text-xs text-warning">
              Variables over {TEST_KEY_MAX_LENGTH} characters render blank in a test; shorten them in the prompt.
            </p>
          )}
          {inputKeys.filter((key) => key.length <= TEST_KEY_MAX_LENGTH && (testRow[key] ?? "") !== "").length >
            TEST_ROW_MAX_KEYS && (
            // Judged on FILLED inputs (the payload carries only
            // those, in prompt order); the rest render blank, so
            // silence here would be an undiagnosed blank variable.
            <p className="text-xs text-warning">
              Only the first {TEST_ROW_MAX_KEYS} filled inputs run in a test (in prompt order); the rest render
              blank.
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <CompactSelect
              value={sourceSheetId}
              onChange={(e) => onSourceSheet(e.target.value)}
              disabled={sheetsLoading}
              aria-label="Borrow test values from sheet"
            >
              <option value="">{sheetsLoading ? "Loading sheets…" : "Borrow values from…"}</option>
              {sheets.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.label}
                </option>
              ))}
            </CompactSelect>
            {sourceSheet && (
              <Button type="button" variant="ghost" size="sm" loading={borrowing} onClick={() => void fillFromSheet()}>
                Fill from its first row
              </Button>
            )}
            {sheetsTruncated && <span className="text-xs text-faint">{sheetsTruncatedNote(sheets.length)}</span>}
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {inputKeys.map((key) => (
              <div key={key}>
                <div className="flex items-center justify-between">
                  <Label htmlFor={`test-${key}`}>{key}</Label>
                  <button
                    type="button"
                    onClick={() => onRemoveKey(key)}
                    aria-label={`Remove ${key} from the prompt and the test`}
                    className="rounded p-0.5 text-faint hover:text-danger"
                  >
                    <X aria-hidden className="h-3.5 w-3.5" />
                  </button>
                </div>
                <Input
                  id={`test-${key}`}
                  value={testRow[key] ?? ""}
                  // The server REFUSES past the bound (never
                  // truncates); the input carrying it keeps the
                  // refusal unreachable from here.
                  maxLength={TEST_VALUE_MAX_LENGTH}
                  onChange={(e) => onTestRow({ ...testRow, [key]: e.target.value })}
                />
              </div>
            ))}
          </div>
        </>
      )}
      {busy && (
        <div>
          <span className="flex items-center gap-2 text-xs text-muted">
            <Spinner className="h-3.5 w-3.5" />
            searching and thinking…
          </span>
          {stale && (
            <p className="mt-0.5 text-xs text-warning">
              Still running | no word from the worker in a while. It may be queued behind other work.
            </p>
          )}
        </div>
      )}
      {result !== null && !busy && (
        <div className="rounded-lg bg-wash px-3 py-2 text-sm">
          {Object.keys(result.cells ?? {}).length > 0 ? (
            <div className="divide-y divide-hairline">
              {Object.entries(result.cells ?? {}).map(([key, value]) => {
                const type = typeByKey.get(key) ?? "text";
                const href = cellHref(type, value);
                const moment = cellMoment(type, value);
                const checkbox = cellCheckbox(type, value);
                return (
                  <div
                    key={key}
                    className="flex flex-col gap-0.5 py-1.5 first:pt-0 last:pb-0 sm:flex-row sm:items-baseline sm:gap-2"
                  >
                    <span className="min-w-0 truncate font-mono text-xs leading-6 text-faint sm:shrink-0">{key}</span>
                    {href ? (
                      <a
                        href={href}
                        {...(cellLinkIsExternal(type) ? { target: "_blank", rel: "noreferrer" } : {})}
                        className="min-w-0 truncate text-signal hover:underline"
                      >
                        {value}
                      </a>
                    ) : moment ? (
                      <LocalTime
                        iso={moment}
                        format={TIME_FORMAT.STAMP}
                        className="min-w-0 font-medium text-foreground"
                        title={moment}
                      />
                    ) : (
                      <span
                        className="line-clamp-3 min-w-0 font-medium text-foreground [overflow-wrap:anywhere]"
                        title={value}
                      >
                        {checkbox ?? value}
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <span className="text-muted">
              Empty: no evidence found or no confident answer (the cells would stay blank).
            </span>
          )}
          {/* A broken provider must not read as a bad agent: failures
              get strong guidance, an all-empty pass a soft one. */}
          {emptyCells && toolsOn && searches.length === 0 && (
            notConfigured.length > 0 ? (
              <p className="mt-2 text-xs text-warning">
                Not set up on this deployment: {notConfigured.join(" | ")} (see Tools). The model could not search.
              </p>
            ) : (
              <p className="mt-2 text-xs text-warning">
                No searches ran: the model never used its tools (try a more capable model), or search isn&rsquo;t set
                up on this deployment (see Tools).
              </p>
            )
          )}
          {emptyCells && rateLimited > 0 && (
            // A rate limit is retried, same query, before it counts
            // as failed; one exhausting its retries closes the door.
            // The park prediction holds only when the run BLANKED: a
            // run that still answered lands its cells in a fill and
            // carries the degraded mark instead, so this renders
            // beside empty cells alone.
            <p className="mt-2 text-xs text-warning">
              {rateLimited} of {searches.length} searches were rate-limited even after retrying. In a fill, this row
              would retry later instead of answering; {searches.some((s) => s.provider === "duckduckgo" && s.status === "rate_limited") ? "A metered search vendor (a deployment setting) gives dedicated throughput." : "if it keeps happening, the search provider's limits are the place to look."}
            </p>
          )}
          {failedSearches > rateLimited && (
            <p className="mt-2 text-xs text-warning">
              {failedSearches - rateLimited} of {searches.length} searches failed: the search provider errored
              (timeout, outage, bad credentials, or a drained vendor balance)
              {/* The follow-up clause renders only when the fact
                  arrived; a hedged fallback would re-ship exactly
                  what this field ends. */}
              {supportFollowup ? `; if it keeps happening, ${supportFollowup}.` : "."}
            </p>
          )}
          {totalDiscarded > 0 && (
            // The degraded-provider tell: the provider SERVED, but
            // off-scope (a demanded site: relaxed away), so what the
            // model saw is thinner than the call count suggests. This
            // notice owns the story whenever discards exist; the
            // returned-nothing hint below yields to it.
            <p className="mt-2 text-xs text-warning">
              The search provider may be serving degraded results: {totalDiscarded} result
              {totalDiscarded === 1 ? " was" : "s were"} off-scope and discarded before the model saw{" "}
              {totalDiscarded === 1 ? "it" : "them"}. Expect thin evidence until it recovers.
            </p>
          )}
          {emptyCells && failedSearches === 0 && searches.length > 0 && totalHits === 0 && totalDiscarded === 0 && (
            <p className="mt-2 text-xs text-muted">
              Every search returned nothing. If queries that match on Google keep returning nothing here, the free
              search provider may be rate-limiting; a metered vendor (a deployment setting) gives
              dedicated throughput.
            </p>
          )}
          {searches.length > 0 && (
            <details className="mt-2 border-t border-hairline pt-2">
              <summary className="cursor-pointer text-xs text-faint hover:text-foreground">
                Searches ({searches.length})
              </summary>
              <ul className="mt-1.5 space-y-1">
                {searches.map((search, index) => (
                  <li key={index} className="truncate text-xs text-muted" title={search.query}>
                    {describeSearch(search)} | {search.query}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {(result.evidence ?? []).length > 0 && (
            <details className="mt-2 border-t border-hairline pt-2">
              <summary className="cursor-pointer text-xs text-faint hover:text-foreground">
                Evidence the model saw ({(result.evidence ?? []).length})
              </summary>
              <ul className="mt-1.5 space-y-1">
                {(result.evidence ?? []).map((line, index) => (
                  <li key={index} className="truncate text-xs text-muted" title={line}>
                    {line}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </div>
  );
}
