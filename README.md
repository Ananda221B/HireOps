# HireOps

HireOps is a local-first AI job-hunting assistant that runs on your own machine. It collects job postings, ranks them against your personal priority list, tailors your CV without inventing skills, and prepares draft applications for you to review before sending.

Everything stays local (SQLite database, YAML settings, and your CV files). Nothing is ever submitted automatically without your sign-off.

## Why I built this

Applying to tech roles involves a lot of repetitive work: checking multiple job boards, reading long descriptions, adjusting CV summaries, and filling out the same form fields over and over. On the other hand, auto-apply bots often hallucinate skills on resumes or send broken applications to recruiters.

HireOps sits in the middle. It uses AI agents to handle the repetitive prep work, puts strict rules in code so the AI cannot fabricate anything or send applications on its own, and leaves the final review and submit button to you.

## How it works

```mermaid
flowchart TD
    A["Find Jobs<br/>Job boards, company pages, LinkedIn extension, or pasted screenshots"] --> B["Sort & Score<br/>Matches your High / Mid / Low priority tiers and removes duplicates"]
    B --> C{"You Pick a Job"}
    C --> D["Prepare CV<br/>Reuses cached role CV or tailors only approved slots in LaTeX"]
    D --> E["Review Studio<br/>Check PDF preview, missing keywords, and cover letter"]
    E --> F["Prepare to Send<br/>Gmail Draft only · Pre-filled Google Form · Local Ready Pack ZIP"]
```

## What it does

- **Finds jobs safely without risking your accounts**
  - Checks public job listings, company career pages (including Greenhouse, Lever, Workable, and Ashby), and optional read-only LinkedIn email alerts.
  - Includes a small Chrome extension so you can save jobs directly from LinkedIn pages you are already browsing with one click.
  - Lets you paste a job link, text, PDF, or screenshot (for example, from a Facebook or LinkedIn post) and extracts the company, role, deadline, and HR email.

- **Ranks jobs around your own priorities**
  - Groups roles into High, Mid, and Low priority tiers.
  - Automatically expands job titles to catch related openings (for example, matching "SQA" or "SDET" under a QA role) while filtering out unrelated matches.
  - Flags deal-breakers like expired deadlines, unpaid roles, or high experience requirements, and warns you if you already applied to that company recently.

- **Tailors your CV without making things up**
  - Your master LaTeX CV is locked: contact details, work history, education, and leadership sections cannot be changed by the AI.
  - Only four specific slots can be updated (profile summary, skills list, 2 projects picked from your project bank, and interests).
  - Every suggested skill is checked in code against your personal skill whitelist. If the model suggests something not on your list, it gets rejected and retried automatically.
  - Checks the compiled PDF to make sure it stays within 1-2 pages and has readable text for recruiter screening tools.
  - Saves tailored CVs by role locally so similar jobs reuse the cached PDF at zero extra API cost. Changing your master template automatically refreshes the cache.

- **Keeps a human in the loop before anything is sent**
  - **Gmail Drafts:** Only asks for permission to create drafts and read alerts. Sending mail (`gmail.send`) is explicitly blocked in code.
  - **Google Forms:** Opens a visible browser window, fills in fields it knows from your profile, highlights custom questions for you to answer, and blocks clicking the Submit button.
  - **Ready Pack:** Bundles the tailored PDF, cover letter, quick-copy profile notes, and application link into a local folder and ZIP file for portal applications.

## Privacy by design

Your personal files are gitignored out of the box:

- `config/*.yaml` (your profile, tier priorities, skills, and project bank)
- `templates/cv_base/master_template.tex` (your real LaTeX CV)
- `.env`, `credentials.json`, `token.json` (API keys and Gmail login)
- `data/`, `applications/`, `cv_library/` (your local job history and generated PDFs)

The repository ships only with fictional sample files (`*.example.yaml` and `master_template.example.tex`) so you can clone and test the app right away without exposing anyone's real data.

## Quick start

### Requirements
- Python 3.11+
- Node.js 18+ (for the web dashboard)
- Optional: a LaTeX distribution with `pdflatex` (like MiKTeX or TeX Live) for compiling PDFs locally, and Playwright Chromium if you want Google Form pre-filling.

### 1. Install backend and frontend dependencies

```bash
# Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt

# Build the web interface
cd frontend
npm install
npm run build
cd ..
```

### 2. Add your API key and personal config

Copy the example environment file and add your API key (Gemini is the default; OpenAI and Anthropic also work):

```bash
cp .env.example .env
```

HireOps runs out of the box with the sample demo configs. When you are ready to use it for your own job search, copy the example files and edit them with your own details:

```bash
cp config/profile.example.yaml config/profile.yaml
cp config/priorities.example.yaml config/priorities.yaml
cp config/project_bank.example.yaml config/project_bank.yaml
cp config/skill_whitelist.example.yaml config/skill_whitelist.yaml
cp templates/cv_base/master_template.example.tex templates/cv_base/master_template.tex
```

### 3. Run the app

```bash
uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000` in your browser.

On Windows, you can also run `.\scripts\start_app.ps1` or create a desktop shortcut with `.\scripts\create_desktop_shortcut.ps1`.

### 4. Optional add-ons

- **Chrome Extension (LinkedIn Capture):** Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and pick the `chrome_extension/` folder.
- **Gmail Drafts:** Create a Google Cloud Desktop OAuth app with the Gmail API enabled, save `credentials.json` in the project root, and click **Connect Gmail** on the Settings page.
- **Daily Background Scan (Windows):** Run `.\scripts\setup_daily_task.ps1 -RunTime "09:30"` (remove anytime with `.\scripts\remove_daily_task.ps1`).

## Running tests

```bash
pytest -v tests
```

The test suite covers LaTeX character escaping, skill whitelist enforcement, locked-template checks, daily API call limits, job deduplication, Gmail scope restrictions, Google Form no-submit blocks, and FastAPI endpoints.

## Project layout

```text
src/
  api/          FastAPI server serving the API and built dashboard
  collectors/   Job board, company page, LinkedIn, and manual intake parsers
  appliers/     Draft-only Gmail helper, visible Google Form pre-filler, Ready Pack builder
  llm/          Swappable Gemini / OpenAI / Anthropic client with daily call caps
  config.py     YAML config loader with safe example fallbacks
  cv_tailor.py  Locked-slot LaTeX tailoring, escaping, compilation, and PDF checks
  cv_library.py Role-based CV cache with SHA-256 staleness checks
  ranker.py     3-tier job matcher and deal-breaker detector
  pipeline.py   Connects scanning, ranking, CV prep, and archiving
frontend/       React + TypeScript + Tailwind dashboard
chrome_extension/  Manifest V3 extension for one-click LinkedIn job capture
config/         Tracked *.example.yaml templates (real *.yaml files stay gitignored)
templates/      Tracked master_template.example.tex (real CV stays gitignored)
scripts/        Local launch, icon generator, and Windows scheduled scan helpers
tests/          Automated unit and guardrail tests
```

## Built with

- **Backend:** Python, FastAPI, Pydantic, SQLite
- **AI & Automation:** Google Gemini / OpenAI / Anthropic APIs, Playwright, LaTeX (`pdflatex`), `pypdf`
- **Frontend & Extension:** React, TypeScript, Vite, Tailwind CSS, Chrome Manifest V3

## License

MIT License — see [LICENSE](LICENSE) for details.
