# Capstone documents

Sources of the capstone deliverables. The final written report (Phase 3) is assembled from one HTML file per
section, so every team member writes, reviews and commits their own part.

```
docs/capstone/
├── build.mjs              assembles report/sections/*.html and renders the PDF
├── shared/                print stylesheet and font references used by every document
├── report/
│   ├── sections/          one file per section, numbered in reading order
│   └── img/               figures used by the sections (synthetic data only)
└── dist/                  build output (git-ignored)
```

## Build the report

```powershell
cd frontend; npm ci; cd ..
node docs/capstone/build.mjs
```

The PDF is written to `docs/capstone/dist/EXILENS-Phase3-Final-Written-Report.pdf`. The build lists any section that
is not in the repository yet and still produces a PDF from the sections that are. On Windows it uses the installed
Microsoft Edge; elsewhere run `npx playwright install chromium` in `frontend/` first.

## Who writes what

| Section | File | Owner |
|---|---|---|
| Cover, contents | `00-cover.html`, `01-contents.html` | Farid |
| 1 Project introduction | `10-introduction.html` | Cavid |
| 2 Executive summary | `20-executive-summary.html` | Chichak |
| 3.1–3.3 Methodology, architecture, tools | `30-01` … `30-03` | Farid |
| 3.4 Data collection | `30-04-sme-data-collection.html` | Jamil |
| 3.5 Detection pipeline | `30-05-sme-detection-pipeline.html` | Banu |
| 3.6 Ownership confirmation | `30-06-sme-ownership.html` | Cavid |
| 3.7 Risk-scoring engine | `30-07-sme-risk-scoring.html` | Banu |
| 3.8 Early warning and reporting | `30-08-sme-early-warning.html` | Chichak |
| 3.9 User interface and dashboard | `30-09-sme-user-interface.html` | Khayala |
| 3.10 Identification and verification | `30-10-sme-verification.html` | Jamil |
| 3.11 Technical evidence | `30-11-sme-technical-evidence.html` | Farid |
| 3.12 Risk severity analysis | `30-12-sme-severity.html` | Banu |
| 3.13 Mitigation and remediation | `30-13-sme-remediation.html` | Chichak |
| 3.14 Security of the platform | `30-14-sme-platform-security.html` | Cavid |
| 3.15 Limitations | `30-15-sme-limitations.html` | Farid |
| 4 Literature review and references | `40-literature-review.html` | Khayala |
| 5.1 Plan versus implementation | `50-01-plan-versus-implementation.html` | Farid |
| 5.2 Learnings | `50-02-learnings.html` | Banu |
| 5.3 Time management | `50-03-time-management.html` | Chichak |
| 5.4 Team dynamics | `50-04-team-dynamics.html` | Cavid |
| 5.5–5.6 Challenges, strategies | `50-05-challenges.html`, `50-06-strategies.html` | Jamil |
| 5.7 Improvements | `50-07-improvements.html` | Khayala |
| 5.8 Lessons learned | `50-08-lessons.html` | Farid |
| Appendices | `90-appendix.html` | Farid |

Figures belong to the section that shows them: `finding-drawer` (3.5, Banu), `asset-drawer-dns` (3.6, Cavid),
`reports` (3.8, Chichak), `findings` (3.9, Khayala).

## How to add or change your section

1. `git switch main` and `git pull`.
2. `git switch -c docs/report-<your-name>` (for example `docs/report-banu`).
3. Add or edit only your own files in `report/sections/` (and your figures in `report/img/`).
4. Run `node docs/capstone/build.mjs` and check your pages in the PDF.
5. Commit with a clear message, for example "Add the risk-scoring section to the final report", push the branch
   and open a pull request. Another member reviews it.

Writing rules: English; the executive summary avoids technical terms; every number must come from the live system,
the test reports or a cited source; screenshots and examples use synthetic data on reserved example domains only;
cite sources in section 4 and refer to them by number, for example [3].
