#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Calidum S.A. de C.V. - Climate Risk Prediction System (MVP)
Activity 10 - Project Management Tool Implementation
Automated set-up of the Scrum workspace in GitHub Projects (Projects v2).

What it builds (idempotent: running it twice does not duplicate anything)
  1. The project "Calidum - Climate Risk Prediction System MVP", linked to your repository,
     with a README that records the team, roles and workflow.
  2. Custom fields: Status (Backlog > Ready > In Progress > Code Review > Testing > Done),
     Item Type, Epic, Priority, Story Points, Sprint (iteration: Sprints 1-5), Traceability ID,
     Business Value, Dependencies, Risk Score, Risk Level, Risk Status.
  3. Issues in the repository, added to the project with every field filled in:
       - 9 epics (Activity 9, Part II section 5)
       - 50 user stories (one per PBI; acceptance criteria as "- [ ]" checklists),
         created as sub-issues of their epic and assigned to the developer who builds them
       - 24 risks from the Activity 8 risk register (label "risk"), assigned to their owner
  4. Saved views (Product Backlog, Sprint Board, Sprint Planning, Roadmap, Epics,
     Risk Register, Defects, Team Workload) and a "Defect" issue form.

Requirements
  - Python 3.8 or newer and the "requests" package:   pip install requests
  - A classic personal access token with the scopes  repo  and  project
    (add read:org if the project belongs to an organization). Fine-grained tokens
    cannot manage projects owned by a personal account.

Usage
  # 1) preview everything without touching GitHub (writes calidum_preview.md)
  python calidum_github_setup.py setup --owner YOUR_LOGIN --repo climate-risk-gh-projects --dry-run

  # 2) real run (token in the GITHUB_TOKEN environment variable)
  python calidum_github_setup.py setup --owner YOUR_LOGIN --repo climate-risk-gh-projects --create-repo \
         --logins PO=rodrigo16bits,SM=Jared-RodriguezdelaCruz,TL=s0rr4,DSL=valeriaromo,DSD=fanny-capuchino,FIN=ElIvanciti

  # 3) after changing data in this file (e.g. who builds a story), bring existing issues up to date;
  #    Status and Risk Status on the board are kept
  python calidum_github_setup.py setup --owner YOUR_LOGIN --repo climate-risk-gh-projects --sync \
         --logins PO=rodrigo16bits,SM=Jared-RodriguezdelaCruz,TL=s0rr4,DSL=valeriaromo,DSD=fanny-capuchino,FIN=ElIvanciti

  # 4) agile metrics from the live board (velocity, completion rate, burndown, defects, risks, workload);
  #    --snapshot appends today's burndown point to a CSV: run it after every daily scrum (A107)
  python calidum_github_setup.py report --owner YOUR_LOGIN --snapshot burndown.csv

  # 5) example progress so the Insights charts show data (Sprints 1-2 done, Sprint 3 half way); --undo reverts it
  python calidum_github_setup.py demo --owner YOUR_LOGIN --repo climate-risk-gh-projects [--undo]

Run "python calidum_github_setup.py setup --help" for every option.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict

try:
    import requests
except ImportError:  # pragma: no cover
    sys.exit("Missing dependency. Install it with:  pip install requests")

try:  # Windows consoles: avoid UnicodeEncodeError on accents and arrows
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

API = "https://api.github.com"
GRAPHQL = API + "/graphql"
REST_VERSION = "2022-11-28"
VIEWS_API_VERSION = "2026-03-10"   # version that exposes the Projects "views" REST endpoint
PROJECT_TITLE = "Calidum - Climate Risk Prediction System MVP"
MARKER_LABEL = "calidum"           # every issue this script creates carries it (used to find them again)

# =====================================================================================
# 1. TEAM  (Activity 7 RACI / Activity 9 Scrum roles). Fill "login" with each person's
#    GitHub username, or pass --logins PO=...,SM=...,TL=...,DSL=...,DSD=...,FIN=...
#    People must already be collaborators of the repository to be assignable.
# =====================================================================================
TEAM = {
    "PO":   {"name": "Rodrigo Zamacona de la Concha", "role": "Product Owner (CEO)", "login": ""},
    "SM":   {"name": "Jared Rodríguez de la Cruz", "role": "Scrum Master (Project Manager)", "login": ""},
    "TL":   {"name": "Gael Esau Ruiz Abundez", "role": "Developer 1 - Technical Lead / DevOps", "login": ""},
    "DSL":  {"name": "Valeria Romo Acevedo", "role": "Developer 2 - Data Science Lead / QA", "login": ""},
    "DSD":  {"name": "Estefanía Capuchino", "role": "Developer 3 - Data Science / Executive Sponsor", "login": ""},
    "FIN":  {"name": "Ivan Omar Chávez Báez", "role": "Compliance & Finance Lead", "login": ""},
}
RISK_OWNER_ROLE = {  # Activity 8 owner text -> TEAM key
    "Data Science Lead (DEV·QA)": "DSL", "Technical Lead (DEV·DevOps)": "TL", "Product Owner": "PO",
    "Project Manager / Scrum Master": "SM", "Finance Lead": "FIN",
}

# =====================================================================================
# 2. FIELD DEFINITIONS
# =====================================================================================
STATUS_OPTIONS = [
    ("Backlog", "GRAY", "In the ordered Product Backlog; not refined for a sprint yet"),
    ("Ready", "BLUE", "Meets the Definition of Ready; can enter sprint planning"),
    ("In Progress", "YELLOW", "Being built in the current sprint"),
    ("Code Review", "ORANGE", "Pull request under review by a different developer"),
    ("Testing", "PURPLE", "Acceptance criteria verified with the SRS verification method"),
    ("Done", "GREEN", "Meets the Definition of Done and accepted by the Product Owner"),
]
ITEM_TYPES = [
    ("Epic", "PURPLE", "Group of related stories (Activity 9, Part II section 5)"),
    ("PBI", "BLUE", "Product Backlog Item. Each PBI has one story with the same number (PB-15 = US-15)"),
    ("User Story", "GREEN", "As a / I want / so that, with acceptance criteria"),
    ("Risk", "RED", "Risk from the Activity 8 risk register"),
    ("Defect", "ORANGE", "Defect found while testing a story"),
]
PRIORITIES = [
    ("High", "RED", "Must Have - MVP (SRS priority High)"),
    ("Medium", "YELLOW", "Should Have (SRS priority Medium)"),
    ("Low", "GREEN", "Could Have (SRS priority Low)"),
    ("Conditional", "GRAY", "Could Have - delivered only if AOD passes NFR-27 at A54"),
]
RISK_LEVELS = [
    ("Critical", "RED", "Exposure 16-25: immediate escalation to the Sponsor"),
    ("High", "ORANGE", "Exposure 11-15: mitigation plan approved in 2 working days"),
    ("Medium", "YELLOW", "Exposure 6-10: reported at the next sprint review"),
    ("Low", "GREEN", "Exposure 1-5: reviewed at the weekly risk review"),
]
RISK_STATUS = [
    ("Open", "BLUE", "Identified and analyzed; trigger not reached"),
    ("In mitigation", "YELLOW", "Preventive actions under way"),
    ("Escalated", "ORANGE", "Decision pending with the PM + PO or the Sponsor"),
    ("Occurred", "RED", "Trigger reached; response plan started"),
    ("Closed", "GREEN", "Trigger window passed or risk eliminated"),
]
EPIC_COLORS = ["BLUE", "GREEN", "GRAY", "PURPLE", "ORANGE", "YELLOW", "PINK", "RED", "BLUE"]
SPRINT_TITLES = ["Data Pipeline", "Prediction Models", "Risk Scoring & Alerts", "Dashboard & Reports", "Testing & Release"]
SPRINT_DAYS = [7, 14, 14, 14, 7]   # 1, 2, 2, 2 and 1 weeks (Activity 6)

# =====================================================================================
# 3. PROJECT DATA (generated from the Activity 9 and Activity 8 deliverables - do not edit by hand)
# =====================================================================================
# 9 epics - Activity 9, Part II section 5
EPICS = [{'id': 'E01',
  'name': 'Data Acquisition',
  'wbs': '3.1.1, 3.2.3',
  'goal': 'Every source arrives on its own calendar, with retries',
  'sp': 15},
 {'id': 'E02', 'name': 'Data Quality & Master Table', 'wbs': '3.1.2', 'goal': 'One clean row per municipality and day', 'sp': 10},
 {'id': 'E03', 'name': 'Provenance & Job Monitoring', 'wbs': '3.1.3', 'goal': 'Every value traceable; failures visible', 'sp': 3},
 {'id': 'E04',
  'name': 'Risk Prediction Models',
  'wbs': '3.2.1–3.2.5',
  'goal': 'Validated, explained models per hazard',
  'sp': 31},
 {'id': 'E05',
  'name': 'Risk Scoring & Alerts',
  'wbs': '3.3.1, 3.3.2, 3.3.4',
  'goal': 'Scores become levels, warnings and an alerts panel',
  'sp': 28},
 {'id': 'E06',
  'name': 'Risk Map & Municipality Dashboard',
  'wbs': '3.3.3, 3.4.1, 3.4.2',
  'goal': 'Map, ranking and municipality detail in plain language',
  'sp': 23},
 {'id': 'E07', 'name': 'Reports & Transparency', 'wbs': '3.4.3', 'goal': 'Reports, export, methodology and attribution', 'sp': 9},
 {'id': 'E08',
  'name': 'Users, Access & Privacy',
  'wbs': '3.4.4',
  'goal': 'Secure access and legal handling of personal data',
  'sp': 12},
 {'id': 'E09',
  'name': 'Release Readiness & Adoption',
  'wbs': '3.5.2, 3.5.4, 5.1',
  'goal': 'Verified, released and adopted MVP',
  'sp': 11}]

# 5 sprints - Activity 6 schedule / Activity 9 Part III sections 4 and 6
SPRINTS = [{'n': 1,
  'weeks': 'W3 (11–15)',
  'length': '1 week',
  'goal': 'Data from every source arrives automatically and passes the quality checks',
  'outcome': 'Automated master table that passes its test (26,444 rows, 0 duplicates, 0% imputed); job status page working',
  'review': 'A40 review + Gate 1',
  'planned_sp': 25},
 {'n': 2,
  'weeks': 'W4–5 (16–25)',
  'length': '2 weeks',
  'goal': 'Each hazard has a validated, explained model, and the AOD decision is made',
  'outcome': 'Models that beat both baselines, drivers signed by Civil Protection, validation report, air quality in or out',
  'review': 'A58 review',
  'planned_sp': 34},
 {'n': 3,
  'weeks': 'W6–7 (26–35)',
  'length': '2 weeks',
  'goal': 'Users see municipal risk levels, alerts and the map',
  'outcome': 'First increment users can operate: levels, early warnings, alerts panel and map, recalculated automatically',
  'review': 'A74 review + Gate 2',
  'planned_sp': 36},
 {'n': 4,
  'weeks': 'W8–9 (36–45)',
  'length': '2 weeks',
  'goal': 'Complete dashboard with reports and access control; pilot under way',
  'outcome': 'Full dashboard used by Civil Protection operators in the pilot, with login, roles and privacy',
  'review': 'A92 review',
  'planned_sp': 39},
 {'n': 5,
  'weeks': 'W10 (46–50)',
  'length': '1 week',
  'goal': 'Tested, accepted and released MVP',
  'outcome': 'MVP in production after load, security and restore tests and a signed UAT',
  'review': 'A105 review after Gate 3',
  'planned_sp': 8}]

