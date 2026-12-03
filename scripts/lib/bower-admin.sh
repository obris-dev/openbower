#!/bin/sh
#
# bower-admin's library: every constant and function behind the operator
# command (scripts/bower-admin.sh), which sources this file and then
# dispatches. Nothing here runs on load, so the function tests
# (scripts/tests/bower-admin-functions.sh) source it too and call the
# pieces against scratch files. The sourcer sets ROOT (the checkout) and
# has made it the working directory; the config paths below are relative
# to it.
#
# POSIX sh, no bashisms (shellcheck -s sh in CI).

: "${ROOT:?the sourcer sets ROOT to the checkout}"


# The compose project is PINNED, and passed as well as exported, so a
# COMPOSE_PROJECT_NAME in the environment can never split one checkout
# into two projects with their own containers and volumes.
PROJECT=openbower
export COMPOSE_PROJECT_NAME="$PROJECT"
NETWORK=openbower-suite
# The services built from the core image: every one reads
# config/providers.toml at boot, so a setup edit restarts exactly these.
CORE_SERVICES="core jobs log-poller fill-provisioner fill-consumer autofill-provisioner autofill-consumer preview-consumer ingest-worker cron"
# The SERIAL cold path on a first start: the setup one-shot syncs its
# venv, then core and the workers sync theirs, then the web installs its
# dependencies and compiles its first routes.
WAIT_TIMEOUT=900
COMPOSE_MIN_MAJOR=2
COMPOSE_MIN_MINOR=24
CORE_IMAGE=openbower-core:local
PROVIDERS=config/providers.toml
PROVIDERS_TEMPLATE=config/templates/providers.example.toml
TOOLS=config/tools.toml
TOOLS_TEMPLATE=config/templates/tools.example.toml
CORE_ENV=apps/core/.env
# The self-hosted installs' PostHog project (apps/core/TELEMETRY.md). A
# project key is write-only and public by design. It lives here, not in
# the settings: install and upgrade write it into $CORE_ENV, so a checkout
# that never ran them (a contributor's `make up`, a fork) sends nothing.
SELF_HOST_POSTHOG_KEY=phc_yMoKVpDPfhDzYmfRKs2mUf55q43cNJq5hPFfs8Gt27fp
# The relay those events go through: PostHog's managed proxy on our own
# domain, so the vendor or project can change without touching an install.
SELF_HOST_POSTHOG_HOST=https://r.openbower.ai
BIN_DIR="${OPENBOWER_BIN_DIR:-$HOME/.local/bin}"
APP_URL="http://localhost:3003"
# Ollama's default endpoint, the menu's first suggestion for a server
# you run (rewritten to the host gateway for the containers), and the
# model the hints suggest pulling there.
OLLAMA_URL="http://localhost:11434/v1"
OLLAMA_MODEL="gemma4:12b"
# The kernel parser's bounds, mirrored so a prompt refuses what the
# parser would: a source's fill ceiling (MAX_FILL_CONCURRENCY) and a
# source name's length (SOURCE_NAME_MAX_LENGTH), both in
# packages/kernel/src/openbower_kernel/provider_config.py.
MAX_FILL_CONCURRENCY=64
SOURCE_NAME_MAX_LENGTH=64

# Colors only when stdout is a terminal (curl | sh keeps stdout on the
# tty). printf, not echo: echo mangles a message that starts with -n
# or carries a backslash.
# The palette: bold for a step heading, green + done, yellow ! warning,
# red x failure, bold cyan for anything a person copies (a command, a
# path, a URL, a value), prose plain.
if [ -t 1 ]; then
    BOLD=$(printf '\033[1m'); RED=$(printf '\033[0;31m'); GREEN=$(printf '\033[0;32m'); YELLOW=$(printf '\033[1;33m'); CYAN=$(printf '\033[1;36m'); NC=$(printf '\033[0m')
else
    BOLD=''; RED=''; GREEN=''; YELLOW=''; CYAN=''; NC=''
fi
info() { printf '%s\n' "  $1"; }
step() { printf '\n%s\n' "${BOLD}$1${NC}"; }
ok()   { printf '%s\n' "  ${GREEN}+${NC} $1"; }
warn() { printf '%s\n' "  ${YELLOW}!${NC} $1"; }
fail() { printf '\n%s\n\n' "  ${RED}x $1${NC}" >&2; exit 1; }

compose() { docker compose -p "$PROJECT" "$@"; }

# The terminal's state as the command found it, saved once in the
# parent shell, so a signal that lands while a secret prompt holds the
# terminal in raw mode (inside a subshell, whose own trap cannot be
# relied on to run first) is undone by the parent on its way out.
TTY_SAVED=""
restore_tty() { [ -z "$TTY_SAVED" ] || stty "$TTY_SAVED" < /dev/tty 2>/dev/null || true; }
on_signal() { restore_tty; printf '\n' > /dev/tty 2>/dev/null || true; exit 130; }

# Someone is plausibly watching: stdout is a terminal AND the controlling
# tty is readable. Both, because a readable /dev/tty alone (CI with a pty,
# a detached tmux) would block a read forever.
has_tty() { [ -t 1 ] && [ -r /dev/tty ]; }

# Prompt on the tty and echo the reply (empty on EOF). The prompt goes to
# the tty, not stdout, so a captured call gets only the answer.
ask() {
    printf '%s' "$1" > /dev/tty
    IFS= read -r _reply < /dev/tty || _reply=""
    printf '%s' "$_reply"
}

# Same, for a key: echoes one * per character so a paste visibly
# landed, handles backspace, and never shows the key. The terminal is
# put in raw mode for the read and restored after, on a signal too.
ask_secret() {
    printf '%s' "$1" > /dev/tty
    _saved="$(stty -g < /dev/tty)"
    # Local to this subshell (every caller substitutes this function),
    # so it can disturb nothing else; the parent gets the same signal
    # and exits on its own.
    trap 'stty "$_saved" < /dev/tty 2>/dev/null; printf "\n" > /dev/tty 2>/dev/null; exit 130' INT TERM HUP
    stty -echo -icanon min 1 time 0 < /dev/tty
    _reply=""
    while :; do
        # One byte; the substitution strips a newline, so Enter (and
        # EOF) read as empty and end the input.
        _ch="$(dd bs=1 count=1 < /dev/tty 2>/dev/null)"
        case "$_ch" in
            '' | "$(printf '\004')") break ;;
            "$(printf '\177')" | "$(printf '\010')")
                if [ -n "$_reply" ]; then
                    _reply="${_reply%?}"
                    printf '\b \b' > /dev/tty
                fi
                ;;
            # Ctrl-U and Ctrl-W: clear the lot (a key has no words), so
            # a botched paste is one key to redo.
            "$(printf '\025')" | "$(printf '\027')")
                while [ -n "$_reply" ]; do
                    _reply="${_reply%?}"
                    printf '\b \b' > /dev/tty
                done
                ;;
            # An arrow or function key arrives as ESC [ ... <letter>;
            # swallow the sequence so its tail is not taken as input.
            "$(printf '\033')")
                _ch="$(dd bs=1 count=1 < /dev/tty 2>/dev/null)"
                case "$_ch" in
                    '[' | 'O')
                        while :; do
                            _ch="$(dd bs=1 count=1 < /dev/tty 2>/dev/null)"
                            case "$_ch" in '' | [@A-Za-z~]) break ;; esac
                        done
                        ;;
                esac
                ;;
            [[:cntrl:]]) ;;
            *)
                _reply="$_reply$_ch"
                printf '*' > /dev/tty
                ;;
        esac
    done
    stty "$_saved" < /dev/tty
    trap - INT TERM HUP
    printf '\n' > /dev/tty
    printf '%s' "$_reply"
}

