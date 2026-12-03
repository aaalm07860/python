# Seeder walkthrough

## Demo flow

Set the demo passwords and run the JWT sign-in and refresh folder before steps 01–09. [Local setup](../README.md#run-locally)

A customer selects contracts manually or enters a payout target for automatic selection. The API previews the fee and payback. On submission, it revalidates balances and saves the Cash Kick under review. Staff approval creates installments for the dashboard.

| Postman step | What to show | Expected result |
|---|---|---|
| 01 · Home | Dashboard for a fresh account | `880000.00` available credit and no payments |
| 02 · My Contracts | Names, per-payment amounts, and available and financed balances | Six demo contracts |
| 03 · Slider | Automatic allocation for a payout target | Allocations for `150000.00` |
| 04 · Review quote | Manual selection using part of the second contract | `150000.00` payout, `20454.55` fee, and `170454.55` payback |
| 05 · Submit | Create a Cash Kick with a name and allocations | `201`, a `Location` header, and `under_review` |
| 06–07 · My Cash Kicks | Show the same request in list and detail | Saved terms, allocations, and estimated maturity |
| 08 · Review | Approve with the staff token | `approved` and 12 installments |
| 09 · Dashboard | Show due dates, the next payment, and outstanding balance | `170454.55` outstanding and `709545.45` available credit |

For the internal demo, resend step 05 using the original body and `request_key`. Disable the pre-request script for that replay because it generates a fresh key on each run. The API returns `200` with the same ID. Duplicate contract selection returns `400`, a balance conflict returns `409`, and a customer token on the review endpoint returns `403`.

For the external demo, run steps 01–09 on a fresh database and show how the response fields correspond to the design screens.

## Existing showcase data

Use the local showcase customer credentials to sign in, then run the dashboard, contracts, and Cash Kick read requests. The showcase customer has six contracts, three Cash Kicks in different review states, and twelve installments. The admin has a separate funding account with two contracts and two Cash Kicks. Run the full write demo against a fresh seeded database.

## Database decisions

The allocation table records how much of each contract funds a Cash Kick. A contract's unused balance can fund another request. Cash Kicks retain their submitted rates and amounts so changes to account terms do not alter historical figures. [Database ER diagram](db-design.md)

Submit and review run inside transactions. SQLite uses `IMMEDIATE` transactions for this POC. A matching retry returns the existing Cash Kick. Rejection releases the allocation and credit holds. Repeating an approval preserves the existing payment schedule. [Django SQLite transaction modes](https://docs.djangoproject.com/en/5.2/ref/databases/#transactions-behavior)

## API and code walkthrough

1. `seeder/urls.py` maps each endpoint to a view. Funding endpoints require a JWT access token in the Bearer header. Review requires staff access.
2. `funding/serializers.py` validates decimal precision, UUIDs, and allocations.
3. `funding/services.py` handles ownership, balances, pricing, retries, and transactional review.
4. `funding/models.py` defines relationships and constraints. Django migrations build the schema.
5. `funding/errors.py` wraps expected API errors. `funding/tests.py` verifies the main flow and edge cases.

The API uses `GET` for reads, `POST` for previews and submission on the Cash Kick collection, and `PATCH` for staff review on the Cash Kick detail URL. A newly created resource returns `201` and a `Location` header. Amounts are returned as decimal strings with two fractional digits. [API sequence diagram and endpoint contracts](api-design.md)

## POC business assumptions

- Demo uses USD and a 12-month term. The fee is treated as a percentage of payback. Payback equals payout divided by one minus the decimal rate, rounded to cents with half-up rounding. Fee equals payback minus payout.
- The two-contract review screen supports the formula with `150000.00 / 0.88 = 170454.55` after rounding. A different selection screen shows inconsistent sample amounts. The demo uses the internally consistent review example.
- Each installment must be at least one cent. Quote and submit reject amounts that would create zero-dollar installments. While under review, maturity is estimated from submission. Approval uses the final installment date and rejection clears maturity.
- Pending and approved requests reserve the payback amount against account credit. Approval schedules equal monthly amounts, allocating spare cents to the earliest installments. The first payment is one calendar month after approval. Credit recycling and actual money movement require business rules and integration.
- Contracts use local seed data. The design shows **Connect Now**, connection retry, and **Sync Now**, but there is no supplied upstream contract source or sync contract. The POC seeds contracts through Django management. Real disbursement, payment collection, credit increase requests, and customer notifications require provider or business rules. Loading, error, and empty-state visuals belong to a browser UI. The WBS demo runs through Postman.
- Scope follows the WBS Django/Postman deliverables. The design exports serve as references for API behavior.

## Git and SonarQube

Use a feature branch such as `feature/seeder-funding`, open a PR into the team's target branch, and attach the coverage result and demo notes. Review the fee assumption and state transitions before merging.

The GitHub workflow runs Django checks, migration checks, and the coverage gate. On the default branch it uploads the SonarQube Cloud analysis for `aaalm07860_python` and waits for the quality gate result. Add a valid `SONAR_TOKEN` as a GitHub Actions repository secret. In SonarQube Cloud, turn off Automatic Analysis before using CI-based analysis so the scanner can upload `coverage.xml`. Push these changes to the default branch or run **Seeder CI** manually on that branch. Check overall coverage and review any open findings in SonarQube Cloud. [SonarQube Cloud coverage guide](https://docs.sonarsource.com/sonarqube-cloud/analyzing-source-code/test-coverage/overview)

## WBS completion evidence

| WBS | Evidence | Status |
|---|---|---|
| 1 · Design best practices, DB design, API design | Guide, DBML, OpenAPI and model constraints | Implemented locally |
| 1 · Design internal review | Review the fee basis, credit hold and state rules in the guide | Team sign-off pending |
| 1 · Git branching and guidelines | Branch and review instructions above | Documented |
| 2 · Project scaffolding and DB setup | Django project, initial migration and seed command | Implemented locally |
| 2 · SonarQube and GitHub Actions | Workflow and Sonar configuration | Remote scan and zero-issue confirmation pending |
| 2 · Scaffolding internal review | CI and migration checks available for reviewer | Team sign-off pending |
| 3 · Models, serialization, views and exception handling | `funding` app | Implemented locally |
| 3 · Implementation internal review | Tests and API specification available for reviewer | Team sign-off pending |
| 4 · Tests and 100% coverage | Coverage gate on the funding application and seeder project package | Verified locally |
| 4 · Review and Postman demos | Collection and walkthrough | Demo prepared, team review and live presentations pending |

## Cross-check against the supplied screens and WBS

The Postman flow covers the seeded Home dashboard, My Contracts, manual and slider selection, quote, submit, My Cash Kicks, and the approved payment schedule. Pending Cash Kicks expose an estimated maturity date for the My Cash Kicks table. The screenshot rounds available credit differently. The API keeps the exact balance of USD 709545.45 after the demo submission.

Local checks passed for nineteen tests and 100% statement and branch coverage in the measured packages. A separate test against a fresh SQLite file submitted pairs of concurrent requests. Same-key retry created one Cash Kick, competing full-balance requests returned one success and one conflict, and simultaneous approvals created one 12-installment schedule.


## Workbook audit

The checklist below uses the row numbers in the workbook's `Python POC` sheet. The workbook's embedded culture slides are learning context for the team. The audit also fixed the payout slider allocation order. It now uses the largest available balances first, so smaller contracts cannot fill the 100-allocation limit before a larger eligible contract is considered.

| Workbook rows | What was checked | Remaining work |
|---|---|---|
| 7 | Design conventions, request and response contracts, and Miro design steps compared with the project. | Compare the linked internal design notes when available. |
| 8–9 | DBML, ER diagram, OpenAPI and API sequence diagram checked locally against models and routes. | DbDiagram and Swagger Editor pages opened. Interactive import was outside the local verification. |
| 10, 16, 23, 26 | Design, scaffolding, implementation, and test evidence is ready for review. | Obtain team sign-off for each internal review. |
| 11–12 | Branch and PR workflow documented. | Compare with the linked branch recording and Git guidelines when accessible. |
| 13, 17 | Django scaffolding, migrations, admin registrations, and seed contracts from the design screens verified. | Confirm business rules for provider-specific behavior if needed. |
| 14–15 | GitHub Actions and SonarQube settings are present. Local statement and branch coverage is 100 percent. | Run CI on the target repository with a SonarQube project and confirm zero issues. The linked Sonar page title refers to GitLab, while the workbook also names GitHub Actions. |
| 18–22 | Models, serializers, views, and exception handling exercised by tests and the demo flow. | Real connection and sync, credit increases, transfers, collections, and notifications need provider details or business rules. The WBS demo is through Postman. |
| 24–25 | Nineteen tests passed. Coverage applies to the `funding` and `seeder` packages, excluding tests and generated migrations. | Remote quality-gate verification remains with rows 14–15. |
| 27–28 | All 10 documented API operations exercised on a fresh local database. | Present the internal and external demos. |

### Workbook link checks

| Cells | Resource | Access and evidence |
|---|---|---|
| G2 | Growth Capital Figma | Live file unavailable in this session. Reviewed the supplied Growth Capital image export. |
| G3 | Seeder walkthrough on Loom | Link attempted. Video contents unavailable in this session. |
| G7 | DB and API notes on Google Docs | Link attempted. Document contents unavailable in this session. |
| G7 | MySQL naming article and Microsoft API design guidance | Public references opened. Seeder uses consistent lowercase snake_case, foreign keys, and resource-oriented API paths. The SQLite schema uses plural table names. |
| B8 | DbDiagram | Public tool page opened. Local DBML and ER diagram are present. |
| G8, G9, I12 | Miro design playbook | Live board unavailable through the web tool. Checked the DB and API frames supplied as screenshots. |
| B9 | Swagger Editor | Public editor page opened. Local OpenAPI JSON is present. |
| G11 | Git branching session on Loom | Link attempted. Video contents unavailable in this session. |
| G12 | Git guidelines on Google Docs | Link and heading attempted. Document contents unavailable in this session. |
| G14 | SonarQube integration on Confluence | Link attempted. Page contents unavailable in this session. |
| G15 | GitHub Actions guide on Google Docs | Link attempted. Document contents unavailable in this session. |
