# jobsearch

A toolkit for running a job search with Claude Code: a job-offer pipeline (sourcing → scoring → tailored CV → application → outreach → follow-ups → interview), career skills (CVs, cover letters, interview prep, salary benchmarking, LinkedIn) and a "pipeline" mod for the Claude app (kanban pane, commands, follow-up toasts).

The repository holds the tooling only. Personal data (CVs, profile, applications, offer database, search criteria) stays on each user's machine and never enters git: the `.gitignore` works as an allowlist.

> The skills, prompts and pipeline messages are written in French; the agents work in English or French and draft applications in either language.

## Contents

| Path | Purpose |
|---|---|
| `CLAUDE.md` | Generic project rules for Claude; your personal rules go in `CLAUDE.local.md` (not versioned) |
| `.claude/skills/` | Career skills: `demarrage` (first-run setup), `candidature` (application), `prep-entretien` (interview prep), `etude-remuneration` (salary study), `ecarter-offres` (discard offers), `point-du-jour` (daily status), `tableau-de-bord` (dashboard), `mod-pipeline`, `documents-word`, `humanizer-candidature`, LinkedIn suite |
| `.claude/references/` | References shared by the skills (hook formulas, LinkedIn benchmarks) and the templates `story-bank.example.md`, `voice-profile.example.md` |
| `.claude/settings.example.json` | Template for the project settings (local marketplace of the mod) |
| `Recherche/pipeline/` | Job pipeline: Python scripts, mod, dashboard, Datasette, tests, docs (details in its [README](Recherche/pipeline/README.md), in French) |
| `bump_version.py` | Release script (see below) |
| `CHANGELOG.md` | Release notes |
| `.github/workflows/tests.yml` | CI: pipeline Python tests on every push |

### Pipeline

| Path | Purpose |
|---|---|
| `scripts/pipeline.py` | Single entry point to read and change offers (`sync`, `score`, `set`, `find`, `stats`, `check-data`, `restore`…) |
| `scripts/db.py` | SQLite storage (`pipeline.db`, single source of truth) |
| `scripts/geo.py`, `mcp_geo.py`, `geo_watch.py` | Target geography and its editor |
| `scripts/parse_veille.py`, `scan_linkedin.py`, `veille_auto.ps1` | Automatic job watch (Windows Task Scheduler) |
| `mods/pipeline/` | Claude mod: kanban pane, `/pipeline`, `/evaluer`, `/postuler`… commands, subagents, `rediger` and `progres` tools, `pipeline-emploi` skill |
| `dashboard/`, `artefacts/` | Sources of the claude.ai pages (dashboard, geography editor, guide) |
| `datasette/` | Read-only browsing of `pipeline.db` |
| `tests/` | Tests (`run.py` runs the Python and mod suites) |

## Installation

Requirements: Windows, Python 3 (run as `py -3`), the Claude app with Claude Code.

1. Clone the repository:
   ```powershell
   git clone https://github.com/ornacea/jobsearch.git
   ```
2. In the Claude app, Code tab, open a session **at the root of the repository**.
3. Type `/demarrage`. The `demarrage` skill handles the whole setup in short rounds of questions, and resumes where it stopped if the session is interrupted:
   - installs the Python dependencies, `.claude/settings.json` and the `pipeline` mod (then restart the app);
   - identity and contact details (`Recherche/pipeline/utilisateur.json`);
   - the search itself: target roles, sectors, company size, ownership, geography and work rights, salary and floor, deal-breakers, languages, weights and thresholds, job watch (`criteres.yaml`);
   - hidden market: companies to follow and recruitment firms (`cibles.yaml`);
   - career, role by role: context, scope, missions, quantified results and key elements of each position held (`CV/career_profile.md`), `CV/SOURCES.md`, Story Bank (`linkedin-interviewer`), confidentiality limits (NDA, non-compete);
   - writing voice (`voice-profile.md`, `linkedin-humanizer --mode profile`);
   - key skills: what 5 to 10 real target offers ask for, matched against proven experience, 10 to 15 skills kept (`CV/competences_cles.md`);
   - master CV (.docx + .pdf, ATS-friendly, checked against the sources) and `CV/Modeles_CV.md`;
   - LinkedIn profile review and rewrite (`linkedin-profile-optimizer`): headline, About, experience entries, skills, Featured, URL, recommendations;
   - job searches: pipeline prospection settings, LinkedIn job alerts, career preferences (Open to work), alerts on other job boards (`Recherche/LinkedIn/recherches.md`);
   - personal rules (`CLAUDE.local.md`);
   - first `sync` and `/pipeline` run on 10 to 20 offers, then criteria tuning: the user's blind verdicts are compared with the scores and weights, scales, pre-filter and thresholds are adjusted.

As long as `utilisateur.json` is missing, `CLAUDE.md` and the mod suggest `/demarrage` at the start of each session.

### Manual installation (without the skill)

Copy each template and fill it in; every resulting file is ignored by git.

| Template | Copy to fill in |
|---|---|
| `Recherche/pipeline/utilisateur.example.json` | `utilisateur.json`: name, e-mail, tracker file name, dashboard URL, Gmail label, closing formula, writing rules, spellings to correct |
| `Recherche/pipeline/criteres.example.yaml` | `criteres.yaml`: roles, countries, criteria, weights, thresholds, deal-breakers (if absent, the template is used) |
| `Recherche/pipeline/cibles.example.yaml` | `cibles.yaml`: companies to follow, search firms |
| `.claude/references/story-bank.example.md` | `story-bank.md`: quantified achievements, stories, confidentiality limits |
| `.claude/references/voice-profile.example.md` | `voice-profile.md`: writing style |
| `.claude/settings.example.json` | `settings.json`: absolute path of `Recherche\pipeline\mods` |

Then install the mod and restart the app:
```powershell
py -3 -m pip install --user -r Recherche/pipeline/requirements.txt
```
```powershell
claude plugin marketplace add ./Recherche/pipeline/mods
```
```powershell
claude plugin install pipeline@recherche-emploi-local
```

### Updates

At startup (at most once a day) the mod checks the latest release of this repository on GitHub, with one anonymous request and no personal data, and shows a notification when a newer version exists. To update:
```powershell
git pull
```
```powershell
claude plugin marketplace update recherche-emploi-local
```
```powershell
claude plugin update pipeline@recherche-emploi-local
```
Then restart the app. To turn the check off: `"verifier_mises_a_jour": false` in `utilisateur.json`. To get an e-mail on each release as well: **Watch → Custom → Releases** on GitHub.

## Usage rules

- Offer states: only through `py -3 Recherche/pipeline/scripts/pipeline.py`, never by editing the database or the Excel tracker (read-only export).
- Outbound actions (connection requests, InMails, e-mails, application forms): exact text and recipient shown first, one confirmation per send.
- Facts in CVs and messages: only those from the sources listed in `CV/SOURCES.md` and the Story Bank.

## Releases

Semantic versioning; the version number is the mod's (`mods/pipeline/.claude-plugin/plugin.json`).

```powershell
py -3 bump_version.py patch "Fix follow-up date calculation"
```

The script runs the tests, bumps the number and `CHANGELOG.md`, creates the "Version X.Y.Z" commit and the `vX.Y.Z` tag, pushes to `origin` and reinstalls the mod. Options: `minor`, `major`, `--sans-tests`, `--sans-push`.

Before any history rewrite, make a backup bundle.