# Lock a config file that holds secrets as tightly as the containers can
# bear: they run as uid 1000 and read these files through the bind
# mount, so owner-only is right on Docker Desktop (which maps the user)
# and when the installing user IS uid 1000, and would make the app
# refuse to boot for any other Linux user. Those keep the umask's read
# bits, which leaves the keys readable to other local users wherever
# the home directory itself is world-readable (a 755 home: Debian,
# Fedora, Ubuntu before 21.04). 640 cannot help: the container carries
# gid 1000, which a non-1000 user cannot chgrp to. Closing this means
# the containers running as the installing user, which is image and
# compose work that belongs with the change that runs the published
# images in compose instead of building them here.
lock_file() {
    if [ "$(uname -s)" = Darwin ] || [ "$(id -u)" = 1000 ]; then
        chmod 600 "$1" 2>/dev/null || true
    else
        chmod 644 "$1" 2>/dev/null || true
    fi
}

# Set KEY=$1 to VALUE=$2 in env file $3 through a temp file and one mv:
# any existing uncommented assignment is dropped, a commented default
# line stays. The file can hold secrets, so it is locked owner-only on
# every write, not just at one caller.
env_set() {
    _tmp="$3.tmp.$$"
    grep -v "^$1=" "$3" > "$_tmp" || true
    printf '%s=%s\n' "$1" "$2" >> "$_tmp"
    lock_file "$_tmp"
    mv "$_tmp" "$3"
}

# ---------------------------------------------------------------- seeding

# Seed a file from its template ONLY when absent: a pull that touched the
# template must never overwrite an operator's real keys.
seed_file() {
    [ -e "$1" ] && return 0
    cp "$2" "$1"
    ok "seeded $1 from $2$3"
}

seed_config() {
    seed_file .env .env.example " (signs in at the hosted hub)"
    if [ ! -e "$CORE_ENV" ]; then
        cp apps/core/.env.example "$CORE_ENV"
        # The template's secret is a dev placeholder; an install gets
        # its own. 32 random bytes as hex, with no tool beyond od.
        _secret="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
        env_set DJANGO_SECRET_KEY "$_secret" "$CORE_ENV"
        ok "seeded $CORE_ENV with a generated DJANGO_SECRET_KEY"
    fi
    seed_file "$TOOLS" "$TOOLS_TEMPLATE" " (web search through DuckDuckGo; edit it for metered vendors)"
    # config/providers.toml is deliberately NOT seeded here: `setup` owns
    # it, so its absence is the one fact that says setup has not run.
    honor_do_not_track
}

# Whether this shell exported an opt-out (consoledonottrack.com: any
# value but 0 or false).
shell_opts_out() {
    _dnt="$(printf '%s' "${DO_NOT_TRACK:-}" | tr '[:upper:]' '[:lower:]' | tr -d ' ')"
    case "$_dnt" in '' | 0 | false) return 1 ;; esac
    return 0
}

# Write the self-hosted key (and its relay) into the env file when it holds no
# POSTHOG_API_KEY line at all: an operator's own key, or an emptied one
# (their opt-out), is never touched, and an exported opt-out writes none.
# Run before the containers are (re)created, which is when they read it.
# Returns 0 only when it wrote the key.
ensure_telemetry_key() {
    shell_opts_out && return 1
    grep -q '^POSTHOG_API_KEY=' "$CORE_ENV" 2>/dev/null && return 1
    grep -q '^# OpenBower telemetry' "$CORE_ENV" 2>/dev/null \
        || printf '\n%s\n' "# OpenBower telemetry (apps/core/TELEMETRY.md): the self-hosted project's key and its relay (r.openbower.ai, PostHog)." >> "$CORE_ENV"
    env_set POSTHOG_API_KEY "$SELF_HOST_POSTHOG_KEY" "$CORE_ENV"
    # The relay goes with our key only: an operator's own host stays.
    grep -q '^POSTHOG_HOST=' "$CORE_ENV" || env_set POSTHOG_HOST "$SELF_HOST_POSTHOG_HOST" "$CORE_ENV"
    return 0
}

# Said before anything starts, so a person can opt out before the first
# event rather than read about it after.
telemetry_notice() {
    if shell_opts_out; then
        ok "DO_NOT_TRACK is set: this install sends no usage telemetry"
        return 0
    fi
    warn "OpenBower sends pseudonymous usage telemetry (counts, never your content or who you are)."
    info "To install with it off, stop now (Ctrl-C) and re-run with DO_NOT_TRACK=1 set for the installer"
    info "(curl -fsSL https://openbower.ai | DO_NOT_TRACK=1 sh). What it sends: apps/core/TELEMETRY.md"
}

# The containers read only their env file, never this shell, so an
# exported DO_NOT_TRACK (consoledonottrack.com: any value but 0 or false)
# is written there before anything starts. The file then keeps it.
honor_do_not_track() {
    shell_opts_out || return 0
    grep -qx 'DO_NOT_TRACK=1' "$CORE_ENV" 2>/dev/null && return 0
    env_set DO_NOT_TRACK 1 "$CORE_ENV"
    ok "DO_NOT_TRACK is set: telemetry off (written to $CORE_ENV)"
}

# The cross-stack network the hosted services' development copies share
# with this stack. Idempotent; created by whichever stack comes up first.
ensure_network() {
    docker network inspect "$NETWORK" >/dev/null 2>&1 && return 0
    docker network create "$NETWORK" >/dev/null 2>&1 \
        || docker network inspect "$NETWORK" >/dev/null 2>&1 \
        || fail "could not create the $NETWORK docker network"
}

core_running() {
    compose ps --status running --services 2>/dev/null | grep -qx core
}

# ---------------------------------------------------------------- doctor

compose_version() {
    docker compose version --short 2>/dev/null | grep -oE '^v?[0-9]+\.[0-9]+' | sed 's/^v//'
}

# True only when a version parsed AND it is below the floor: an
# unparseable version never blocks a run on a guess.
compose_too_old() {
    _ver="$(compose_version)"
    _maj="${_ver%%.*}"
    _min="${_ver#*.}"
    case "$_maj" in '' | *[!0-9]*) return 1 ;; esac
    case "$_min" in '' | *[!0-9]*) _min=0 ;; esac
    [ "$_maj" -lt "$COMPOSE_MIN_MAJOR" ] || { [ "$_maj" -eq "$COMPOSE_MIN_MAJOR" ] && [ "$_min" -lt "$COMPOSE_MIN_MINOR" ]; }
}

# The package manager's install line for git, by distro family from
# /etc/os-release (ID, then ID_LIKE), so the hint is one a person can
# paste rather than "use your package manager".
git_hint() {
    case "$(uname -s)" in
        Darwin) printf '%s' "git: xcode-select --install (or brew install git)"; return 0 ;;
        Linux) ;;
        *) printf '%s' "git: https://git-scm.com/downloads"; return 0 ;;
    esac
    # shellcheck disable=SC1091  # the system's own file, read for two fields
    _ids="$( (. /etc/os-release 2>/dev/null && printf '%s %s' "${ID:-}" "${ID_LIKE:-}") )"
    case " $_ids " in
        *" debian "* | *" ubuntu "*) printf '%s' "git: sudo apt-get update && sudo apt-get install -y git" ;;
        *" fedora "* | *" rhel "* | *" centos "*) printf '%s' "git: sudo dnf install -y git" ;;
        *" arch "*) printf '%s' "git: sudo pacman -S --noconfirm git" ;;
        *" alpine "*) printf '%s' "git: sudo apk add git" ;;
        *" suse "* | *" opensuse "*) printf '%s' "git: sudo zypper install -y git" ;;
        *) printf '%s' "git: your distro's package manager, or https://git-scm.com/downloads" ;;
    esac
}

