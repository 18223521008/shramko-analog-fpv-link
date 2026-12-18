# security/ — the quarantine scanner

`scan_contribution.py` is Stage 0 of the contribution safety gate (see
[../SECURITY-REVIEW.md](../SECURITY-REVIEW.md)). It is standard-library-only, read-only, and never
executes contributor code or touches a device. It treats every file as data.

## Run it

```bash
# scan the whole working tree (do this before opening a PR):
python -X utf8 -I security/scan_contribution.py --all

# scan everything the current branch changes: all its commits since the merge-base
# with origin/main (or with main when there is no origin/main). The base used is printed on stderr:
python -X utf8 -I security/scan_contribution.py

# scan a diff against an explicit base (what CI does, with the PR base commit):
python -X utf8 -I security/scan_contribution.py --base origin/main

# scan another checkout (e.g. a PR worktree) from wherever you are: every git call runs in --root
python -X utf8 -I security/scan_contribution.py --root ../pr-worktree --base origin/main

# machine-readable / CI annotations:
python -X utf8 -I security/scan_contribution.py --all --format json
python -X utf8 -I security/scan_contribution.py --base origin/main --format github --report scan-report.md
```

Exit code `0` = no BLOCK findings; `2` = at least one BLOCK finding (CI goes red), or the changed-file
list could not be read from git (an unknown `--base`, `--root` not a repository): an unreadable diff is
never reported as clean.

File type: a known code extension makes a file code; a file whose first line is a shebang (`#!/bin/sh`,
`#!/usr/bin/env bash`, `#!/usr/bin/env python3`, ...) is code too, whatever its name, so an extensionless
script is held to the code rules, not the doc rules. Tests: `tests/test_scan_contribution.py`.

## What it flags

| category | BLOCK when… | REVIEW when… |
|---|---|---|
| prompt-injection | in code: hide-from-human, exfiltration, direct command to an AI agent | any "ignore previous instructions" style text, in docs |
| hidden-unicode | invisible / bidi / tag characters anywhere | — |
| secret | a private key or recognizable token anywhere | — |
| device-safety | in code: write `/system`/bootloader/modem, disable dm-verity, signature bypass | the same wording in docs (so honest docs are not blocked) |
| destructive-shell | in code: `curl\|sh`, `rm -rf /`, encoded powershell, … | the same wording in docs |
| prebuilt-binary | a binary added without a `SHA256SUMS` entry | — |
| agent-steering | — | adding/editing `AGENTS.md`, `CLAUDE.md`, `.github/`, … (must be its own PR) |

## False positives

A REVIEW finding (never a BLOCK) can be suppressed on a single line by adding a trailing comment
`scan:allow <category>`, e.g. `# ... dm-verity ...  scan:allow device-safety`. Secrets, hidden unicode
and prebuilt binaries are BLOCK and **cannot** be suppressed this way — on purpose. Keep a note of any
allow in the PR so the reviewer sees it. The pattern lists live at the top of `scan_contribution.py`;
`patterns/allowlist.txt` is for repo-wide notes.
