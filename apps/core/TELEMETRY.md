# Telemetry

A self-hosted OpenBower sends **pseudonymous, opt-out** usage telemetry. This
page is the whole of it: why, exactly what is sent, what never is, and
how to turn it off.

## Why

OpenBower is open source and runs on your machine, so without this we
cannot tell whether anyone finishes an install, keeps it running, or
which parts they use. A small pseudonymous signal is how we decide what to
build next. That is its only purpose.

## The promises

- **On by default, off in one command.** `bower-admin telemetry disable`,
  `DO_NOT_TRACK=1`, or an empty `POSTHOG_API_KEY` (see below). Off sends
  nothing, including no record that you turned it off.
- **Pseudonymous.** The install is a random id minted on first run. A
  person is a keyed hash of their account id, made with a secret that
  never leaves your install, so neither we nor the analytics vendor can
  turn it back into an account, even though we run the sign-in service.
  No email, no name. The ids are stable, so one install's events (and
  one person's on it) can be told apart and followed over time, never
  tied to who you are. Everything is sent by your server, never your
  browser.
- **Where, roughly.** Your server's IP reaches PostHog like any request
  does, and PostHog derives roughly where the install runs from it
  (country, region, city and the like). That is the server's location,
  often a cloud region, never your users'.
- **Never your content.** No cell values, prompts, column or sheet
  names, URLs, model names or source names. Counts, kinds and the
  version only.
- **Never in your way.** Every send is best-effort; a failure cannot
  touch an install, a fill or a request.

## What is sent

Every event carries `version`, `deployment` (`self_hosted`) and
`instance_id`, and creates no person profile. The PostHog library adds
its own to every event as well: `$lib` and `$lib_version` (the library),
`$python_runtime` and `$python_version`, and `$os` and `$os_version`
(the container's, so Linux and its kernel release).

| Event | When | Properties |
|---|---|---|
| `install_completed` | the first time `bower-admin install` finishes (a re-run sends nothing) | (none) |
| `instance_heartbeat` | once a day | below |
| `telemetry_enabled` | turned back on after being off | (none) |

The daily heartbeat reports the last full UTC day, once, shortly after
midnight UTC (a day the install was not running is skipped):

- `day` (the date it reports), and the container's `os` and `arch` (Linux
  under Docker on any host; `arch` tells an Apple-silicon or ARM machine from
  an Intel one)
- that day: `rows_added`, `cells_by_state` (cells first recorded that
  day: filled, unverified, no_evidence...), `runs_by_status`,
  `webhooks_by_status`

```json
{
  "event": "instance_heartbeat",
  "distinct_id": "3f0c...-random-uuid",
  "properties": {
    "version": "0.0.17", "deployment": "self_hosted", "instance_id": "3f0c...",
    "day": "2026-12-02", "os": "Linux", "arch": "x86_64",
    "rows_added": 40,
    "cells_by_state": {"filled": 112, "unverified": 6, "no_evidence": 9},
    "runs_by_status": {"done": 41},
    "webhooks_by_status": {"ok": 38}
  }
}
```

### What people do

A few actions are sent by the server once they succeed, whichever way
they came in (`via`: `app` for the browser, `api` for an API key):

| Event | Properties |
|---|---|
| `sheet_created` | `origin` (`manual`, `csv`: made in the app or by API, or imported from a CSV) |
| `column_added` | `kind` (`plain`, `ai`, `webhook`); `type` for a plain column; for an AI column, `agent` (`own` prompt or a `saved` agent) and `provider` (the protocol its model speaks) |
| `fill_started` | `scoped` (a row count was named) |
| `agent_created` | `provider` (the protocol its model speaks) |
| `signal_created` | `type` (the signal type) |

The person is a keyed hash of their account id, made with this
install's secret, so the same person reads as the same id here and as
nothing anywhere else. Each action carries the `instance_id` and creates
no person profile.

The app in your browser sends nothing to us. If you set your own
`NEXT_PUBLIC_POSTHOG_KEY` when building the web, it records pageviews to
your own PostHog project instead.

## Turning it off

- `bower-admin telemetry disable` (and `enable`, `status`), with the stack running
- `DO_NOT_TRACK=1` ([the convention](https://consoledonottrack.com/)): exported in your shell before
  `bower-admin install` or `bower-admin up`, which write it into `apps/core/.env`, or set there yourself
- an empty `POSTHOG_API_KEY=` in `apps/core/.env`: install and upgrade never overwrite a key line,
  yours or empty. Removing the line is not an opt-out: it means "the default", and the next
  install or upgrade writes the key back.

The containers read `apps/core/.env` when they start, so after editing it run
`bower-admin up` (a restart does not re-read it). To send to your own PostHog
instead, set `POSTHOG_API_KEY` (and `POSTHOG_HOST`) there.

## Where it goes

A PostHog project in the US region, through our relay, `r.openbower.ai`
(PostHog's managed proxy on our domain). `bower-admin install` (and
`upgrade`, for an install from before telemetry) writes the key and the
relay into `apps/core/.env` as `POSTHOG_API_KEY` and `POSTHOG_HOST`; nothing ships in the code, so a
checkout that never ran them sends nothing. The key is public and
write-only: it can send events, never read them.