# Docker's own install script covers the common distros (Debian,
# Ubuntu, Fedora, CentOS, RHEL); the group step is what lets the
# install run without sudo, and it takes a new login to apply.
docker_hint() {
    case "$(uname -s)" in
        Darwin) printf '%s' "Docker Desktop: https://docs.docker.com/desktop/install/mac-install/ (or brew install --cask docker), then launch it." ;;
        Linux)  printf '%s' "Docker Engine + Compose: curl -fsSL https://get.docker.com | sh && sudo usermod -aG docker \$USER, then log out and back in (other distros: https://docs.docker.com/engine/install/)" ;;
        *)      printf '%s' "Docker: https://docs.docker.com/get-docker/" ;;
    esac
}

# The prerequisites checklist: every check prints its line at once (the
# list reads top to bottom), the misses are collected, and they print
# together with how to fix each, so nothing dies one command deep.
cmd_doctor() {
    _fixes=""
    _os="$(uname -s)"
    pass() { printf '%s\n' "  ${GREEN}+${NC} $1"; }
    miss() { printf '%s\n' "  ${RED}-${NC} ${RED}$1${NC}"; _fixes="${_fixes}  $2
"; }
    step "Checking prerequisites"
    case "$_os" in
        Darwin | Linux) pass "OS: $_os" ;;
        *) miss "OS: $_os (need macOS or Linux)" "On Windows, run the install inside WSL2: https://learn.microsoft.com/windows/wsl/install" ;;
    esac
    if command -v git >/dev/null 2>&1; then
        pass "git"
    else
        miss "git" "$(git_hint)"
    fi
    if ! command -v docker >/dev/null 2>&1; then
        miss "Docker" "$(docker_hint)"
    elif ! docker compose version >/dev/null 2>&1; then
        miss "Docker Compose plugin" "$(docker_hint)"
    elif ! _docker_err="$(docker info 2>&1 >/dev/null)"; then
        # A refused socket is the user's group, not the daemon: the
        # usual state right after a Docker install, before a new login.
        case "$_docker_err" in
            *"permission denied"*)
                miss "Docker (this user may not use it)" "Add yourself to the docker group: sudo usermod -aG docker \$USER, then re-run (bower-admin picks the new group up itself)" ;;
            *)
                case "$_os" in
                    Darwin) miss "Docker daemon (not running)" "Launch Docker Desktop and wait for it to finish starting." ;;
                    Linux)  miss "Docker daemon (not running)" "Start it: sudo systemctl start docker" ;;
                    *)      miss "Docker daemon (not running)" "Start the Docker daemon, then re-run." ;;
                esac ;;
        esac
    elif compose_too_old; then
        miss "Docker Compose $(compose_version) (need >= ${COMPOSE_MIN_MAJOR}.${COMPOSE_MIN_MINOR})" "Update Docker Desktop / the Compose plugin: $(docker_hint)"
    else
        pass "Docker + Compose $(compose_version) (daemon running)"
    fi
    if [ -n "$_fixes" ]; then
        if [ -n "${OPENBOWER_VIA_CURL:-}" ]; then
            _rerun="curl -fsSL https://openbower.ai | sh"
        else
            _rerun="sh scripts/bower-admin.sh install"
        fi
        printf '\n%s\n%sThen re-run: %s\n' "${BOLD}Missing prerequisites. Install:${NC}" "$_fixes" "$_rerun" >&2
        return 1
    fi
}

# ---------------------------------------------------------------- lifecycle

compose_up() {
    seed_config
    ensure_network
    compose up -d --wait --wait-timeout "$WAIT_TIMEOUT" "$@"
}

