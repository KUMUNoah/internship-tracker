# Internship Tracker

Collects internship postings from public company job boards (Greenhouse, Lever, Ashby),
tracks which ones are new, and (eventually) ranks them against my resume and emails a daily digest.
Built to learn AWS: the end state is a serverless pipeline provisioned with Terraform.

## Roadmap

- [x] **Step 1: Local script.** Fetch boards in parallel, normalize into one `Posting` shape, filter internships, store as JSON/CSV, report new postings.
- [ ] **Step 2: Serverless on AWS.** Lambda handler that calls `collect()`; postings in DynamoDB (`key` = partition key); raw JSON to S3; EventBridge schedule.
- [ ] **Step 3: Matching and alerts.** Embed descriptions, rank by similarity to resume, daily digest via SES/SNS.
- [ ] **Step 4: Infrastructure as code.** Everything in Terraform; GitHub Actions runs tests and deploys on push.
- [ ] **Step 5: Frontend and observability.** API Gateway and a static site on S3/CloudFront; CloudWatch dashboard and alarms.

## Run it

Needs Python 3.10+. No third-party packages are needed to run it.

```bash
python3 -m tracker                          # all locations
python3 -m tracker --location california    # CA (+ remote) only
```

Output goes to `data/postings.json` (the store) and `data/internships.csv` (open in Excel).
Run it again later: only postings you haven't seen are listed as NEW.

Tests:

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m pytest
```

## Adding companies

Edit `companies.json`. The board token is the slug in the company's careers URL:

| Board      | Careers URL looks like                     | Token    |
|------------|--------------------------------------------|----------|
| Greenhouse | `boards.greenhouse.io/stripe`              | `stripe` |
| Lever      | `jobs.lever.co/palantir`                   | `palantir` |
| Ashby      | `jobs.ashbyhq.com/openai`                  | `openai` |

A wrong token shows up as a `!` line at the end of the run; it doesn't stop the other boards.

## Layout

```
tracker/
  models.py    Posting dataclass (the one normalized shape)
  sources.py   fetch + parse per board (stdlib only, so it runs in Lambda unchanged)
  filters.py   internship and location filters
  storage.py   JSON/CSV store (replaced by DynamoDB in step 2)
  __main__.py  CLI; collect() is the future Lambda core
tests/         parser, filter and storage tests (no network)
```
