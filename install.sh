#!/usr/bin/env bash
# Install the gitlab-ticket-agent skill and the tka CLI for the current user.
#   ./install.sh            link skill + CLI, create a starter config if none
set -euo pipefail

here="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
skills="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
bin_dir="${TKA_BIN_DIR:-$HOME/.local/bin}"
config="${TKA_CONFIG:-$HOME/.config/gitlab-ticket-agent/config.json}"

command -v glab >/dev/null || { echo "glab is required: https://gitlab.com/gitlab-org/cli" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
command -v git >/dev/null || { echo "git is required" >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "python 3.9 or later is required" >&2; exit 1; }
glab auth status >/dev/null 2>&1 || echo "warning: glab is not logged in (run: glab auth login)" >&2

agents="${CLAUDE_AGENTS_DIR:-$HOME/.claude/agents}"
mkdir -p "$skills" "$bin_dir" "$agents" "$(dirname "$config")"
ln -sfn "$here" "$skills/gitlab-ticket-agent"
ln -sfn "$here/bin/tka" "$bin_dir/tka"
for a in "$here"/agents/*.md; do ln -sfn "$a" "$agents/$(basename "$a")"; done
echo "skill:  $skills/gitlab-ticket-agent -> $here"
echo "cli:    $bin_dir/tka"
echo "agents: $agents/tka-judge.md, $agents/tka-check.md"

if [[ ! -f "$config" ]]; then
  cp "$here/config.example.json" "$config"
  echo "config: wrote $config. Set \"project\" and \"repo_paths\" before the first run."
else
  echo "config: kept existing $config"
fi
case ":$PATH:" in *":$bin_dir:"*) ;; *) echo "note: add $bin_dir to PATH" ;; esac