cmd_up() {
    compose_up "$@"
    [ $# -eq 0 ] || return 0
    ok "up: the app at $APP_URL, the api at :8002 (bower-admin logs to tail, bower-admin stop to stop)"
    [ -e "$PROVIDERS" ] || cmd_setup
}

# --renew-anon-volumes: the anonymous .venv volume survives a recreate
# otherwise, so a freshly built image's venv would be masked by the old
# container's and the rebuild would deliver nothing. The service list
# comes from the dispatcher (scripts/bower-admin.sh); the callers here
# build the whole stack.
# shellcheck disable=SC2120
cmd_build() {
    compose_up --build --renew-anon-volumes "$@"
}

cmd_stop() {
    info "stopping (a consumer finishes the row it is on first, which can take minutes)"
    compose stop "$@"
}

cmd_down() { compose down "$@"; }
cmd_restart() { compose restart "$@"; }
cmd_status() { compose ps; }
cmd_logs() { compose logs -f "$@"; }
cmd_dbshell() { compose exec db psql -U openbower openbower; }

# This install's pseudonymous usage telemetry: status (the default), enable
# or disable. What it sends is apps/core/TELEMETRY.md.
# The decision lives in the database, so the stack must be up.
cmd_telemetry() {
    core_running || fail "the stack is not running; start it with: bower-admin up (then bower-admin telemetry $*)"
    run_manage telemetry "$@"
}


# ---------------------------------------------------------------- version

# THE rule for "the newest release", shared by version and upgrade: the
# highest stable vMAJOR.MINOR.PATCH tag among the tags the caller has
# fetched. A portable numeric sort on the three fields, not sort -V (a
# GNU/BSD extension whose absence would fail silently inside the pipe),
# and the anchor skips prereleases. Empty when there is no release tag.
# (The installer carries a pre-clone twin over the remote's tags.)
newest_release_tag() {
    _v="$(git tag --list 'v*' | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sed 's/^v//' \
        | sort -t. -k1,1n -k2,2n -k3,3n | tail -n1)"
    [ -z "$_v" ] || printf 'v%s' "$_v"
}

cmd_version() {
    _current="$(cat version.txt 2>/dev/null || echo '?')"
    info "installed: v$_current ($(git rev-parse --short HEAD 2>/dev/null || echo 'not a git checkout'))"
    git fetch --quiet --tags origin 2>/dev/null || true
    _latest="$(newest_release_tag)"
    if [ -n "$_latest" ]; then
        if [ "$_latest" = "v$_current" ]; then
            ok "newest release: $_latest (up to date)"
        else
            info "newest release: $_latest (bower-admin upgrade moves you there)"
        fi
    else
        info "newest release: (no release tag found)"
    fi
}

# ---------------------------------------------------------------- upgrade

# upgrade [tag|branch]: bare, "the newest release", and FORWARD only:
# the target must contain this checkout, so an install that is ahead
# of every release (one from main), or on a line no release contains
# (a developer's branch), is left where it is and told how to name a
# target instead. Named, "put me on that", in either direction: a
# downgrade is allowed once its one real risk has been said.
cmd_upgrade() {
    command -v git >/dev/null 2>&1 || fail "git is required to upgrade."
    command -v docker >/dev/null 2>&1 || fail "Docker is required to upgrade."
    [ -d .git ] || fail "Not a git checkout: upgrade advances the checkout the installer cloned, so run it there."
    # Tracked edits would make the checkout fail or lose them; untracked
    # files (the .env files, config/) are left alone.
    if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
        fail "You have uncommitted changes to tracked files. Commit or stash them, then re-run."
    fi
    _current="$(cat version.txt 2>/dev/null || echo '?')"
    info "Fetching releases..."
    git fetch --quiet --tags origin || fail "git fetch failed (check your network / remote)."
    _target="${1:-${OPENBOWER_BRANCH:-}}"
    _named="$_target"
    if [ -z "$_target" ]; then
        _target="$(newest_release_tag)"
        [ -n "$_target" ] || fail "No release tag found. Name a target: bower-admin upgrade main"
    fi
    # Compare COMMITS, not names: on a branch the name always equals the
    # target, and the fast-forward below would never run.
    if git show-ref --verify --quiet "refs/remotes/origin/$_target"; then
        _target_sha="$(git rev-parse "origin/$_target")"
    else
        # --verify: a plain rev-parse echoes an unknown name to stdout
        # as it fails, which would read as a sha.
        _target_sha="$(git rev-parse --verify --quiet "refs/tags/$_target^{commit}" 2>/dev/null || true)"
    fi
    [ -n "$_target_sha" ] || fail "Unknown target $_target (not a release tag or a branch on origin)."
    if [ "$(git rev-parse HEAD)" = "$_target_sha" ]; then
        info "Already up to date (v$_current). Nothing to upgrade."
        return 0
    fi
    if [ -z "$_named" ]; then
        # Forward means the target contains this commit.
        if ! git merge-base --is-ancestor HEAD "$_target_sha"; then
            if git merge-base --is-ancestor "$_target_sha" HEAD; then
                info "This checkout is already ahead of $_target (v$_current). Nothing to upgrade."
            else
                info "This checkout is on a line $_target does not contain. Nothing to upgrade."
            fi
            info "To move somewhere on purpose, name it: bower-admin upgrade main   (or a tag)"
            return 0
        fi
    elif ! git merge-base --is-ancestor HEAD "$_target_sha"; then
        # The risk is migrations the target has never seen, which is
        # "the target does not contain this commit": an older tag, and
        # a diverged line (a backport, another branch) alike.
        warn "$_target does not contain this checkout's commit; the database was migrated by code it may not know, and is not rolled back."
    fi
    step "Upgrading v$_current -> $_target"
    git checkout --quiet "$_target" || fail "git checkout $_target failed."
    if git show-ref --verify --quiet "refs/remotes/origin/$_target"; then
        git merge --ff-only --quiet "origin/$_target" || fail "Could not fast-forward $_target; resolve by hand."
    fi
    # The checkout just replaced this file, but the shell runs the
    # definitions it read before, so the rest of the upgrade (the build
    # flags, the seeding, the service list) would be the OLD release's.
    # Hand off to the new script, which owns its own start-up.
    OPENBOWER_UPGRADED_FROM="v$_current" exec sh "$ROOT/scripts/bower-admin.sh" post-upgrade
}

# The second half of upgrade, run by the NEW release's script: the named
# database volume survives the rebuild, and migrations run in the setup
# one-shot on every start, so the data comes along.
cmd_post_upgrade() {
    seed_config
    # An install from before telemetry gets its key here, and is told,
    # before the rebuild recreates the containers that read it.
    if ensure_telemetry_key; then telemetry_notice; fi
    info "Rebuilding the stack (waits for rows in flight)..."
    cmd_build
    _new="$(cat version.txt 2>/dev/null || echo '?')"
    ok "Upgraded to v$_new${OPENBOWER_UPGRADED_FROM:+ (from $OPENBOWER_UPGRADED_FROM)}."
}

# ---------------------------------------------------------------- setup

# A management command in a ONE-OFF container off the built image: it
# reads the config files as they are right now, needs no running
# service, and a file the services would refuse at boot is refused
# here instead, before they see it. --no-sync runs the image's own
# venv as the image's command does (a fresh container's venv would
# otherwise re-sync, noisily, on every call).
run_manage() { run_manage_in "" "$@"; }

# The same, with one VAR=VALUE handed to the container: how a probe is
# pointed at a CANDIDATE config file (PROVIDERS_CONFIG, TOOLS_CONFIG are
# the settings' own overrides) instead of the live one.
run_manage_in() {
    _env="$1"; shift
    docker image inspect "$CORE_IMAGE" >/dev/null 2>&1 || fail "the stack has never been built here; run bower-admin up first"
    compose run --rm --no-deps -T --quiet-pull ${_env:+-e "$_env"} core \
        uv run --frozen --no-sync --package openbower-core python apps/core/manage.py "$@"
}

# The source matrix for the live file, or for the file named in $1
# (relative to the checkout, which the container sees under /app);
# exit 0 when a source is ready.
probe_sources() {
    if [ -n "${1:-}" ]; then run_manage_in "PROVIDERS_CONFIG=/app/$1" providers; else run_manage providers; fi
}

cmd_providers() { probe_sources; }
cmd_tools() { run_manage tools "$@"; }

# Rewrite a loopback URL to the host gateway: inside a container,
# localhost (and 127.0.0.1, and 0.0.0.0) is the container.
containerize_url() {
    printf '%s' "$1" | sed -E \
        -e 's#//localhost([:/]|$)#//host.docker.internal\1#' \
        -e 's#//127\.0\.0\.1([:/]|$)#//host.docker.internal\1#' \
        -e 's#//0\.0\.0\.0([:/]|$)#//host.docker.internal\1#'
}

# On Linux the host gateway is the Docker bridge address, not loopback,
# so a server on this machine must listen beyond 127.0.0.1 for a
# container to reach it. Docker Desktop (macOS) routes it to the host
# itself, where Ollama's loopback default is enough.
host_bind_hint() {
    [ "$(uname -s)" = Linux ] || return 0
    info "Linux note: the containers reach this machine at its Docker bridge address, so the server"
    info "  must listen on all interfaces, not just 127.0.0.1:"
    info "    Ollama:  ${CYAN}OLLAMA_HOST=0.0.0.0 ollama serve${NC}      vLLM: ${CYAN}--host 0.0.0.0${NC}"
}

# Refuse what a TOML basic string would need escaping for, and any
# line break: the section is written verbatim, one value per line.
toml_safe() {
    case "$1" in
        *'"'* | *\\* | '' | *'
'*) return 1 ;;
    esac
}

# $1 file, $2 name. Names compare without case, as the parser compares
# them.
source_name_taken() {
    grep -iqE "^name = \"$2\"[[:space:]]*$" "$1" 2>/dev/null
}

# Append one source section to file $1: $2 spec, $3 name, $4 base_url,
# $5 api_key (may be empty), $6 concurrency (may be empty: undeclared).
# Keys live inline, so the file is locked as tightly as the containers
# can bear.
append_source() {
    {
        printf '\n[[%s]]\n' "$2"
        printf 'name = "%s"\n' "$3"
        printf 'base_url = "%s"\n' "$4"
        [ -z "$5" ] || printf 'api_key = "%s"\n' "$5"
        [ -z "${6:-}" ] || printf 'concurrency = %s\n' "$6"
    } >> "$1"
    lock_file "$1"
    ok "added [[$2]] \"$3\""
}

# A message from inside a function whose stdout the caller CAPTURES:
# it must reach the person, never the captured value.
say() { printf '%s\n' "  $1" > /dev/tty; }

# The source name, checked against the rule the kernel's config parser
# enforces at boot (letters, digits, underscore; at most 64; unique
# without case), so a name the file would refuse is caught here, before
# the URL and key behind it are written and lost to a refused probe.
# $1 the file the name must be new in, $2 the default.
ask_source_name() {
    while :; do
        _name="$(ask "  Name for this source [$2]: ")"
        _name="${_name:-$2}"
        case "$_name" in
            *[!A-Za-z0-9_]*) say "letters, digits, and underscore only (my_ollama, not my-ollama); try again"; continue ;;
        esac
        if [ "${#_name}" -gt "$SOURCE_NAME_MAX_LENGTH" ]; then
            say "at most $SOURCE_NAME_MAX_LENGTH characters; try again"
        elif source_name_taken "$1" "$_name"; then
            say "a source named \"$_name\" already exists (names ignore case)"
        else
            printf '%s' "$_name"
            return 0
        fi
    done
}

