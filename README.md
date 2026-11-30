# Calidum · GitHub Projects set-up (Activity 10)

`calidum_github_setup.py` builds the whole Scrum workspace for the **Climate Risk Prediction System (MVP)** in GitHub Projects:

- the project and its README
- 12 custom fields, including the Sprint iterations
- 83 issues: 9 epics, 50 user stories and 24 risks, all fields filled in
- 8 saved views
- a Defect issue form

Running it again does not create duplicates. It skips anything that already exists and fills in whatever is missing.

| What it creates | Source |
|---|---|
| 9 epics (`[E01]`–`[E09]`, label `epic`), assigned to the Product Owner | Activity 9, Part II §5 |
| 50 user stories (`[US-01]`–`[US-50]`, label `user-story`). Each is a sub-issue of its epic, assigned to the developer who builds it, with acceptance criteria as `- [ ]` checklists | Activity 9, Parts II–III |
| 24 risks (`[R-01]`–`[R-24]`, label `risk`), assigned to the risk owner | Activity 8 risk register |
| Sprint 1–5 iterations of 7, 14, 14, 14 and 7 days | Activity 6 schedule |

---

## 1. Requirements (5 minutes)

1. **Python 3.8 or newer.** Check with `python --version`. On Windows use `py --version`.
2. **The `requests` package:** `pip install requests`.
3. **A GitHub repository for the code.** The script can create it for you with `--create-repo`.
4. **Every team member must be a collaborator of that repository**, or GitHub cannot assign issues to them. Go to *Repository → Settings → Collaborators → Add people*.

## 2. Create the token (`GITHUB_TOKEN`)

Use a **classic** personal access token. Fine-grained tokens cannot manage a project that belongs to a personal account.

1. Go to GitHub → your avatar → **Settings** → **Developer settings** → **Personal access tokens** → **Tokens (classic)** → **Generate new token (classic)**.
2. In **Note**, write `calidum-projects`.
3. Set **Expiration** to 30 days.
4. Tick these scopes:
   - **`repo`**: full control of repositories, which is needed to create issues, labels and the issue form.
   - **`project`**: full control of projects.
   - **`read:org`**: only if the repository and project belong to an **organization**.
5. Click **Generate token** and copy it. It starts with `ghp_`. GitHub shows it only once.
6. Put the token in an environment variable for the current terminal:

   | Terminal | Command |
   |---|---|
   | macOS / Linux (bash, zsh) | `export GITHUB_TOKEN=ghp_yourtoken` |
   | Windows PowerShell | `$env:GITHUB_TOKEN="ghp_yourtoken"` |
   | Windows CMD | `set GITHUB_TOKEN=ghp_yourtoken` |

   Do **not** write the token inside the script, and do not commit it.

   If you use GitHub CLI, you can skip the token. Run `gh auth login`, then `gh auth refresh -s project`, and the script will use `gh auth token`.

## 3. Preview first (dry run: nothing is sent to GitHub)

```bash
python calidum_github_setup.py setup --owner YOUR_LOGIN --repo climate-risk-gh-projects --dry-run
```

This prints everything the script would create and writes `calidum_preview.md` with the body and field values of all 83 issues.

## 4. Run it for real

```bash
python calidum_github_setup.py setup --owner YOUR_LOGIN --repo climate-risk-gh-projects --create-repo ^
  --logins PO=rodrigo16bits,SM=Jared-RodriguezdelaCruz,TL=s0rr4,DSL=valeriaromo,DSD=fanny-capuchino,FIN=ElIvanciti ^
  --sprint1-start 2026-11-23
```

