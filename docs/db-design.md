# Seeder database design

The diagram shows the application tables in SQLite and the Django user they reference. Django also manages authentication, admin, and session tables. The DBML includes the Simple JWT outstanding-token and blacklist tables used by logout. The ER diagram below focuses on funding relationships.

## From user story to schema

**Seeder user story.** A customer checks available credit, selects contracts and payout amounts, reviews a quote, and submits a Cash Kick. After staff approval, the customer can see the payment schedule.

| Design step | How it applies to Seeder |
|---|---|
| 1. Break down the system | Account owns contracts, customer selects funding amounts, staff reviews the submission, and approval creates installments. |
| 2. Identify nouns | User, funding account, contract, Cash Kick, allocation, and payment. Reviewer is a staff role on a Django user. |
| 3. Identify properties | Account has a credit limit, term and fee rate. Contract has a reference and financeable amount. Cash Kick has a name, status and quoted amounts. Allocation has a payout amount. Payment has a due date, amount and status. |
| 4. Split or combine objects | Login identity belongs to `auth_user`. Funding terms belong to `accounts`. Each installment is stored in its own row. The quote preview is computed, and the submitted amounts are saved on the Cash Kick. |
| 5. Map entities to columns and keys | Each application table has an `id` primary key. Columns such as `account_id` and `cash_kick_id` link each row to its parent. |
| 6. Create the entities | Django models define the application entities. The initial funding migration creates their SQLite tables. |
| 7. Identify relationships | A user may have one account. An account can own multiple contracts and Cash Kicks. A Cash Kick can have multiple payments. Contracts and Cash Kicks have a many-to-many relationship. |
| 8. Draw the relationships | The ER diagram below shows which links are required and which collections can be empty. For example, an under-review Cash Kick has zero payments. |
| 9. Create a join table | `cash_kick_contracts` stores one row per Cash Kick and contract pair, including the allocated payout. The composite unique constraint prevents duplicate links for the same pair. |

At the database level, a Cash Kick can reference zero or more allocation rows. On the normal submission path, the API requires at least one allocation and writes the Cash Kick and its allocations in one transaction.

```mermaid
erDiagram
    auth_user ||--o| accounts : "may own"
    accounts ||--o{ contracts : "owns"
    accounts ||--o{ cash_kicks : "submits"
    cash_kicks ||--o{ cash_kick_contracts : "has allocations"
    contracts ||--o{ cash_kick_contracts : "funds allocations"
    cash_kicks ||--o{ payments : "has installments"

    auth_user {
        integer id PK
        varchar username UK
    }
    accounts {
        bigint id PK
        integer user_id FK, UK
        decimal credit_limit
        smallint term_months
        decimal fee_rate
    }
    contracts {
        bigint id PK
        bigint account_id FK
        varchar reference
        varchar name
        varchar payment_frequency
        decimal payment_amount
        decimal financeable_amount
    }
    cash_kicks {
        bigint id PK
        bigint account_id FK
        varchar name
        varchar status
        smallint term_months
        decimal fee_rate
        decimal payout_amount
        decimal payback_amount
        decimal fee_amount
        datetime created_at
        datetime reviewed_at
        uuid request_key
        varchar request_fingerprint
    }
    cash_kick_contracts {
        bigint id PK
        bigint cash_kick_id FK
        bigint contract_id FK
        decimal payout_amount
    }
    payments {
        bigint id PK
        bigint cash_kick_id FK
        smallint installment_number
        date due_date
        decimal amount
        varchar status
    }
```

| Table | Unique combination | What it enforces |
|---|---|---|
| `contracts` | `account_id + reference` | A contract reference appears once per account. |
| `cash_kicks` | `account_id + request_key` | Retrying a submission with the same UUID can return the existing record. |
| `cash_kick_contracts` | `cash_kick_id + contract_id` | A contract gets one allocation per Cash Kick. |
| `payments` | `cash_kick_id + installment_number` | Each installment appears once per Cash Kick. |

**Demo explanation.** A Cash Kick can be funded by several contracts. The join table records the payout allocated to each contract, leaving its unused balance available for another request. The Cash Kick stores its agreed fee and payback. Approval creates installments from that payback amount.

[Schema with sample records](schema-with-records.dbml) · [DbDiagram import file](schema.dbml) · [Django models](../funding/models.py) · [API flow](api-design.md)