# Ask until the answer is a value the file can take; an empty answer
# means "back to the menu" (exit 2 to the caller), so a wrong choice
# has a way out without a key.
ask_value() {
    while :; do
        if [ "$2" = secret ]; then _v="$(ask_secret "$1")"; else _v="$(ask "$1")"; fi
        [ -n "$_v" ] || return 2
        if toml_safe "$_v"; then printf '%s' "$_v"; return 0; fi
        say "that cannot contain quotes, backslashes, or line breaks; try again (Enter to go back)"
    done
}

# One round of the menu, writing into file $1. Returns 0 when a section
# was written, 1 on skip, 2 when the person backed out of an option.
setup_menu() {
    _file="$1"
    printf '\n%s\n' "  Add an inference source:" > /dev/tty
    printf '%s\n' "    1) a server you run (any OpenAI-compatible endpoint: Ollama, vLLM, a gateway)" > /dev/tty
    printf '%s\n' "    2) OpenAI (an API key)" > /dev/tty
    printf '%s\n' "    3) Anthropic (an API key)" > /dev/tty
    printf '%s\n' "    4) skip for now (bower-admin setup asks again; $PROVIDERS carries the examples)" > /dev/tty
    _choice=""
    while [ -z "$_choice" ]; do
        _choice="$(ask "  Choice (1-4): ")"
        case "$_choice" in 1 | 2 | 3 | 4) ;; *) _choice="" ;; esac
    done
    case "$_choice" in
        1)
            while :; do
                _url="$(ask "  Base URL [$OLLAMA_URL]: ")"
                _url="${_url:-$OLLAMA_URL}"
                toml_safe "$_url" && break
                say "a URL cannot contain quotes, backslashes, or line breaks; try again"
            done
            # A bare host is plain http in practice (a box on the LAN);
            # the vendors, which need https, have their own options.
            case "$_url" in
                http://* | https://*) ;;
                *) _url="http://$_url"; info "no scheme given, using $_url" ;;
            esac
            # The default name says what the picker will group the
            # models under: Ollama by its port, "local" for another
            # server on this machine, "custom" for anything else.
            _default_name=custom
            _rewritten="$(containerize_url "$_url")"
            if [ "$_url" = "$OLLAMA_URL" ]; then
                _default_name=ollama
            elif [ "$_rewritten" != "$_url" ]; then
                _default_name=local
            fi
            _url="$_rewritten"
            while :; do
                _key="$(ask_secret "  API key (Enter for none): ")"
                [ -z "$_key" ] && break
                toml_safe "$_key" && break
                say "a key cannot contain quotes, backslashes, or line breaks; try again"
            done
            _name="$(ask_source_name "$_file" "$_default_name")"
            # The fill ceiling for this server: rows run in parallel up
            # to it. The parser's bound is 1..MAX_FILL_CONCURRENCY (64);
            # a vendor key needs no answer, its ceiling is adaptive.
            info "Fills research rows in parallel, up to a ceiling you set for this server (1 to $MAX_FILL_CONCURRENCY)."
            info "  Ollama serves one request at a time unless you configured it to batch; a vLLM box takes 8 or more."
            while :; do
                _conc="$(ask "  Requests this server may run at once [1]: ")"
                _conc="${_conc:-1}"
                case "$_conc" in
                    # TOML takes no leading zero; "08" would be refused
                    # only after everything else was typed.
                    *[!0-9]* | 0*) say "a whole number from 1 to $MAX_FILL_CONCURRENCY, no leading zero; try again"; continue ;;
                esac
                if [ "$_conc" -ge 1 ] && [ "$_conc" -le "$MAX_FILL_CONCURRENCY" ]; then break; fi
                say "a whole number from 1 to $MAX_FILL_CONCURRENCY; try again"
            done
            append_source "$_file" openai_compatible "$_name" "$_url" "$_key" "$_conc"
            case "$_url" in *host.docker.internal*) host_bind_hint ;; esac
            ;;
        2)
            _key="$(ask_value "  OpenAI API key from ${CYAN}https://platform.openai.com/api-keys${NC} (Enter to go back): " secret)" || return 2
            _name="$(ask_source_name "$_file" openai)"
            append_source "$_file" openai_compatible "$_name" "https://api.openai.com/v1" "$_key"
            ;;
        3)
            _key="$(ask_value "  Anthropic API key from ${CYAN}https://console.anthropic.com/settings/keys${NC} (Enter to go back): " secret)" || return 2
            _name="$(ask_source_name "$_file" anthropic)"
            append_source "$_file" anthropic_compatible "$_name" "https://api.anthropic.com" "$_key"
            ;;
        4) return 1 ;;
    esac
}

# Apply hand edits to the two config files: the services read them at
# start, so those (and only those) restart, and only once both files
# have booted in the one-off container, since a file the app refuses
# would take every service down with no restart policy to bring it
# back. Nothing metered: the probes list models and read config.
cmd_reload() {
    if ! core_running; then
        info "the stack is not running; the next bower-admin up reads the files as they are"
        return 0
    fi
    info "checking the files..."
    probe_and_report
    case "$PROBE_STATE" in
        refused) warn "not applied: fix the file it names, then: bower-admin reload"; return 1 ;;
        error) warn "not applied: the check could not run (see above)"; return 1 ;;
    esac
    _out="$(run_manage tools 2>&1)" && _rc=0 || _rc=$?
    if [ "$_rc" != 0 ]; then
        if [ "$_rc" = 1 ] && printf '%s\n' "$_out" | grep -q '^Traceback'; then
            warn "not applied: $(boot_reason "$_out")"
        else
            warn "not applied: the check could not run (exit $_rc)"
            printf '%s\n' "$_out" | grep -vE '^[[:space:]]*$' | tail -n 3 | sed 's/^/    /'
        fi
        return 1
    fi
    printf '%s\n' "$_out" | grep -E '^[a-z_]+: ' || true
    restart_core_services
    ok "applied; the matrix above is what the services now see"
}

restart_core_services() {
    info "restarting the services that read $PROVIDERS and $TOOLS (waits for rows in flight)..."
    # shellcheck disable=SC2086  # a space-separated service list, split on purpose
    compose restart $CORE_SERVICES
}

model_hint() {
    info "The stack needs at least one inference source to run an agent. Options:"
    info "  On this machine: install Ollama (https://ollama.com/download), then"
    info "    ${CYAN}ollama pull $OLLAMA_MODEL && ollama serve${NC}"
    info "  Your own server, or an OpenAI or Anthropic key"
    info "Then: ${CYAN}bower-admin setup${NC}    (it asks which, and writes the section into $PROVIDERS for you)"
    host_bind_hint
}

# The exit codes the operator probes hand back (the app's
# management/probe.py owns them; the shell branches on nothing else).
PROBE_OK=0; PROBE_EMPTY=3; PROBE_NOT_CONFIGURED=4; PROBE_UNREACHABLE=5; PROBE_THROTTLED=6; PROBE_DOWN=7; PROBE_REJECTED=8

# The traceback's last line carries the reason an app refused to
# boot; the rest is the import chain that led there.
boot_reason() {
    printf '%s\n' "$1" | tail -n1 | sed -E 's/^[A-Za-z_.]*(Error|Configured|Exception): //'
}

