# Telemetry

A self-hosted OpenBower sends **anonymous, opt-out** usage telemetry. This
page is the whole of it: why, exactly what is sent, what never is, and
how to turn it off.

## Why

OpenBower is open source and runs on your machine, so without this we
cannot tell whether anyone finishes an install, keeps it running, or
which parts they use. A small anonymous signal is how we decide what to
build next. That is its only purpose.

## The promises

- **On by default, off in one command.** `bower-admin telemetry disable`,
  `DO_NOT_TRACK=1`, or an empty `POSTHOG_API_KEY` (see below). Off sends
  nothing, including no record that you turned it off.
- **Anonymous.** The install is a random id minted on first run. A
  person is a keyed hash of their account id, made with a secret that
  never leaves your install, so neither we nor the analytics vendor can
  turn it back into an account, even though we run the sign-in service.
  No email, no name. IP geolocation is off.
- **Never your content.** No cell values, prompts, column or sheet
  names, URLs, model names or source names. Counts, kinds and the
  version only.
- **Never in your way.** Every send is best-effort; a failure cannot
  touch an install, a fill or a request.

## What is sent

Every event carries `version`, `deployment` (`self_hosted`) and
`instance_id`, and creates no person profile.

| Event | When | Properties |
|---|---|---|
| `install_completed` | `bower-admin install` finished | (none) |
| `instance_heartbeat` | once a day | below |
| `telemetry_enabled` | turned back on after being off | (none) |

The daily heartbeat:

- the machine: `os`, `arch`
- what the install holds: `accounts`, `sheets`, `rows`,
  `columns_by_kind` (plain, ai, webhook), `agents_by_custody` (saved,
  per_column), `agents_by_provider` (the protocol their model speaks)
- the last 24 hours: `rows_added_24h`, `cells_by_state_24h` (filled,
  unverified, no_evidence...), `runs_by_status_24h`,
  `webhooks_by_status_24h`

```json
{
  "event": "instance_heartbeat",
  "distinct_id": "3f0c...-random-uuid",
  "properties": {
    "version": "0.0.17", "deployment": "self_hosted", "instance_id": "3f0c...",
    "os": "Linux", "arch": "x86_64",
    "accounts": 1, "sheets": 4, "rows": 312,
    "columns_by_kind": {"plain": 9, "ai": 5, "webhook": 1},
    "agents_by_custody": {"saved": 2, "per_column": 3},
    "agents_by_provider": {"openai_compatible": 5},
    "rows_added_24h": 40,
    "cells_by_state_24h": {"filled": 112, "unverified": 6, "no_evidence": 9},
    "runs_by_status_24h": {"done": 41},
    "webhooks_by_status_24h": {"ok": 38}
  }
}
```

### In the app

While telemetry is on, the app in your browser sends pageviews and a few
named actions (`sheet_created`, `column_added`, `fill_started`) with
kinds only, as the same anonymous person id the server would use and
with the `instance_id`. Text on the page is masked and URLs keep no
query. The app asks this install's API whether to send at all, so off
here is off there too.

## Turning it off

- `bower-admin telemetry disable` (and `enable`, `status`)
- `DO_NOT_TRACK=1` in `apps/core/.env` ([the convention](https://consoledonottrack.com/))
- an empty `POSTHOG_API_KEY=` in `apps/core/.env`

To send to your own PostHog instead, set `POSTHOG_API_KEY` (and
`POSTHOG_HOST`) there.

## Where it goes

A PostHog project in the US region. The key in the code is a public,
write-only key: it can send events, never read them.