The line-continuation character depends on the terminal: `^` in Windows CMD, `` ` `` in PowerShell, `\` on macOS and Linux. You can also write the whole command on one line.

- `--owner`: the GitHub user or organization that owns the repository. For a personal account, it must be the account that owns the token.
- `--logins`: each person's GitHub username by Scrum role. The username is the final part of the profile URL (for example, `https://github.com/fanny-capuchino` gives `fanny-capuchino`):

  | Role key | Person | Scrum role |
  |---|---|---|
  | `PO` | Rodrigo (`rodrigo16bits`) | Product Owner |
  | `SM` | Jared (`Jared-RodriguezdelaCruz`) | Scrum Master |
  | `TL` | Gael (`s0rr4`) | Developer 1 · DevOps |
  | `DSL` | Valeria (`valeriaromo`) | Developer 2 · Data Science Lead / QA |
  | `DSD` | Estefanía (`fanny-capuchino`) | Developer 3 · Data Science / Executive Sponsor |
  | `FIN` | Ivan (`ElIvanciti`) | Compliance & Finance |

  Valeria and Estefanía are both Data Science stakeholders and developers. Estefanía builds US-12, US-21 and US-22 (6 SP). The validation report (US-37) stays with Valeria, because Estefanía, as Sponsor, uses it to accept the models (R-21). About 16 h of Valeria's Activity 7 hours move to Estefanía; the total stays 973 h. Another developer tests Estefanía's stories, and the Product Owner accepts them.

  Without `--logins`, issues are created but not assigned.
- `--sprint1-start`: the first day of Sprint 1. If you leave it out, the script uses next Monday. The other sprints follow automatically at 7, 14, 14, 14 and 7 days.
- The run makes about **280 write requests**. The script waits 1 second after each one so it stays under GitHub's limit of 80 writes per minute. Expect **6–10 minutes**.
- If it stops for any reason (network, rate limit, Ctrl+C), **run the same command again**. Nothing is duplicated.

## 5. Re-run after a change (assignees, swapped stories)

Your `metrics.md` of 11/27 showed `unassigned 142`: the issues were created without assignees. Run setup again with `--logins` and `--sync`:

```bash
python calidum_github_setup.py setup --owner YOUR_LOGIN --repo climate-risk-gh-projects --sync ^
  --logins PO=rodrigo16bits,SM=Jared-RodriguezdelaCruz,TL=s0rr4,DSL=valeriaromo,DSD=fanny-capuchino,FIN=ElIvanciti
```

- It assigns every issue to the person in the data (builder for stories, PO for epics, owner for risks), and removes a wrong assignee. That is how US-21 moves to Estefanía and US-37 back to Valeria.
- It rewrites the body of any issue whose text changed (for example the Built by / Tested by table of US-21 and US-37).
- It does **not** touch Status or Risk Status: whatever the team has moved on the board stays. Add `--reset-status` only if you want to put everything back to Backlog / Ready.
- Do it **before** you move cards for the demo, so the board is clean first.

## 6. Check the result

```bash
python calidum_github_setup.py report --owner YOUR_LOGIN --out reports/metrics.md
```

The report prints, per sprint:
- committed stories, done stories and completion rate
- planned story points and done story points (velocity)
- defects per sprint

It also prints the burndown of the sprint running today (remaining story points against the ideal line), open risks by level, the remaining story points per person, and a validation line. After setup, that line must read **epics 9/9 · stories 50/50 · risks 24/24 · story points 142/142**, and the remaining story points per person must read **fanny-capuchino 6 · s0rr4 77 · valeriaromo 59** (no `unassigned`).

**Daily burndown (A107).** After every daily scrum, the Scrum Master runs:

```bash
python calidum_github_setup.py report --owner YOUR_LOGIN --snapshot burndown.csv
```

Each run adds one row (date, sprint, planned, remaining, done, ideal). Chart the CSV in Excel or Sheets to get an exact burndown. Use `--sprint N` if no sprint is running on that date.

Defects count when their Item Type is **Defect** or they carry the `defect` label. A defect from the Defect form is counted in the sprint chosen in the form until the Scrum Master sets its Sprint field.

## Demo data (example only)

To show the Insights charts before real work starts, `demo` makes the board look as if the team had finished Sprints 1 and 2 and were half way through Sprint 3:

```bash
python calidum_github_setup.py demo --owner YOUR_LOGIN --repo climate-risk-gh-projects --dry-run   # print the demo state only
python calidum_github_setup.py demo --owner YOUR_LOGIN --repo climate-risk-gh-projects             # apply it (~130 writes, 2-3 min)
python calidum_github_setup.py demo --owner YOUR_LOGIN --repo climate-risk-gh-projects --undo      # revert it
```