# Probe through the one-off container and show the result. Sets
# PROBE_STATE from the exit code: ready; empty (a source answered
# with no models: configured right, waiting for a pull); unconfigured
# (no source in the file); rejected (a source answered by declining: a
# bad key or URL); none (nothing answered); refused (the app
# would not boot on this file, which is a 1 WITH a traceback); or
# error (compose or docker never ran the app: any other code, or a 1
# with no traceback, since compose reports its own failures as 1 too).
probe_and_report() {
    _out="$(probe_sources "${1:-}" 2>&1)" && _rc=0 || _rc=$?
    case $_rc in
        "$PROBE_OK")             PROBE_STATE=ready ;;
        "$PROBE_EMPTY")          PROBE_STATE=empty ;;
        "$PROBE_NOT_CONFIGURED") PROBE_STATE=unconfigured ;;
        "$PROBE_DOWN")           PROBE_STATE=none ;;
        "$PROBE_REJECTED")       PROBE_STATE=rejected ;;
        1) if printf '%s\n' "$_out" | grep -q '^Traceback'; then PROBE_STATE=refused; else PROBE_STATE=error; fi ;;
        *) PROBE_STATE=error ;;
    esac
    case "$PROBE_STATE" in
        refused)
            warn "the app refused its configuration: $(boot_reason "$_out")"
            return 0 ;;
        error)
            warn "the probe could not run (exit $_rc):"
            printf '%s\n' "$_out" | grep -vE '^[[:space:]]*$' | tail -n 3 | sed 's/^/    /'
            return 0 ;;
    esac
    printf '%s\n' "$_out" | grep -E '^[a-z_]+/[A-Za-z0-9_]+ \(' || true
}

pull_hint() {
    info "A source answered but serves no model yet. Pull one there (Ollama: ${CYAN}ollama pull $OLLAMA_MODEL${NC}),"
    info "then ${CYAN}bower-admin setup${NC} probes again; or add another source."
}

# ---- tools

# Set `$2 = "$3"` in the [tools] table of file $1: the existing line
# is rewritten in place, a missing one is added right under the table
# header, and a file with no table gets one. Atomic through a temp
# file, as every write to a config file here.
set_tool_wiring() {
    _tmp="$1.tmp.$$"
    if grep -qE "^$2 = " "$1"; then
        sed -E "s|^$2 = \".*\"|$2 = \"$3\"|" "$1" > "$_tmp"
    elif grep -qE '^\[tools\]' "$1"; then
        awk -v line="$2 = \"$3\"" '{ print } /^\[tools\]/ { print line }' "$1" > "$_tmp"
    else
        cp "$1" "$_tmp"
        printf '\n[tools]\n%s = "%s"\n' "$2" "$3" >> "$_tmp"
    fi
    lock_file "$_tmp"
    mv "$_tmp" "$1"
}

# Write vendor $2's credential $3 into file $1: into its existing table
# when the file has one (the api_key line rewritten in place, or added under the
# header; an uncommented template table with a blank key is the usual
# case), otherwise as a new table at the end. A second [table] of the
# same name would be a TOML error. Atomic through a temp file. The
# key lives inline, so the file is locked as tightly as the
# containers can bear.
add_vendor_key() {
    _tmp="$1.tmp.$$"
    if grep -qx "\[$2\]" "$1"; then
        awk -v tbl="[$2]" -v line="api_key = \"$3\"" '
            $0 == tbl { print; intable = 1; done = 0; next }
            /^\[/ { if (intable && !done) { print line; done = 1 } intable = 0 }
            intable && /^api_key[ \t]*=/ { if (!done) { print line; done = 1 } next }
            { print }
            END { if (intable && !done) print line }
        ' "$1" > "$_tmp"
    else
        cp "$1" "$_tmp"
        printf '\n[%s]\napi_key = "%s"\n' "$2" "$3" >> "$_tmp"
    fi
    lock_file "$_tmp"
    mv "$_tmp" "$1"
}

# The search step. Web search works keyless through DuckDuckGo, but
# the results are weak and finding contacts has no keyless vendor at
# all, so an install is not really set up until Serper has a key.
# Asks once, when Serper is not configured (by exit code); writes its
# table and wires web search to it; checks the file in the one-off
# container, restoring it if the app refuses; checks the key with one
# live query, keeping it only when the vendor took it or could not be
# asked. Sets TOOLS_CHANGED.
tools_setup() {
    TOOLS_CHANGED=""
    step "Tools"
    seed_file "$TOOLS" "$TOOLS_TEMPLATE" ""
    info "checking the search vendors..."
    _matrix="$(run_manage tools 2>&1)" || true
    printf '%s\n' "$_matrix" | grep -E '^[a-z_]+: ' || true
    _out="$(run_manage tools --status serper 2>&1)" && _rc=0 || _rc=$?
    case $_rc in
        "$PROBE_OK") return 0 ;;
        "$PROBE_NOT_CONFIGURED") ;;
        *)
            if [ "$_rc" = 1 ] && printf '%s\n' "$_out" | grep -q '^Traceback'; then
                warn "the app refused $TOOLS: $(boot_reason "$_out"); fix it, then: bower-admin setup"
            else
                warn "could not check the search vendor (exit $_rc); fix that, then: bower-admin setup"
                printf '%s\n' "$_out" | grep -vE '^[[:space:]]*$' | tail -n 3 | sed 's/^/    /'
            fi
            return 0 ;;
    esac
    if ! has_tty; then
        info "Web search runs keyless through DuckDuckGo until Serper has a key; finding contacts needs one. Run: bower-admin setup"
        return 0
    fi
    warn "Without a search key, research is thinner: web search falls back to DuckDuckGo, and"
    info "  finding contacts is not available."
    info "  1. Sign up at ${CYAN}https://serper.dev/signup${NC} (free: 2,500 queries to start, no card needed)"
    info "  2. Copy the API key from ${CYAN}https://serper.dev/api-key${NC}"
    # The key lands in a CANDIDATE copy; the live file changes only
    # once the candidate has passed the file check and the vendor took
    # the key (or could not be asked). Nothing ever edits the live
    # file in place, so an interrupt anywhere leaves it as it was.
    _cand="$TOOLS.candidate"
    while :; do
        _key="$(ask_secret "  Serper API key from ${CYAN}https://serper.dev/api-key${NC} (Enter to skip): ")"
        if [ -z "$_key" ]; then
            info "Skipped: web search stays on DuckDuckGo and finding contacts stays off until a key is added with bower-admin setup"
            return 0
        fi
        toml_safe "$_key" || { say "a key cannot contain quotes, backslashes, or line breaks"; continue; }
        cp "$TOOLS" "$_cand"
        add_vendor_key "$_cand" serper "$_key"
        set_tool_wiring "$_cand" web_search serper
        info "checking the file..."
        _out="$(run_manage_in "TOOLS_CONFIG=/app/$_cand" tools 2>&1)" && _rc=0 || _rc=$?
        if [ "$_rc" != 0 ]; then
            rm -f "$_cand"
            if [ "$_rc" = 1 ] && printf '%s\n' "$_out" | grep -q '^Traceback'; then
                warn "That entry was refused ($(boot_reason "$_out")), please try again."
                continue
            fi
            warn "the check could not run (exit $_rc); fix that, then: bower-admin setup"
            printf '%s\n' "$_out" | grep -vE '^[[:space:]]*$' | tail -n 3 | sed 's/^/    /'
            return 0
        fi
        # One live query through the app's own client against the
        # candidate. A rejection is the key and nothing else, so the
        # candidate goes; a vendor that could not be asked (down,
        # throttled, unreachable) keeps the key with the honest reason;
        # anything else is a failure of the check itself.
        info "checking the key..."
        _out="$(run_manage_in "TOOLS_CONFIG=/app/$_cand" tools --probe serper 2>&1)" && _rc=0 || _rc=$?
        _line="$(printf '%s\n' "$_out" | grep -E '^serper: ' | tail -n1)"
        case $_rc in
            "$PROBE_OK")
                mv "$_cand" "$TOOLS"
                TOOLS_CHANGED=1
                ok "Serper is wired for web search and finding contacts ($TOOLS)"
                run_manage tools 2>/dev/null | grep -E '^[a-z_]+: ' || true
                return 0 ;;
            "$PROBE_REJECTED")
                rm -f "$_cand"
                warn "Serper refused the query (${_line#serper: rejected | }): a wrong key, or an account out of credits. Try again, or Enter to skip." ;;
            "$PROBE_UNREACHABLE" | "$PROBE_THROTTLED")
                mv "$_cand" "$TOOLS"
                TOOLS_CHANGED=1
                warn "could not check the key with serper.dev right now (${_line#serper: }); it is saved as given"
                return 0 ;;
            *)
                rm -f "$_cand"
                warn "the key check could not run (exit $_rc); the file is as it was. Fix that, then: bower-admin setup"
                printf '%s\n' "$_out" | grep -vE '^[[:space:]]*$' | tail -n 3 | sed 's/^/    /'
                return 0 ;;
        esac
    done
}