# 50 PBIs, each with its user story (PB-xx = US-xx) - Activity 9 Parts II and III
PBIS = [{'n': 1,
  'pb': 'PB-01',
  'us': 'US-01',
  'epic': 'E01',
  'fr': 'FR-01',
  'feature': 'Daily NASA POWER download',
  'value': 'Fresh inputs for every hazard',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 1,
  'role': 'member of the data science team',
  'want': 'daily NASA POWER data downloaded for the 11 municipalities',
  'so': 'risk scores use the latest weather',
  'ac': ['The job runs every 24 h and stores data for all 11 municipalities.',
         'Each run logs start time, end time and status (NFR-32).',
         'A run with any municipality missing is marked as failed.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A29, A38',
  'deps': 'None',
  'nfr': 'NFR-32'},
 {'n': 2,
  'pb': 'PB-02',
  'us': 'US-02',
  'epic': 'E01',
  'fr': 'FR-02',
  'feature': 'Monthly NASA POWER revision',
  'value': 'Correct history',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 1,
  'role': 'member of the data science team',
  'want': 'the last 3 months of NASA POWER data re-downloaded every month',
  'so': 'provisional values are replaced by revised ones',
  'ac': ['Once a month the last 3 months are replaced for every municipality.',
         'Replaced records carry the new dataset version (FR-14).',
         'Records older than 3 months are unchanged.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A29, A38',
  'deps': 'PB-01',
  'nfr': ''},
 {'n': 3,
  'pb': 'PB-03',
  'us': 'US-03',
  'epic': 'E01',
  'fr': 'FR-03',
  'feature': 'CHIRPS pentad download',
  'value': 'Timely rainfall data',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 1,
  'role': 'cooperative representative',
  'want': 'precipitation loaded after each CHIRPS pentad release',
  'so': 'drought and rain risks reflect recent rainfall',
  'ac': ['The job runs on days 2, 7, 12, 17, 22 and 27 of each month.',
         'New pentad data is stored for all 11 municipalities.',
         'A failed download follows the retry rule (PB-07).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A31, A38',
  'deps': 'None',
  'nfr': ''},
 {'n': 4,
  'pb': 'PB-04',
  'us': 'US-04',
  'epic': 'E01',
  'fr': 'FR-04',
  'feature': 'CHIRPS final replacement',
  'value': 'Correct history',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 1,
  'role': 'member of the data science team',
  'want': 'preliminary CHIRPS data replaced by the final monthly product',
  'so': 'history matches the official record',
  'ac': ['Preliminary values are replaced within 7 days of the final release.',
         'The dataset version changes from preliminary to final.',
         'Affected scores are recalculated (PB-47).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A31, A38',
  'deps': 'PB-03',
  'nfr': ''},
 {'n': 5,
  'pb': 'PB-05',
  'us': 'US-05',
  'epic': 'E01',
  'fr': 'FR-05',
  'feature': 'MAIAC AOD download (conditional)',
  'value': 'Option to add the air quality hazard',
  'moscow': 'Could Have (conditional)',
  'priority': 'Conditional',
  'sp': 3,
  'sprint': 2,
  'role': 'member of the data science team',
  'want': 'daily MAIAC AOD data downloaded behind an on/off switch',
  'so': 'air quality can be activated if aerosol data passes NFR-27',
  'ac': ['With the switch off, no AOD job runs.',
         'With the switch on, daily AOD is stored using the Earthdata login from environment variables (NFR-07).',
         'Missing days stay missing; 0% imputed.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A44',
  'deps': 'PB-08',
  'nfr': 'NFR-07'},
 {'n': 6,
  'pb': 'PB-06',
  'us': 'US-06',
  'epic': 'E01',
  'fr': 'FR-06',
  'feature': 'INEGI import on request',
  'value': 'Correct geography',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 1,
  'sprint': 1,
  'role': 'system administrator',
  'want': 'to import INEGI municipal data on request',
  'so': 'boundaries, elevation and population stay current',
  'ac': ['The administrator starts the import from the administration panel.',
         'Boundaries, elevation and population are refreshed for the 11 municipalities.',
         'The import is logged with date and result.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A33, A38',
  'deps': 'None',
  'nfr': ''},
 {'n': 7,
  'pb': 'PB-07',
  'us': 'US-07',
  'epic': 'E01',
  'fr': 'FR-07',
  'feature': 'Download retries',
  'value': 'Continuity',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 1,
  'sprint': 1,
  'role': 'Technical Lead',
  'want': 'each failed download retried up to 3 times',
  'so': 'short outages do not leave gaps',
  'ac': ['A simulated outage produces exactly 3 retries.',
         'After the third failure the job is marked failed on the status page (PB-46).',
         'A successful retry stores the data normally.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A33, A38',
  'deps': 'PB-01, PB-03',
  'nfr': ''},
 {'n': 8,
  'pb': 'PB-08',
  'us': 'US-08',
  'epic': 'E02',
  'fr': 'FR-08',
  'feature': 'Raw data store',
  'value': 'Reproducibility',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 1,
  'role': 'environmental researcher',
  'want': 'every downloaded file kept unmodified',
  'so': 'results can be reproduced and audited',
  'ac': ['Raw files are identical to the files received from the source.',
         'Raw and processed data are stored in separate areas.',
         'The master table can be rebuilt from the raw files (NFR-12).'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A34, A36',
  'deps': 'PB-01, PB-03',
  'nfr': 'NFR-12'},
 {'n': 9,
  'pb': 'PB-09',
  'us': 'US-09',
  'epic': 'E02',
  'fr': 'FR-09',
  'feature': 'Sentinel values to missing',
  'value': 'Trustworthy inputs',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 1,
  'sprint': 1,
  'role': 'member of the data science team',
  'want': 'sentinel values such as -999 converted to missing',
  'so': 'models never learn from fake numbers',
  'ac': ['100% of injected -999 values become missing.',
         '0% of model input values are imputed (NFR-23).',
         'Each conversion is counted per source in the load log.'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A30, A36',
  'deps': 'PB-08',
  'nfr': 'NFR-23'},
 {'n': 10,
  'pb': 'PB-10',
  'us': 'US-10',
  'epic': 'E02',
  'fr': 'FR-10',
  'feature': 'Duplicate removal',
  'value': 'Trustworthy inputs',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 1,
  'sprint': 1,
  'role': 'member of the data science team',
  'want': 'duplicate municipality–date records removed',
  'so': 'each day counts once',
  'ac': ['Injected duplicates are removed.', 'The master table has 26,444 unique rows for 01/01/2020–07/31/2026 (NFR-22).'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A30, A36',
  'deps': 'PB-08',
  'nfr': 'NFR-22'},
 {'n': 11,
  'pb': 'PB-11',
  'us': 'US-11',
  'epic': 'E02',
  'fr': 'FR-11',
  'feature': 'Out-of-range flags',
  'value': 'Trustworthy inputs',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 1,
  'role': 'member of the data science team',
  'want': 'values outside plausible physical ranges flagged without being deleted',
  'so': 'suspicious data is reviewed, not lost',
  'ac': ['Injected out-of-range values are flagged.',
         'Flagged values remain stored.',
         'Flags appear in the data quality summary of each load.'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A30, A36',
  'deps': 'PB-08',
  'nfr': ''},
 {'n': 12,
  'pb': 'PB-12',
  'us': 'US-12',
  'epic': 'E02',
  'fr': 'FR-12',
  'feature': 'Municipality name matching',
  'value': 'Correct joins',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 1,
  'role': 'member of the data science team',
  'want': 'municipality names matched to the INEGI official catalog',
  'so': 'data from every source joins correctly',
  'ac': ['All names map to the 11 INEGI municipality codes.', 'An unknown name stops the load and is reported.'],
  'built_by': 'DSD',
  'tested_by': 'TL',
  'activities': 'A32, A36',
  'deps': 'PB-06',
  'nfr': ''},
 {'n': 13,
  'pb': 'PB-13',
  'us': 'US-13',
  'epic': 'E02',
  'fr': 'FR-13',
  'feature': 'Gridded averaging per municipality',
  'value': 'Municipal resolution',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 1,
  'role': 'member of the data science team',
  'want': 'gridded CHIRPS and MAIAC values averaged inside each municipality boundary',
  'so': 'every municipality has one value per day',
  'ac': ['Only grid cells inside the INEGI boundary are averaged.',
         'A manual recalculation for one municipality matches the stored value within 1%.'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A32, A36',
  'deps': 'PB-06, PB-12',
  'nfr': ''},
 {'n': 14,
  'pb': 'PB-14',
  'us': 'US-14',
  'epic': 'E03',
  'fr': 'FR-14',
  'feature': 'Data provenance records',
  'value': 'Traceability',
  'moscow': 'Should Have',
  'priority': 'Medium',
  'sp': 1,
  'sprint': 1,
  'role': 'environmental researcher',
  'want': 'the source, dataset version and download date of every file recorded',
  'so': 'I can trace each value to its origin',
  'ac': ['Every raw file has source, version and download date.', 'Provenance can be consulted by source and date.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A35',
  'deps': 'PB-08',
  'nfr': ''},
 {'n': 15,
  'pb': 'PB-15',
  'us': 'US-15',
  'epic': 'E04',
  'fr': 'FR-15',
  'feature': 'Heatwave risk score',
  'value': 'Early warning of heat',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 8,
  'sprint': 2,
  'role': 'Civil Protection operator',
  'want': 'a next-day heatwave risk score (0–100) for each municipality',
  'so': 'I can prepare before extreme heat',
  'ac': ['A score from 0 to 100 exists for each of the 11 municipalities after each data update.',
         'In walk-forward validation its F1-score is higher than persistence and climatology (NFR-25).',
         'The leakage test passes (NFR-24).'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A43, A45, A47, A48, A49',
  'deps': 'PB-08–PB-13; label review with Civil Protection (A48)',
  'nfr': 'NFR-24, NFR-25'},
 {'n': 16,
  'pb': 'PB-16',
  'us': 'US-16',
  'epic': 'E04',
  'fr': 'FR-16',
  'feature': 'Drought risk score',
  'value': 'Agricultural planning',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 5,
  'sprint': 2,
  'role': 'cooperative representative',
  'want': 'a drought risk score (0–100) for each municipality',
  'so': 'I can plan sowing and irrigation',
  'ac': ['A score from 0 to 100 exists for each municipality after each data update.',
         'Its F1-score is higher than both baselines (NFR-25).',
         'Drought events are labeled with the SPI rule agreed in A18 and reviewed in A48.'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A47, A48, A50',
  'deps': 'PB-15; A48',
  'nfr': 'NFR-25'},
 {'n': 17,
  'pb': 'PB-17',
  'us': 'US-17',
  'epic': 'E04',
  'fr': 'FR-17',
  'feature': 'Extreme precipitation risk score',
  'value': 'Early warning of heavy rain',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 5,
  'sprint': 2,
  'role': 'cooperative representative',
  'want': 'a next-day extreme precipitation risk score for each municipality',
  'so': 'I can protect crops and farm infrastructure',
  'ac': ['A score from 0 to 100 exists for each municipality for the next day.',
         'Rainfall uses a two-stage model (rain or no rain, then intensity).',
         'Its F1-score is higher than both baselines (NFR-25).'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A47, A48, A50',
  'deps': 'PB-15; A48',
  'nfr': 'NFR-25'},
 {'n': 18,
  'pb': 'PB-18',
  'us': 'US-18',
  'epic': 'E04',
  'fr': 'FR-18',
  'feature': 'Air quality risk score (conditional)',
  'value': 'Fourth hazard',
  'moscow': 'Could Have (conditional)',
  'priority': 'Conditional',
  'sp': 3,
  'sprint': 2,
  'role': 'Civil Protection operator',
  'want': 'an air quality risk score for each municipality',
  'so': 'I can warn vulnerable groups about pollution episodes',
  'ac': ['The AOD-based configuration (Run B) produces a score from 0 to 100 for each municipality.',
         "The score is published only if A54 approves AOD under NFR-27; otherwise the item moves to Won't Have and no air "
         'quality score is shown.',
         'The score is labeled as an aerosol-based estimate, not a PM2.5 measurement (NFR-31).'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A52, A54',
  'deps': 'PB-05, PB-38; AOD decision (A54)',
  'nfr': 'NFR-27, NFR-31'},
 {'n': 19,
  'pb': 'PB-19',
  'us': 'US-19',
  'epic': 'E05',
  'fr': 'FR-19',
  'feature': 'Risk level classification',
  'value': 'Actionable levels',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 5,
  'sprint': 3,
  'role': 'Civil Protection operator',
  'want': 'each score classified as Low, Moderate, High or Critical',
  'so': 'I can act without interpreting numbers',
  'ac': ['Levels use the thresholds agreed with Civil Protection in the workshop (A63).',
         'Boundary values are classified correctly (A67).',
         'Each level is shown with color and text label (NFR-15).'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A61, A63, A64, A67',
  'deps': 'PB-15–PB-17; threshold workshop (A63)',
  'nfr': 'NFR-15'},
 {'n': 20,
  'pb': 'PB-20',
  'us': 'US-20',
  'epic': 'E05',
  'fr': 'FR-20',
  'feature': 'Threshold configuration',
  'value': 'Adaptability',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 3,
  'role': 'system administrator',
  'want': 'to change the risk level thresholds',
  'so': 'levels can be tuned after the pilot',
  'ac': ['Only the Administrator role can edit thresholds (FR-42).',
         'A new threshold applies from the next recalculation.',
         'Every change is recorded in the audit log (FR-45).'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A64',
  'deps': 'PB-19, PB-42',
  'nfr': ''},
 {'n': 21,
  'pb': 'PB-21',
  'us': 'US-21',
  'epic': 'E04',
  'fr': 'FR-21',
  'feature': 'Main contributing variables (SHAP)',
  'value': 'Explainable predictions',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 2,
  'role': 'member of the data science team',
  'want': 'the three variables that contributed most to each score',
  'so': 'we can check the model against environmental knowledge',
  'ac': ['Each score stores its three main SHAP contributors.',
         'Stored contributors match SHAP values recalculated by the Data Science Lead.',
         'Civil Protection signs the driver review for each hazard (A56, NFR-26).'],
  'built_by': 'DSD',
  'tested_by': 'DSL',
  'activities': 'A55, A56, A57',
  'deps': 'PB-15–PB-17',
  'nfr': 'NFR-26'},
 {'n': 22,
  'pb': 'PB-22',
  'us': 'US-22',
  'epic': 'E05',
  'fr': 'FR-22',
  'feature': 'Data date per score',
  'value': 'Honest information',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 1,
  'sprint': 3,
  'role': 'Civil Protection operator',
  'want': 'to see the date of the data behind each score',
  'so': 'I know how current it is',
  'ac': ['Every score shows the date of its most recent source data.',
         'During a source outage the last valid score shows its older date (NFR-10).'],
  'built_by': 'DSD',
  'tested_by': 'TL',
  'activities': 'A64',
  'deps': 'PB-19',
  'nfr': 'NFR-10'},
 {'n': 23,
  'pb': 'PB-23',
  'us': 'US-23',
  'epic': 'E05',
  'fr': 'FR-23',
  'feature': 'Early warning generation',
  'value': 'Early warning',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 3,
  'role': 'Civil Protection operator',
  'want': 'an early warning when a municipality reaches the High level',
  'so': 'I can mobilize resources before the event',
  'ac': ['A score at the High threshold generates a warning; one point below does not.',
         'Each warning records municipality, hazard, level and data date.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A69',
  'deps': 'PB-19, PB-39, PB-47',
  'nfr': ''},
 {'n': 24,
  'pb': 'PB-24',
  'us': 'US-24',
  'epic': 'E05',
  'fr': 'FR-24',
  'feature': 'Alerts panel',
  'value': 'Situational awareness',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 5,
  'sprint': 3,
  'role': 'Civil Protection operator',
  'want': 'a panel listing every municipality at High or Critical',
  'so': 'I see all active risks at once',
  'ac': ['The panel lists exactly the municipalities and hazards at High or Critical (A71).',
         'Entries are ordered by level, then by score.',
         'The panel loads within 3 s for 95% of requests (NFR-01).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A70, A71',
  'deps': 'PB-23',
  'nfr': 'NFR-01'},
 {'n': 25,
  'pb': 'PB-25',
  'us': 'US-25',
  'epic': 'E06',
  'fr': 'FR-25',
  'feature': 'Interactive risk map',
  'value': 'Situational awareness',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 5,
  'sprint': 3,
  'role': 'Civil Protection operator',
  'want': 'a map of Aguascalientes colored by risk level',
  'so': 'I see where risk is concentrated',
  'ac': ['Map colors match the stored levels of the 11 municipalities.',
         'The map loads within 3 s for 95% of requests (NFR-01).',
         'Every color also has a text label (NFR-15).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A72, A73',
  'deps': 'PB-19, PB-47',
  'nfr': 'NFR-01, NFR-15'},
 {'n': 26,
  'pb': 'PB-26',
  'us': 'US-26',
  'epic': 'E06',
  'fr': 'FR-26',
  'feature': 'Hazard filter',
  'value': 'Focus',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 3,
  'role': 'Civil Protection operator',
  'want': 'to filter the map by hazard',
  'so': 'I focus on one threat at a time',
  'ac': ['The filter switches between heatwave, drought and extreme precipitation (and air quality only if approved).',
         'Map and ranking update together with the filter.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A72, A73',
  'deps': 'PB-25',
  'nfr': ''},
 {'n': 27,
  'pb': 'PB-27',
  'us': 'US-27',
  'epic': 'E06',
  'fr': 'FR-27',
  'feature': '30-day municipality history',
  'value': 'Trend awareness',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 4,
  'role': 'Civil Protection operator',
  'want': 'the 30-day risk history of a municipality when I select it',
  'so': 'I see whether risk is rising or falling',
  'ac': ['Selecting a municipality shows 30 daily scores per hazard.', 'Days without data appear as gaps, never as zero.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A78, A89',
  'deps': 'PB-25',
  'nfr': ''},
 {'n': 28,
  'pb': 'PB-28',
  'us': 'US-28',
  'epic': 'E06',
  'fr': 'FR-28',
  'feature': 'Municipality ranking',
  'value': 'Prioritization',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 4,
  'role': 'Civil Protection operator',
  'want': 'municipalities ranked by risk score for the selected hazard',
  'so': 'I prioritize limited resources',
  'ac': ['The ranking order matches the stored scores.', 'The ranking follows the hazard filter.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A84, A89',
  'deps': 'PB-26',
  'nfr': ''},
 {'n': 29,
  'pb': 'PB-29',
  'us': 'US-29',
  'epic': 'E06',
  'fr': 'FR-29',
  'feature': 'Plain-language level descriptions',
  'value': 'Understandable information',
  'moscow': 'Should Have',
  'priority': 'Medium',
  'sp': 3,
  'sprint': 4,
  'role': 'cooperative representative',
  'want': 'a plain-language description next to each risk level',
  'so': 'I understand what each level means without technical training',
  'ac': ['Each level has a Spanish description approved by Civil Protection (A79).',
         'Descriptions use no technical terms such as F1, SHAP or percentile.'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A79',
  'deps': 'PB-19',
  'nfr': ''},
 {'n': 30,
  'pb': 'PB-30',
  'us': 'US-30',
  'epic': 'E06',
  'fr': 'FR-30',
  'feature': 'Drivers in plain language',
  'value': 'Explainable predictions',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 4,
  'role': 'Civil Protection operator',
  'want': 'the three main contributing variables of a score in plain language',
  'so': 'I understand why the risk is high',
  'ac': ['Selecting a score shows its three drivers in Spanish plain language.',
         'The drivers shown match the stored SHAP contributors (PB-21).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A78, A89',
  'deps': 'PB-21, PB-27',
  'nfr': ''},
 {'n': 31,
  'pb': 'PB-31',
  'us': 'US-31',
  'epic': 'E06',
  'fr': 'FR-31',
  'feature': 'Population and elevation',
  'value': 'Context for decisions',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 1,
  'sprint': 4,
  'role': 'Civil Protection operator',
  'want': 'the population and elevation of the selected municipality',
  'so': 'I weigh exposure when planning a response',
  'ac': ['Displayed values match the INEGI data loaded by PB-06.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A78',
  'deps': 'PB-06',
  'nfr': ''},
 {'n': 32,
  'pb': 'PB-32',
  'us': 'US-32',
  'epic': 'E06',
  'fr': 'FR-32',
  'feature': 'Comparison with past years',
  'value': 'Seasonal planning',
  'moscow': 'Should Have',
  'priority': 'Medium',
  'sp': 3,
  'sprint': 4,
  'role': 'cooperative representative',
  'want': 'current indicators compared with the same month of each year since 2020',
  'so': 'I compare this season with past ones',
  'ac': ['The comparison shows the same month for every year from 2020.', 'Values match the master table.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A78, A89',
  'deps': 'PB-27',
  'nfr': ''},
 {'n': 33,
  'pb': 'PB-33',
  'us': 'US-33',
  'epic': 'E07',
  'fr': 'FR-33',
  'feature': 'PDF risk report',
  'value': 'Official communication',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 4,
  'role': 'Civil Protection operator',
  'want': 'a PDF risk report for a selected municipality',
  'so': 'I share it in meetings with municipal authorities',
  'ac': ['The report contains current scores, levels, drivers and data date.',
         'It is generated within 10 s (NFR-04).',
         'It is labeled as a Calidum estimate (NFR-31).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A87',
  'deps': 'PB-27',
  'nfr': 'NFR-04, NFR-31'},
 {'n': 34,
  'pb': 'PB-34',
  'us': 'US-34',
  'epic': 'E07',
  'fr': 'FR-34',
  'feature': 'CSV export',
  'value': 'Research access',
  'moscow': 'Could Have',
  'priority': 'Low',
  'sp': 2,
  'sprint': 4,
  'role': 'environmental researcher',
  'want': 'to export historical risk scores to CSV for a date range',
  'so': 'I can use them in conservation studies',
  'ac': ['Exported rows match the selected date range.', 'Each row includes the data date and model version.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A87',
  'deps': 'PB-27',
  'nfr': ''},
 {'n': 35,
  'pb': 'PB-35',
  'us': 'US-35',
  'epic': 'E07',
  'fr': 'FR-35',
  'feature': 'Methodology page',
  'value': 'Transparency',
  'moscow': 'Should Have',
  'priority': 'Medium',
  'sp': 2,
  'sprint': 4,
  'role': 'environmental researcher',
  'want': 'a methodology page describing sources, update schedules and limitations',
  'so': 'I can judge how reliable the results are',
  'ac': ['The page describes every data source, its update schedule and the model limitations.',
         'The Data Science Lead approves the content.'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A83',
  'deps': 'PB-37',
  'nfr': ''},
 {'n': 36,
  'pb': 'PB-36',
  'us': 'US-36',
  'epic': 'E07',
  'fr': 'FR-36',
  'feature': 'Data source attribution',
  'value': 'Compliance with terms of use',
  'moscow': 'Should Have',
  'priority': 'Medium',
  'sp': 2,
  'sprint': 4,
  'role': 'environmental researcher',
  'want': 'the attribution of each data source on every view that shows its data',
  'so': "providers' terms of use are respected",
  'ac': ['Attribution appears on every view with source data.',
         'The terms-of-use checklist is complete for every source (NFR-30).'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A83, A85',
  'deps': 'PB-25',
  'nfr': 'NFR-30'},
 {'n': 37,
  'pb': 'PB-37',
  'us': 'US-37',
  'epic': 'E04',
  'fr': 'FR-37',
  'feature': 'Validation report vs baselines',
  'value': 'Evidence for acceptance',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 5,
  'sprint': 2,
  'role': 'Executive Sponsor',
  'want': 'a year-by-year validation report against persistence and climatology',
  'so': 'I accept or reject each hazard model on evidence',
  'ac': ['The report covers each hazard and each test year with precision, recall, F1-score and ROC-AUC.',
         'The Technical Lead reproduces the F1-scores within 0.02 (A53).',
         'The report is ready before the Sprint 2 review.'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A51, A53',
  'deps': 'PB-15–PB-17',
  'nfr': ''},
 {'n': 38,
  'pb': 'PB-38',
  'us': 'US-38',
  'epic': 'E04',
  'fr': 'FR-38',
  'feature': 'With and without AOD comparison',
  'value': 'Evidence-based scope decision',
  'moscow': 'Should Have',
  'priority': 'Medium',
  'sp': 2,
  'sprint': 2,
  'role': 'Executive Sponsor',
  'want': 'both model configurations evaluated under the same walk-forward validation',
  'so': 'the aerosol decision is based on evidence',
  'ac': ['Run A and Run B use identical folds and metrics.',
         'The result states whether Run B improves the F1-score (NFR-27).',
         'The decision is recorded at A54.'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A52, A54',
  'deps': 'PB-05, PB-37',
  'nfr': 'NFR-27'},
 {'n': 39,
  'pb': 'PB-39',
  'us': 'US-39',
  'epic': 'E05',
  'fr': 'FR-39',
  'feature': 'Model version activation',
  'value': 'Continuity',
  'moscow': 'Should Have',
  'priority': 'Medium',
  'sp': 3,
  'sprint': 3,
  'role': 'member of the data science team',
  'want': 'to activate a new model version without interrupting the dashboard',
  'so': 'improvements reach users safely',
  'ac': ['Activating a new version under load keeps the dashboard available.',
         'The active version and its activation date appear in the administration panel.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A66',
  'deps': 'PB-47',
  'nfr': ''},
 {'n': 40,
  'pb': 'PB-40',
  'us': 'US-40',
  'epic': 'E08',
  'fr': 'FR-40',
  'feature': 'User authentication',
  'value': 'Security',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 4,
  'role': 'system administrator',
  'want': 'every user to log in before seeing the dashboard',
  'so': 'only authorized people access risk data',
  'ac': ['Unauthenticated access is redirected to the login page.',
         'Passwords are stored only as salted one-way hashes (NFR-06).',
         'All traffic uses HTTPS with TLS 1.2 or higher (NFR-05).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A88, A91',
  'deps': 'Processing agreement signed (A80)',
  'nfr': 'NFR-05, NFR-06'},
 {'n': 41,
  'pb': 'PB-41',
  'us': 'US-41',
  'epic': 'E08',
  'fr': 'FR-41',
  'feature': 'User roles',
  'value': 'Security',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 4,
  'role': 'system administrator',
  'want': 'each user assigned one role',
  'so': 'people see only what their job needs',
  'ac': ['Each user has exactly one of the five roles: Administrator, Data Science, Civil Protection, Cooperative, Researcher.',
         "A test user per role confirms the role's permissions."],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A88',
  'deps': 'PB-40',
  'nfr': ''},
 {'n': 42,
  'pb': 'PB-42',
  'us': 'US-42',
  'epic': 'E08',
  'fr': 'FR-42',
  'feature': 'Administrator-only functions',
  'value': 'Integrity of alerts',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 4,
  'role': 'system administrator',
  'want': 'threshold configuration and user administration restricted to administrators',
  'so': 'no one else can change alert behavior',
  'ac': ['Non-administrator roles are denied access to configuration and user administration.',
         'Denied attempts are recorded in the audit log.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A88, A91',
  'deps': 'PB-41',
  'nfr': ''},
 {'n': 43,
  'pb': 'PB-43',
  'us': 'US-43',
  'epic': 'E08',
  'fr': 'FR-43',
  'feature': 'Privacy notice',
  'value': 'Legal compliance',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 1,
  'sprint': 4,
  'role': 'Civil Protection operator',
  'want': 'to see the privacy notice before giving my personal data',
  'so': 'I know how my data will be used',
  'ac': ['The privacy notice appears before the registration form.',
         'Only name, institutional email, organization and role are collected (NFR-28).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A90',
  'deps': 'PB-40',
  'nfr': 'NFR-28'},
 {'n': 44,
  'pb': 'PB-44',
  'us': 'US-44',
  'epic': 'E08',
  'fr': 'FR-44',
  'feature': 'ARCO requests',
  'value': 'Legal compliance',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 4,
  'role': 'Civil Protection operator',
  'want': 'to submit access, rectification, cancellation or opposition requests about my data',
  'so': 'I can exercise my rights under the law',
  'ac': ['A logged-in user can submit an ARCO request.',
         'Each request is recorded with date and status, and the Finance Lead is notified.'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A90',
  'deps': 'PB-43',
  'nfr': ''},
 {'n': 45,
  'pb': 'PB-45',
  'us': 'US-45',
  'epic': 'E08',
  'fr': 'FR-45',
  'feature': 'Audit log',
  'value': 'Accountability',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 4,
  'role': 'system administrator',
  'want': 'an audit log of logins, threshold changes and role changes',
  'so': 'every sensitive change can be traced',
  'ac': ['Logins, threshold changes and role changes each create an entry with user and time.',
         'Entries are kept for at least 12 months (NFR-08).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A90, A91',
  'deps': 'PB-40',
  'nfr': 'NFR-08'},
 {'n': 46,
  'pb': 'PB-46',
  'us': 'US-46',
  'epic': 'E03',
  'fr': 'FR-46',
  'feature': 'Job status page',
  'value': 'Operational control',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 2,
  'sprint': 1,
  'role': 'system administrator',
  'want': 'to see the result of the last run of each download job',
  'so': 'I detect failures quickly',
  'ac': ['The page lists every job with its last run time and status.',
         'A forced failure appears as failed.',
         'The cause can be found in the logs within 30 minutes (NFR-33).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A37, A39',
  'deps': 'PB-01, PB-07',
  'nfr': 'NFR-33'},
 {'n': 47,
  'pb': 'PB-47',
  'us': 'US-47',
  'epic': 'E05',
  'fr': 'NFR-02, NFR-10',
  'feature': 'Automatic scoring service (enabler)',
  'value': 'Always-available information',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 8,
  'sprint': 3,
  'role': 'Civil Protection operator',
  'want': 'scores recalculated automatically after each data update, and kept when a source fails',
  'so': 'the dashboard is always current or clearly dated',
  'ac': ['Recalculation for all municipalities and hazards finishes within 2 h of new data (NFR-02).',
         'With a source disabled, the last valid scores remain visible with their data date (NFR-10).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A62, A65, A68',
  'deps': 'PB-15–PB-17',
  'nfr': 'NFR-02, NFR-10'},
 {'n': 48,
  'pb': 'PB-48',
  'us': 'US-48',
  'epic': 'E09',
  'fr': 'NFR-16, NFR-17',
  'feature': 'User guide and operator training (enabler)',
  'value': 'Adoption',
  'moscow': 'Should Have',
  'priority': 'Medium',
  'sp': 3,
  'sprint': 4,
  'role': 'Civil Protection operator',
  'want': 'a Spanish user guide and a short training',
  'so': 'I can use the dashboard from the first day of the pilot',
  'ac': ['The Spanish user guide is delivered before UAT (NFR-17).',
         'Training lasts 2 hours or less and operators score at least 90% on the comprehension check (NFR-16).'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A77, A81, A86',
  'deps': 'PB-24, PB-25',
  'nfr': 'NFR-16, NFR-17'},
 {'n': 49,
  'pb': 'PB-49',
  'us': 'US-49',
  'epic': 'E09',
  'fr': 'NFR-01, NFR-03, NFR-05, NFR-07',
  'feature': 'Performance and security verification (enabler)',
  'value': 'Release confidence',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 5,
  'sprint': 5,
  'role': 'Executive Sponsor',
  'want': 'the system tested for load and security before release',
  'so': 'it meets its quality requirements',
  'ac': ["With 50 concurrent users, the map's 95th-percentile load time is 3 s or less (NFR-01, NFR-03).",
         'The TLS scan passes on every endpoint (NFR-05).',
         'No credentials appear in the source code (NFR-07).'],
  'built_by': 'DSL',
  'tested_by': 'TL',
  'activities': 'A95, A96, A97',
  'deps': 'Feature freeze at the Sprint 4 review (A92)',
  'nfr': 'NFR-01, NFR-03, NFR-05, NFR-07'},
 {'n': 50,
  'pb': 'PB-50',
  'us': 'US-50',
  'epic': 'E09',
  'fr': 'NFR-09, NFR-11, NFR-12',
  'feature': 'Production release and restore (enabler)',
  'value': 'Availability',
  'moscow': 'Must Have',
  'priority': 'High',
  'sp': 3,
  'sprint': 5,
  'role': 'Civil Protection operator',
  'want': 'the MVP deployed to production with tested backups',
  'so': 'the service is available and recoverable',
  'ac': ['The restore test finishes within 4 hours (NFR-11).',
         'The master table can be rebuilt from raw files (NFR-12).',
         'Production deployment happens only after the Gate 3 approval (A103).'],
  'built_by': 'TL',
  'tested_by': 'DSL',
  'activities': 'A101, A104',
  'deps': 'PB-49; UAT and Gate 3 (A103)',
  'nfr': 'NFR-11, NFR-12'}]

# 24 risks - Activity 8 risk register, analysis, response plan
RISKS = [{'id': 'R-01',
  'name': 'Models fail to beat the baselines',
  'desc': 'One or more hazard models do not reach a higher F1-score than the persistence and climatology baselines (NFR-25)',
  'category': 'RC1.1 Data & Models',
  'source': 'SRS NFR-25; Data Acquisition Strategy (record 2020–2026)',
  'cause': 'Short record (2,404 days, 26,444 municipality-days) with few extreme events per municipality and hazard',
  'consequence': 'Hazard cannot be accepted at UAT; model rework inside Sprint 2, which has no float',
  'wbs': '3.2.2, 3.2.5',
  'owner': 'Data Science Lead (DEV·QA)',
  'p': 4,
  'i': 5,
  'exposure': 20,
  'level': 'Critical',
  'tolerance': 'Immediate escalation',
  'strategy': 'Mitigate',
  'preventive': 'Count labeled events per hazard in A20 (week 2); pool municipalities into one global model when a hazard has '
                'fewer than 30 events (A49 compares both); run the baseline comparison per hazard in A51 by day 23',
  'responsible': 'Data Science Lead (DEV·QA)',
  'residual': '2 × 5 = 10 (Medium)',
  'trigger': "On day 23 (A51), a hazard's walk-forward F1-score is not above the best baseline",
  'response': 'Retrain that hazard with the pooled global model and a reduced feature set before the Sprint 2 review; if it '
              'still fails, the PO raises a change request to deliver it as “experimental” or move it to Future Extensions',
  'outcome': 'No hazard reaches users without beating both baselines'},
 {'id': 'R-02',
  'name': 'Unreliable event labels',
  'desc': 'Historical heatwave, drought and flood events are labeled incorrectly',
  'category': 'RC1.1 Data & Models',
  'source': 'WBS 2.2.4 Model Validation Plan; schedule A18, A47, A48',
  'cause': 'Sparse CENAPRED disaster records and ambiguous thresholds (90th-percentile heat, SPI) per municipality',
  'consequence': 'Models learn the wrong target; validation results and alert thresholds become meaningless',
  'wbs': '2.2.4, 3.2.2',
  'owner': 'Data Science Lead (DEV·QA)',
  'p': 3,
  'i': 4,
  'exposure': 12,
  'level': 'High',
  'tolerance': 'Mitigate',
  'strategy': 'Mitigate',
  'preventive': 'Write the labeling rules in A18 with their source; check 20 labeled events against CENAPRED declaratorias '
                'before training; Civil Protection reviews the labels in A48',
  'responsible': 'Data Science Lead (DEV·QA)',
  'residual': '2 × 4 = 8 (Medium)',
  'trigger': 'More than 3 of the 20 sampled events disagree with official records, or Civil Protection rejects the labels in A48',
  'response': 'Correct the rule and relabel before A49 starts; record the change in the validation plan',
  'outcome': 'Labels agreed with Civil Protection before model training'},
 {'id': 'R-03',
  'name': 'False alarms erode trust',
  'desc': 'The system issues too many High-level warnings that do not match real events',
  'category': 'RC1.1 Data & Models',
  'source': 'Project Charter risk; SN-03; SRS FR-19, FR-23',
  'cause': 'Thresholds set too low or a poorly calibrated model',
  'consequence': 'Civil Protection stops trusting or using the alerts panel; reputational damage to Calidum',
  'wbs': '3.3.1, 3.3.2',
  'owner': 'Data Science Lead (DEV·QA)',
  'p': 3,
  'i': 5,
  'exposure': 15,
  'level': 'High',
  'tolerance': 'Mitigate',
  'strategy': 'Mitigate',
  'preventive': 'Propose thresholds from back-test results (A61) and agree a maximum false-alarm share with Civil Protection in '
                'the workshop (A63); log every warning against observed events during the pilot (A82)',
  'responsible': 'Data Science Lead (DEV·QA)',
  'residual': '2 × 4 = 8 (Medium)',
  'trigger': 'During the pilot, the false-alarm share exceeds the value agreed in A63 for two consecutive weeks',
  'response': 'Raise the High threshold for that hazard through the administrator panel (FR-20) and re-run the back-test; inform '
              'Civil Protection of the change',
  'outcome': 'False-alarm share within the agreed limit by UAT'},
 {'id': 'R-04',
  'name': 'Missing or sentinel values distort the data',
  'desc': 'Values such as -999 or gaps enter the master table as real data',
  'category': 'RC1.1 Data & Models',
  'source': 'Project Charter risk; SRS FR-09, NFR-23',
  'cause': 'Sources mark missing data with sentinel values; CHIRPS and NASA POWER gaps',
  'consequence': 'Biased features and wrong risk scores',
  'wbs': '3.1.2',
  'owner': 'Data Science Lead (DEV·QA)',
  'p': 2,
  'i': 4,
  'exposure': 8,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Mitigate',
  'preventive': 'Convert sentinels to missing in A30; test the master table in A36 (26,444 rows, 0 duplicates, 0% imputed); '
                'publish a score only with valid inputs',
  'responsible': 'Data Science Lead (DEV·QA)',
  'residual': '1 × 4 = 4 (Low)',
  'trigger': 'A36 or a later daily load finds a sentinel value or a duplicate key',
  'response': 'Stop publication for the affected day, fix the cleaning rule and rebuild from raw files (NFR-12)',
  'outcome': '0 sentinel values in model inputs'},
 {'id': 'R-05',
  'name': 'Feature leakage inflates validation',
  'desc': 'Features for day t use information from after day t',
  'category': 'RC1.1 Data & Models',
  'source': 'SRS NFR-24; schedule A43, A45',
  'cause': 'Rolling windows or accumulations computed over the full series',
  'consequence': 'Validation looks better than real performance; the model fails in the pilot',
  'wbs': '3.2.1',
  'owner': 'Data Science Lead (DEV·QA)',
  'p': 2,
  'i': 5,
  'exposure': 10,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Mitigate',
  'preventive': 'Run the automated leakage test (A45) on every feature change; the Technical Lead reproduces the validation '
                'independently (A53)',
  'responsible': 'Data Science Lead (DEV·QA)',
  'residual': '1 × 5 = 5 (Low)',
  'trigger': 'The leakage test fails, or A53 cannot reproduce the F1-scores within 0.02',
  'response': 'Fix the feature code and re-run A51 before the Sprint 2 review',
  'outcome': 'Validation results reproducible by a second team member'},
 {'id': 'R-06',
  'name': 'Dashboard or recalculation too slow',
  'desc': 'The map loads in more than 3 s or the daily recalculation takes more than 2 h',
  'category': 'RC1.2 Architecture & Performance',
  'source': 'SRS NFR-01, NFR-02; RBS 3.1.1 server (2 vCPU, 4 GB)',
  'cause': 'Small cloud server and on-the-fly computation of scores and map layers',
  'consequence': 'NFR-01 or NFR-02 fails in Sprint 5 testing; poor experience for operators',
  'wbs': '3.3.3, 3.3.4',
  'owner': 'Technical Lead (DEV·DevOps)',
  'p': 2,
  'i': 3,
  'exposure': 6,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Mitigate',
  'preventive': 'Measure recalculation time in A68 and map load in A73 (Sprint 3), two sprints before the load test (A96); store '
                'pre-computed scores per municipality',
  'responsible': 'Technical Lead (DEV·DevOps)',
  'residual': '1 × 3 = 3 (Low)',
  'trigger': 'A68 or A73 measures more than 80% of the limit (1.6 h or 2.4 s)',
  'response': 'Pre-compute map layers after each recalculation and cache them',
  'outcome': 'NFR-01 and NFR-02 met with margin before Sprint 5'},
 {'id': 'R-07',
  'name': 'Data source outage or delay',
  'desc': 'NASA POWER, CHIRPS or INEGI are unavailable or publish later than expected',
  'category': 'RC3.1 Data Providers',
  'source': 'Project Charter assumption and constraint (2–3 day latency); SRS FR-07, NFR-10',
  'cause': "Provider maintenance, rate limits or publication delays outside Calidum's control",
  'consequence': 'Stale risk scores; failed download jobs',
  'wbs': '3.1.1, 3.3.4',
  'owner': 'Technical Lead (DEV·DevOps)',
  'p': 3,
  'i': 3,
  'exposure': 9,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Mitigate',
  'preventive': 'Retries (A33), fallback to last valid scores with their data date (A65), job status page (A37)',
  'responsible': 'Technical Lead (DEV·DevOps)',
  'residual': '3 × 2 = 6 (Medium)',
  'trigger': 'A source fails all retries, or no new data arrives for more than 5 days',
  'response': 'Show the data date warning on the dashboard and notify Civil Protection; retry manually once the source is back',
  'outcome': 'The dashboard never shows scores without their data date'},
 {'id': 'R-08',
  'name': 'Data source format or API change',
  'desc': 'A provider changes its API, file format or authentication',
  'category': 'RC1.3 Integration',
  'source': 'RBS 2.1.1–2.1.4; SRS NFR-19, NFR-20',
  'cause': 'New CHIRPS version, INEGI endpoint or token changes, Earthdata login changes',
  'consequence': 'Ingestion jobs break; rework in the pipeline',
  'wbs': '3.1.1',
  'owner': 'Technical Lead (DEV·DevOps)',
  'p': 2,
  'i': 3,
  'exposure': 6,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Mitigate',
  'preventive': 'One module per source (NFR-19) and all URLs in one configuration file (NFR-20); check provider notices at the '
                'weekly risk review (A109)',
  'responsible': 'Technical Lead (DEV·DevOps)',
  'residual': '2 × 2 = 4 (Low)',
  'trigger': 'A download job fails with a format or authentication error',
  'response': 'Update the source module and configuration; re-run the peer test of that job (A38 procedure)',
  'outcome': 'Only the affected source module changes'},
 {'id': 'R-09',
  'name': 'Source data revisions',
  'desc': 'NASA POWER provisional values and CHIRPS preliminary data are revised after publication',
  'category': 'RC3.1 Data Providers',
  'source': 'Data Acquisition Strategy; SRS FR-02, FR-04, FR-14',
  'cause': 'Providers replace provisional data with final values (2–3 months for NASA POWER, monthly for CHIRPS)',
  'consequence': 'Past inputs and scores change; small model drift',
  'wbs': '3.1.1, 3.1.2',
  'owner': 'Data Science Lead (DEV·QA)',
  'p': 4,
  'i': 2,
  'exposure': 8,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Accept',
  'preventive': 'Accepted by design: monthly re-download (FR-02), CHIRPS final replacement (FR-04) and dataset version per file '
                '(FR-14)',
  'responsible': 'Data Science Lead (DEV·QA)',
  'residual': '4 × 1 = 4 (Low)',
  'trigger': 'A revision changes more than 5% of the values of one month',
  'response': 'Rebuild the master table for that month and re-score; note the revision in the methodology page',
  'outcome': 'Historical data always matches the latest official version'},
 {'id': 'R-10',
  'name': 'Aerosol data (AOD) does not improve the model',
  'desc': 'MAIAC AOD fails NFR-27, so the air quality hazard approved in the scope change cannot be delivered',
  'category': 'RC1.1 Data & Models',
  'source': 'Charter 2026-V2 change request; SRS NFR-27; Data Acquisition Strategy (about 20% missing days, weak PM2.5 '
            'correlation)',
  'cause': 'Cloud-cover gaps and a weak relation between AOD and ground-level pollution',
  'consequence': 'Fourth hazard dropped after stakeholders expected it; effort on A44 and A52 not reused',
  'wbs': '1.1.3, 3.2.3',
  'owner': 'Data Science Lead (DEV·QA)',
  'p': 4,
  'i': 3,
  'exposure': 12,
  'level': 'High',
  'tolerance': 'Mitigate',
  'strategy': 'Escalate',
  'preventive': 'Time-box AOD work to A44 (1 day) and A52 (0.5 day); tell Civil Protection in the walkthrough (A7) that air '
                'quality is conditional; the Sponsor decides at A54 (week 5)',
  'responsible': 'Data Science Lead (DEV·QA)',
  'residual': '4 × 1 = 4 (Low)',
  'trigger': 'A52 shows that the configuration with AOD has an F1-score equal to or below the one without it',
  'response': 'The Sponsor decides at A54 to drop air quality; the PO updates the backlog and informs Civil Protection at the '
              'Sprint 2 review',
  'outcome': 'A documented decision by week 5, with no air quality work in Sprints 3–5 if rejected'},
 {'id': 'R-11',
  'name': 'Cloud provider outage',
  'desc': 'The DigitalOcean server or database is unavailable during the pilot or after release',
  'category': 'RC3.2 Cloud Services',
  'source': 'RBS 3.1.1, 3.1.2, 2.3.3; SRS NFR-09, NFR-11',
  'cause': 'Provider incident or data-center failure',
  'consequence': 'Dashboard unavailable; NFR-09 (99% availability) at risk',
  'wbs': '3.5.4',
  'owner': 'Technical Lead (DEV·DevOps)',
  'p': 2,
  'i': 4,
  'exposure': 8,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Transfer',
  'preventive': "Rely on the provider's service level and weekly backups (NL4); run the restore test before release (A101); keep "
                'the staging server as a warm standby',
  'responsible': 'Technical Lead (DEV·DevOps)',
  'residual': '2 × 2 = 4 (Low)',
  'trigger': 'Production unavailable for more than 30 minutes',
  'response': 'Restore the latest backup on the staging server and point the domain to it',
  'outcome': 'Service restored in 4 hours or less (NFR-11)'},
 {'id': 'R-12',
  'name': 'Scores mistaken for official alerts',
  'desc': 'Users or media treat Calidum risk scores as official SMN or CENAPRED alerts',
  'category': 'RC3.3 Regulatory & Public Alerts',
  'source': 'SRS NFR-31; Stakeholder Register (urban residents)',
  'cause': 'Scores shared outside Civil Protection without context',
  'consequence': 'Contradiction with official alerts; legal and reputational exposure',
  'wbs': '3.4.3',
  'owner': 'Product Owner',
  'p': 2,
  'i': 4,
  'exposure': 8,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Mitigate',
  'preventive': 'Label every view and report as a Calidum estimate (NFR-31); explain limits in the methodology page (A83) and in '
                'operator training (A77)',
  'responsible': 'Product Owner',
  'residual': '1 × 4 = 4 (Low)',
  'trigger': 'A score or report is published outside Civil Protection without the label',
  'response': 'Contact the publisher with the methodology page; Civil Protection issues the clarification',
  'outcome': 'Every published score carries the estimate label'},
 {'id': 'R-13',
  'name': 'Sprint 2 overload on the Data Science team',
  'desc': 'The Data Science Lead uses 7 of 10 days in Sprint 2 with no float (7.5 before Developer 3 took A55)',
  'category': 'RC2.1 Schedule',
  'source': 'Schedule section 4.5 (critical path); Activity 7 team load',
  'cause': 'Core model work (features, labels, three models and SHAP) still depends heavily on the Data Science Lead',
  'consequence': 'The week-5 milestone slips, delaying thresholds (Sprint 3) and the pilot (week 8)',
  'wbs': '3.2',
  'owner': 'Project Manager / Scrum Master',
  'p': 4,
  'i': 4,
  'exposure': 16,
  'level': 'Critical',
  'tolerance': 'Immediate escalation',
  'strategy': 'Mitigate',
  'preventive': 'Developer 3 builds the SHAP explanations (US-21, A55); the Technical Lead takes A53 and A57; check the '
                'burndown at every daily scrum (A106, A107); drop the AOD comparison (A52) first if the sprint slips',
  'responsible': 'Project Manager / Scrum Master',
  'residual': '3 × 3 = 9 (Medium)',
  'trigger': "On day 20 the Data Science Lead's remaining work is more than 1 day behind the burndown",
  'response': "Drop A52 and decide AOD as rejected; use the Technical Lead's 2-day reserve (A46) for support tasks",
  'outcome': 'Sprint 2 review held on day 25 with the three core models'},
 {'id': 'R-14',
  'name': 'Sprint 1 pipeline not ready at Gate 1',
  'desc': 'The whole data pipeline must be built in one week with no float',
  'category': 'RC2.1 Schedule',
  'source': 'Schedule (Sprint 1 = week 3, zero float); Data Acquisition Strategy rated “Conditionally Ready”',
  'cause': 'Open data conditions (formats, dates, licenses) still unresolved when Sprint 1 starts',
  'consequence': 'Gate 1 not passed; Sprint 2 starts without a validated master table',
  'wbs': '3.1',
  'owner': 'Technical Lead (DEV·DevOps)',
  'p': 3,
  'i': 4,
  'exposure': 12,
  'level': 'High',
  'tolerance': 'Mitigate',
  'strategy': 'Mitigate',
  'preventive': "Close the open conditions list (A16) by day 5; start from the data science team's existing scripts and master "
                'table; Gate 1 checklist reviewed on day 13',
  'responsible': 'Technical Lead (DEV·DevOps)',
  'residual': '2 × 4 = 8 (Medium)',
  'trigger': 'On day 13 the master table test (A36) or any ingestion job test (A38) fails',
  'response': 'Focus the development team on the failing item; move the job status page (A37) to Sprint 2 if needed',
  'outcome': 'Gate 1 passed in week 3'},
 {'id': 'R-15',
  'name': 'Sprint 5 compression',
  'desc': 'Tests, fixes, UAT, Gate 3 and deployment fit into five days with no float',
  'category': 'RC2.1 Schedule',
  'source': 'Schedule (Sprint 5 critical chain)',
  'cause': 'Defects found late leave no time to fix and re-test before UAT',
  'consequence': 'Release delayed past week 10, or released with open critical defects',
  'wbs': '3.5',
  'owner': 'Project Manager / Scrum Master',
  'p': 3,
  'i': 5,
  'exposure': 15,
  'level': 'High',
  'tolerance': 'Mitigate',
  'strategy': 'Mitigate',
  'preventive': 'Feature freeze at the Sprint 4 review (A92); run the load and TLS tests on day 46 (A96, A97); daily defect '
                'triage during Sprint 5',
  'responsible': 'Project Manager / Scrum Master',
  'residual': '2 × 5 = 10 (Medium)',
  'trigger': 'An open critical defect on day 48, before UAT (A100)',
  'response': 'Fix and re-test only critical defects; the Sponsor decides at Gate 3 (A103) whether to release or delay',
  'outcome': 'No release with open critical defects'},
 {'id': 'R-16',
  'name': 'Key-person dependency',
  'desc': 'The project depends on one Technical Lead and one Data Science Lead; Developer 3 provides limited Data Science backup',
  'category': 'RC2.2 Resources',
  'source': 'RBS 1.3.1, 1.3.2; Activity 7 (287.5 h and 275.5 h, about 72% load each)',
  'cause': 'Illness, academic load or departure of either role-specific lead',
  'consequence': 'A one-week absence stops a whole sprint',
  'wbs': '3.1–3.5',
  'owner': 'Project Manager / Scrum Master',
  'p': 3,
  'i': 4,
  'exposure': 12,
  'level': 'High',
  'tolerance': 'Mitigate',
  'strategy': 'Mitigate',
  'preventive': 'Cross-review by a developer who did not build the story; module documentation (NFR-21); code and notes in '
                'the shared repository every day',
  'responsible': 'Project Manager / Scrum Master',
  'residual': '3 × 3 = 9 (Medium)',
  'trigger': 'Either role-specific lead is unavailable for more than 2 working days',
  'response': 'The remaining development team takes the critical-path tasks; the PO moves lower-priority stories out of the sprint',
  'outcome': 'No single absence stops a sprint'},
 {'id': 'R-17',
  'name': 'Budget overrun beyond the reserve',
  'desc': 'Rework or extra effort exceeds the MXN 15,707 contingency reserve',
  'category': 'RC2.3 Cost',
  'source': 'Activity 7 budget (MXN 157,070) and Charter ±10% authority',
  'cause': 'Model retraining, defect fixing or unplanned stakeholder sessions',
  'consequence': 'Cost baseline exceeded; Sponsor approval required',
  'wbs': 'All',
  'owner': 'Project Manager / Scrum Master',
  'p': 2,
  'i': 5,
  'exposure': 10,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Mitigate',
  'preventive': 'Biweekly budget report with variance (A112); escalation above 10% (A113); every change request includes its '
                'cost (A110)',
  'responsible': 'Project Manager / Scrum Master',
  'residual': '1 × 5 = 5 (Low)',
  'trigger': 'Actual cost exceeds planned cost by more than 10% in a budget report',
  'response': 'The Finance Lead escalates to the Sponsor (A113); the PO removes low-priority stories',
  'outcome': 'Cost variance kept within ±10%'},
 {'id': 'R-18',
  'name': 'Cloud costs in US dollars increase',
  'desc': 'Exchange-rate changes or price increases raise the cloud bill',
  'category': 'RC2.3 Cost',
  'source': 'Activity 7 non-labor costs NL1–NL5 (US$128.80)',
  'cause': 'Peso depreciation or provider price changes',
  'consequence': 'Small cost increase (cloud is 1.5% of the budget)',
  'wbs': '3.1.1, 3.3.4, 3.5.4',
  'owner': 'Finance Lead',
  'p': 2,
  'i': 1,
  'exposure': 2,
  'level': 'Low',
  'tolerance': 'Accept',
  'strategy': 'Accept',
  'preventive': 'No action; absorbed by the reserve',
  'responsible': 'Finance Lead',
  'residual': '2 × 1 = 2 (Low)',
  'trigger': 'Cloud cost exceeds MXN 3,000 for the project',
  'response': 'Record it in the next budget report',
  'outcome': 'Recorded variance'},
 {'id': 'R-19',
  'name': 'Civil Protection not available',
  'desc': 'Civil Protection cannot attend reviews, workshops, training, pilot or UAT on schedule',
  'category': 'RC4.1 Stakeholders',
  'source': 'Stakeholder Register; schedule A7, A48, A56, A63, A81, A82, A100',
  'cause': 'Emergency operations and competing priorities of the agency',
  'consequence': 'Decisions on labels and thresholds delayed; the pilot cannot start in week 8',
  'wbs': '3.2.2, 3.3.1, 3.5.3',
  'owner': 'Product Owner',
  'p': 3,
  'i': 4,
  'exposure': 12,
  'level': 'High',
  'tolerance': 'Mitigate',
  'strategy': 'Mitigate',
  'preventive': 'At Gate 1 (week 3), book the dates of every session with a named liaison; send material 2 days before each '
                'session; offer remote sessions',
  'responsible': 'Product Owner',
  'residual': '2 × 4 = 8 (Medium)',
  'trigger': 'A session is cancelled or the liaison does not confirm 2 days before',
  'response': 'Reschedule within the same sprint; hold the session remotely; the liaison approves by email',
  'outcome': 'All Civil Protection sessions held in their planned sprint'},
 {'id': 'R-20',
  'name': 'Scope creep',
  'desc': 'New requests outside the MVP enter the backlog without change control',
  'category': 'RC4.2 Scope & Approvals',
  'source': 'SRS 1.2 and 8.3 (out of scope and future extensions); Charter change control',
  'cause': 'Stakeholders ask for email or SMS alerts, more municipalities, real-time data or PM2.5 values',
  'consequence': 'Schedule and cost increase; MVP goals diluted',
  'wbs': '1.2.2, 4.2.3',
  'owner': 'Product Owner',
  'p': 3,
  'i': 4,
  'exposure': 12,
  'level': 'High',
  'tolerance': 'Mitigate',
  'strategy': 'Avoid',
  'preventive': 'Every new request goes through change control (A110, A111) and is checked against the PM authority limits; '
                'out-of-scope items go to the Future Extensions list',
  'responsible': 'Product Owner',
  'residual': '2 × 3 = 6 (Medium)',
  'trigger': 'A story enters a sprint backlog without an approved change request',
  'response': 'Remove the story; assess it with its cost and schedule impact; the Sponsor decides if it exceeds PM authority',
  'outcome': 'Sprint backlogs contain only baseline or approved items'},
 {'id': 'R-21',
  'name': 'Sponsor conflict of interest',
  'desc': 'The Executive Sponsor also develops Data Science stories (US-12, US-21, US-22) and approves the models at A54',
  'category': 'RC4.3 Governance',
  'source': 'Project Charter roles; Activity 7 RACI (Sponsor accountable for A54, A103, A118)',
  'cause': 'Small company where the Sponsor also works on the project',
  'consequence': 'Gate and AOD decisions may look biased; the client may question acceptance',
  'wbs': '4.2.1, 3.2.3',
  'owner': 'Project Manager / Scrum Master',
  'p': 3,
  'i': 3,
  'exposure': 9,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Escalate',
  'preventive': 'Estefanía does not build the acceptance evidence (the validation report US-37 stays with the Data Science '
                'Lead) and does not review or accept her own stories; another developer tests her work. Decisions on models '
                '(A54) and release (A103) are co-signed by the PO (CEO), and the Technical Lead independently reproduces the '
                'results (A53)',
  'responsible': 'Project Manager / Scrum Master',
  'residual': '1 × 3 = 3 (Low)',
  'trigger': 'A gate decision is taken without the co-signature or the independent evidence',
  'response': 'The PM reopens the decision at the next review',
  'outcome': 'Every model and release decision has independent evidence'},
 {'id': 'R-22',
  'name': 'Personal data processed without legal basis',
  'desc': 'User data is processed before the data processing agreement is signed',
  'category': 'RC5.1 Data Protection',
  'source': 'SRS NFR-28, NFR-29; Stakeholder Register (SABG); schedule A19, A80',
  'cause': "Agreement signature (A80) delayed by the public agency's legal review",
  'consequence': 'Go-live blocked or sanction under LGPDPPSO/LFPDPPP',
  'wbs': '2.2.3, 3.4.4',
  'owner': 'Finance Lead',
  'p': 2,
  'i': 5,
  'exposure': 10,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Avoid',
  'preventive': 'No real personal data in any environment before A80; collect only name, institutional email, organization and '
                'role (NFR-28); privacy notice before registration (A90)',
  'responsible': 'Finance Lead',
  'residual': '1 × 5 = 5 (Low)',
  'trigger': 'A80 is not signed by the Sprint 4 review (A92)',
  'response': 'Use test accounts only; escalate the signature to the Sponsor and the Civil Protection director',
  'outcome': 'No personal data processed without a signed agreement'},
 {'id': 'R-23',
  'name': 'Unauthorized access or credential leak',
  'desc': 'An attacker or unauthorized user accesses the administrator panel or the source credentials',
  'category': 'RC5.2 Access & Credentials',
  'source': 'SRS FR-40–FR-45, NFR-05–NFR-08; RBS 3.2.2',
  'cause': 'Weak passwords, credentials stored in code, missing role checks',
  'consequence': 'Changed thresholds, false or missing warnings, data exposure',
  'wbs': '3.4.4, 3.1.1',
  'owner': 'Technical Lead (DEV·DevOps)',
  'p': 2,
  'i': 4,
  'exposure': 8,
  'level': 'Medium',
  'tolerance': 'Monitor',
  'strategy': 'Mitigate',
  'preventive': 'Secrets in environment variables (NFR-07); account lockout and hashed passwords (NFR-06, NFR-07); audit log of '
                'threshold and role changes (FR-45); security tests (A91) and TLS scan (A97)',
  'responsible': 'Technical Lead (DEV·DevOps)',
  'residual': '1 × 4 = 4 (Low)',
  'trigger': 'The audit log shows a threshold or role change not linked to a change request, or a security test fails',
  'response': 'Lock the affected account, rotate credentials, restore thresholds from the audit log',
  'outcome': 'No unauthorized change remains in production'},
 {'id': 'R-24',
  'name': 'UAT rejected or low usability',
  'desc': 'Operators cannot use the dashboard reliably (NFR-13: 90% find the highest-risk municipality in 60 s)',
  'category': 'RC6.1 Acceptance & Usability',
  'source': 'SRS NFR-13, NFR-16; Stakeholder Register (limited digital skills)',
  'cause': 'Interface designed without operator feedback; training too short',
  'consequence': 'UAT not signed; rework in Sprint 5',
  'wbs': '3.5.3, 5.1.1',
  'owner': 'Product Owner',
  'p': 3,
  'i': 4,
  'exposure': 12,
  'level': 'High',
  'tolerance': 'Mitigate',
  'strategy': 'Mitigate',
  'preventive': 'Train operators before the pilot (A81); measure NFR-13 every week of the pilot (A82); fix the top three '
                'usability findings in Sprint 5',
  'responsible': 'Product Owner',
  'residual': '2 × 4 = 8 (Medium)',
  'trigger': 'Usability success below 90% in the first pilot week',
  'response': 'Run a short follow-up training session and fix the screens with the most errors',
  'outcome': 'UAT signed with usability of at least 90%'}]

# =====================================================================================
# 4. GRAPHQL DOCUMENTS (validated against the public GitHub GraphQL schema)
# =====================================================================================
Q_VIEWER = """query Viewer { viewer { login id } }"""

Q_FIND_USER_PROJECT = """
query FindUserProject($login: String!, $q: String!) {
  user(login: $login) { id projectsV2(first: 50, query: $q) { nodes { id number title url closed } } }
}"""

Q_FIND_ORG_PROJECT = """
query FindOrgProject($login: String!, $q: String!) {
  organization(login: $login) { id projectsV2(first: 50, query: $q) { nodes { id number title url closed } } }
}"""

Q_REPO = """
query RepoInfo($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) { id nameWithOwner url labels(first: 100) { nodes { id name } } }
}"""

Q_REPO_ISSUES = """
query RepoIssues($owner: String!, $name: String!, $after: String) {
  repository(owner: $owner, name: $name) {
    issues(first: 100, after: $after, labels: ["calidum"], states: [OPEN, CLOSED]) {
      pageInfo { hasNextPage endCursor }
      nodes { id number title url body state parent { id } assignees(first: 10) { totalCount nodes { id login } } }
    }
  }
}"""

Q_USER_ID = """query UserId($login: String!) { user(login: $login) { id login } }"""

M_CREATE_PROJECT = """
mutation CreateProject($ownerId: ID!, $title: String!, $repositoryId: ID) {
  createProjectV2(input: {ownerId: $ownerId, title: $title, repositoryId: $repositoryId}) {
    projectV2 { id number url title }
  }
}"""

M_UPDATE_PROJECT = """
mutation UpdateProject($projectId: ID!, $desc: String, $readme: String) {
  updateProjectV2(input: {projectId: $projectId, shortDescription: $desc, readme: $readme}) { projectV2 { id } }
}"""

M_LINK_REPO = """
mutation LinkRepo($projectId: ID!, $repositoryId: ID!) {
  linkProjectV2ToRepository(input: {projectId: $projectId, repositoryId: $repositoryId}) { repository { id } }
}"""

Q_FIELDS = """
query ProjectFields($projectId: ID!) {
  node(id: $projectId) {
    ... on ProjectV2 {
      number
      url
      fields(first: 50) {
        nodes {
          ... on ProjectV2Field { id databaseId name dataType }
          ... on ProjectV2SingleSelectField { id databaseId name dataType options { id name } }
          ... on ProjectV2IterationField {
            id databaseId name dataType
            configuration {
              iterations { id title startDate duration }
              completedIterations { id title startDate duration }
            }
          }
        }
      }
      views(first: 50) { nodes { name } }
    }
  }
}"""

M_CREATE_FIELD = """
mutation CreateField($input: CreateProjectV2FieldInput!) {
  createProjectV2Field(input: $input) {
    projectV2Field {
      ... on ProjectV2Field { id name }
      ... on ProjectV2SingleSelectField { id name }
      ... on ProjectV2IterationField { id name }
    }
  }
}"""

M_UPDATE_FIELD = """
mutation UpdateField($input: UpdateProjectV2FieldInput!) {
  updateProjectV2Field(input: $input) {
    projectV2Field {
      ... on ProjectV2SingleSelectField { id name }
      ... on ProjectV2IterationField { id name }
    }
  }
}"""

M_CREATE_ISSUE = """
mutation CreateIssue($input: CreateIssueInput!) {
  createIssue(input: $input) { issue { id number title url } }
}"""

M_ADD_SUB_ISSUE = """
mutation AddSubIssue($issueId: ID!, $subIssueId: ID!) {
  addSubIssue(input: {issueId: $issueId, subIssueId: $subIssueId}) { issue { id } }
}"""

M_UPDATE_ISSUE = """
mutation UpdateIssue($id: ID!, $body: String!) {
  updateIssue(input: {id: $id, body: $body}) { issue { id } }
}"""

M_REMOVE_ASSIGNEES = """
mutation RemoveAssignees($assignableId: ID!, $assigneeIds: [ID!]!) {
  removeAssigneesFromAssignable(input: {assignableId: $assignableId, assigneeIds: $assigneeIds}) { clientMutationId }
}"""

M_ADD_ASSIGNEES = """
mutation AddAssignees($assignableId: ID!, $assigneeIds: [ID!]!) {
  addAssigneesToAssignable(input: {assignableId: $assignableId, assigneeIds: $assigneeIds}) { clientMutationId }
}"""

M_CLOSE_ISSUE = """
mutation CloseIssue($id: ID!) { closeIssue(input: {issueId: $id, stateReason: COMPLETED}) { issue { id } } }"""

M_REOPEN_ISSUE = """
mutation ReopenIssue($id: ID!) { reopenIssue(input: {issueId: $id}) { issue { id } } }"""

M_DELETE_ISSUE = """
mutation DeleteIssue($id: ID!) { deleteIssue(input: {issueId: $id}) { clientMutationId } }"""

M_ADD_ITEM = """
mutation AddItem($projectId: ID!, $contentId: ID!) {
  addProjectV2ItemById(input: {projectId: $projectId, contentId: $contentId}) { item { id } }
}"""

Q_ITEMS = """
query ProjectItems($projectId: ID!, $after: String) {
  node(id: $projectId) {
    ... on ProjectV2 {
      items(first: 100, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id
          isArchived
          itemType: fieldValueByName(name: "Item Type") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
          status: fieldValueByName(name: "Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
          sprint: fieldValueByName(name: "Sprint") { ... on ProjectV2ItemFieldIterationValue { title startDate duration } }
          points: fieldValueByName(name: "Story Points") { ... on ProjectV2ItemFieldNumberValue { number } }
          riskLevel: fieldValueByName(name: "Risk Level") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
          riskStatus: fieldValueByName(name: "Risk Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
          content {
            ... on Issue { number title state body labels(first: 10) { nodes { name } } assignees(first: 5) { nodes { login } } }
          }
        }
      }
    }
  }
}"""


def build_set_fields_mutation(n):
    """One request that sets n field values of one project item (aliases u0..un-1)."""
    var_defs = ["$p: ID!", "$i: ID!"]
    body = []
    for k in range(n):
        var_defs += [f"$f{k}: ID!", f"$v{k}: ProjectV2FieldValue!"]
        body.append(f"  u{k}: updateProjectV2ItemFieldValue(input: {{projectId: $p, itemId: $i, fieldId: $f{k}, value: $v{k}}}) "
                    "{ projectV2Item { id } }")
    return "mutation SetFields(" + ", ".join(var_defs) + ") {\n" + "\n".join(body) + "\n}"


# =====================================================================================
# 5. API CLIENTS
# =====================================================================================
class ApiError(RuntimeError):
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


def log(msg=""):
    print(msg, flush=True)


class GitHub:
    """Thin GitHub client: GraphQL + REST, retries on rate limits and 5xx errors."""

    def __init__(self, token, delay=1.0):
        self.s = requests.Session()
        self.s.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": REST_VERSION,
            "User-Agent": "calidum-github-setup",
        })
        self.delay = delay
        self.writes = 0
        self.dry = False

    def _request(self, method, url, **kw):
        r = None
        for attempt in range(6):
            r = self.s.request(method, url, timeout=90, **kw)
            limited = r.status_code in (403, 429) and ("rate limit" in r.text.lower() or "Retry-After" in r.headers)
            if limited:
                wait = int(r.headers.get("Retry-After") or 0) or 60 * (attempt + 1)
                if r.headers.get("X-RateLimit-Remaining") == "0":
                    wait = max(wait, int(r.headers.get("X-RateLimit-Reset", "0")) - int(time.time()) + 5)
                log(f"    GitHub rate limit reached - waiting {wait} s and retrying...")
                time.sleep(wait)
                continue
            if r.status_code in (502, 503, 504):
                time.sleep(5 * (attempt + 1))
                continue
            return r
        return r

    def gql(self, query, variables=None, write=False):
        for attempt in range(4):
            r = self._request("POST", GRAPHQL, json={"query": query, "variables": variables or {}})
            if r.status_code != 200:
                raise ApiError(f"GraphQL HTTP {r.status_code}: {r.text[:600]}", r.status_code)
            data = r.json()
            errors = data.get("errors") or []
            if any(e.get("type") == "RATE_LIMITED" for e in errors):
                log("    GraphQL rate limit reached - waiting 60 s...")
                time.sleep(60)
                continue
            if errors:
                raise ApiError("; ".join(e.get("message", str(e)) for e in errors))
            if write:
                self.writes += 1
                if self.delay:
                    time.sleep(self.delay)   # stay far below the secondary limit (80 writes/minute)
            return data["data"]
        raise ApiError("GraphQL rate limit persisted after 4 retries")

    def rest(self, method, path, body=None, ok=(200, 201), version=None, write=False):
        headers = {"X-GitHub-Api-Version": version} if version else None
        r = self._request(method, API + path, json=body, headers=headers)
        if r.status_code not in ok:
            raise ApiError(f"REST {method} {path} -> HTTP {r.status_code}: {r.text[:400]}", r.status_code)
        if write:
            self.writes += 1
            if self.delay:
                time.sleep(self.delay)
        return r


class DryRun(GitHub):
    """Offline stand-in: answers every call with plausible data so the full flow can be previewed."""

    def __init__(self):
        self.delay, self.writes, self.dry, self.n = 0, 0, True, 0
        self.calls = Counter()
        self.fields = [  # what a new project already has
            {"id": "F_title", "databaseId": 1, "name": "Title", "dataType": "TITLE"},
            {"id": "F_assignees", "databaseId": 2, "name": "Assignees", "dataType": "ASSIGNEES"},
            {"id": "F_status", "databaseId": 3, "name": "Status", "dataType": "SINGLE_SELECT",
             "options": [{"id": "o_todo", "name": "Todo"}, {"id": "o_ip", "name": "In Progress"}, {"id": "o_done", "name": "Done"}]},
            {"id": "F_labels", "databaseId": 4, "name": "Labels", "dataType": "LABELS"},
            {"id": "F_subissues", "databaseId": 5, "name": "Sub-issues progress", "dataType": "SUB_ISSUES_PROGRESS"},
        ]

    def _id(self, prefix):
        self.n += 1
        return f"{prefix}_{self.n}"

    def gql(self, query, variables=None, write=False):
        op = re.search(r"(?:query|mutation)\s+(\w+)", query).group(1)
        self.calls[op] += 1
        v = variables or {}
        if write:
            self.writes += 1
        if op == "Viewer":
            return {"viewer": {"login": "dry-run-user", "id": "U_dry"}}
        if op in ("FindUserProject", "FindOrgProject"):
            key = "user" if op == "FindUserProject" else "organization"
            return {key: {"id": "OWNER_dry", "projectsV2": {"nodes": []}}}
        if op == "RepoInfo":
            return {"repository": {"id": "R_dry", "nameWithOwner": f"{v['owner']}/{v['name']}",
                                   "url": f"https://github.com/{v['owner']}/{v['name']}", "labels": {"nodes": []}}}
        if op == "RepoIssues":
            return {"repository": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
        if op == "UserId":
            return {"user": {"id": "U_" + v["login"], "login": v["login"]}}
        if op == "CreateProject":
            return {"createProjectV2": {"projectV2": {"id": "PVT_dry", "number": 1, "title": v["title"],
                                                      "url": "https://github.com/users/OWNER/projects/1"}}}
        if op in ("UpdateProject", "LinkRepo", "AddSubIssue", "SetFields", "UpdateIssue", "AddAssignees", "RemoveAssignees"):
            return {}
        if op == "ProjectFields":
            return {"node": {"number": 1, "url": "https://github.com/users/OWNER/projects/1",
                             "fields": {"nodes": self.fields}, "views": {"nodes": [{"name": "View 1"}]}}}
        if op == "CreateField":
            inp = v["input"]
            f = {"id": self._id("F"), "databaseId": 100 + self.n, "name": inp["name"], "dataType": inp["dataType"]}
            if inp["dataType"] == "SINGLE_SELECT":
                f["options"] = [{"id": self._id("opt"), "name": o["name"]} for o in inp["singleSelectOptions"]]
            if inp["dataType"] == "ITERATION":
                its = [{"id": self._id("it"), **i} for i in inp["iterationConfiguration"]["iterations"]]
                f["configuration"] = {"iterations": its, "completedIterations": []}
            self.fields.append(f)
            return {"createProjectV2Field": {"projectV2Field": {"id": f["id"], "name": f["name"]}}}
        if op == "UpdateField":
            inp = v["input"]
            for f in self.fields:
                if f["id"] == inp["fieldId"] and "singleSelectOptions" in inp:
                    f["options"] = [{"id": self._id("opt"), "name": o["name"]} for o in inp["singleSelectOptions"]]
            return {"updateProjectV2Field": {"projectV2Field": {"id": inp["fieldId"], "name": "x"}}}
        if op == "CreateIssue":
            i = v["input"]
            num = self.calls["CreateIssue"]
            return {"createIssue": {"issue": {"id": self._id("I"), "number": num, "title": i["title"],
                                              "url": f"https://github.com/OWNER/REPO/issues/{num}"}}}
        if op == "AddItem":
            return {"addProjectV2ItemById": {"item": {"id": self._id("PVTI")}}}
        if op == "ProjectItems":
            return {"node": {"items": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
        raise ApiError(f"dry run: unknown operation {op}")

    def rest(self, method, path, body=None, ok=(200, 201), version=None, write=False):
        self.calls[f"REST {method}"] += 1
        if write:
            self.writes += 1

        class R:
            headers = {"X-OAuth-Scopes": "repo, project"}

            def __init__(self, data, status=200):
                self._d, self.status_code = data, status

            def json(self):
                return self._d
        m = re.match(r"^/users/([^/]+)$", path) or re.match(r"^/orgs/([^/]+)$", path)
        if method == "GET" and path == "/user":
            return R({"login": "dry-run-user", "id": 1})
        if method == "GET" and m:
            return R({"login": m.group(1), "id": 1, "type": "User"})
        if method == "POST" and path.endswith("/labels"):
            return R({"node_id": "LA_" + body["name"], "name": body["name"]}, 201)
        if method == "GET" and "/contents/" in path:
            raise ApiError("not found", 404)
        return R({}, 201)


# =====================================================================================
# 6. HELPERS
# =====================================================================================
def team_name(key):
    t = TEAM[key]
    return f"@{t['login']} ({t['name']})" if t["login"] else t["name"]


def rng(nums, pre):
    """[1,2,3,5] -> 'PRE-01–PRE-03, PRE-05'"""
    nums, out, i = sorted(nums), [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(f"{pre}-{nums[i]:02d}" + (f"–{pre}-{nums[j]:02d}" if j > i else ""))
        i = j + 1
    return ", ".join(out)


def next_monday(today=None):
    today = today or dt.date.today()
    return today + dt.timedelta(days=(7 - today.weekday()) % 7)


def sprint_calendar(start):
    cal, d = [], start
    for k, days in enumerate(SPRINT_DAYS):
        cal.append({"title": f"Sprint {k + 1} - {SPRINT_TITLES[k]}", "startDate": d.isoformat(), "duration": days})
        d += dt.timedelta(days=days)
    return cal


def story_title(p):
    return f"[{p['us']}] {p['feature']}"


def story_body(p, epic):
    ac = "\n".join(f"- [ ] **AC{k + 1}.** {a}" for k, a in enumerate(p["ac"]))
    sp = SPRINTS[p["sprint"] - 1]
    return f"""## User story
**As a{'n' if p['role'][0].lower() in 'aeiou' else ''}** {p['role']},
**I want** {p['want']},
**so that** {p['so']}.

## Traceability
| FR | Epic | PBI | User story | Sprint | Schedule activities (Activity 6) |
|---|---|---|---|---|---|
| {p['fr']} | {epic['id']} {epic['name']} (WBS {epic['wbs']}) | {p['pb']} | {p['us']} | Sprint {p['sprint']}, {sp['weeks'].replace(' (', ', days ').rstrip(')')} | {p['activities']} |

| Priority | MoSCoW | Story points | Business value | Built by | Tested by |
|---|---|---|---|---|---|
| {p['priority']} | {p['moscow']} | {p['sp']} | {p['value']} | {team_name(p['built_by'])} | {team_name(p['tested_by'])} |

**Dependencies:** {p['deps']}
**Related NFRs:** {p['nfr'] or 'None'}
**Sprint goal:** {sp['goal']}

## Acceptance criteria
{ac}

## Definition of Done
- [ ] Code merged through a pull request reviewed by a different developer who did not build the story
- [ ] Unit tests pass and integration tests pass in staging
- [ ] Every acceptance criterion verified with the SRS verification method
- [ ] Configuration in the single config file; no secrets in code (NFR-07, NFR-20)
- [ ] Documentation updated (data dictionary, methodology page or user guide)
- [ ] Accepted by the Product Owner at the sprint review

_Source: Calidum Agile Execution Plan 2026-V1 (Activity 9)._"""


def epic_stories(epic):
    return [p for p in PBIS if p["epic"] == epic["id"]]


def initial_story_status(p):
    return "Ready" if p["sprint"] == 1 else "Backlog"


def epic_trace(epic):
    st = epic_stories(epic)
    frs = [int(p["fr"][3:]) for p in st if p["fr"].startswith("FR-") and len(p["fr"]) == 5]
    nums = [p["n"] for p in st]
    parts = [rng(frs, "FR")] if frs else []
    if any(not (p["fr"].startswith("FR-") and len(p["fr"]) == 5) for p in st):
        parts.append("NFR enablers")
    return f"{' + '.join(parts)} → {epic['id']} → {rng(nums, 'PB')} → {rng(nums, 'US')}"


def epic_title(e):
    return f"[{e['id']}] {e['name']}"


def epic_body(e):
    rows = "\n".join(f"| {p['us']} | {p['feature']} | {p['fr']} | {p['priority']} | {p['sp']} | Sprint {p['sprint']} |"
                     for p in epic_stories(e))
    return f"""## Epic {e['id']} - {e['name']}
**Epic goal:** {e['goal']}
**WBS work packages:** {e['wbs']}
**Story points:** {e['sp']}
**Traceability:** {epic_trace(e)}

| User story | Feature | Requirement | Priority | SP | Sprint |
|---|---|---|---|---|---|
{rows}

The stories above are sub-issues of this epic, so its progress bar shows how many are closed.

_Source: Calidum Agile Execution Plan 2026-V1 (Activity 9), Part II section 5._"""


def risk_title(r):
    return f"[{r['id']}] {r['name']}"


def risk_body(r):
    return f"""## Risk {r['id']} - {r['name']}
**Description:** {r['desc']}

| Category | Probability (1-5) | Impact (1-5) | Exposure (P × I) | Priority | Tolerance action | Strategy |
|---|---|---|---|---|---|---|
| {r['category']} | {r['p']} | {r['i']} | {r['exposure']} | {r['level']} | {r['tolerance']} | {r['strategy']} |

**Owner:** {r['owner']}
**Source:** {r['source']}
**Cause:** {r['cause']}
**Potential consequence:** {r['consequence']}
**WBS elements affected:** {r['wbs']}

### Mitigation strategy (preventive actions)
{r['preventive']}

### Trigger and response
- **Trigger:** {r['trigger']}
- **Response:** {r['response']}
- **Expected outcome:** {r['outcome']}
- **Target residual exposure:** {r['residual']}

_Source: Calidum Risk Management Plan 2026-V1 (Activity 8). Update the "Risk Status" field at the weekly risk review (A109)._"""


PROJECT_README = """# Calidum - Climate Risk Prediction System (MVP)

| Item | Value |
|---|---|
| Company | Calidum S.A. de C.V. |
| Project name | Climate Risk Prediction System (MVP) |
| Product name | Calidum Climate Risk Prediction System |
| Team name | Calidum Scrum Team |
| Product Owner | Rodrigo Zamacona de la Concha (CEO) |
| Scrum Master | Jared Rodríguez de la Cruz (Project Manager) |
| Developer 1 / DevOps | Gael Esau Ruiz Abundez (Technical Lead) |
| Developer 2 / QA | Valeria Romo Acevedo (Data Science Lead) |
| Developer 3 / Data Science | Estefanía Capuchino (also Executive Sponsor) |
| Compliance & Finance | Ivan Omar Chávez Báez (Finance Lead) |
| Key Data Science stakeholders | Valeria Romo Acevedo and Estefanía Capuchino |

**Product Goal:** by the end of week 10, Civil Protection operators can see a validated, explained next-day risk level for heatwave,
drought and extreme precipitation in each of the 11 municipalities of Aguascalientes, receive warnings at the High level, and share
the results in official reports; the data updates automatically and personal data is handled lawfully.

**Workflow:** Backlog → Ready → In Progress → Code Review → Testing → Done.
Ready = Definition of Ready met. Done = Definition of Done met and accepted by the Product Owner at the sprint review.

**Sprints (Activity 6):** 1 Data Pipeline (1 week) · 2 Prediction Models (2) · 3 Risk Scoring & Alerts (2) · 4 Dashboard & Reports (2) · 5 Testing & Release (1).

**Backlog:** 9 epics · 50 user stories (one per PBI) · 142 story points (115 Must Have = MVP) · 24 risks from the Activity 8 register.
"""


DEFECT_FORM = """name: Defect
description: Report a defect found while testing a user story (Calidum Scrum workflow)
title: "[DEF] "
labels: ["calidum", "defect"]
projects: ["{owner}/{number}"]
body:
  - type: input
    id: story
    attributes:
      label: Related user story
      description: ID of the story whose acceptance criteria failed (for example US-15)
      placeholder: US-15
    validations:
      required: true
  - type: dropdown
    id: sprint
    attributes:
      label: Sprint where it was found
      options: ["Sprint 1", "Sprint 2", "Sprint 3", "Sprint 4", "Sprint 5"]
    validations:
      required: true
  - type: dropdown
    id: severity
    attributes:
      label: Severity
      options: ["Critical (blocks release)", "High", "Medium", "Low"]
    validations:
      required: true
  - type: textarea
    id: steps
    attributes:
      label: Steps to reproduce, expected and actual result
    validations:
      required: true
"""


# =====================================================================================
# 7. SET-UP STEPS
# =====================================================================================
def preflight(gh, args):
    r = gh.rest("GET", "/user")
    me = r.json()
    scopes = [s.strip() for s in (r.headers.get("X-OAuth-Scopes") or "").split(",") if s.strip()]
    log(f"Authenticated as {me.get('login')}; token scopes: {', '.join(scopes) or 'not reported (fine-grained token?)'}")
    if scopes:
        missing = [s for s in ("repo", "project") if s not in scopes]
        if missing:
            sys.exit(f"The token is missing the scope(s): {', '.join(missing)}. Create a classic token with 'repo' and 'project'.")
    else:
        log("  Warning: fine-grained tokens cannot manage projects owned by a personal account. Use a classic token.")
    return me


def resolve_owner(gh, login):
    d = gh.rest("GET", f"/users/{login}").json()
    kind = "org" if d.get("type") == "Organization" else "user"
    q = Q_FIND_ORG_PROJECT if kind == "org" else Q_FIND_USER_PROJECT
    data = gh.gql(q, {"login": login, "q": PROJECT_TITLE})
    node = data["organization" if kind == "org" else "user"]
    return {"login": login, "kind": kind, "id": node["id"], "rest_id": d.get("id"), "projects": node["projectsV2"]["nodes"]}


def ensure_repo(gh, owner, name, create, private):
    try:
        return gh.gql(Q_REPO, {"owner": owner["login"], "name": name})["repository"]
    except ApiError as e:
        if not create:
            sys.exit(f"Repository {owner['login']}/{name} not found ({e}). Create it or add --create-repo.")
    path = f"/orgs/{owner['login']}/repos" if owner["kind"] == "org" else "/user/repos"
    gh.rest("POST", path, {"name": name, "private": private, "auto_init": True,
                           "description": "Calidum - Climate Risk Prediction System (MVP) for the 11 municipalities of Aguascalientes"},
            write=True)
    log(f"Created repository {owner['login']}/{name}")
    if gh.dry:
        return gh.gql(Q_REPO, {"owner": owner["login"], "name": name})["repository"]
    for _ in range(10):  # GitHub needs a moment before the new repo is queryable
        try:
            return gh.gql(Q_REPO, {"owner": owner["login"], "name": name})["repository"]
        except ApiError:
            time.sleep(2)
    sys.exit("The repository was created but could not be read back; run the script again.")


def ensure_project(gh, owner, repo):
    found = [p for p in owner["projects"] if p["title"] == PROJECT_TITLE and not p["closed"]]
    if found:
        proj = found[0]
        log(f"Project already exists: {proj['url']}")
    else:
        proj = gh.gql(M_CREATE_PROJECT, {"ownerId": owner["id"], "title": PROJECT_TITLE, "repositoryId": repo["id"]},
                      write=True)["createProjectV2"]["projectV2"]
        log(f"Created project #{proj['number']}: {proj['url']}")
    try:
        gh.gql(M_LINK_REPO, {"projectId": proj["id"], "repositoryId": repo["id"]}, write=True)
    except ApiError as e:
        log(f"  (repository link: {e})")
    gh.gql(M_UPDATE_PROJECT, {"projectId": proj["id"], "readme": PROJECT_README,
                              "desc": "Scrum workspace for the Calidum Climate Risk Prediction System MVP (Aguascalientes)."},
           write=True)
    return proj


def get_fields(gh, project):
    node = gh.gql(Q_FIELDS, {"projectId": project["id"]})["node"]
    fields = {f["name"]: f for f in node["fields"]["nodes"] if f}
    views = [v["name"] for v in node["views"]["nodes"]]
    return fields, views


def opts(spec):
    return [{"name": n, "color": c, "description": d} for n, c, d in spec]


def ensure_fields(gh, project, sprint_start):
    fields, _ = get_fields(gh, project)
    epic_opts = [(f"{e['id']} {e['name']}", EPIC_COLORS[k % len(EPIC_COLORS)], e["goal"][:100]) for k, e in enumerate(EPICS)]
    wanted = [
        ("Item Type", "SINGLE_SELECT", ITEM_TYPES), ("Epic", "SINGLE_SELECT", epic_opts),
        ("Priority", "SINGLE_SELECT", PRIORITIES), ("Story Points", "NUMBER", None), ("Sprint", "ITERATION", None),
        ("Traceability ID", "TEXT", None), ("Business Value", "TEXT", None), ("Dependencies", "TEXT", None),
        ("Risk Score", "NUMBER", None), ("Risk Level", "SINGLE_SELECT", RISK_LEVELS), ("Risk Status", "SINGLE_SELECT", RISK_STATUS),
    ]
    # Status: replace the default Todo / In Progress / Done with the six-step Scrum workflow
    st = fields.get("Status")
    if st and [o["name"] for o in st.get("options", [])] != [o[0] for o in STATUS_OPTIONS]:
        gh.gql(M_UPDATE_FIELD, {"input": {"fieldId": st["id"], "singleSelectOptions": opts(STATUS_OPTIONS)}}, write=True)
        log("Status field set to: " + " > ".join(o[0] for o in STATUS_OPTIONS))
    for name, dtype, spec in wanted:
        f = fields.get(name)
        if f and f["dataType"] != dtype:
            sys.exit(f"Field '{name}' already exists with type {f['dataType']} (expected {dtype}). Rename or delete it and run again.")
        if dtype == "SINGLE_SELECT":
            if not f:
                gh.gql(M_CREATE_FIELD, {"input": {"projectId": project["id"], "name": name, "dataType": dtype,
                                                  "singleSelectOptions": opts(spec)}}, write=True)
                log(f"Created field '{name}' ({len(spec)} options)")
            else:
                have = {o["name"] for o in f["options"]}
                if not {s[0] for s in spec} <= have:
                    gh.gql(M_UPDATE_FIELD, {"input": {"fieldId": f["id"], "singleSelectOptions": opts(spec)}}, write=True)
                    log(f"Updated options of field '{name}'")
        elif dtype == "ITERATION":
            if not f:
                cal = sprint_calendar(sprint_start)
                gh.gql(M_CREATE_FIELD, {"input": {"projectId": project["id"], "name": name, "dataType": dtype,
                                                  "iterationConfiguration": {"startDate": cal[0]["startDate"], "duration": 14,
                                                                             "iterations": cal}}}, write=True)
                log(f"Created field 'Sprint' with 5 iterations from {cal[0]['startDate']} "
                    f"({', '.join(str(c['duration']) for c in cal)} days)")
        elif not f:
            gh.gql(M_CREATE_FIELD, {"input": {"projectId": project["id"], "name": name, "dataType": dtype}}, write=True)
            log(f"Created field '{name}' ({dtype.lower()})")
    fields, views = get_fields(gh, project)
    its = fields["Sprint"]["configuration"]
    sprint_ids = {}
    for it in its["iterations"] + its["completedIterations"]:
        m = re.match(r"Sprint (\d)", it["title"])
        if m:
            sprint_ids[int(m.group(1))] = it["id"]
    missing = [n for n in range(1, 6) if n not in sprint_ids]
    if missing:
        sys.exit(f"The 'Sprint' field has no iteration titled 'Sprint {missing[0]} ...'. Rename its iterations and run again.")
    return fields, views, sprint_ids


def option_id(fields, field, name):
    for o in fields[field]["options"]:
        if o["name"] == name:
            return o["id"]
    raise KeyError(f"option '{name}' not found in field '{field}'")


LABELS = [("calidum", "1F3864", "Created by the Calidum set-up script"), ("epic", "6F42C1", "Epic"),
          ("user-story", "0E8A16", "User story (one per PBI)"), ("risk", "D73A4A", "Risk from the Activity 8 register"),
          ("defect", "E99695", "Defect found in testing"), ("conditional", "BFBFBF", "Air quality: only if AOD passes NFR-27")]


def ensure_labels(gh, owner, repo):
    have = {l["name"]: l["id"] for l in repo["labels"]["nodes"]}
    for name, color, desc in LABELS:
        if name not in have:
            r = gh.rest("POST", f"/repos/{owner['login']}/{repo_name(repo)}/labels",
                        {"name": name, "color": color, "description": desc}, ok=(201,), write=True)
            have[name] = r.json()["node_id"]
            log(f"Created label '{name}'")
    return have


def repo_name(repo):
    return repo["nameWithOwner"].split("/", 1)[1]


def resolve_users(gh):
    ids = {}
    for key, t in TEAM.items():
        if t["login"]:
            try:
                ids[key] = gh.gql(Q_USER_ID, {"login": t["login"]})["user"]["id"]
            except ApiError as e:
                log(f"  Warning: GitHub user '{t['login']}' ({t['name']}) not found: {e}")
    if not ids:
        log("  No GitHub logins given: issues will not be assigned (use --logins or fill TEAM).")
    return ids


def existing_issues(gh, owner, repo):
    out, after = {}, None
    while True:
        d = gh.gql(Q_REPO_ISSUES, {"owner": owner["login"], "name": repo_name(repo), "after": after})["repository"]["issues"]
        for n in d["nodes"]:
            m = re.match(r"^\[([A-Z]+-?\d+)\]", n["title"])
            if m:
                out[m.group(1)] = n
        if not d["pageInfo"]["hasNextPage"]:
            return out
        after = d["pageInfo"]["endCursor"]


def ensure_issue(gh, ctx, key, title, body, labels, assignee_key, parent_id=None):
    ex = ctx["issues"].get(key)
    if ex:
        if parent_id and not (ex.get("parent") or {}).get("id"):
            try:
                gh.gql(M_ADD_SUB_ISSUE, {"issueId": parent_id, "subIssueId": ex["id"]}, write=True)
            except ApiError as e:
                log(f"    could not link {key} to its epic: {e}")
        have = [a["id"] for a in ((ex.get("assignees") or {}).get("nodes") or [])]
        want = ctx["users"].get(assignee_key)
        if want and want not in have and (ctx.get("sync") or not have):
            try:
                gh.gql(M_ADD_ASSIGNEES, {"assignableId": ex["id"], "assigneeIds": [want]}, write=True)
                log(f"    {key}: assigned to {TEAM[assignee_key]['name']}")
            except ApiError as e:
                log(f"    could not assign {key}: {e}")
        if want and ctx.get("sync") and [a for a in have if a != want]:
            try:  # --sync: the data decides who builds the story (e.g. after US-21 / US-37 were swapped)
                gh.gql(M_REMOVE_ASSIGNEES, {"assignableId": ex["id"], "assigneeIds": [a for a in have if a != want]}, write=True)
            except ApiError as e:
                log(f"    could not remove old assignees of {key}: {e}")
        if ctx.get("sync") and (ex.get("body") or "").replace("\r\n", "\n").strip() != body.strip():
            gh.gql(M_UPDATE_ISSUE, {"id": ex["id"], "body": body}, write=True)
            log(f"    {key}: issue body updated")
        return ex, False
    inp = {"repositoryId": ctx["repo"]["id"], "title": title, "body": body,
           "labelIds": [ctx["labels"][l] for l in labels]}
    if assignee_key in ctx["users"]:
        inp["assigneeIds"] = [ctx["users"][assignee_key]]
    if parent_id:
        inp["parentIssueId"] = parent_id
    try:
        issue = gh.gql(M_CREATE_ISSUE, {"input": inp}, write=True)["createIssue"]["issue"]
    except ApiError as e:
        if "assigneeIds" not in inp and "parentIssueId" not in inp:
            raise
        log(f"    {key}: {e} - retrying without assignee/parent")
        inp.pop("assigneeIds", None)
        parent = inp.pop("parentIssueId", None)
        issue = gh.gql(M_CREATE_ISSUE, {"input": inp}, write=True)["createIssue"]["issue"]
        if parent:
            try:
                gh.gql(M_ADD_SUB_ISSUE, {"issueId": parent, "subIssueId": issue["id"]}, write=True)
            except ApiError as e2:
                log(f"    could not link {key} to its epic: {e2}")
    ctx["issues"][key] = issue
    return issue, True


def keep_board_state(values, new, args):
    """On a re-run, do not overwrite the Status and Risk Status the team has moved on the board."""
    if new or args.reset_status:
        return values
    return {k: v for k, v in values.items() if k not in ("Status", "Risk Status")}


def set_item_fields(gh, ctx, content_id, values):
    """Add the issue to the project (no-op if already there) and set all its field values in one request."""
    for attempt in range(3):
        try:
            item = gh.gql(M_ADD_ITEM, {"projectId": ctx["project"]["id"], "contentId": content_id}, write=True)
            break
        except ApiError as e:
            # A new sub-issue is also added by the project's "Auto-add sub-issues" workflow; when both inserts
            # race, GitHub rejects ours. Once the other insert lands, the same call returns the existing item.
            if "already exists" not in str(e) or attempt == 2:
                raise
            time.sleep(3)
    item_id = item["addProjectV2ItemById"]["item"]["id"]
    fields = ctx["fields"]
    pairs = []
    for name, val in values.items():
        if val is None or val == "":
            continue
        f = fields[name]
        if f["dataType"] == "SINGLE_SELECT":
            v = {"singleSelectOptionId": option_id(fields, name, val)}
        elif f["dataType"] == "NUMBER":
            v = {"number": float(val)}
        elif f["dataType"] == "ITERATION":
            v = {"iterationId": val}
        else:
            v = {"text": str(val)}
        pairs.append((f["id"], v))
    variables = {"p": ctx["project"]["id"], "i": item_id}
    for k, (fid, v) in enumerate(pairs):
        variables[f"f{k}"], variables[f"v{k}"] = fid, v
    gh.gql(build_set_fields_mutation(len(pairs)), variables, write=True)
    return item_id


def create_views(gh, ctx, owner):
    fields, existing = get_fields(gh, ctx["project"])
    fid = {n: f.get("databaseId") for n, f in fields.items()}

    def ids(*names):
        return [fid[n] for n in names if fid.get(n)]
    specs = [
        dict(name="Product Backlog", layout="table", filter="-label:risk -label:defect",
             visible_fields=ids("Title", "Assignees", "Status", "Item Type", "Epic", "Priority", "Story Points", "Sprint",
                                "Traceability ID", "Business Value", "Dependencies"),
             group_by=ids("Epic"), sort_by=[[fid["Priority"], "asc"]] if fid.get("Priority") else None),
        dict(name="Sprint Board", layout="board", filter="label:user-story sprint:@current",
             vertical_group_by=ids("Status"), visible_fields=ids("Title", "Assignees", "Story Points", "Priority", "Epic")),
        dict(name="Sprint Planning", layout="table", filter="label:user-story", group_by=ids("Sprint"),
             visible_fields=ids("Title", "Assignees", "Status", "Priority", "Story Points", "Traceability ID")),
        dict(name="Roadmap", layout="roadmap", filter="label:user-story,epic"),
        dict(name="Epics", layout="table", filter="label:epic",
             visible_fields=ids("Title", "Assignees", "Status", "Story Points", "Sub-issues progress", "Traceability ID")),
        dict(name="Risk Register", layout="table", filter="label:risk", group_by=ids("Risk Level"),
             sort_by=[[fid["Risk Score"], "desc"]] if fid.get("Risk Score") else None,
             visible_fields=ids("Title", "Assignees", "Risk Level", "Risk Score", "Risk Status", "Traceability ID")),
        dict(name="Defects", layout="table", filter="label:defect", group_by=ids("Sprint"),
             visible_fields=ids("Title", "Assignees", "Status", "Sprint", "Labels")),
        dict(name="Team Workload", layout="table", filter="label:user-story -status:Done", group_by=ids("Assignees"),
             visible_fields=ids("Title", "Status", "Sprint", "Story Points", "Epic")),
    ]
    base = (f"/orgs/{owner['login']}" if owner["kind"] == "org" else f"/users/{owner['rest_id']}") + \
        f"/projectsV2/{ctx['project']['number']}/views"
    made = 0
    for s in specs:
        if s["name"] in existing:
            continue
        body = {k: v for k, v in s.items() if v}
        try:
            gh.rest("POST", base, body, ok=(200, 201), version=VIEWS_API_VERSION, write=True)
            made += 1
        except ApiError as e:
            try:  # fall back to the minimum (name, layout, filter)
                gh.rest("POST", base, {k: body[k] for k in ("name", "layout", "filter")}, ok=(200, 201),
                        version=VIEWS_API_VERSION, write=True)
                made += 1
                log(f"  View '{s['name']}' created with default columns ({e.status}); adjust its fields in the UI.")
            except ApiError as e2:
                log(f"  Could not create view '{s['name']}' through the API ({e2.status}). Create it in the UI (see README).")
    log(f"Views created: {made} of {len(specs)} (existing ones skipped)")


def create_defect_form(gh, owner, repo, project):
    path = f"/repos/{owner['login']}/{repo_name(repo)}/contents/.github/ISSUE_TEMPLATE/defect.yml"
    try:
        gh.rest("GET", path)
        log("Defect issue form already exists")
        return
    except ApiError as e:
        if e.status != 404:
            log(f"  Could not check the defect form: {e}")
            return
    content = DEFECT_FORM.format(owner=owner["login"], number=project["number"])
    try:
        gh.rest("PUT", path, {"message": "Add Calidum defect issue form", "content": base64.b64encode(content.encode()).decode()},
                ok=(200, 201), write=True)
        log("Created issue form .github/ISSUE_TEMPLATE/defect.yml")
    except ApiError as e:
        log(f"  Could not create the defect form: {e}")


def write_preview(path, ctx_plan):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# Dry-run preview - {PROJECT_TITLE}\n\n")
        for title, values, body in ctx_plan:
            fh.write(f"---\n\n# {title}\n\n**Project fields:** " +
                     " · ".join(f"{k}: {v}" for k, v in values.items() if v not in (None, "")) + f"\n\n{body}\n\n")
    log(f"Preview of every issue written to {path}")


def cmd_setup(args):
    gh = DryRun() if args.dry_run else GitHub(get_token(), delay=args.delay)
    apply_logins(args.logins)
    start = dt.date.fromisoformat(args.sprint1_start) if args.sprint1_start else next_monday()
    log(f"== {PROJECT_TITLE} ==" + ("   [DRY RUN - nothing is sent to GitHub]" if gh.dry else ""))
    preflight(gh, args)
    owner = resolve_owner(gh, args.owner)
    repo = ensure_repo(gh, owner, args.repo, args.create_repo, not args.public)
    project = ensure_project(gh, owner, repo)
    fields, _, sprint_ids = ensure_fields(gh, project, start)
    ctx = {"project": project, "repo": repo, "fields": fields, "labels": ensure_labels(gh, owner, repo),
           "users": resolve_users(gh), "issues": existing_issues(gh, owner, repo), "sync": args.sync}
    plan, created = [], Counter()
    sprint_title = {n: sprint_calendar(start)[n - 1]["title"] for n in range(1, 6)}

    log(f"\n-- Epics ({len(EPICS)})")
    epic_issue = {}
    for e in EPICS:
        values = {"Status": "Backlog", "Item Type": "Epic", "Epic": f"{e['id']} {e['name']}", "Priority":
                  min((p["priority"] for p in epic_stories(e)), key=[o[0] for o in PRIORITIES].index),
                  "Story Points": e["sp"], "Traceability ID": epic_trace(e), "Business Value": e["goal"]}
        issue, new = ensure_issue(gh, ctx, e["id"], epic_title(e), epic_body(e), ["calidum", "epic"], "PO")
        set_item_fields(gh, ctx, issue["id"], keep_board_state(values, new, args))
        epic_issue[e["id"]] = issue
        created["epics"] += new
        plan.append((epic_title(e), values, epic_body(e)))
        log(f"  {'+' if new else '='} {epic_title(e)}  ({e['sp']} SP)")

    log(f"\n-- User stories ({len(PBIS)})")
    epic_by_id = {e["id"]: e for e in EPICS}
    for p in PBIS:
        e = epic_by_id[p["epic"]]
        values = {"Status": initial_story_status(p), "Item Type": "User Story",
                  "Epic": f"{e['id']} {e['name']}", "Priority": p["priority"], "Story Points": p["sp"],
                  "Sprint": sprint_ids[p["sprint"]], "Traceability ID": f"{p['fr']} → {e['id']} → {p['pb']} → {p['us']} → Sprint {p['sprint']}",
                  "Business Value": p["value"], "Dependencies": p["deps"]}
        labels = ["calidum", "user-story"] + (["conditional"] if p["priority"] == "Conditional" else [])
        body = story_body(p, e)
        issue, new = ensure_issue(gh, ctx, p["us"], story_title(p), body, labels, p["built_by"], epic_issue[e["id"]]["id"])
        set_item_fields(gh, ctx, issue["id"], keep_board_state(values, new, args))
        created["stories"] += new
        shown = dict(values, Sprint=sprint_title[p["sprint"]])
        plan.append((story_title(p), shown, body))
        log(f"  {'+' if new else '='} {story_title(p)}  ({p['sp']} SP, Sprint {p['sprint']}, {p['priority']}, {TEAM[p['built_by']]['name']})")

    log(f"\n-- Risks ({len(RISKS)})")
    for r in RISKS:
        owner_key = RISK_OWNER_ROLE.get(r["owner"], "SM")
        values = {"Item Type": "Risk", "Risk Score": r["exposure"], "Risk Level": r["level"], "Risk Status": "Open",
                  "Traceability ID": f"{r['id']} → WBS {r['wbs']}"}
        issue, new = ensure_issue(gh, ctx, r["id"], risk_title(r), risk_body(r), ["calidum", "risk"], owner_key)
        set_item_fields(gh, ctx, issue["id"], keep_board_state(values, new, args))
        created["risks"] += new
        plan.append((risk_title(r), values, risk_body(r)))
        log(f"  {'+' if new else '='} {risk_title(r)}  ({r['level']}, exposure {r['exposure']}, owner {TEAM[owner_key]['name']})")

    if not args.skip_views:
        log("\n-- Views")
        create_views(gh, ctx, owner)
    if not args.skip_defect_form:
        create_defect_form(gh, owner, repo, project)
    if gh.dry:
        write_preview(args.preview, plan)
        log(f"\nDry run complete: {gh.writes} write requests would be sent. API calls: {dict(gh.calls)}")
    log(f"\nDone. New issues: {created['epics']} epics, {created['stories']} stories, {created['risks']} risks "
        f"(of {len(EPICS)}, {len(PBIS)}, {len(RISKS)}). Write requests: {gh.writes}.")
    log(f"Project: {project['url']}")
    log("Next: create the Insights charts and set the built-in workflows (README, steps 6-7).")


# =====================================================================================
# 8. REPORT: agile metrics read from the live board
# =====================================================================================
def cmd_report(args):
    gh = GitHub(get_token(), delay=0)
    owner = resolve_owner(gh, args.owner)
    proj = [p for p in owner["projects"] if p["title"] == PROJECT_TITLE]
    if not proj:
        sys.exit("Project not found. Run the setup command first.")
    items, after = [], None
    while True:
        d = gh.gql(Q_ITEMS, {"projectId": proj[0]["id"], "after": after})["node"]["items"]
        items += [i for i in d["nodes"] if not i["isArchived"]]
        if not d["pageInfo"]["hasNextPage"]:
            break
        after = d["pageInfo"]["endCursor"]

    def val(i, k, sub="name"):
        return (i.get(k) or {}).get(sub)

    def labels(i):
        return {l["name"] for l in (((i.get("content") or {}).get("labels") or {}).get("nodes") or [])}

    def defect_sprint(i):
        """Sprint of a defect: the Sprint field if the Scrum Master set it, else the sprint chosen in the Defect form."""
        s = val(i, "sprint", "title")
        if s:
            return s
        m = re.search(r"Sprint where it was found\s+(Sprint \d)", (i.get("content") or {}).get("body") or "")
        return next((t for t in sprint_titles if m and t.startswith(m.group(1) + " ")), None) or (m.group(1) if m else "No sprint")

    stories = [i for i in items if val(i, "itemType") == "User Story"]
    sprint_titles = sorted({val(i, "sprint", "title") for i in stories if val(i, "sprint", "title")})
    lines = [f"# Agile metrics - {PROJECT_TITLE}", f"_Generated {dt.datetime.now():%Y-%m-%d %H:%M}_", "",
             "| Sprint | Committed stories | Done stories | Completion rate | Planned SP | Done SP (velocity) | Defects |",
             "|---|---|---|---|---|---|---|"]
    by_sprint = defaultdict(list)
    for i in stories:
        by_sprint[val(i, "sprint", "title") or "No sprint"].append(i)
    defect_items = [i for i in items if val(i, "itemType") == "Defect" or "defect" in labels(i)]
    defects = Counter(defect_sprint(i) for i in defect_items)
    for s in sorted(by_sprint):
        st = by_sprint[s]
        done = [i for i in st if val(i, "status") == "Done"]
        planned = sum((val(i, "points", "number") or 0) for i in st)
        vel = sum((val(i, "points", "number") or 0) for i in done)
        rate = f"{100 * len(done) / len(st):.0f}%" if st else "-"
        lines.append(f"| {s} | {len(st)} | {len(done)} | {rate} | {planned:g} | {vel:g} | {defects.get(s, 0)} |")
    open_def = sum(1 for i in defect_items if (i.get("content") or {}).get("state") == "OPEN")
    lines += ["", f"**Defects:** {len(defect_items)} reported, {open_def} open."]

    # ---- sprint burndown: remaining story points of the current sprint today
    today = dt.date.today()
    cur = None
    for i in stories:
        it = i.get("sprint") or {}
        if it.get("startDate"):
            start = dt.date.fromisoformat(it["startDate"])
            if start <= today < start + dt.timedelta(days=it["duration"]):
                cur = (it["title"], start, it["duration"])
                break
    if args.sprint:
        cur = next(((t, dt.date.fromisoformat((i.get("sprint") or {})["startDate"]), (i.get("sprint") or {})["duration"])
                    for i in stories for t in [val(i, "sprint", "title")] if t and t.startswith(f"Sprint {args.sprint} ")), cur)
    if cur:
        title, start, duration = cur
        st = by_sprint.get(title, [])
        planned = sum((val(i, "points", "number") or 0) for i in st)
        remaining = sum((val(i, "points", "number") or 0) for i in st if val(i, "status") != "Done")
        elapsed = min(max((today - start).days, 0), duration)
        ideal = planned * (1 - elapsed / duration)
        lines += ["", f"**Sprint burndown ({title}, day {min(elapsed + 1, duration)} of {duration}):** remaining {remaining:g} of {planned:g} SP "
                      f"(ideal line: {ideal:.1f} SP)."]
        if args.snapshot:
            new_file = not os.path.exists(args.snapshot)
            with open(args.snapshot, "a", encoding="utf-8") as fh:
                if new_file:
                    fh.write("date,sprint,planned_sp,remaining_sp,done_sp,ideal_remaining_sp\n")
                fh.write(f"{today.isoformat()},{title},{planned:g},{remaining:g},{planned - remaining:g},{ideal:.1f}\n")
            log(f"Burndown snapshot appended to {args.snapshot}")
    else:
        lines += ["", "**Sprint burndown:** no sprint is running today (use --sprint N to pick one)."]

    risks = [i for i in items if val(i, "itemType") == "Risk"]
    open_r = [i for i in risks if val(i, "riskStatus") != "Closed"]
    lvl = Counter(val(i, "riskLevel") for i in open_r)
    lines += ["", f"**Open risks:** {len(open_r)} of {len(risks)} - " +
              ", ".join(f"{k}: {lvl.get(k, 0)}" for k in ("Critical", "High", "Medium", "Low"))]
    load = defaultdict(float)
    for i in stories:
        if val(i, "status") != "Done":
            who = [a["login"] for a in ((i.get("content") or {}).get("assignees") or {}).get("nodes", [])] or ["unassigned"]
            for w in who:
                load[w] += val(i, "points", "number") or 0
    lines += ["", "**Remaining story points by assignee:** " + ", ".join(f"{k} {v:g}" for k, v in sorted(load.items()))]
    epics = [i for i in items if val(i, "itemType") == "Epic"]
    total_sp = sum((val(i, "points", "number") or 0) for i in stories)
    lines += ["", "**Validation (Activity 10, Step 12):** "
              f"epics {len(epics)}/{len(EPICS)} · stories {len(stories)}/{len(PBIS)} · risks {len(risks)}/{len(RISKS)} · "
              f"story points {total_sp:g}/{sum(p['sp'] for p in PBIS)} · stories without sprint: "
              f"{sum(1 for i in stories if not val(i, 'sprint', 'title'))}"]
    text = "\n".join(lines)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        log(f"\nSaved to {args.out}")


# =====================================================================================
# 9. DEMO: example progress (Sprints 1-2 done, Sprint 3 half way) so the Insights charts show data
# =====================================================================================
DEMO_SPRINT3 = ["Done", "Done", "Done", "In Progress", "In Progress", "Code Review", "Testing", "Ready", "Ready"]
DEMO_RISKS = ["In mitigation", "In mitigation", "Escalated", "Occurred"]  # highest exposure first; the lowest is Closed
DEMO_DEFECTS = [("D-01", 1, "US-01", "Done"), ("D-02", 2, "US-15", "Done"),  # (key, sprint, story tested, Status)
                ("D-03", 2, "US-16", "In Progress"), ("D-04", 3, "US-19", "In Progress")]


def demo_plan():
    """Demo Status of the stories of Sprints 1-3 and their epics, and demo Risk Status of five risks."""
    stories = {}
    for s in (1, 2, 3):
        sp = [p for p in PBIS if p["sprint"] == s]
        states = {1: ["Done"] * len(sp), 2: ["Done"] * (len(sp) - 1) + ["Testing"], 3: DEMO_SPRINT3}[s]
        stories.update({p["us"]: st for p, st in zip(sp, states)})
    epics = {}
    for e in EPICS:
        st = [stories.get(p["us"]) for p in epic_stories(e)]
        if all(x == "Done" for x in st):
            epics[e["id"]] = "Done"
        elif any(x not in (None, "Ready") for x in st):
            epics[e["id"]] = "In Progress"
    ranked = sorted(RISKS, key=lambda r: -r["exposure"])
    risks = dict(zip((r["id"] for r in ranked), DEMO_RISKS))
    risks[ranked[-1]["id"]] = "Closed"
    return stories, epics, risks


def cmd_demo(args):
    stories, epics, risks = demo_plan()
    by_us = {p["us"]: p for p in PBIS}
    log(f"== {PROJECT_TITLE}: " + ("UNDO demo progress" if args.undo else "demo progress") + " ==")
    if args.undo:
        log("  These demo states go back to Ready / Backlog / Open, and the demo defects are deleted:")
    for s in (1, 2, 3):
        sp = [p for p in PBIS if p["sprint"] == s]
        done = [p for p in sp if stories[p["us"]] == "Done"]
        log(f"  Sprint {s}: {len(done)}/{len(sp)} stories Done, {sum(p['sp'] for p in done)}/{sum(p['sp'] for p in sp)} SP, "
            f"{sum(1 for d in DEMO_DEFECTS if d[1] == s)} defects")
    log("  Epics: " + ", ".join(f"{k} {v}" for k, v in epics.items()))
    log("  Risks: " + ", ".join(f"{k} {v}" for k, v in risks.items()))
    if args.dry_run:
        log("\nDry run: nothing was sent to GitHub.")
        return

    gh = GitHub(get_token(), delay=args.delay)
    owner = resolve_owner(gh, args.owner)
    proj = [p for p in owner["projects"] if p["title"] == PROJECT_TITLE and not p["closed"]]
    if not proj:
        sys.exit("Project not found. Run the setup command first.")
    repo = ensure_repo(gh, owner, args.repo, False, True)
    fields, _, sprint_ids = ensure_fields(gh, proj[0], next_monday())
    ctx = {"project": proj[0], "repo": repo, "fields": fields, "labels": ensure_labels(gh, owner, repo),
           "users": {}, "issues": existing_issues(gh, owner, repo), "sync": False}

    def apply(key, values, close):
        issue = ctx["issues"].get(key)
        if not issue:
            log(f"  {key}: not in the repository - skipped")
            return
        if not close and issue.get("state") == "CLOSED":
            gh.gql(M_REOPEN_ISSUE, {"id": issue["id"]}, write=True)
        set_item_fields(gh, ctx, issue["id"], values)
        if close and issue.get("state") != "CLOSED":
            gh.gql(M_CLOSE_ISSUE, {"id": issue["id"]}, write=True)
        log(f"  {key}: " + ", ".join(f"{k} {v}" for k, v in values.items() if k != "Sprint") + (" (closed)" if close else ""))

    log("\n-- Stories, epics and risks")
    for us, st in stories.items():
        apply(us, {"Status": initial_story_status(by_us[us]) if args.undo else st}, not args.undo and st == "Done")
    for eid, st in epics.items():
        apply(eid, {"Status": "Backlog" if args.undo else st}, False)
    for rid, st in risks.items():
        apply(rid, {"Risk Status": "Open" if args.undo else st}, False)

    log("\n-- Defects")
    for key, sprint, story, st in DEMO_DEFECTS:
        if args.undo:
            if key in ctx["issues"]:
                gh.gql(M_DELETE_ISSUE, {"id": ctx["issues"][key]["id"]}, write=True)
                log(f"  {key}: deleted")
            continue
        body = (f"_Example data created by `calidum_github_setup.py demo`; `demo --undo` deletes it._\n\n"
                f"Found while testing {story} in Sprint {sprint}.")
        ensure_issue(gh, ctx, key, f"[{key}] (demo) Example defect found while testing {story}", body,
                     ["calidum", "defect"], None, (ctx["issues"].get(story) or {}).get("id"))
        apply(key, {"Item Type": "Defect", "Status": st, "Sprint": sprint_ids[sprint]}, st == "Done")

    log(f"\nDone. Write requests: {gh.writes}. Check it with: python calidum_github_setup.py report --owner {args.owner}")
    if not args.undo:
        log("Run 'demo --undo' with the same options before the team starts real work (README, section 'Demo data').")


# =====================================================================================
# 10. CLI
# =====================================================================================
def get_token():
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not tok:
        try:
            tok = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=15).stdout.strip()
        except Exception:
            tok = ""
    if not tok:
        sys.exit("No token found. Set GITHUB_TOKEN (classic token with the 'repo' and 'project' scopes). See README.")
    return tok


def apply_logins(spec):
    if not spec:
        return
    for pair in spec.split(","):
        if "=" not in pair:
            sys.exit(f"Bad --logins entry '{pair}'. Use ROLE=login, e.g. TL=s0rr4")
        k, v = (x.strip() for x in pair.split("=", 1))
        if k.upper() not in TEAM:
            sys.exit(f"Unknown role '{k}'. Roles: {', '.join(TEAM)}")
        TEAM[k.upper()]["login"] = v.lstrip("@")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Calidum GitHub Projects set-up (Activity 10)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup", help="create or update the project, fields, issues and views")
    s.add_argument("--owner", required=True, help="GitHub user or organization that owns the repo and the project")
    s.add_argument("--repo", required=True, help="repository name, e.g. climate-risk-gh-projects")
    s.add_argument("--create-repo", action="store_true", help="create the repository if it does not exist")
    s.add_argument("--public", action="store_true", help="make a newly created repository public (default: private)")
    s.add_argument("--logins", help="GitHub usernames by role: PO=..,SM=..,TL=..,DSL=..,DSD=..,FIN=..")
    s.add_argument("--sprint1-start", help="first day of Sprint 1 (YYYY-MM-DD); default: next Monday")
    s.add_argument("--delay", type=float, default=1.0, help="seconds to wait after each write (default 1.0)")
    s.add_argument("--skip-views", action="store_true", help="do not create the saved views")
    s.add_argument("--skip-defect-form", action="store_true", help="do not add the Defect issue form to the repo")
    s.add_argument("--sync", action="store_true",
                   help="update the body and assignee of issues that already exist so they match the data in this script")
    s.add_argument("--reset-status", action="store_true",
                   help="also reset Status / Risk Status of existing items (by default a re-run keeps the board as the team left it)")
    s.add_argument("--dry-run", action="store_true", help="preview everything offline; nothing is sent to GitHub")
    s.add_argument("--preview", default="calidum_preview.md", help="dry-run preview file (default calidum_preview.md)")
    r = sub.add_parser("report", help="print velocity, completion rate, burndown, defects, risks and workload from the board")
    r.add_argument("--owner", required=True)
    r.add_argument("--repo", required=False, help="(not needed; kept for symmetry with setup)")
    r.add_argument("--out", help="also save the report as Markdown")
    r.add_argument("--snapshot", help="append today's burndown point of the current sprint to this CSV (run it daily, A107)")
    r.add_argument("--sprint", type=int, choices=range(1, 6), help="sprint for the burndown if none is running today")
    d = sub.add_parser("demo", help="example progress on the board (Sprints 1-2 done, Sprint 3 half way); --undo reverts it")
    d.add_argument("--owner", required=True)
    d.add_argument("--repo", required=True)
    d.add_argument("--undo", action="store_true", help="reopen the stories, reset Status / Risk Status and delete the demo defects")
    d.add_argument("--delay", type=float, default=1.0, help="seconds to wait after each write (default 1.0)")
    d.add_argument("--dry-run", action="store_true", help="print the demo state only; nothing is sent to GitHub")
    args = ap.parse_args(argv)
    try:
        {"setup": cmd_setup, "report": cmd_report, "demo": cmd_demo}[args.cmd](args)
    except ApiError as e:
        sys.exit(f"\nGitHub API error: {e}\nNothing already created is lost: fix the cause and run the same command again.")
    except KeyboardInterrupt:
        sys.exit("\nInterrupted. Run the same command again to continue where it stopped.")


if __name__ == "__main__":
    main()
