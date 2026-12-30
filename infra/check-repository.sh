#!/usr/bin/env bash
# Run from the repository root. Inspect Git's index, including force-added files.
set -euo pipefail

ignored=$(git ls-files --cached --ignored --exclude-per-directory=.gitignore)
if [[ -n "$ignored" ]]; then
  printf 'Tracked files conflict with repository ignore rules. Review git ls-files -ci --exclude-per-directory=.gitignore.\n' >&2
  exit 1
fi

# Check only the owner's identities, leaving other contributors' choices alone.
# Never print actual addresses to the build log.
if ! git log --format='%an%x09%ae%n%cn%x09%ce' HEAD |
  awk -F '\t' '($1 == "Szczepan Grela" || $1 == "SzczepanGrela") &&
      $2 !~ /@users[.]noreply[.]github[.]com$/ { private_email = 1 }
      END { exit private_email }'; then
  printf 'Use the GitHub noreply address for the project owner. Check author and committer metadata.\n' >&2
  exit 1
fi