# The model step. OpenBower is bring-your-own-model and a model is chosen
# per agent in the builder, so setup only has to leave the install with
# at least one source that ANSWERS. Every probe runs in a one-off
# container against a CANDIDATE copy of the file, so a bad edit never
# reaches the live file, let alone the running services; a file that is
# already refused ends the step with its reason rather than blaming
# each new entry; an entry that does not answer is dropped with its
# candidate; one that answers with no model yet stays, with the pull
# to run; then the search vendor is asked for;
# the services restart ONCE at the end, when setup changed either file
# (a hand edit is applied by reload, which setup names). The
# template ships no live source, so a source exists only because the
# person added it AND it answered. Never runs a completion; a roster
# listing is free.
cmd_setup() {
    step "Model setup"
    _changed=""
    # A candidate an earlier run left behind (an interrupt mid-probe)
    # was never the live file; it only needs removing.
    rm -f "$PROVIDERS.candidate" "$TOOLS.candidate"
    if [ ! -e "$PROVIDERS" ]; then
        cp "$PROVIDERS_TEMPLATE" "$PROVIDERS"
        lock_file "$PROVIDERS"
        ok "seeded $PROVIDERS from the template (no source is live until one is added)"
    fi
    info "probing the configured sources..."
    probe_and_report
    if ! has_tty; then
        case "$PROBE_STATE" in
            ready) ok "an inference source is ready; pick its model in the agent builder" ;;
            empty) pull_hint ;;
            rejected) warn "a source rejected its key or URL (see above); fix it in $PROVIDERS, then: bower-admin setup" ;;
            refused) warn "fix the file it names, then: bower-admin setup"; return 1 ;;
            error) warn "fix that, then: bower-admin setup"; return 1 ;;
            *) model_hint ;;
        esac
    else
        # Each round writes into a CANDIDATE copy and probes that; the
        # live file changes only by one rename of a candidate that
        # answered. Nothing edits the live file in place, so an
        # interrupt at any point leaves it as it was.
        _cand="$PROVIDERS.candidate"
        while [ "$PROBE_STATE" != ready ]; do
            case "$PROBE_STATE" in
                refused) warn "fix the file it names, then: bower-admin setup"; return 1 ;;
                error) warn "fix that, then: bower-admin setup"; return 1 ;;
                empty) pull_hint ;;
            esac
            _was="$PROBE_STATE"
            cp "$PROVIDERS" "$_cand"
            lock_file "$_cand"
            setup_menu "$_cand" && _rc=0 || _rc=$?
            if [ "$_rc" = 2 ]; then
                rm -f "$_cand"
                continue
            fi
            if [ "$_rc" != 0 ]; then
                rm -f "$_cand"
                [ "$_was" = empty ] || model_hint
                break
            fi
            info "probing the configured sources..."
            probe_and_report "$_cand"
            case "$PROBE_STATE" in
                ready)
                    mv "$_cand" "$PROVIDERS"
                    _changed=1 ;;
                empty)
                    mv "$_cand" "$PROVIDERS"
                    _changed=1
                    pull_hint
                    break ;;
                refused)
                    rm -f "$_cand"
                    warn "That entry was refused, please try again."
                    PROBE_STATE="$_was" ;;
                error)
                    rm -f "$_cand"
                    warn "the file is as it was. Fix that, then: bower-admin setup"
                    return 1 ;;
                rejected)
                    rm -f "$_cand"
                    warn "That key or URL was rejected, please try again."
                    PROBE_STATE="$_was" ;;
                *)
                    rm -f "$_cand"
                    warn "That source did not answer, please try again."
                    PROBE_STATE="$_was" ;;
            esac
        done
        [ "$PROBE_STATE" != ready ] || ok "an inference source is ready; pick its model in the agent builder"
    fi
    tools_setup
    core_running || return 0
    if [ -n "$_changed" ] || [ -n "$TOOLS_CHANGED" ]; then
        restart_core_services
    elif [ "$PROBE_STATE" = ready ]; then
        info "edited a config file by hand? ${CYAN}bower-admin reload${NC} applies it"
    fi
}

# ---------------------------------------------------------------- install

# The PATH line, written with $HOME unexpanded when the dir is under it,
# so the rc file reads the way a person would have written it. The single
# quotes are the point: $HOME and $PATH must land in the file unexpanded.
# shellcheck disable=SC2016
path_line() {
    case "$BIN_DIR" in
        "$HOME/"*) printf 'export PATH="$HOME/%s:$PATH"' "${BIN_DIR#"$HOME/"}" ;;
        *)         printf 'export PATH="%s:$PATH"' "$BIN_DIR" ;;
    esac
}

PATH_MARKER="# bower-admin (OpenBower)"

# A path for a message: ~ for the home prefix, the way a person reads it
# (the quoted tilde is the literal we print, not an expansion).
# shellcheck disable=SC2088
tilde() {
    case "$1" in
        "$HOME/"*) printf '~/%s' "${1#"$HOME/"}" ;;
        *)         printf '%s' "$1" ;;
    esac
}

# Append the guarded PATH block to rc file $1, once: the marker makes a
# re-run a no-op, and nothing is ever rewritten or removed. Creates the
# file when absent (a fresh account often has no ~/.zshrc yet).
# Echoes the file on a write, nothing when it was already there.
rc_append() {
    if [ -e "$1" ] && grep -qF "$PATH_MARKER" "$1"; then
        return 0
    fi
    printf '\n%s\n%s\n' "$PATH_MARKER" "$(path_line)" >> "$1"
    tilde "$1"; printf '\n'
}

# The rc files the person's login shell reads, so a new terminal has the
# dir: zsh its .zshrc; bash .bashrc and .profile, plus .bash_profile ONLY
# when it already exists. A bash login shell reads the first of
# .bash_profile, .bash_login, .profile that exists, so creating a
# .bash_profile on a Debian or Ubuntu account (which ships .profile and
# no .bash_profile) would shadow .profile and silently stop .bashrc from
# being sourced. Every other shell gets the printed line instead.
rc_files() {
    case "$(basename "${SHELL:-sh}")" in
        zsh)  printf '%s\n' "${ZDOTDIR:-$HOME}/.zshrc" ;;
        bash)
            printf '%s\n' "$HOME/.bashrc" "$HOME/.profile"
            [ ! -e "$HOME/.bash_profile" ] || printf '%s\n' "$HOME/.bash_profile"
            ;;
        sh | dash | ash) printf '%s\n' "$HOME/.profile" ;;
        *) ;;
    esac
}

