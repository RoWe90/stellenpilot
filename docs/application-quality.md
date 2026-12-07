# Application quality and profile validation

Stellenpilot does not invent or rewrite your employment history. In CVs,
experience bullet points are copied verbatim from `profile.toml`. Poorly
parsed imports cannot be fixed by selecting a more expensive LLM.

## Before generating applications

From Unraid / Docker Compose:

```bash
cd /mnt/user/appdata/stellenpilot-source/unraid || exit 1
docker compose exec -T stellenpilot stellenpilot --home /data doctor
```

The doctor reports obvious imported-CV corruption, including:

- Descriptions or bullet marks inside an experience title or company field
- Unusually long titles or company fields
- Duplicate bullet points in a single position

For a bad profile, document generation stops with a specific error instead
of silently producing another malformed application. No profile file is
modified automatically. Edit the private `profile.toml` and review the
facts, dates and project claims:

```bash
TERM=xterm nano /mnt/user/appdata/stellenpilot/profile.toml
```

Example of a well-structured position:

```toml
[[experience]]
title = "Software Developer"
company = "Example GmbH"
dates = "05/2022 – heute"
bullets = [
  "Entwicklung und Automatisierung von Python-Werkzeugen für Datenanalysen.",
  "Pflege von Datenpipelines und Abstimmung mit Entwicklungsteams.",
]
```

Do not place job descriptions in `title` or `company`. Keep each bullet as
one complete, truthful statement without leading bullet glyphs.

## Generation and layout

The DOCX renderer uses DIN A4 (210 × 297 mm). Select
`cv_style = "lebenslauf"` for the refined, restrained one-column design:
consistent Carlito typography (provided in the Docker image), matched navy
and teal accents, structured skill pairs, right-aligned job dates,
distinct employer labels, and page-break protection for job headings.
The `classic` and `compact` CV layouts remain available as alternatives.
Cover letters automatically use the matching letterhead and subject styling.

The design intentionally avoids photos, icons, graphics, text boxes and full
page sidebars. It is editable in Word and preserves text extraction for
Applicant Tracking Systems. It does not shorten or embellish any facts.

The prompts emphasize specific experiences and job requirements rather than
volunteering missing skills. Unsupported claims continue to be rejected.
If an AI fails or produces unsupported claims, the report documents the
fallback; **review `report.md` and both documents before sending**.

You can change the layout and language in `/data/config.toml`:

```toml
[tailor]
cv_style = "lebenslauf"
letter_language = "de"
```

Edit the existing `[tailor]` block, do not add a duplicate block.
After editing the profile or settings, restart Stellenpilot and explicitly
regenerate a selected application. Existing documents and job records are
not overwritten unless you regenerate the same job/date.

## Verification

Run from a Python environment with the project's dependencies:

```bash
python -m unittest discover -s tests -p 'test_application_quality.py' -v
python -m unittest discover -s tests
```

Check resulting DOCX files in an office editor and PDFs in a PDF viewer.
The document builder does not guarantee a two-page CV irrespective of input
length. Remove irrelevant entries or shorten *verified facts* in the profile
rather than shrinking the font until the contents are unreadable.

## Intelligent CV selection (v2)

Configure in the dashboard under Settings → Tailoring, or in the existing
\`[tailor]\` section of \`/data/config.toml\`:

\`\`\`toml
cv_style = "lebenslauf"
cv_focus = "balanced"       # full | balanced | concise
cv_education = "compact"    # compact | full | essential
\`\`\`

Only the modern German layout uses the selection options. They do not alter
\`profile.toml\`, a source bullet's wording, a job title or the original career
chronology. The most relevant source bullets from the LLM/keyword plan are
selected in ranked order: \`full\` retains everything, \`balanced\` initially
keeps up to 6 bullets for the latest job, 3 for the next, then 2 per earlier
role (and 1 for the fifth onward), and \`concise\` keeps 4/2/2/1/1.
At least one bullet is retained for every role with source bullets.

All education entries are retained by default. \`compact\` puts each on a
single logical paragraph; \`full\` adds more space. The opt-in \`essential\`
setting skips education explicitly marked "ohne Abschluss"/"kein Abschluss"
or "abgebrochen". Relevance is not proof of completion.

If the first PDF render has more than two CV pages in \`balanced\` mode,
the engine retries the CV once in \`concise\` mode. It never makes the font
unreadably small merely to force a page target. A CV may legitimately
remain longer than two pages.

## Quality report and factual guardrails

Each generated \`report.md\` now has:
- **CV-Auswahl:** counts of omitted bullets and unfinished education entries,
  or confirmation that no selection was needed.
- **Dokumentenprüfung:** actual PDF page counts and readable warning/error
  codes (e.g. missing DOCX, missing source bullets, non-A4, sparse pages,
  overlong CV, failed PDF conversion).

The checks run locally; no personal document is uploaded for review.
Errors in DOCX or produced PDF block marking an application ready, while
warnings remain visible in the report. If PDF export is enabled, missing PDFs block
Ready as well. Set `make_pdf = false` for an intentional DOCX-only workflow. The check cannot
certify visual beauty, correctness of facts outside known tool/number checks,
or suitability for a specific Applicant Tracking System. Review all documents
before submission.

The LLM receives an additional shortlist of source evidence tied to the job.
One retry is allowed for unsupported statements or generic / badly structured
letters; a factually safe draft wins over a worse generic fallback.
Common German compound spelling errors are corrected **only in generated
summaries and letter prose**, never in profile bullet points.


## Two-page balance and action-evidence checks (v3)

When a balanced CV already renders to one or two A4 pages, Stellenpilot
tries to reintroduce omitted, *profile-backed* bullets, prioritizing recent
positions and the original relevance order. A separate temporary LibreOffice
render checks the candidate; the live CV is replaced **only** if that candidate
stays within two pages and passes the document integrity checks. The search
uses a bounded number of renders; the saved profile never changes. A report
entry records how many previously omitted activities were restored. If the
fuller CV requires three pages, Stellenpilot retains the largest fitting
tested prefix of relevant experience instead. Page density is a preference,
not a guarantee that every two-page CV must fill both pages.

The letter review also checks two unsupported *action* inferences that were
observed in a real application: past experience defining acceptance criteria,
and responsibility for deployments based solely on the presence of Docker
or CI/CD in a skills list. Source statements must support the claimed action
(and for deployment, mention the tool/action relationship). When evidence is
missing, the draft is rejected and the LLM is asked to revise it. The
fallback remains subject to the existing truth checks. This is a targeted
guard, **not** a universal semantic fact verifier: review each letter manually.

Regression coverage: \`tests/test_application_quality_v3.py\` simulates page
counts without requiring a live LLM, checks the maximum-fitting selection,
and verifies the known unsupported-claim patterns.
