# Stellenpilot 1.0.0+rw.1 · RoWe90 Edition

## Unraid / Docker server installation

This fork includes an **Unraid-ready Docker Compose stack** with a password-protected HTTPS gateway, persistent appdata, an optional daily search scheduler, and support for **OpenCode Go**.

**[Unraid installation guide →](unraid/README.md)** · [Docker Compose configuration](unraid/compose.yaml) · [OpenCode configuration](unraid/README.md#opencode-go-api)

> The Unraid stack is separate from the upstream desktop installation. Configure a password and trust the local HTTPS CA before using it. Do not expose the dashboard port directly.

**Know where you stand in the job market.**

Job analytics and AI job matching in one platform. Its agents find the jobs that fit you, show why your CV misses the others and write a CV and cover letter that only says what is true. Free, local, no account.

[![PyPI](https://img.shields.io/pypi/v/stellenpilot)](https://pypi.org/project/stellenpilot/)
[![Python](https://img.shields.io/pypi/pyversions/stellenpilot)](https://pypi.org/project/stellenpilot/)
[![tests](https://github.com/RoWe90/stellenpilot/actions/workflows/tests.yml/badge.svg)](https://github.com/RoWe90/stellenpilot/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/srvskr1/stellenpilot/blob/main/LICENSE)
[![Website](https://img.shields.io/badge/website-stellenpilot.dev-2563eb)](https://stellenpilot.dev)
[![Product Hunt](https://img.shields.io/badge/Product%20Hunt-Stellenpilot-DA552F?logo=producthunt&logoColor=white)](https://www.producthunt.com/products/stellenpilot)

![Stellenpilot in 40 seconds: Home, scored jobs with honest gaps, a tailored CV and cover letter, a mock interview and the applications board](https://raw.githubusercontent.com/srvskr1/stellenpilot/main/docs/demo.gif)

<sub>All names, companies and jobs in this demo are fictional.</sub>

**New in 1.0.0:** Today is now your job hunt at a glance. Pick 4, 8 or 12 weeks and compare them with the weeks before. See your best new matches, why your CV misses the others and which skill would add the most matches. Applications are ranked by match, stage or waiting time. Four models run on your own data, on your computer: a forecast of when an offer could come (with a slider for how many applications a week), skills that are clearly rising or falling, a For you order learned from your swipes, and reply rates with their likely range so a source with 2 applications does not look like a winner. Problems you can fix show as one plain line at the bottom, and the company watchlist now reads Workable too. Older releases are on the [releases page](https://github.com/srvskr1/stellenpilot/releases).


## Install this fork

For Unraid use the [migration and rollback guide](unraid/MIGRATION.md). For local development check out this repository and run `python -m pip install -e ".[gmail]"` in a virtual environment with Python 3.11 or later. Run `stellenpilot init` in a new, private data directory and then `stellenpilot serve`.

The [upstream project](https://github.com/srvskr1/stellenpilot) maintains the public website, desktop installers, Homebrew and PyPI packages. Those distributions do not contain the extensions above.

## Why try it

* **Private.** The built in AI runs on your computer. Your CV never leaves it.
* **Shows where you stand.** See where your applications stop, which German level jobs ask for, and which skill would unlock the most new matches.
* **Honest.** A truth guard rejects any sentence your CV does not back up, and every score comes with your real gaps.
* **Made for Germany.** 7 job boards plus about 200 company career pages, and it reads which German level an ad really needs. The app speaks English and German.
* **You stay in control.** It never applies for you and never contacts a company.

## How it works

<img src="docs/how-it-works.svg" alt="How it works: collect from 7 job boards and 200 company sites, score every job 0 to 100, write a CV and cover letter for the best matches, Gmail moves your applications forward, and you decide what to send." width="100%">

Every day, by itself, it collects new ads and removes duplicates, scores each one against your CV, writes a CV and cover letter for the best matches (Word and PDF), and with Gmail connected moves your applications forward as replies come in. Interviews get a prep pack and a mock interview.

## More

| page | what is in it |
|---|---|
| [The AI](https://github.com/srvskr1/stellenpilot/blob/main/docs/ai.md) | what it does, the truth guard, measured results, built in AI vs Ollama vs Claude or OpenAI, speed |
| [Features](https://github.com/srvskr1/stellenpilot/blob/main/docs/features.md) | daily autopilot, company watchlist, email sync, digest, the five dashboard pages |
| [Job sources](https://github.com/srvskr1/stellenpilot/blob/main/docs/sources.md) | every source, its limits and terms, other countries |
| [Privacy and safety](https://github.com/srvskr1/stellenpilot/blob/main/docs/privacy.md) | what stays on your computer and what does not |
| [Commands](https://github.com/srvskr1/stellenpilot/blob/main/docs/commands.md) | every `stellenpilot` command and the project layout |
| [Install guide](https://github.com/srvskr1/stellenpilot/blob/main/INSTALL.md) | Windows, Mac, Linux and Docker, from zero to your first search |
| [Uninstall](https://github.com/srvskr1/stellenpilot/blob/main/docs/uninstall.md) | remove the daily search, the program and your data |

## Contributing

Issues and pull requests are welcome. Found a bug? [Open a bug report](https://github.com/srvskr1/stellenpilot/issues/new?template=bug_report.md); it is public, so leave out API keys and CV details. Read [docs/architecture.md](https://github.com/srvskr1/stellenpilot/blob/main/docs/architecture.md) first, it explains the decisions that are easy to undo by accident. New sources should use an official or clearly permitted API, follow the shape in `stellenpilot/sources/__init__.py`, and come with an offline test.

Built with an AI pair programmer, decisions are mine.

## License

MIT, see [LICENSE](https://github.com/srvskr1/stellenpilot/blob/main/LICENSE). Credits for ideas and data are in [NOTICE.md](https://github.com/srvskr1/stellenpilot/blob/main/NOTICE.md). The built in AI uses [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT) and [Qwen3.5](https://huggingface.co/Qwen) models (Apache 2.0), downloaded from their official sources.