| Item | Demo state |
|---|---|
| Sprint 1 | 14 of 14 stories Done and closed (25 SP) |
| Sprint 2 | 7 of 8 Done and closed; US-38 in Testing |
| Sprint 3 | 3 of 9 Done and closed; the rest in In Progress, Code Review, Testing or Ready |
| Epics | Done when all their stories are Done, otherwise In Progress (they are not closed) |
| Defects | `[D-01]`–`[D-04] (demo)`: one in Sprint 1, two in Sprint 2 and one in Sprint 3, each a sub-issue of the story where it was found. Two are closed |
| Risks | R-01 and R-13 In mitigation, R-03 Escalated, R-15 Occurred, R-18 Closed |

`--undo` reopens the stories, sets Status back to Ready (Sprint 1) or Backlog, sets those five risks back to Open and deletes the demo defects, which needs admin rights on the repository.

Before you run it:
- `--undo` also resets any **real** progress on those items. Undo the demo before the team starts moving cards.
- Closing assigned issues sends a notification to each assignee.
- Do not save the demo report over `reports/metrics.md`. Use another file, for example `report --out reports/metrics_demo.md`.
- If the *Item reopened* workflow is on, it may change the Status after `--undo`. Check with `report` and run `--undo` again if needed.

What the Insights charts show:
- Velocity, Completion Rate, Defects per Sprint, Epic Progress, Backlog Summary, Workload and Open Risks use current field values, so they update straight away.
- The historical **Sprint Burndown** cannot be backdated. GitHub records the real time of each change, so it shows a single drop today, not a curve.
- `sprint:@current` points at the sprint running on the real calendar, so it may not be Sprint 3. During the demo, set the Burndown chart and the Sprint Board view filter to `sprint:"Sprint 3 - Risk Scoring & Alerts"`, and put `@current` back afterwards.

## 7. Built-in workflows (manual, 2 minutes)

The API cannot set these. Go to *Project → ⋯ → Workflows* and set them so the board follows the Definition of Done:

| Workflow | Set Status to | Why |
|---|---|---|
| Item added to project | **Backlog** | New items enter the Product Backlog |
| Pull request linked to issue | **Code Review** | Work is under peer review |
| Code changes requested | **In Progress** | Back to the builder |
| Code review approved / Pull request merged | **Testing** | Acceptance criteria still have to be verified |
| Item closed | **Done** | The PO closes the issue when accepting it at the review |
| Auto-add sub-issues to project | On | Defects linked to a story enter the board |

If your plan does not offer one of these workflows, move the card by hand. The statuses still apply.

## 8. Insights charts (manual, 5 minutes)

The API cannot create charts. Go to *Project → Insights → New chart → Configure*:

| Chart | Layout | X-axis | Group by | Y-axis | Filter |
|---|---|---|---|---|---|
| **Velocity** | Column | Sprint | — | Sum of Story Points | `label:user-story status:Done` |
| **Sprint Burndown** (historical) | Line | Time | — | Sum of Story Points | `label:user-story sprint:@current` |
| **Sprint Completion Rate** | Stacked column | Sprint | Status | Count of items | `label:user-story` |
| **Defects per Sprint** | Column | Sprint | — | Count of items | `label:defect` |
| **Epic Progress** | Stacked bar | Epic | Status | Sum of Story Points | `label:user-story` |
| **Product Backlog Summary** | Stacked column | Priority | Status | Sum of Story Points | `label:user-story` |
| **Workload Distribution** | Stacked bar | Assignees | Status | Sum of Story Points | `label:user-story -status:Done` |
| **Open & Critical Risks** | Stacked column | Risk Level | Risk Status | Count of items | `label:risk -risk-status:Closed` |

How to read the Sprint Burndown: GitHub draws a burn-up, with lines for **Open** and **Completed**. The **Open** line, filtered to the current sprint, is the remaining work, which is the burndown. The **Completed** line is the burn-up.

## 9. Troubleshooting

| Message | Fix |
|---|---|
| `token is missing the scope(s)` | Create a new classic token with `repo` and `project`. |
| `Could not resolve to a User` | `--owner` or a `--logins` username is misspelled. |
| `Resource not accessible by personal access token` | You used a fine-grained token. Use a classic one. |
| `Field '…' already exists with type …` | A field with that name but a different type exists. Rename it in the project and run again. |
| `rate limit reached – waiting …` | Normal. The script waits and continues on its own. |
| A view says "created with default columns" | Open the view and choose its fields in the UI. The specification is in the Activity 10 document, Step 10. |
