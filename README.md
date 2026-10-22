# marketing-weekly-report

Turns a Google Ads export, a LinkedIn Campaign Manager export and a small enquiries CSV into a six slide weekly PowerPoint and a Markdown summary. The metric definitions live in one YAML file, so the report says the same thing every week no matter who runs it.

Built by [Niket Jain](https://niketjain.pages.dev). MIT licence. Sample data is fictional (a made up fleet maintenance software company called Kestrel Systems).

## What it does

- Reads the raw CSV exports as they come: title rows, total rows, "Impr." and "Total Spent" column names, dates written either way round.
- Works out the report week (Monday to Sunday) and compares it with the week before: spend, clicks, impressions, per platform and per campaign.
- Decides which enquiries are genuine with written rules (what the message must mention, what rejects it, which designations count) and lists them by name, company and designation.
- Says in words when a week has none: "No genuine enquiries this week. Last week had 2." Never a column of zeros.
- Writes a six slide deck and a `report.md` with the same content.
- Can draft the "what changed" slide with Claude or Gemini if you pass `--ai` and have a key. Off by default. Never needed.

## Why it exists

Weekly reports drift. One week "leads" means form fills, the next week it means anything the ad platform counted. One week brand campaigns are in, the next they are out. Putting the definitions in `config/definitions.yaml` and the maths in tested code fixes that, and the deck looks the same every Monday.

## Run it in three commands

```
pip install -r requirements.txt
python -m pytest -q
python -m weekly_report build --google samples/google_ads.csv --linkedin samples/linkedin.csv --enquiries samples/enquiries.csv --week-ending 2026-10-18 --out out
```

Leave out `--week-ending` to report on the last complete week. Give only `--google` or only `--linkedin` if you run one platform.

Output from the sample run:

```
Report for 12 Oct to 18 Oct 2026
  Google Ads spend up 19% ($8,092 to $9,663).
  Google Ads clicks up 16% (1,038 to 1,201).
  LinkedIn spend up 23% ($3,298 to $4,065).
  LinkedIn clicks up 23% (319 to 393).
  3 genuine enquiries this week, 2 last week.
  wrote out\weekly-report-2026-10-18.pptx and out\report.md
```

The enquiries section of the generated `report.md`:

```
## Genuine enquiries

3 genuine enquiries this week, 2 last week.

| Date | Name | Company | Designation | Source | Message |
| --- | --- | --- | --- | --- | --- |
| 2026-10-13 | Omar Haddad | Summit Earthworks | Fleet Manager | Google Ads | We have 95 vehicles and need inspection reminders. Can we see a demo? |
| 2026-10-14 | Chloe Martin | Beacon Field Services | Director of Operations | LinkedIn | Looking for a quote for fleet maintenance software, 210 vans. |
| 2026-10-16 | Hannah Weiss | Lakeshore Transit Co | Head of Fleet | Website | Pricing for 60 buses please, our current tool is retiring its cheap plan. |
```

Run the same command with `--week-ending 2026-10-04` and the sentence becomes "No genuine enquiries this week. Last week had 1." with a note on who wrote in and why they were not counted.

## How it works

![How it works](docs/how-it-works.svg)

### The six slides

| Slide | What is on it |
| --- | --- |
| 1 | Title and the week, for example "12 Oct to 18 Oct 2026" |
| 2 | Spend, clicks and impressions per platform, this week against last, with one sentence per change |
| 3 | Genuine enquiries in words, then the list (date, name, company, designation, source) |
| 4 | Campaign table: spend, clicks, cost per click, spend change |
| 5 | What changed: rule based bullets, or an AI draft from the same facts with `--ai` |
| 6 | Next week: standing items from the config plus anything the rules flagged |

### Genuine enquiry rules

An enquiry counts when all three hold:

1. The message has none of the reject words (`job`, `resume`, `guest post`, `our agency` ...).
2. The message mentions at least one thing you sell (`fleet`, `maintenance`, `demo`, `pricing` ...).
3. The designation contains a buyer word (`director`, `head`, `vp`, `manager` ...). Switch this off with `designation_required: false`.

Words match as whole words, any case, so "leader" does not match "lead". Every enquiry gets a reason in plain words, and the ones not counted are listed under the sentence so nobody wonders where they went.

### Week maths

- Weeks run Monday to Sunday. `--week-ending` accepts any date inside the week you want.
- Only campaigns whose name starts with an entry in `campaigns_in_scope` are counted. Leave the list empty to count everything.
- Change is `(this week - last week) / last week`. When last week was zero the report says "new" or "no comparison" instead of dividing by zero.
- Platform reported conversions are read but not shown. Enquiries come from your own CSV, which is the only count a sales team believes.

## Input files

**Google Ads campaign export** (Campaigns, Download, CSV). Expected columns, any of these names:

| Field | Accepted column names |
| --- | --- |
| campaign | Campaign, Campaign name |
| date | Day, Date |
| impressions | Impr., Impressions |
| clicks | Clicks |
| cost | Cost, Spend, Amount spent |
| conversions | Conversions, Conv. (read, not shown) |

Title rows above the header and the "Total: Account" row at the bottom are skipped.

**LinkedIn Campaign Manager export** (Export, Campaign performance, daily):

| Field | Accepted column names |
| --- | --- |
| campaign | Campaign Name |
| date | Start Date (in UTC), Date |
| impressions | Impressions |
| clicks | Clicks |
| cost | Total Spent, Spend |
| conversions | Leads, Conversions (read, not shown) |

**enquiries.csv**, which you keep yourself: `date, name, company, designation, message, source`. Source values map to display names in `definitions.yaml` (`google_ads`, `linkedin_ads`, `website`, `referral`).

Dates: ISO (2026-10-18) always works. Slash dates are read day first unless the file proves it is month first (a value like 10/18/2026), which is how LinkedIn exports from a US account look.

## Configuration

Everything is in `config/definitions.yaml`:

- `brand_line`, `currency`, `currency_symbol`, `rounding`
- `campaigns_in_scope`: name prefixes, case does not matter
- `sources`: how source codes are shown
- `genuine_enquiry`: `message_must_mention_any`, `message_reject_if_any`, `designation_allowlist`, `designation_required`
- `next_week`: standing bullets for slide 6

Pass a different file with `--definitions`.

## Optional AI summary

`--ai` drafts slide 5 from the computed facts (never from the raw CSVs) using plain HTTP calls:

- `ANTHROPIC_API_KEY` set: Claude (`claude-opus-5-5`)
- else `GEMINI_API_KEY` set: Gemini (`gemini-2.5-flash`)
- neither, or any error: the rule based bullets are used and the run still succeeds

The slide subtitle says which model drafted it, so a reader can tell.

## GitHub Actions

`.github/workflows/weekly-report.yml` runs every Monday at 04:00 UTC and on demand. It runs the tests, builds the report from the sample data and uploads the PPTX and `report.md` as an artifact. To make it real, commit your exports (or download them in an earlier step) and drop `--week-ending`.

## Limits

- It reads exports, it does not call the ad APIs. Two downloads a week is the price of no credentials in the repo.
- Genuine enquiry rules are keyword rules. They are transparent, not clever. Read the "not counted" list now and then and adjust the words.
- One currency per report. Convert before you export if the platforms bill in different currencies.
- The deck is plain on purpose: text and tables, no charts, no theme file.

## Licence

MIT. Copyright 2026 Niket Jain.
