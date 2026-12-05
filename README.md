# marketing-weekly-report

Turns a Google Ads export, a LinkedIn Campaign Manager export and a small enquiries CSV into a six slide weekly PowerPoint and a Markdown summary. The metric definitions live in one YAML file, so the report says the same thing every week no matter who runs it.

[![Tests](https://github.com/Nikkk2312/marketing-weekly-report/actions/workflows/tests.yml/badge.svg)](https://github.com/Nikkk2312/marketing-weekly-report/actions/workflows/tests.yml)

![Slide 2 of the sample deck: spend and clicks per platform, this week against last week](docs/slide-spend-and-clicks.png)

Built by [Niket Jain](https://niketjain.pages.dev). MIT licence. Sample data is fictional (a made up fleet maintenance software company called Kestrel Systems).

## The problem

Weekly reports drift. One week "leads" means form fills, the next week it means anything the ad platform counted, and brand campaigns are in one week and out the next.
Putting the definitions in `config/definitions.yaml` and the maths in tested code fixes that, and the deck looks the same every Monday.

## What it does

- Reads the raw CSV exports as they come: title rows, total rows, "Impr." and "Total Spent" column names, currency signs, dates written either way round. Nothing has to be renamed or saved again first.
- Works out the report week (Monday to Sunday) and compares it with the week before: spend, clicks, impressions, per platform and per campaign.
- Decides which enquiries are genuine with written rules (what the message must mention, what rejects it, which designations count) and lists them by name, company and designation.
- Says in words when a week has none: "No genuine enquiries this week. Last week had 2." Never a column of zeros.
- Writes a six slide deck and a `report.md` with the same content.
- Tells you when something looks off instead of guessing quietly: a file that covers other dates, a cell that is not a number, a date it could not read, a misspelt setting. These come out as `Note:` lines after the summary.
- Can draft the "what changed" slide with Claude or Gemini if you pass `--ai` and have a key. Off by default. Never needed.

## Quick start

You need Python 3.10 or newer. On macOS or Linux type `python3` if `python` is not found.

```
git clone https://github.com/Nikkk2312/marketing-weekly-report.git
cd marketing-weekly-report
python -m pip install -r requirements.txt
python -m pytest -q
python -m weekly_report demo
```

If pip answers `externally-managed-environment` (recent Ubuntu, Debian and Homebrew Python do), run `python3 -m venv .venv` and `source .venv/bin/activate` first, then repeat the pip line.

The demo builds the report for the sample week and prints:

```
Report for 12 Oct to 18 Oct 2026
  Google Ads spend up 19% ($8,092 to $9,663).
  Google Ads clicks up 16% (1,038 to 1,201).
  LinkedIn spend up 23% ($3,298 to $4,065).
  LinkedIn clicks up 23% (319 to 393).
  3 genuine enquiries this week, 2 last week.
  wrote out/weekly-report-2026-10-18.pptx and out/report.md
```

The two files it writes are also saved in [examples/](examples) so you can look without running anything: [report.md](examples/report.md) and [weekly-report-2026-10-18.pptx](examples/weekly-report-2026-10-18.pptx).

To build from your own files:

```
python -m weekly_report build --google samples/google_ads.csv --linkedin samples/linkedin.csv --enquiries samples/enquiries.csv --week-ending 2026-10-18 --out out
```

- Leave out `--week-ending` to report on the last complete week. It accepts any date inside the week you want.
- Give only `--google` or only `--linkedin` if you run one platform.
- The sample `config/definitions.yaml` only counts the four sample campaigns. Before the first run on your own exports, put your own campaign name prefixes in `campaigns_in_scope` or empty the list. If nothing matches, the tool says so and lists the campaigns it found.
- A mistake (a missing file, wrong columns, a broken config) stops the run with one line that says what to fix.

Run the build with `--week-ending 2026-10-04` and the sentence becomes "No genuine enquiries this week. Last week had 1." followed by who wrote in and why they were not counted.

## How it works

```mermaid
flowchart LR
    G["Google Ads CSV"] --> L["Read the exports"]
    K["LinkedIn CSV"] --> L
    E["enquiries.csv"] --> L
    L --> W["Week maths, this week against last"]
    L --> R["Genuine enquiry rules"]
    D["definitions.yaml"] -.-> W
    D -.-> R
    W --> O["Six slide deck and report.md"]
    R --> O
    A["AI draft, only with --ai"] -.-> O
```

A fuller picture is in [docs/how-it-works.svg](docs/how-it-works.svg).

### The six slides

![All six slides of the sample deck](docs/six-slides.png)

| Slide | What is on it |
| --- | --- |
| 1 | Title and the week, for example "12 Oct to 18 Oct 2026" |
| 2 | Spend, clicks and impressions per platform, this week against last, with one sentence per change |
| 3 | Genuine enquiries in words, then the list (date, name, company, designation, source), then who was not counted and why |
| 4 | Campaign table: spend, clicks, cost per click, spend change |
| 5 | What changed: rule based bullets, or an AI draft from the same facts with `--ai` |
| 6 | Next week: standing items from the config plus anything the rules flagged |

Nothing runs off a slide. The campaign slide shows as many campaigns as fit, biggest spend first, and adds the rest up in one "Other campaigns" row. The enquiry slide shows the first seven. `report.md` always has every row.

### Genuine enquiry rules

An enquiry counts when all three hold:

1. The message has none of the reject words (`job`, `resume`, `guest post`, `our agency` ...).
2. The message mentions at least one thing you sell (`fleet`, `maintenance`, `demo`, `quote` ...).
3. The designation contains a buyer word (`director`, `head`, `vp`, `manager` ...). Switch this off with `designation_required: false`.

Words match as whole words, any case, so "leader" does not match "lead". Every enquiry gets a reason in plain words, and the ones not counted are named under the list so nobody wonders where they went.

### Week maths

- Weeks run Monday to Sunday.
- Only campaigns whose name starts with an entry in `campaigns_in_scope` are counted. Leave the list empty to count everything.
- Change is `(this week - last week) / last week`, shown as a whole percent. A half rounds away from zero. When last week was zero the report says "new" or "no comparison" instead of dividing by zero.
- Money is rounded the way people round by hand, so $8,640.50 shows as $8,641.
- Platform reported conversions are read but not shown. Enquiries come from your own CSV, which is the only count a sales team believes.
- `tests/test_hand_computed.py` has a small set of exports with the arithmetic written out, and checks that the screen, `report.md` and the slides all carry those numbers.

## Configuration

### Input files

**Google Ads campaign export** (Campaigns, Download, CSV). Add the Day segment first so there is one row per campaign per day.

| Field | Accepted column names |
| --- | --- |
| campaign | Campaign, Campaign name |
| date | Day, Date |
| impressions | Impr., Impressions |
| clicks | Clicks |
| cost | Cost, Spend, Amount spent, or any of these with a currency such as Cost (EUR) |
| conversions | Conversions, Conv. (read, not shown) |

**LinkedIn Campaign Manager export** (Export, Campaign performance, with the daily time breakdown):

| Field | Accepted column names |
| --- | --- |
| campaign | Campaign Name |
| date | Start Date (in UTC), Date |
| impressions | Impressions |
| clicks | Clicks |
| cost | Total Spent, Spend |
| conversions | Leads, Conversions (read, not shown) |

**enquiries.csv**, which you keep yourself: `date, name, company, designation, message, source`. A form export with headers like Timestamp, Job Title or Lead Source also works. Source values map to display names in `definitions.yaml` (`google_ads`, `linkedin_ads`, `website`, `referral`).

What the reader copes with, so the export works as downloaded:

- Encodings: UTF-8, UTF-16 (what LinkedIn and the Google Ads "Excel .csv" download use) and the Windows code page. Commas, semicolons or tabs between columns.
- Title lines above the header and "Total:" rows below the data are skipped. A real campaign whose name starts with "Total" is kept.
- Money such as `1,234.50`, `1.234,50`, `$1,234.50`, `Rs.1,234.50` or `1,234.50 USD`. Blank cells and `--` count as zero. A cell that is not a number counts as zero and is named in a note.
- Dates: ISO (2026-10-18) always works, with or without a time. Slash dates are read day first unless the file shows otherwise: a value like 10/18/2026 proves month first, and in a daily export the order that gives days in a row wins. When the tool had to choose, it says which way it read them.

### definitions.yaml

Everything is in `config/definitions.yaml`:

- `brand_line`, `currency`, `currency_symbol`, `rounding` (decimal places for money, 0 to 4)
- `campaigns_in_scope`: name prefixes, case does not matter
- `sources`: how source codes are shown
- `genuine_enquiry`: `message_must_mention_any`, `message_reject_if_any`, `designation_allowlist`, `designation_required`
- `next_week`: standing bullets for slide 6

Pass a different file with `--definitions`. The file is checked before anything is counted: a wrong kind of value stops the run, and a setting the tool does not know (usually a spelling slip) is pointed out.

### Optional AI summary

`--ai` drafts slide 5 using plain HTTP calls:

- `ANTHROPIC_API_KEY` set: Claude (`claude-opus-5-5`)
- else `GEMINI_API_KEY` set: Gemini (`gemini-3.5-flash-lite`)
- neither, or any error: the rule based bullets are used, the run still succeeds, and a note says why

Set the key in your shell, or copy [.env.example](.env.example) to `.env` in the folder you run from. `ANTHROPIC_MODEL` and `GEMINI_MODEL` change the model without editing code.

Those four names are the only ones read from `.env`. Every other line in the file is ignored and nothing is written to the environment, so a stray `.env` cannot change how the run behaves. A model name must be letters, digits, dots and hyphens. A key is never printed, not even inside an error from the service.

Only computed facts are sent: the week, the spend sentences, the enquiry count, and campaign names with their totals. The raw CSVs and the names, companies and messages in the enquiries file never leave your machine. The slide subtitle names the model that drafted it, so a reader can tell.

## GitHub Actions

- `.github/workflows/tests.yml` runs the tests and the demo on Linux, Windows and macOS on every push.
- `.github/workflows/weekly-report.yml` runs every Monday at 04:00 UTC and on demand. It runs the tests, builds the report from the sample data and uploads the PPTX and `report.md` as an artifact. To make it real, commit your exports (or download them in an earlier step) and drop `--week-ending`.

## Tests

```
python -m pytest -q
```

The tests cover the week maths, the enquiry rules, a set of exports worked out by hand, exports shaped the way the platforms and Excel really write them, every error message, decks with far too many campaigns and enquiries, the config checks, and the AI path with stubbed replies. No test calls a real AI service.

## Limits

- It reads exports, it does not call the ad APIs. Two downloads a week is the price of no credentials in the repo.
- The exports must be daily (one row per campaign per day). A summary export cannot be split into weeks, and the tool says so.
- Genuine enquiry rules are keyword rules. They are transparent, not clever. Read the "not counted" list now and then and adjust the words.
- One currency per report. A currency sign in the export is dropped, not converted, so convert before you export if the platforms bill in different currencies.
- A file where every slash date can be read two ways is a judgement call. The tool picks the reading that fits and tells you. Write dates as YYYY-MM-DD to remove the doubt.
- The deck is plain on purpose: text and tables, no charts, no theme file. It was checked by eye in PowerPoint on Windows, not in Keynote or Google Slides.
- The `--ai` path is tested with stubbed replies. The Gemini call was also run against the live service on the sample data. The Claude call was not.
- The demo and the default config are read from the cloned folder, so run the commands from there.
- GitHub pauses scheduled workflows in a repository with no activity for 60 days. Turn the weekly run back on from the Actions tab if that happens.

## Licence

MIT. Copyright 2026 Niket Jain.

Personal open-source project.
