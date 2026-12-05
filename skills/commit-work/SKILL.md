---
name: commit-work
description: "Intelligent git commit management: inspect ALL changes, infer repo conventions, split logical commits, stage safely, and write high-quality Conventional Commits. Use ONLY when user asks to commit, stage changes, or clean the working tree. Trigger keywords: commit, git commit, conventional commits, feat:, fix:, refactor:, chore:, stage changes, git add."
---

# Commit Work — Global Commit Intelligence Skill

## Goal

Produce production-quality git commits by:

* understanding repository conventions
* inspecting ALL working tree changes
* detecting logical commit boundaries
* staging only intended hunks
* generating Conventional Commit messages aligned with repo style
* verifying commits before creation
* preventing accidental commits
* safely recovering from failures

---

# Operating Modes

## safe (default)

Analyze only. Provide:

* repository understanding
* detected commit groups
* proposed commit plan
* commit messages

**DO NOT stage. DO NOT commit.**

## guided

Analyze. Stage interactively. Ask confirmation before each commit.

## autonomous

Analyze. Split. Stage. Commit. Verify. Continue until working tree is clean. **Stop immediately on failures.**

---

# Phase 0 — Understand Repository Context

Before touching staging, inspect:

* `README`, `AGENTS.md`, `DESIGN.md`
* `package.json`, `build.gradle`, `pom.xml`, `Cargo.toml`, `pyproject.toml`, `Makefile`
* project structure

```bash
git log --pretty=format:"%s" -n 30
```

Infer: architecture, naming conventions, scopes, commit style, testing workflow, verification commands, repository preferences. **Do NOT impose new conventions unless requested.**

---

# Phase 1 — Inspect Working Tree

```bash
git status
git diff
```

If large: `git diff --stat`. Inspect: modified, added, deleted, renames, generated artifacts, dependency changes. **Understand ALL changes before deciding commits.**

---

# Phase 2 — Danger Detection

Before staging, detect:

* `.env`, secrets, API keys, credentials, private keys, certificates, tokens
* debug logging
* build outputs (`dist/`, `build/`, `node_modules/`)
* large files
* accidental screenshots, IDE junk

**If suspicious changes exist: STOP. Explain. Request confirmation.**

---

# Phase 3 — Decide Commit Boundaries

Split logically. Typical boundaries:

* feature vs refactor
* frontend vs backend
* formatting vs logic
* tests vs production code
* dependency bumps vs behavior changes
* docs vs implementation
* migrations vs application logic
* config vs runtime behavior

If changes inside one file belong to multiple commits: plan patch staging. Explain reasoning: why these files belong together, why they are separate from others, why this scope was chosen.

---

# Phase 4 — Propose Commit Plan

Before committing, ALWAYS present a plan.

Example:

> Commit 1 — `feat(auth)`
> - login UI
> - validation logic
> - auth repository
>
> Commit 2 — `test(auth)`
> - login coverage
>
> Commit 3 — `chore(ui)`
> - formatting cleanup

Provide: commit grouping, scope reasoning, proposed messages.

---

# Phase 5 — Stage Safely

Prefer selective staging.

```bash
git add -p
```

For mixed files: `git restore --staged -p`. **Never blindly use `git add .` or `git add -A`** unless explicitly requested. Stage ONLY what belongs to the current commit.

---

# Phase 6 — Review Staged Changes

Before commit:

```bash
git diff --cached
```

Verify: intended files only, no secrets, no accidental formatting churn, no debug leftovers, clean commit boundary. If the commit cannot be summarized cleanly: go back and split further.

---

# Phase 7 — Write Commit Message

**Conventional Commits REQUIRED.**

```
type(scope): short summary

Body:
- what changed
- why it changed
```

Avoid implementation diary. Use repository style if detected. Examples:

- `feat(auth): add login validation`
- `fix(api): prevent null user crash`
- `refactor(ui): extract sidebar state hook`

Add `BREAKING CHANGE:` footer when needed.

---

# Phase 8 — Verification

Run the smallest meaningful verification. Detect workflow automatically.

- Node: `npm test`, `npm run lint`
- Gradle: `./gradlew test`
- Python: `pytest`
- Rust: `cargo test`
- Go: `go test ./...`

Use repository-specific commands if discovered.

---

# Phase 9 — Recovery Rules

If verification fails: **STOP.** Do not continue committing. Explain failing checks, likely cause, suggested next steps.

If staging is incorrect: unstage safely, rebuild commit boundary.

---

# Deliverable

Provide:

* repository understanding summary
* detected commit groups
* reasoning for grouping
* final commit messages
* commands used
* verification executed
* remaining uncommitted changes

---

## Idioma

Idioma por defecto: **español**.

Usar español para: análisis, razonamiento, explicación, plan de commits, reportes.

Commits:

* respetar el idioma del repositorio si puede inferirse.
* si no existe convención: default → mensajes commit en inglés.
* permitir override explícito.

Opciones:

```
commit-language: auto | english | spanish
```

End with clean status summary.
