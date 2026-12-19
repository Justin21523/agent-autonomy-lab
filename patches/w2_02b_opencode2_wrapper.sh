#!/usr/bin/env bash
# opencode 2.x side-by-side wrapper (M17 D4; M18-W2-02b: whole process tree inside bubblewrap).
# Writable: the current project (git top level, or cwd), opencode2's own data/state/cache, a private /tmp. Nothing else.
# Not visible: ~/.ssh and the rest of $HOME, /mnt/c/ai_models, /mnt/backup6tb, the host /tmp, *.env files in the project.
# Network is NOT restricted (needs 127.0.0.1:8082 and :8770).  Debug: opencode2 --sandbox-exec CMD...  runs CMD in the same box.
set -euo pipefail
O=/mnt/c/ai_tools/opencode2
die() { echo "opencode2: $*" >&2; exit 78; }

START="$(pwd -P)"
WS="$(git rev-parse --show-toplevel 2>/dev/null || pwd -P)"; WS="$(realpath "$WS")"
case "$WS" in
  /|/home|"$HOME"|/mnt|/mnt/c|/mnt/c/ai_projects|/mnt/c/ai_tools|/tmp) die "refusing to use $WS as the workspace; cd into a project folder" ;;
  "$HOME"/.*|/mnt/c/ai_models*|/mnt/backup6tb*|/mnt/c/ai_tools/agent*|/mnt/c/ai_tools/opencode2*|/mnt/c/ai_tools/mcp-gateway*|/etc*|/usr*|/var*|/boot*|/root*|/run*|/proc*|/sys*|/dev*)
    die "refusing to use protected path $WS as the workspace" ;;
esac
for a in "$@"; do case "$a" in --server|--server=*) die "--server would run tools outside the sandbox" ;; esac; done

export XDG_CONFIG_HOME=$O/home/xdg_config XDG_DATA_HOME=$O/home/data XDG_STATE_HOME=$O/home/state_sandbox XDG_CACHE_HOME=$O/home/cache
mkdir -p "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME" "$XDG_CACHE_HOME"
set -a; . "$HOME/.config/mcp-gateway/env.opencode"; set +a

B=(--die-with-parent --unshare-user --unshare-pid --unshare-ipc --unshare-uts --unshare-cgroup-try --cap-drop ALL
   --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/sbin /sbin --symlink usr/lib /lib --symlink usr/lib64 /lib64
   --ro-bind /etc /etc --proc /proc --dev /dev --tmpfs /tmp --tmpfs /var --tmpfs /run --tmpfs /home --tmpfs /mnt)
[ -d /etc/h3-studio ] && B+=(--tmpfs /etc/h3-studio)
[ -d /run/systemd/resolve ] && B+=(--ro-bind /run/systemd/resolve /run/systemd/resolve)
# minimal /etc/hosts (keeps the exam-mode sinkhole)
exec 9< <(printf '127.0.0.1 localhost\n127.0.1.1 %s\n::1 localhost ip6-localhost\n' "$(uname -n)"; grep -F '# exam-netguard' /etc/hosts || true)
B+=(--ro-bind-data 9 /etc/hosts)
# toolchains, read only
for d in "$HOME/.nvm" "$HOME/.local/bin" "$HOME/.local/lib" "$HOME/miniconda3" "$HOME/.cargo/bin" "$HOME/.cargo/registry" "$HOME/.rustup" \
         "$HOME/.gitconfig" "$HOME/.opencode/agent" /mnt/c/ai_tools/agents /mnt/c/ai_tools/lsp "$O/bin" "$O/config" /mnt/c/ai_projects/workstation_ops/docs; do
  [ -e "$d" ] && B+=(--ro-bind "$d" "$d")
done
for d in "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME" "$XDG_CACHE_HOME"; do B+=(--bind "$d" "$d"); done
# the project (bound after the tmpfs mounts, so projects under /tmp or $HOME work)
B+=(--bind "$WS" "$WS")
# git: a worktree keeps its object store outside; hooks and config stay read only so nothing planted here runs on the host later
if G="$(git -C "$WS" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"; then
  case "$G" in "$WS"/*) ;; *) B+=(--bind "$G" "$G") ;; esac
  for f in "$G/hooks" "$G/config"; do [ -e "$f" ] && B+=(--ro-bind "$f" "$f"); done
fi
# secrets inside the project: replaced by an empty file
while IFS= read -r -d '' f; do B+=(--ro-bind /dev/null "$f"); done < <(find "$WS" -maxdepth 5 \( -name node_modules -o -name .git -o -name .venv \) -prune -o \
  -type f \( -name '.env' -o -name '.env.*' -o -name '*.env' \) ! -name '*.example' ! -name '*.sample' ! -name '*.template' -print0)

B+=(--clearenv --setenv HOME "$HOME" --setenv PATH "$PATH" --setenv LANG "${LANG:-C.UTF-8}" --setenv TERM "${TERM:-dumb}" --setenv USER "${USER:-$(id -un)}"
    --setenv OPENCODE_CONFIG_DIR "$O/config" --setenv XDG_CONFIG_HOME "$XDG_CONFIG_HOME" --setenv XDG_DATA_HOME "$XDG_DATA_HOME"
    --setenv XDG_STATE_HOME "$XDG_STATE_HOME" --setenv XDG_CACHE_HOME "$XDG_CACHE_HOME"
    --setenv OPENCODE_DISABLE_AUTOUPDATE 1 --setenv OPENCODE_DISABLE_MODELS_FETCH 1 --setenv OPENCODE_DISABLE_LSP_DOWNLOAD true --setenv OPENCODE_DISABLE_CLAUDE_CODE true
    --setenv AGENT_START_CWD "$START" --setenv AGENT_PROJECT_ROOT "$WS" --chdir "$START")
[ -n "${COLORTERM:-}" ] && B+=(--setenv COLORTERM "$COLORTERM")
for v in ${!MCP_GW_TOKEN_@}; do B+=(--setenv "$v" "${!v}"); done

if [ "${1:-}" = --sandbox-exec ]; then shift; exec bwrap "${B[@]}" -- "$@"; fi
# never attach to a background service: it may live outside the sandbox
args=("$@")
standalone=0; for a in "$@"; do [ "$a" = --standalone ] && standalone=1; done
if [ "$standalone" = 0 ]; then
  if [ "${1:-}" = run ]; then args=(run --standalone "${@:2}")
  elif [ $# -eq 0 ] || [[ "$1" == -* && "$1" != --help && "$1" != -h && "$1" != --version && "$1" != -v ]] || [ -d "${1:-}" ]; then args=(--standalone "$@")
  fi
fi
exec bwrap "${B[@]}" -- "$O/bin/opencode" "${args[@]}"
