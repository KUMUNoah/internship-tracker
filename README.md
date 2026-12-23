# Internship Tracker

Finds internship postings on 1,000+ company job boards, reads application emails to track
where each application stands, and shows both on a private dashboard. Serverless on AWS.

```
EventBridge (6 h) -> collector Lambda -> DynamoDB postings -----+-> digest Lambda (daily) -> SNS email
EventBridge (daily) -> email Lambda -> DynamoDB applications ---+-> API Lambda <- API Gateway <- dashboard
   mailbox credential: SSM Parameter Store       sign-in: Cognito        hosting: S3 + CloudFront
CloudWatch alarms -> SNS email when a job fails or stops running
```

**Status:** the collector, its 6-hour schedule and the postings table are deployed. The email reader,
digest, alarms, API and dashboard are written and tested but not deployed yet.

## Deploy

```bash
aws login --remote
./deploy.sh
```

`infra/stack.yaml` defines everything except the collector Lambda, its schedule and the postings
table, which were created by hand (policies in `infra/*.json`). Settings are remembered between deploys:
`./deploy.sh AlertEmail=you@example.com EmailReader=ENABLED`.

Email privacy: the mailbox is opened read-only, and only status, company, role, date and subject are stored.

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
  discovery.py, sources.py, filters.py   find boards, fetch postings, keep the relevant ones
  storage_dynamo.py, postings_view.py    postings table: write, read
  email_rules.py                         what an email means (pure functions)
  applications.py                        applications table and status rules
  ranking.py                             AI/ML, SWE or Other
  lambda_handler, email_handler, digest_handler, api_handler   one per Lambda
infra/stack.yaml   CloudFormation        web/   dashboard
scripts/import_tracker.py   one-time import of the application spreadsheet
tests/             no network or AWS needed
```