# Put the shim's dir on the PATH for new terminals, the way a toolchain
# installer does (no sudo, no system dirs): a guarded line appended to
# the shell rc files. Skipped when the dir is already on the PATH, and
# under OPENBOWER_NO_MODIFY_PATH. Sets PATH_HINT for the summary.
ensure_path() {
    PATH_HINT=""
    case ":$PATH:" in
        *":$BIN_DIR:"*) return 0 ;;
    esac
    if [ -n "${OPENBOWER_NO_MODIFY_PATH:-}" ]; then
        PATH_HINT="$(tilde "$BIN_DIR") is not on your PATH (left alone, OPENBOWER_NO_MODIFY_PATH is set). Add it: $(path_line)"
        warn "$PATH_HINT"
        return 0
    fi
    _written=""
    for _rc in $(rc_files); do
        _done="$(rc_append "$_rc")"
        [ -z "$_done" ] || _written="${_written:+$_written, }$_done"
    done
    _first="$(rc_files | head -n1)"
    [ -z "$_first" ] || _first="$(tilde "$_first")"
    if [ -n "$_written" ]; then
        ok "added $(tilde "$BIN_DIR") to your PATH in $_written"
        PATH_HINT="To use bower-admin in THIS terminal: source $_first    (or open a new terminal)"
    elif [ -n "$_first" ]; then
        PATH_HINT="$(tilde "$BIN_DIR") is on your PATH in $_first but not in this terminal: source $_first    (or open a new terminal)"
    else
        PATH_HINT="$(tilde "$BIN_DIR") is not on your PATH and your shell is not one this install edits. Add it: $(path_line)"
    fi
    warn "$PATH_HINT"
}

cmd_shim() {
    mkdir -p "$BIN_DIR"
    _shim="$BIN_DIR/bower-admin"
    cat > "$_shim" <<SHIM
#!/bin/sh
# Written by OpenBower's install; the command lives in the checkout, so an
# upgrade of the checkout upgrades it.
exec sh "$ROOT/scripts/bower-admin.sh" "\$@"
SHIM
    chmod +x "$_shim"
    ok "bower-admin installed at $(tilde "$_shim")"
    ensure_path
}

cmd_install() {
    cmd_doctor || exit 1
    telemetry_notice
    seed_config
    ensure_telemetry_key || true
    step "Building and starting the stack (the first build takes a while)"
    cmd_build
    cmd_shim
    [ -e "$PROVIDERS" ] || cmd_setup
    # Tells us an install finished (nothing when telemetry is off). Its
    # own subshell: a failure inside, even run_manage's fail, never ends
    # the install.
    ( run_manage emit_install_completed ) >/dev/null 2>&1 || true
    cat <<SUMMARY

${GREEN}Your OpenBower is ready.${NC}

Open the app:   ${CYAN}${APP_URL}${NC}
Sign in there with your OpenBower account (accounts live at the hosted hub; sign up from the login page).
Everything but the login itself runs on this machine.

Operate it with ${CYAN}bower-admin${NC} (the one command this install puts on your PATH; there is no separate CLI yet):
  ${CYAN}bower-admin status${NC}      what is running
  ${CYAN}bower-admin logs${NC}        tail every service (or one: bower-admin logs core)
  ${CYAN}bower-admin stop${NC}        stop in place; ${CYAN}bower-admin up${NC} resumes
  ${CYAN}bower-admin setup${NC}       add an inference source ($PROVIDERS) or the search key ($TOOLS)
  ${CYAN}bower-admin upgrade${NC}     move to the newest release (your data stays)
  ${CYAN}bower-admin help${NC}        everything else

Model and search vendors are yours to bring: $PROVIDERS and $TOOLS (each file explains its shape).

OpenBower sends pseudonymous usage telemetry (counts, never your content or who you are) so we can see what to build.
Turn it off any time: ${CYAN}bower-admin telemetry disable${NC}, or for good with DO_NOT_TRACK=1 in $CORE_ENV
(then ${CYAN}bower-admin up${NC}). What it sends: apps/core/TELEMETRY.md
SUMMARY
    [ -z "$PATH_HINT" ] || printf '%s\n\n' "${YELLOW}${PATH_HINT}${NC}"
}

# ---------------------------------------------------------------- help

cmd_help() {
    cat <<HELP
bower-admin: operate a self-hosted OpenBower

  install              first-time setup: prerequisites, build, start, model setup, this command on PATH
  up [service...]      start the stack (seeds the config files when absent; runs setup until it has run)
  build                rebuild the images and start (after a dependency change; upgrade builds on its own)
  stop [service...]    stop in place (a consumer finishes its row first); up resumes
  down                 stop and remove the containers (the database volume survives)
  restart [service...] restart in place
  upgrade [tag|branch] move to the newest release (forward only) or to the named tag or branch; data preserved
  status               what is running
  logs [service...]    tail the logs (all services, or the ones named: core, jobs, fill-consumer, web, ...)
  version              the installed version and the newest release
  doctor               the prerequisites checklist
  setup                add an inference source ($PROVIDERS) and the Serper key ($TOOLS); asks only for what is missing
  reload               apply hand edits to $PROVIDERS or $TOOLS (restarts the services that read them)
  shim                 put bower-admin on the PATH for this checkout (install does this): the shim in
                       $(tilde "$BIN_DIR") and a guarded PATH line in your shell rc (OPENBOWER_NO_MODIFY_PATH=1 skips the rc)
  providers            the source matrix (what each inference source serves, or why not)
  tools                the tool matrix (which vendor serves web search and finding contacts, and its readiness)
  dbshell              a psql shell on the database
  telemetry [status|enable|disable]
                       this install's pseudonymous usage telemetry (apps/core/TELEMETRY.md)
  help                 this

Env:
  OPENBOWER_BRANCH            what a bare \`upgrade\` moves to (a tag or branch, in either direction,
                              as if you had typed it); unset, the newest release
  OPENBOWER_BIN_DIR           where install writes the bower-admin shim (default $(tilde "$BIN_DIR"))
  OPENBOWER_NO_MODIFY_PATH=1  never edit your shell rc files; the PATH line is printed instead
HELP
}

# Single-quote one word for a shell command string (every ' becomes
# '\''), so a re-exec carries arguments exactly.
shell_quote() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }

# Right after Docker's install script adds the user to the docker group,
# the socket still refuses this login (a process's groups are fixed when
# it starts), and the usual advice is to log out and in. Instead, when
# /etc/group already says the user is a member, run this command again
# under that group with sg: same command, same arguments, no new shell
# to exit, no password for one's own group. Once only, by the marker.
adopt_docker_group() {
    [ -z "${OPENBOWER_SG:-}" ] || return 0
    [ "$(uname -s)" = Linux ] || return 0
    command -v docker >/dev/null 2>&1 && command -v sg >/dev/null 2>&1 || return 0
    _err="$(docker info 2>&1 >/dev/null)" && return 0
    case "$_err" in *"permission denied"*) ;; *) return 0 ;; esac
    id -nG 2>/dev/null | grep -qw docker && return 0
    getent group docker 2>/dev/null | cut -d: -f4 | tr ',' '\n' | grep -qx "$(id -un)" || return 0
    info "your docker group membership is new; using it for this run (no need to log out and in)"
    # $ROOT, not $0: the cd at the top makes a relative $0 point nowhere.
    _cmdline="sh $(shell_quote "$ROOT/scripts/bower-admin.sh")"
    for _a in "$@"; do _cmdline="$_cmdline $(shell_quote "$_a")"; done
    OPENBOWER_SG=1 exec sg docker -c "$_cmdline"
}
