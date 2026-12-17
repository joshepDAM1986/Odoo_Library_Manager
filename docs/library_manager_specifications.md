# Functional specification — Library Manager

| | |
|---|---|
| **Module** | `library_manager` |
| **Version described** | 17.0.3.12.0 |
| **Platform** | Odoo 17.0 (Community), PostgreSQL |
| **Dependencies** | `base`, `mail`, `contacts`, `account`; Python library `requests` |
| **License** | LGPL-3 |

This document describes **what the module does and which rules it follows**, not how to install it (that is in the [README](../README.md)). It reflects the behaviour of the code in the stated version: if the code and this document disagree, one of them has a bug and must be fixed.

[Appendix A](#appendix-a-code-map) maps each group of requirements to the files that implement it.

Every requirement has an identifier (`RF-…` functional, `RNF-…` non-functional; from the Spanish *requisito funcional / no funcional*) so it can be cited in commits, PRs and tests.

## Contents

1. [Objective and scope](#1-objective-and-scope)
2. [Roles and permissions](#2-roles-and-permissions)
3. [Data model](#3-data-model)
4. [Books](#4-books)
5. [Authors and categories](#5-authors-and-categories)
6. [Members and contacts](#6-members-and-contacts)
7. [Loans](#7-loans), including [reservations](#74-reservations) and [late fees](#75-late-fees)
8. [Scheduled jobs](#8-scheduled-jobs)
9. [AI category suggestion](#9-ai-category-suggestion)
10. [Home dashboard](#10-home-dashboard)
11. [Statistics](#11-statistics)
12. [PDF report](#12-pdf-report)
13. [Non-functional requirements](#13-non-functional-requirements)
14. [Known limitations](#14-known-limitations)
15. [Glossary](#15-glossary)

- [Appendix A. Code map](#appendix-a-code-map)

---

## 1. Objective and scope

Manage a small library from Odoo: catalogue of books, authors, categories, members and loans, with automatic due-soon and overdue notices, renewals and suspensions, usage statistics and a home dashboard.

**In scope**

- A catalogue with one record per book (each record is one lendable copy).
- The full loan cycle: draft, ongoing, returned, cancelled, lost.
- Members linked to Odoo contacts (`res.partner`).
- Membership types with a monthly fee, an optional sales tax, a per-type monthly loan limit, suspension for non-payment and daily late-payment interest.
- Email notices (due soon, overdue, suspension, reactivation and reservation available) and automatic suspension for late returns.
- Late fees with a configurable rate, grace days and cap, draft customer invoices and suspension tied to unpaid fees.
- Loan renewals with a configurable period and maximum.
- A per-book reservation queue (waiting list) that notifies the first member when a book is returned and blocks renewals while someone is waiting.
- A bar-free loan calendar that paints the day cell itself: blue loan start, solid orange expected end while pending, red overdue or missed deadline, green return date, purple for days with several event categories; a legend explains the palette and the side calendar uses the same colours.
- Statistics, a home dashboard and a PDF report per author.
- Optional category suggestion through the Google Gemini API.
- Autofill of book and author metadata from the Open Library public API, one record at a time or through a background queue.

**Out of scope** (not implemented)

- Several lendable copies of the same title (a `library.book` record is one copy, so each queue belongs to one book).
- A limit on simultaneous loans per member (the membership type limits loans per calendar month, not concurrent loans).
- Multi-company and record rules (`ir.rule`).
- Portal or web access for members.

## 2. Roles and permissions

There are two security groups. The **Library** menu is only visible to users who have at least the reader group.

| Group | Technical ID | Description |
|---|---|---|
| Library: Reader | `group_library_user` | Read-only. |
| Library: Librarian | `group_library_manager` | Full control. Includes the reader group, contact management (`base.group_partner_manager`) and invoicing (`account.group_account_invoice`). |

- **RF-SEG-01** The reader has read-only access to books, authors, categories, members, membership types, membership fees, loans, reservations, late fees and statistics.
- **RF-SEG-02** The librarian can read, create, modify and delete books, authors, categories, members, membership types and loans.
- **RF-SEG-03** Statistics (`library.loan.report`) are read-only for everyone, including the librarian.
- **RF-SEG-04** The administrator (`base.user_admin`) and the superuser (`base.user_root`) are librarians when the module is installed.
- **RF-SEG-05** The library fields added to the contact (memberships and their counter) are only visible to users in the reader group or higher.
- **RF-SEG-06** The *Mark as Lost*, *Recover* and *Suggest Categories (AI)* buttons on the book are only shown to librarians.
- **RF-SEG-07** The Open Library refresh queue (`library.metadata.refresh`) is read-only and only visible to librarians, and so is its menu entry *Open Library Queue*. Jobs are created by the *Queue Open Library Refresh* actions, which check on the server that the user is a librarian before creating them with elevated rights.
- **RF-SEG-08** Reservations are read-only for readers; only librarians can create, cancel or fulfil them. The *Fulfill* and *Cancel* buttons are hidden from readers.
- **RF-SEG-09** Late fees are read-only for readers; only librarians can mark them paid/unpaid or create invoices. The *Create Invoice* button additionally requires invoicing rights.
- **RF-SEG-10** Membership fees are read-only for readers; the daily job creates and updates them. Only librarians manage membership types, and creating a fee invoice additionally requires invoicing rights.

## 3. Data model

```mermaid
erDiagram
    AUTHOR ||--o{ BOOK : writes
    BOOK }o--o{ CATEGORY : classifies
    BOOK ||--o{ LOAN : "is lent in"
    MEMBER ||--o{ LOAN : requests
    BOOK ||--o{ RESERVATION : "has a queue of"
    MEMBER ||--o{ RESERVATION : reserves
    MEMBERSHIP_TYPE ||--o{ MEMBER : classifies
    MEMBER ||--o{ MEMBERSHIP_PAYMENT : "is charged"
    PARTNER ||--o{ MEMBER : "is a member as"
```

| Model | Technical name | Notes |
|---|---|---|
| Book | `library.book` | With chatter (`mail.thread`). Ordered by title. |
| Author | `library.author` | With chatter (`mail.thread`) and photo. Ordered by name; optional unique Open Library ID. |
| Category | `library.category` | Name and description; displayed as an uncoloured tag. |
| Member | `library.member` | Delegation inheritance (`_inherits`) from `res.partner`. With chatter. A membership type is required at creation; Free is the default. |
| Membership type | `library.membership.type` | Fee, optional sales tax, monthly loan limit, grace days and daily late interest. |
| Membership fee | `library.membership.payment` | One record per member and calendar month. With chatter, paid/pending state and optional invoice. |
| Loan | `library.loan` | With chatter. Ordered by loan date, newest first. |
| Reservation | `library.reservation` | With chatter. Waiting list of one book, ordered by reservation date and id (FIFO). |
| Statistics | `library.loan.report` | Read-only SQL view (`_auto = False`). |
| Refresh job | `library.metadata.refresh` | Queue of Open Library refreshes. Each job targets exactly one book or one author. Newest first. No chatter. |
| Contact | `res.partner` | Extended with the library memberships. |

Books, authors and members also store a computed *Initial* (`name_initial`): the first letter of the title or name in capitals and without accents (`A`–`Z`), or `#` for digits, symbols and non-Latin alphabets. It feeds the side filter panel of their list views.

**Referential integrity** (`ondelete='restrict'`):

- **RF-DAT-01** An author who has books cannot be deleted.
- **RF-DAT-02** A book or a member who has loans cannot be deleted. The same applies when it has reservations (also `ondelete='restrict'`).
- **RF-DAT-03** A contact who is a member cannot be deleted.
- **RF-DAT-04** Deleting a book or an author also deletes its refresh jobs (`ondelete='cascade'`).

## 4. Books

### 4.1 Data

Title (not enforced as required, so that a new book can be started from an ISBN or an Open Library ID alone; see section 4.4), ISBN, optional Open Library ID (work `OL…W` or edition `OL…M`), edition publication year, first publication year, publisher, publication place, language code, physical format, Dewey and Library of Congress classifications, pages, description, cover image (max. 1024 px, with a 128 px thumbnail), author, categories and status.

- **RF-LIB-01** The ISBN is unique across the whole catalogue.
- **RF-LIB-02** The same author cannot have two books with the same title. The rule is a database constraint, so it does not apply to books without an author or without a title.
- **RF-LIB-03** The number of pages cannot be negative.
- **RF-LIB-04** The publication year cannot be later than the current year. There is no lower limit, so ancient works can be catalogued (autofill, however, ignores years before 1000).
- **RF-LIB-05** Changes of author and status are recorded in the chatter.
- **RF-LIB-06** The book shows how many loans it has had and lets you open them.
- **RF-LIB-12** The book also shows a *Reservations* smart button with the number of active (`pending` or `available`) reservations, which opens that book's queue.

### 4.2 Statuses

```mermaid
stateDiagram-v2
    [*] --> available
    available --> borrowed: a loan is confirmed
    borrowed --> available: the loan is returned or cancelled
    available --> lost: Mark as Lost
    borrowed --> lost: Mark as Lost
    lost --> available: Recover
```

- **RF-LIB-07** A new book starts as `available`.
- **RF-LIB-08** Only an `available` book can become `borrowed`, and only a `borrowed` one can go back to `available` through a return. In the interface these two changes are always made through a loan; the book has no buttons for them.
- **RF-LIB-09** *Mark as Lost* can be applied to an available or borrowed book. If the book is already lost, it is rejected with an error.
- **RF-LIB-10** When a borrowed book is marked as lost:
  1. its ongoing loan becomes `lost`;
  2. the member who had it is suspended, with the reason noted in their chatter (see RF-SOC-07);
  3. every active reservation for the book is cancelled and each waiter with an email gets a cancellation notice (RF-RES-10);
  4. the book becomes `lost`.
- **RF-LIB-11** *Recover* only applies to lost books and leaves them `available`. It does **not** reopen the lost loan **nor** reactivate the member: the book may have been replaced with another copy, and that does not exempt the member.

### 4.3 Views

Catalogue-style kanban (cover and a coloured status label), list and form, with a side filter panel by initial letter of the title and by status (both with counters).

### 4.4 Autofill from ISBN or Open Library ID

The *Autofill from ISBN or Open Library ID* button in the book form header completes a book from the [Open Library](https://openlibrary.org/) public API. It needs no key or configuration. The Open Library ID may identify a work (`OL…W`) or an edition (`OL…M`); when both ISBN and ID are provided, it queries the ISBN first, supplements missing data from its matching Open Library record, and falls back to the supplied ID if the ISBN has no record.

- **RF-ISBN-01** Only librarians can use it: the button is hidden for readers and the server checks the group too.
- **RF-ISBN-02** ISBN lookup normalises spaces and hyphens and uppercases the value (so a lowercase `x` check digit works), then validates the ISBN-10 or ISBN-13 check digit; an ISBN-13 must start with 978 or 979. Alternatively, lookup accepts a work ID (`OL…W`) or edition ID (`OL…M`), also when it is pasted as an Open Library URL or path (for example `/works/OL123W` or `https://openlibrary.org/books/OL123M.json`), and rejects malformed IDs before calling the API.
- **RF-ISBN-03** An ISBN that already belongs to another book is rejected before calling the API, with the title of the existing book. The normalised ISBN is what gets stored.
- **RF-ISBN-04** The action refreshes every supported bibliographic field for which Open Library returns a usable value, overwriting differing local values and making no write when they match. If Open Library has no usable value for a populated local field, it keeps that value and lists the field in a chatter note.
- **RF-ISBN-05** It refreshes the title (including subtitle when available), ISBN, Open Library ID, author, edition and first publication years, publisher, publication place, language code, physical format, classification, pages, description, cover and up to three categories from the returned subjects. Existing categories are matched by normalized name; missing categories are created and linked. The selected subject set replaces the book's previous categories. The publication year is read from the edition's publish date, falling back to the first publication date; only four-digit years from 1000 up to the current year are accepted. Since a title is needed to save the book, pressing the button on an unsaved book creates it with the returned data and reopens the form. It does not alter circulation status.
- **RF-ISBN-06** An author is created only when no local author matches (see RF-ISBN-10 for the matching rules). Only the first author is used, because the model stores one.
- **RF-ISBN-07** The cover URL is the first available of medium, large and small in the response; for a work or edition ID it is the medium image of the record's first valid cover (falling back to its work). The cover is skipped when it is empty, is not an image (by `Content-Type`) or is larger than 5 MB. A cover failure never blocks the rest of the fields; the notification then warns about it and the existing cover is kept.
- **RF-ISBN-08** Timeouts (30 s), connection errors, HTTP errors and ISBNs without data are reported as clear messages, never as a traceback. For a saved book the failure is shown as a persistent warning notification and noted in the chatter together with the local values that were kept; in a queued job the same message is stored on the job, which is marked *Failed*.
- **RF-ISBN-09** A notification and chatter note list changed fields, retained local values and applicable conflicts or download errors; unchanged values are not written.
- **RF-ISBN-10** When the book response provides an author key, the module fetches that author's record and stores the key uniquely on `library.author`. Existing authors are matched by key first, then by normalized name and aliases; multiple possible matches stop autofill with an explanation rather than creating a duplicate.
- **RF-ISBN-11** The matching author's name, birth and death dates, biography, alternate names, external links and photo are refreshed when Open Library supplies usable values. Unparseable birth dates are ignored; an unavailable author record does not prevent the book metadata from being filled.
- **RF-ISBN-12** An Open Library work ID is fetched from the Works API; an edition ID is fetched from the Editions API. Edition lookup uses its parent work for author and subject data when needed. When both identifiers are present, the ISBN result is primary and the matching Open Library record supplements missing fields; a missing ISBN result falls back to the saved ID.
- **RF-ISBN-13** Open Library IDs are stored on books but are not unique: several physical copies may refer to the same work. A work or edition lookup can fill title, author, year, pages, cover and description when supplied. An edition lookup also stores its valid ISBN when available and not assigned to another local book; work IDs do not select an arbitrary ISBN from their many editions.
- **RF-ISBN-14** Librarians can select books in the list and queue a metadata refresh, including selecting all books when a full refresh is needed. Books without an ISBN or Open Library ID are skipped (the notification says how many) and books that already have a queued or processing job are not queued again. If nothing is selected, or none of the selected books is eligible, the action is rejected with an error. Refresh jobs overwrite local fields when Open Library supplies values.
- **RF-ISBN-15** Refresh jobs run in the background in batches of up to ten per minute (see section 8.4), with each job's start and result committed separately so progress remains visible. A job is *Queued*, *Processing*, *Done* or *Failed*. In queued runs the module waits one second before every request to Open Library. State, result message and estimated processing time are available to librarians under *Library > Others > Open Library Queue*. The estimate uses queue position, the next scheduled cron run and the average duration of the last 20 completed jobs (20 seconds when there is none). Jobs left in progress for more than ten minutes are requeued automatically.
- **RF-ISBN-16** Individual and queued book refreshes use the same field mapping and overwrite rules. They record changed fields, locally retained fields without a usable Open Library value, ISBN conflicts and cover-download failures in the book chatter.

The ISBN endpoint (`/api/books?bibkeys=ISBN:...&format=json&jscmd=data`) does not return the description. Work and edition records may include it. Data quality and availability depend on Open Library, a free service without an SLA.

## 5. Authors and categories

**Authors**: name (required), photo, birth and death dates, biography, alternate names, external links, optional unique Open Library ID and their books. Autofill refreshes available author details and downloads the linked Open Library photo when present. List, kanban and form views display or edit the photo. The author list has a side filter panel by initial letter. Empty optional values (Open Library ID, birth and death dates) are shown as “NA” in read-only mode by the module's field widgets.

- **RF-AUT-01** The author's name is unique.
- **RF-AUT-02** The birth date cannot be in the future.
- **RF-AUT-03** The author shows how many books they have (with direct access to the list) and the total pages written, which is recalculated whenever the pages of any of their books change.
- **RF-AUT-04** The author's PDF report is printed from the author form (see section 12).
- **RF-AUT-05** Librarians can use *Autofill from Open Library* in the author form. It uses the stored Open Library ID or searches by exact normalized name/alias, rejects missing or ambiguous matches, and refreshes the name, Open Library ID, birth and death dates, biography, alternate names, external links and author photo when available.
- **RF-AUT-06** Librarians can select authors in the list and queue background refreshes. Authors that already have a queued or processing job are not queued again. Existing author fields are overwritten when Open Library returns values, and job results appear with book refreshes under *Library > Others > Open Library Queue*.
- **RF-AUT-07** Individual and queued author refreshes share the same overwrite rules. Authors have a chatter, where each check records updated fields and existing local fields retained because Open Library had no usable value.
- **RF-AUT-08** If a refresh would rename the author to a name already used (ignoring case) by another local author, or assign an Open Library ID already held by another local author, it stops with an explanation and changes nothing.
- **RF-AUT-09** Birth and death dates are accepted as `YYYY-MM-DD`, `D Month YYYY`, `Month D, YYYY`, their abbreviated-month variants, or a bare year; dates that cannot be parsed or lie in the future are ignored. Alternate names are stored one per line and external links as `Title: URL` lines (only `http` and `https` links). The photo comes from the Open Library covers service and is kept only when it is an image of at most 5 MB.

**Categories**: name (required) and description. Many-to-many relation with books. They are managed from *Others > Categories*.

## 6. Members and contacts

### 6.1 Members

A member is a library record linked to an Odoo contact. Personal data (name, email, phone, language…) lives in the contact; the member record adds the member number, join date, status, notes and their loans.

- **RF-SOC-01** When a member is created they are automatically given a sequential number in the format `LM0001`. The number is unique and is not copied when duplicating.
- **RF-SOC-11** A member's DNI/NIF uses the inherited `res.partner.vat` Tax ID field; it is optional, but when present it must be unique among library members (case- and punctuation-insensitive). It can be entered on the contact before conversion or on the member form later.
- **RF-SOC-02** The join date defaults to the day of creation.
- **RF-SOC-03** A member is `active`, `suspended` or `cancelled`. They start as `active`. Status changes are recorded in the chatter.
- **RF-SOC-04** A suspended or cancelled member **cannot start new loans**, but a suspended member **can return** the ones they already have. A member without a membership type also cannot start new loans; having no type is no longer treated as unlimited borrowing.
- **RF-SOC-05** A suspended member is marked as “Name (Suspended)” in every dropdown and search. The label follows the user's language (for example “Suspendido” in Spanish).
- **RF-SOC-06** The librarian can suspend and reactivate by hand with the *Suspend* and *Activate* buttons. *Activate* only applies to suspended members; a cancelled member can only be returned to `active` with *Renew Membership*. When a member becomes suspended or reactivated, a corresponding notice email is queued if the member has an email address.
- **RF-SOC-07** The system automatically suspends an active member in three cases, noting the reason in their chatter and, when the member becomes suspended, queuing a suspension notice email if they have an email address:
  - they have an ongoing loan whose due date has passed (daily job, RF-CRON-04);
  - a book they had on loan is marked as lost (RF-LIB-10);
  - their membership fee is unpaid after the type's grace days (daily job, RF-CRON-15).
- **RF-SOC-08** Reactivation after an overdue loan or a lost book is **always manual**. Neither returning the book nor recovering it reactivates the member. When reactivated, the member receives a reactivation notice email if they have an email address. If a member who still has an overdue loan is reactivated, the next run of the daily job suspends them again. Suspensions caused by unpaid late fees or membership fees are reactivated automatically once those debts are settled and no other cause keeps the member suspended (RF-MUL-05, RF-SOC-18). A cancelled member is never reactivated automatically.
- **RF-SOC-09** A member can be archived (`active` field) without deleting them.
- **RF-SOC-10** The member shows how many loans they have had and lets you open them.
- **RF-SOC-12** The member list has a side filter panel by initial letter of the name and by status (both with counters).

### 6.2 Membership types and fees

A membership type defines the monthly price, the monthly loan allowance and what happens when the fee is not paid. Every new member is assigned one type, defaulting to the Free type. The type can later be cleared when a librarian cancels the membership.

| Model / field | Meaning |
|---|---|
| `library.membership.type.name`, `description`, `active` | Type name, free text and archive flag. The name is unique. |
| `monthly_fee`, `currency_id` | Amount charged every month in the company currency; 0 makes the type free. |
| `tax_id` | Optional sales tax applied to the fee and late-interest invoice lines. Empty means no tax. |
| `monthly_loan_limit` | Maximum loans per calendar month; 0 means unlimited. |
| `max_ongoing_loans` | Maximum loans the member may have ongoing at the same time; 0 means unlimited. |
| `suspension_grace_days` | Days after the fee due date before the member is suspended. |
| `late_interest_rate` | Daily percentage applied to the unpaid fee for each day late; 0 disables interest. |
| `library.membership.payment` | One fee per member and calendar month, with `name` (`MC00001`), `period_date`, `due_date`, `monthly_fee`, `grace_days`, `interest_rate`, `days_late`, `interest_amount`, `total_amount`, `state`, `payment_date`, `paid_by` and optional `invoice_id`. |
| `library.member.membership_type_id` | Required when creating a member and defaulted to Free. It may be empty after cancellation. The member also shows the type's monthly and ongoing limits, the loans of the current month, the ongoing loan count, the next due date and the unpaid fee count and amount. |
| `library.member.membership_end_date` | Date on which the librarian cancelled the membership. Read-only and kept as history. |
| `library.member.membership_previous_type_id` | Type kept when the membership was cancelled so it can be restored on renewal. Read-only and cleared after renewal. |

- **RF-SOC-13** Membership types can be created, edited and archived in *Others > Membership Types*. Monthly fee, monthly loan limit, maximum ongoing loans, grace days and daily interest cannot be negative; the daily interest cannot exceed 100%. The optional tax must be a sales tax. The type form shows how many members use it.
- **RF-SOC-14** A member is linked to at most one membership type. Members without a type, or with a free type, are not charged.
- **RF-SOC-15** A daily job creates one fee per month for every active member with a payable type. The period is the first day of the calendar month and the due date its last day. The type's fee, grace days and interest rate are copied as a snapshot, so later type changes do not alter existing fees. A SQL constraint allows only one fee per member and period. When a fee is created, a renewal notice email is queued if the member has an email address.
- **RF-SOC-16** The job creates a draft customer invoice for the fee with a single line for the monthly amount and the `LMMEMB` income account, using the company's first sales journal. The line carries the type's optional sales tax, which is also applied to the late-interest line. If it cannot create the invoice (for example, no journal or no invoicing rights), the fee is kept and the error is logged; invoicing rights are required to create it manually.
- **RF-SOC-17** While a fee is pending, the job updates the last counted day daily. Interest is `monthly_fee × daily_rate / 100 × days_late`, where days late are counted from the due date, and the total is the fee plus the interest. Draft invoices are updated with the current interest; posted or paid invoices are not modified.
- **RF-SOC-18** When the invoice of a fee is registered as paid (`paid` or `in_payment`), the fee becomes paid and records the date and user. The member is reactivated if they are `suspended`, the suspension was due to the membership fee and they have no other overdue fee or late fee, no overdue loan and no manual suspension; a `cancelled` member is left as-is.
- **RF-SOC-19** If a pending fee is overdue by more than its grace days, the job suspends the member with the reason `membership` and notes the period and due date in the chatter; the ordinary suspension notice email is queued when the member has an email address.
- **RF-SOC-20** A membership type with a monthly loan limit rejects the confirmation of a new loan when the member already has that many ongoing, returned or lost loans dated in the current calendar month. Draft and cancelled loans do not count, and the limit resets on the first day of each month. A member without a type cannot confirm loans; a type whose limit is 0 means unlimited.
- **RF-SOC-21** The member form has a *Cancel Membership* button, visible only for librarians and only when the member has a type and is not already cancelled. After confirmation it sets the status to `cancelled`, clears any suspension reason, saves the type in `membership_previous_type_id`, clears the type, stores the cancellation date in `membership_end_date`, posts a note in the chatter and queues a cancellation notice email if the member has an email address. Pending fees and their invoices are kept so the member can still pay outstanding debts, but a cancelled member cannot borrow or reserve books.
- **RF-SOC-22** When a membership fee is created by the job, a renewal notice email is queued with the period, type, monthly fee and due date if the member has an email address. The notice is sent once per fee, even if the job runs again.
- **RF-SOC-23** Every new member must have a membership type. The default type is *Free*, available in every database with a monthly fee of 0, no tax or late interest, and a monthly loan limit of 1. This type does not generate fees or invoices. A librarian may later cancel the membership, marking the member `cancelled`, leaving the type empty and stopping future fees.
- **RF-SOC-24** The member form has a *Renew Membership* button, visible only for librarians and only for `cancelled` members. After confirmation it returns the member to `active`, restores `membership_previous_type_id` (or *Free* when there is no previous type), clears `membership_end_date` and the saved previous type, posts a note in the chatter and queues a re-subscription notice email if the member has an email address. Pending fees remain payable and new monthly fees are generated from the next daily job.
- **RF-SOC-25** A membership type with a maximum number of ongoing loans rejects the confirmation of a new loan when the member already has that many `ongoing` loans. Only ongoing loans count, regardless of their loan date; drafts, returned, cancelled and lost loans do not count. Returning or cancelling an ongoing loan frees a slot immediately. A type whose maximum is 0 means unlimited, and a member without a type cannot confirm loans. This limit is checked alongside the monthly limit and also applies to loans fulfilled from reservations.

### 6.3 Contacts

- **RF-CON-01** A contact who is a member shows a smart button and a *Library* tab listing their memberships. Both are hidden for contacts without any membership.
- **RF-CON-02** From the contact list or form, *Action > Create library member* turns the selected contacts into members **without duplicating the contact**.
- **RF-CON-03** That action skips contacts who are already members, even if the member is archived. If all the selected contacts already were, it is rejected with an error.
- **RF-CON-04** If a single member is created its form is opened; if several are created, the list is opened.

## 7. Loans

### 7.1 Data

Reference, book, member, loan date, due date, return date, status, days overdue, renewal count and the timestamps of the reminder and overdue notices.

- **RF-PRE-01** Every loan gets an automatic, read-only reference in the format `LN0001`.
- **RF-PRE-02** The loan date defaults to today; the due date, to today + the configured loan period (14 days by default, see section 8.4).
- **RF-PRE-03** The due date cannot be earlier than the loan date (the same day is allowed).
- **RF-PRE-04** The return date cannot be earlier than the loan date (the same day is allowed).
- **RF-PRE-05** When choosing a book in the form, only `available` books are offered.
- **RF-PRE-06** Book, member and loan date can only be edited in draft. The due date can be edited in draft and while ongoing. These restrictions are applied by the form (read-only fields); the server does not reject a direct write to those fields.
- **RF-PRE-07** Changes of book, member, return date and status are recorded in the chatter.

### 7.2 Statuses and transitions

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> ongoing: Confirm
    draft --> cancelled: Cancel
    ongoing --> ongoing: Renew
    ongoing --> returned: Return
    ongoing --> cancelled: Cancel
    ongoing --> lost: the book is marked as lost
    returned --> [*]
    cancelled --> [*]
    lost --> [*]
```

| Action | Starting status | Conditions | Effect |
|---|---|---|---|
| **Confirm** | `draft` | The member is `active` with a membership type, the book `available`, and neither the monthly nor the ongoing loan limit reached. | Book → `borrowed`; loan → `ongoing`. |
| **Return** | `ongoing` | — | Book → `available`; loan → `returned`; return date = today; the first `pending` reservation (if any) is notified and becomes `available` (section 7.4). |
| **Renew** | `ongoing` | The member is `active`, the loan has not reached the maximum number of renewals and nobody is waiting for the book. | Due date extended by the configured period; `renewal_count` + 1; both email notices re-armed; chatter message. |
| **Cancel** | `draft` or `ongoing` | — | If it was ongoing and the book is still `borrowed`, the book → `available` and the first pending reservation is notified (section 7.4). Loan → `cancelled`. |
| *(automatic)* | `ongoing` | The book is marked as lost. | Loan → `lost`; member suspended. |

- **RF-PRE-08** Any action launched from a status where it is not allowed is rejected with an error message, without changing anything.
- **RF-PRE-09** `returned`, `cancelled` and `lost` are final statuses. In particular, a `lost` loan cannot be returned or cancelled: it stays as a record of who had the book.
- **RF-PRE-10** Only draft loans can be deleted. The rest are history.
- **RF-PRE-11** If you try to confirm a draft for a suspended or cancelled member, or for a member without a membership type, the form warns you beforehand and the confirmation is rejected.
- **RF-PRE-14** *Renew* extends the due date by the configured renewal period (7 days by default, section 8.4). If the loan is already late, the period is counted from today, not from the old due date.
- **RF-PRE-15** A loan can be renewed at most the configured number of times (2 by default). The member must be `active` and have a membership type; a suspended or cancelled member cannot renew. Each renewal is logged in the chatter.
- **RF-PRE-16** Renewing clears both notice timestamps because the due date changes, so the due-soon reminder and the overdue notice can be sent again for the new deadline.
- **RF-PRE-18** *Renew* is rejected while the book has any `pending` or `available` reservation (section 7.4). The guard runs before the due date is extended, so a rejected renewal changes nothing.
- **RF-PRE-17** The *Calendar* action/menu (a child of the *Loans* dropdown) opens a read-only calendar built from `library.loan.event`, a SQL view with one row per relevant date: `loan_date` (start), `due_date` (expected end, only while pending or when it was missed) and `return_date` (return, only when it exists). There is no `date_stop` and every event is a FullCalendar **background** event, so no bars and no chips are drawn: the day cell itself is coloured. Colour encodes the event type (blue start, solid orange pending end (flagged by `is_hatched`), red missed end, green return, grey cancelled/lost). A due date is omitted once the book is returned on or before the deadline, so the only green marker is the return date itself (`Devolución`); a late return keeps the due date in red as evidence of the delay and adds the green return date. When a date holds events of different categories the cell is painted purple (*multiple events*) instead of choosing a priority. A legend above the calendar maps each colour to its meaning. The calendar opens in month view; clicking a coloured day opens a dialog listing that day's events (status and *book (member)* label); the whole event row is a button that opens the original loan. A computed `event_status` field supplies the displayed status: *Loan start*, *Expected end*, *Overdue*, *Return date* (`Devolución`) and *Cancelled / lost*. The custom `js_class` controller also passes `dayCellClass` to the side `DatePicker`, tinting every event day with the same palette. The old bar calendar of `library.loan` is kept inactive and the *Loans* action no longer offers it.

### 7.3 Overdue

A loan is **overdue** when it is `ongoing` and its due date is **before** today. The due date itself does not yet count as late. “Overdue” is not a status: it is derived from the date. The same calculation is used by the calendar for a loan returned after its deadline (`return_date > due_date`), where it paints the due date in red; a return on or before the deadline leaves no due-date marker.

- **RF-PRE-12** Days overdue are calculated as follows and are never negative:

  | Status | Days overdue |
  |---|---|
  | `ongoing` | today − due date |
  | `returned` | return date − due date |
  | any other | 0 |

- **RF-PRE-13** The form shows a warning on overdue loans and an alert on lost ones. The list highlights overdue loans and offers one filter per status (*Draft*, *Ongoing*, *Returned*, *Cancelled*, *Lost*) plus *Overdue*.

### 7.4 Reservations

Each `library.book` record has its own waiting list (`library.reservation`), because one record is one lendable copy. The queue is ordered by reservation date and then by id, so the oldest reservation is first.

```mermaid
stateDiagram-v2
    [*] --> pending: librarian creates it
    pending --> available: the book is returned (first in queue)
    pending --> cancelled: Cancel
    available --> fulfilled: Fulfill (creates the loan)
    available --> cancelled: Cancel
    fulfilled --> [*]
    cancelled --> [*]
```

| Field | Meaning |
|---|---|
| `book_id`, `member_id` | Book and member waiting, both required and protected from deletion. |
| `reservation_date` | When the reservation was created; defaults to now and is read-only. |
| `state` | `pending`, `available`, `fulfilled` or `cancelled`. |
| `notified_at` | When the *available* notice was queued; prevents duplicate notices for the same reservation. |
| `loan_id` | Loan created (or reused) when the reservation is fulfilled. |
| `reservation_label`, `queue_position` | Computed *book (member)* label and 1-based position in the active queue (0 outside it). On an unsaved form the position is also computed, counting the new reservation as the last one. |
| `waiting_count`, `expected_available_date` | Computed preview shown as soon as the book is chosen: people already waiting for that book (excluding this reservation) and estimated return date (the latest ongoing loan's due date, or today when the book is available; false for a lost book). |

- **RF-RES-01** Only librarians create reservations; readers see them read-only. A new reservation starts as `draft` and only becomes `pending` when the librarian presses *Confirm Reservation*. Only `active` members with a membership type, and a member cannot have two active reservations for the same book. The same member may wait for different books.
- **RF-RES-02** Active states are `pending` and `available`. Both occupy a queue position and block renewals; `draft`, `fulfilled` and `cancelled` are outside the queue and do not block renewals.
- **RF-RES-03** Whenever the book becomes available (loan return, loan cancellation) or the reservation at the head of the queue is cancelled, only the first `pending` reservation of that book is notified by email and moves to `available`; the rest stay `pending` and keep their order. If the first reservation is already `available`, no second notice is queued. A cancellation while the book is borrowed does not notify anybody: the notice waits for the return.
- **RF-RES-04** The notice uses the `mail_template_library_reservation_available` template, is sent as the admin user (never *OdooBot*), and is queued with `force_send=False`: Odoo's *Mail: Email Queue Manager* delivers it. If the member has no email, the state still changes but no mail is queued.
- **RF-RES-05** Returning a book does **not** create a loan automatically: it only notifies the first member. When the librarian presses *Fulfill*, the module creates the loan for the reserved book and member (loan date = today, due date from the configured loan period), confirms it with the standard loan flow (active member, book `available` → `borrowed`, automatic reference) and sets the reservation to `fulfilled` with `loan_id` linked. If an ongoing loan for that book and member already exists, it is reused instead of creating another one. Fulfilling a non-`available` reservation is rejected.
- **RF-RES-06** *Cancel* is allowed only from `pending` or `available`; cancelling frees the renewal block and moves later reservations up in the queue. If the book is available, the new head is notified and becomes `available` immediately (RF-RES-03).
- **RF-RES-07** Changes of book, member and state are recorded in the chatter; the book's *Reservations* smart button and the *Reservations* menu (under *Loans*) open the list with book/member/status filters and grouping.
- **RF-RES-08** No new cron is needed: the notice is queued synchronously in the return action.
- **RF-RES-09** The *Confirm Reservation* button appears next to *Cancel Reservation* for `pending` reservations. Odoo saves the form before running the button method, so the button replaces the default save icon and logs the confirmation in the chatter. It is rejected outside `pending`.
- **RF-RES-10** Marking a book as lost cancels all its `pending` and `available` reservations and queues one notice per waiter with an email address (`mail_template_library_reservation_lost`, admin sender, `force_send=False`); the reason is logged in each reservation's chatter. A lost book cannot be reserved afterwards. Recovering the book does not restore the cancelled reservations.
- **RF-RES-11** Before saving a reservation, selecting a book shows how many other people are waiting and the estimated availability date, taken from the due date of that book's ongoing loan (or today if it is already available). These are computed read-only fields, so they refresh whenever the book changes. The date uses the `library_na_date` widget, so a lost book (no estimated date) displays `NA` instead of a blank cell.
- **RF-RES-12** An inherited view of `mail.view_mail_tree` adds a **To** column (`email_to`) to Settings > Technical > Emails, so the recipient address is visible without opening each message.
- **RF-RES-13** A reservation can only be created for a book that is currently on loan: `_check_book_has_ongoing_loan` requires an ongoing `library.loan` for that book, and the form restricts the *Book* selector to `borrowed` books. A returned/available book must be borrowed instead, and a lost book cannot be reserved (RF-RES-10). Draft or returned loans do not qualify. State transitions of an existing reservation are unaffected.
- **RF-RES-14** The member who currently holds the ongoing loan cannot reserve that same book (`_check_member_is_not_the_borrower`); they can renew it instead while nobody else is waiting (RF-PRE). Another member may join the queue.
- **RF-RES-15** Only draft reservations can be deleted (`@api.ondelete`), mirroring draft loans (RF-PRE-10). Once confirmed, a reservation stays in the history and must be cancelled instead, so the FIFO queue is updated and the next waiter can be notified. Confirming rechecks that the book still has an ongoing loan and that the member is not its borrower.

### 7.5 Late fees

One `library.late.fee` record per loan, numbered `MF00001`, visible in the *Late Fees* tab, before the *Loans* dropdown, and through smart buttons on the member and the loan.

| Field | Meaning |
|---|---|
| `loan_id`, `book_id`, `member_id`, `due_date` | Source loan and copied context; the loan is protected from deletion. |
| `end_date`, `grace_days` | Last counted day and grace snapshot used to compute `days_late`. |
| `rate_per_day`, `max_amount`, `currency_id` | Settings snapshot and company currency. |
| `days_late`, `amount` | Stored computed values: `max(end_date − due_date − grace_days, 0) × rate_per_day`, capped by `max_amount` when positive. |
| `state`, `payment_date`, `paid_by` | `unpaid → paid`, with the date and user recorded when marked paid. |
| `invoice_id`, `invoice_state` | Optional draft customer invoice and its payment status. |

- **RF-MUL-01** A daily cron creates a fee for every ongoing loan past its due date and updates the `end_date` of unpaid fees to today. It never creates two fees for the same loan (SQL unique constraint) and does nothing when the rate is 0. Returned loans that were already late get one historical fee on the first run, using the real return date.
- **RF-MUL-02** The rate, grace days and maximum amount are read from settings when the fee is created and stored on it, so later setting changes do not modify existing fees.
- **RF-MUL-03** Returning, cancelling or marking the book as lost freezes `end_date`; the daily cron does not change fees whose loan has ended. A paid fee is never modified either.
- **RF-MUL-04** Librarians use *Mark as Paid* and *Mark as Unpaid*; the status, payment date and paying user are tracked. Paying a fee that is already paid, or resetting one that is unpaid, is rejected. Once the fee's invoice has a registered payment (`partial`, `in_payment` or `paid`), the fee cannot be reset to unpaid.
- **RF-MUL-05** An unpaid fee keeps the member suspended after the book is returned. Once every fee is paid, the member is reactivated only if they are `suspended`, have no other overdue loan and their suspension was not manual; a cancelled member stays cancelled. The suspension reason (`overdue`, `late_fee`, `membership` or `manual`) is stored on the member and shown in the form while suspended.
- **RF-MUL-06** *Create Invoice* creates one draft `out_invoice` for the member with a single line (`days_late × rate_per_day`) and reuses it on later presses. It is only available for paid fees (an unpaid fee is rejected), uses the company's first sales journal and the module's `LMFINE` income account (created on demand if the XML record was not loaded), requires invoicing rights, and never posts or registers a payment. `contacts` and `account` are module dependencies.
- **RF-MUL-07** Readers have read-only access to late fees and do not see the payment/invoice buttons.
- **RF-MUL-08** Late fees cannot be deleted: `unlink` is rejected and the list view hides the delete action, so fees remain as payment history.

## 8. Scheduled jobs

Six independent scheduled jobs (five daily and one every minute), active from installation and with no limit on executions (`numbercall = -1`).

- **RF-CRON-13** All four module notices (overdue, due soon, suspension and reactivation) set `email_from` on their `mail.template` to the admin user's email address (`base.user_admin`), so they never appear as sent by *OdooBot* even though the daily jobs run as the superuser. Actual delivery is still handled by Odoo's standard *Mail: Email Queue Manager*.
- **RF-CRON-14** A fifth daily job, *Library: Update late fees*, creates and updates fees without sending email. It runs as the superuser and `numbercall = -1` keeps it active indefinitely.
- **RF-CRON-15** A sixth daily job, *Library: Update membership fees*, creates the current month's membership fee, its draft invoice and its renewal notice email, updates pending interest and draft invoices, and suspends members whose fee is past the type's grace days. It also marks paid fees and reactivates members when the invoice is paid. It runs as the superuser and `numbercall = -1` keeps it active indefinitely.

### 8.1 Overdue email notice

- **RF-CRON-01** Once a day, one email is queued for each overdue loan that has not been notified yet and whose member has an email address.
- **RF-CRON-02** Each loan is notified **only once**: when the email is queued, the date and time of the notice are stored. Loans of members without an email are skipped without being marked, so they will be notified if an address is added later.
- **RF-CRON-03** Changing the due date clears the notice mark: if the loan becomes overdue again, it is notified again.
- The email uses the *Library: Overdue loan notice* template (book, reference and due date), written in English and rendered in the member's language. It is queued; actual delivery depends on the outgoing mail server configured in Odoo.

### 8.2 Due soon reminder

- **RF-CRON-10** Once a day, one reminder is queued for each ongoing loan whose due date is exactly the configured number of days ahead (3 by default, section 8.4) and whose member has an email address.
- **RF-CRON-11** Each loan is reminded **only once**: when the reminder is queued, its timestamp is stored. Members without an email are skipped without being marked, so they can be reminded later if an address is added.
- **RF-CRON-12** Changing the due date clears the reminder timestamp. Setting the reminder period to 0 sends it on the due date itself; the overdue notice starts the following day.
- The email uses the *Library: Loan due soon notice* template (book, reference and due date), translated through the member's language like the other notices.

### 8.3 Suspension for lateness

- **RF-CRON-04** Once a day, every active member with at least one loan overdue by more than the configured grace period is suspended, **whether or not they have an email**, and the loan, the book and the due date that caused it are noted in their chatter. If the suspension is applied, the membership suspension notice email is queued when the member has an email address.
- **RF-CRON-05** A member who is already suspended is not processed again and does not receive duplicate messages or duplicate suspension emails from that job.
- **RF-CRON-06** The grace period delays **only the suspension**, not the overdue email of section 8.1, which is queued from the due date. The suspension email is queued at the time the member becomes suspended.

### 8.4 Settings screen

*Settings > Library* groups the module options. They are stored in `ir.config_parameter` under the existing `library_manager.*` keys, so installations upgrading from previous versions keep their values.

| Setting | Parameter | Default | Effect |
|---|---|---|---|
| Gemini API Key | `library_manager.gemini_api_key` | — | Enables the AI category suggestion (section 9). |
| Gemini Model | `library_manager.gemini_model` | `gemini-3.5-flash-lite` | Model used by the AI suggestion. |
| Default Loan Period | `library_manager.loan_days` | 14 | Due date of new loans. |
| Grace Period Before Suspension | `library_manager.grace_days` | 0 | Days after the due date before the suspension job acts. |
| Due Soon Reminder | `library_manager.reminder_days` | 3 | Days before the due date when the reminder is queued; 0 sends it on the due date. |
| Renewal Period | `library_manager.renewal_days` | 7 | Days added to the due date by each renewal. |
| Maximum Renewals | `library_manager.max_renewals` | 2 | Renewals allowed per loan; 0 disables the button's effect. |
| Late Fee per Day | `library_manager.late_fee_per_day` | 1.00 | Amount per late day, in company currency; 0 disables fee generation. |
| Late Fee Grace Days | `library_manager.late_fee_grace_days` | 0 | Days after the due date before the fee starts. Independent from suspension grace. |
| Maximum Late Fee per Loan | `library_manager.late_fee_max_amount` | 0 | Cap per loan; 0 means no limit. |

- **RF-SET-01** The loan and renewal periods must be at least 1 day; the grace period, the reminder period, the maximum renewals, the late fee per day, the late fee cap and the late fee grace period cannot be negative. Any other value is rejected when saving.
- **RF-SET-02** Changing the loan period affects only loans created afterwards; existing loans keep their due date. Renewal settings are read when *Renew* is pressed.
- **RF-SET-03** If a parameter is manually edited to something that is not a valid integer, the module falls back to the default (14 days of loan, 0 days of grace, 3 days for the reminder, 7 days per renewal, 2 renewals) instead of failing.
- **RF-SET-04** The Settings app is restricted to administrators; the values are global parameters, not per company.

### 8.5 Open Library refresh queue

- **RF-CRON-07** Every minute the job *Library: Refresh Open Library metadata queue* first requeues the jobs that have been *Processing* for more than ten minutes (or have no start time), then processes up to ten *Queued* jobs in order of creation.
- **RF-CRON-08** Each job is claimed (*Processing*) and committed before its Open Library requests start, runs as the superuser in the language of the user who requested it, and is committed again as *Done* (with the result message) or *Failed* (with the error message). A failing job does not stop the rest of the batch.
- **RF-CRON-09** A job runs the same autofill as the form button (`action_fill_from_isbn` for a book, `action_fill_from_openlibrary` for an author), so the overwrite and chatter rules are identical (RF-ISBN-16, RF-AUT-07).

## 9. AI category suggestion

Optional feature. The *Suggest Categories (AI)* button on the book asks the Google Gemini API to choose categories from the title, author, year and description.

### 9.1 Configuration

Configured in *Settings > Library* (see section 8.3) and stored as system parameters (*Settings > Technical > System Parameters*):

| Key | Required | Default value |
|---|---|---|
| `library_manager.gemini_api_key` | Yes | — |
| `library_manager.gemini_model` | No | `gemini-3.5-flash-lite` |

### 9.2 Behaviour

- **RF-IA-01** Only librarians can use the feature. It is checked on the server in addition to hiding the button, so a reader cannot invoke it through RPC either.
- **RF-IA-02** Without a configured key, the action stops with a message pointing to *Settings > Library*. The rest of the module is unaffected.
- **RF-IA-03** The model name must start with `gemini-` and contain only letters, numbers, `-`, `_` and `.`. Any other value is rejected before calling the API.
- **RF-IA-04** If no category exists, the action stops and asks you to create some first.
- **RF-IA-05** The model can only choose among **already existing** categories. Names it returns that match none are discarded. The comparison ignores case and surrounding whitespace.
- **RF-IA-06** At most **3** categories are added, and only the first three names returned by the model are considered. They are **added** to those the book already had: none is ever removed.
- **RF-IA-07** The result is reported with a notification: a success one with the added categories, or a warning if no suggestion matches.
- **RF-IA-08** All failures are shown as understandable messages, never as a traceback:

  | Situation | Message to the user |
  |---|---|
  | No response within 30 s | Timed out; try again. |
  | Network error | Could not connect; check the server's connection. |
  | HTTP 400 | Gemini rejected the request. |
  | HTTP 401 / 403 | Authentication or permission error; check the key. |
  | HTTP 404 | Model not found or not available for the key. |
  | HTTP 429 | Quota or rate limit exceeded. |
  | Other HTTP | Generic error with the code. |
  | Empty response, no candidates, or not a JSON list of strings | Invalid category response. |

### 9.3 Security and privacy

- **RNF-IA-01** The key is sent in the `x-goog-api-key` header, never in the URL, and is not written to the logs.
- **RNF-IA-02** Only the title, author, year and description of the book, plus the list of category names, are sent to Google. No member or loan data is sent.

## 10. Home dashboard

First tab of the menu (*Home*). An editorial-style OWL dashboard with a book-shelf hero, grouped counters and shortcuts. The hero includes a *Discover a book* carousel that shows a random selection of up to 12 available books (cover, title and author) with previous/next arrows, a slide animation in the direction of travel and a link to open the book form; it advances automatically every 6 seconds (pausing while hovered or focused) and, on reaching the last book, loads another random batch with books not currently shown; it shows a fallback cover when the image is missing and a message when no book is available. Book and author kanban views emphasize their cover/photo, while forms share a warm, theme-aware visual treatment. Sections are stacked, and each one lays its cards out in a responsive row (one row per section on desktop, two columns on tablet and mobile), keeping the original editorial look. The dashboard shows these counters:

| Section | Cards |
|---|---|
| Books | Available books, Borrowed books, Lost books |
| Members | Active members, Suspended members |
| Loans | Draft loans, Ongoing loans, Overdue loans, Returned loans, Cancelled loans |
| Reservations | Draft reservations, Pending reservations, Available reservations, Fulfilled reservations, Cancelled reservations |
| Late Fees | Unpaid late fees, Paid late fees |

- **RF-PAN-01** Each card shows the number of records that meet its filter, and clicking it opens the matching list with that same filter applied.
- **RF-PAN-02** The dashboard header keeps only theme selection and refresh; record creation is done from each model's regular views.
- **RF-PAN-03** The dashboard header lets the user switch between four themes (*Editorial*, the default; *Ocean*, *Desert* and *Forest*). The selected theme is saved in the browser (`localStorage`, key `library_manager.theme`), applied to `document.body` as `o_library_theme_<id>` so library views keep the same look, and restored automatically whenever the backend is loaded.
- **RF-PAN-04** Reservation and late-fee counters are grouped by `state` in the same batched read used for the other sections; the card labels and the *Reservations* / *Late Fees* section titles are translatable.
- **RF-PAN-05** The *Discover a book* carousel loads a random selection of up to 12 available books on each load, advances automatically every 6 seconds (pausing while the panel is hovered or focused), and when it reaches the last book it loads another random batch made of books not currently shown; it keeps the index inside the list when moving with the arrows, marks a book whose cover fails to load so a placeholder is shown instead, and clicking the cover, the title button or the *Open book* button opens that book's form in a dialog.

## 11. Statistics

*Statistics* menu, on the read-only model `library.loan.report`.

| Submenu | Report | Initial view |
|---|---|---|
| Popularity | Most Borrowed Books | Lines: loans per month and book |
| Popularity | Most Read Authors | Lines: loans per month and author |
| Popularity | Most Active Readers | Lines: loans per month and member |
| Activity | Loans per Month | Lines: loans per month |
| Activity | Loans by Status | Pie chart by status |
| Activity | Loan Analysis | Pivot table: books × months |

- **RF-EST-01** Only `ongoing`, `returned` and `lost` loans count. Drafts and cancelled loans do not appear in any statistic. Because the report starts from the catalogue, every book without counted loans still appears as one row with 0 loans and no loan data: it adds nothing to the counts but is visible in lists and groupings.
- **RF-EST-02** Available measures: number of loans, number of overdue loans and average days late. The days late of a loan are the larger of 0 and (return date, or today when there is none) − due date; lost loans and rows without a loan carry no value, so they do not enter that average.
- **RF-EST-03** The three popularity reports open with the **Top 5** filter active and offer Top 5 / 10 / 20 filters to change the displayed ranking. Empty months are not filled with a synthetic *None* series, so a Top N chart shows exactly N entities.
- **RF-EST-04** Ranking positions are calculated over the full history and without ties: with the same number of loans, the order is by identifier. They are not recalculated when other filters (for example, a date range) are applied.
- **RF-EST-05** All reports can be filtered by *Ongoing*, *Returned* and *Overdue*, and grouped by book, author, member, month and status. There is no filter for lost loans; they can be seen by grouping by status.

## 12. PDF report

- **RF-INF-01** From an author's form, *Print PDF* generates a QWeb report with the author's name, birth date and biography (when present), a table of their books (title, ISBN, year, pages and status) and the totals of books and pages.

## 13. Non-functional requirements

- **RNF-01 Compatibility.** Odoo 17.0. View syntax is that of this version (`<tree>`, `invisible="…"` without `attrs`); operation on other versions is not guaranteed.
- **RNF-02 Language.** Source texts are in English and translatable. A Spanish translation is included (`i18n/es.po`).
- **RNF-03 Testing.** The module includes automated tests (`TransactionCase`) covering books, name initials, members, contacts, loans (including due-soon notices, renewals and the old calendar removal), loan calendar events (one row per date, early returns dropping the due marker, late returns keeping it red, distinct colours for pending/overdue/return), reservations (FIFO order, return/cancellation/lost-book notices, confirm button, form preview, loan creation on fulfil, renewal block and reader permissions), late fees (creation, grace/cap/rate, freezing on return/cancel, paid status, invoices, suspension and smart buttons), membership types and monthly fees (validation, per-type monthly limits, fee generation, daily interest, suspension, reactivation, invoices and optional sales taxes, unsubscribe, manual re-subscription and renewal notices), status side panels with counters on loans, reservations and late fees, settings, statistics, the Gemini integration and the Open Library ISBN lookup (both external APIs mocked). They do **not** yet cover authors beyond the print button, lookups by work or edition ID and the other Open Library helpers (category creation from subjects, author matching by key or alias, author autofill and photo/date parsing), the refresh queue, the OWL dashboard or the PDF layout (see Appendix A). Every behaviour change must come with its tests, and the suite must finish with `0 failed, 0 error(s)`.
- **RNF-04 Migrations.** The migration scripts were removed and the module has no `migrations/` directory, so versions 17.0.2.21.0 and later (the current one is 17.0.3.12.0) ship none either. Version 17.0.3.12.0 adds `max_ongoing_loans`; it needs no data migration because the default 0 means unlimited. Future data changes between versions should go in `migrations/<version>/` scripts. History of the removed scripts, which ends at 17.0.2.20.0: Version 17.0.2.1.0 moves the ongoing loans of books that were already marked as lost to `lost`. Version 17.0.2.2.0 adds the settings screen; it needs no data migration because it reuses the existing parameter keys. Version 17.0.2.3.0 adds ISBN autofill; version 17.0.2.4.0 adds the author key; version 17.0.2.5.0 adds author-form autofill; version 17.0.2.6.0 adapts book lookup to ISBN or Open Library ID; version 17.0.2.7.0 adds background bulk refreshes; version 17.0.2.8.0 adds member DNI/NIF uniqueness; version 17.0.2.9.0 adds ISBN autofill from an edition ID; version 17.0.2.10.0 fills empty DNI values on existing demo members; version 17.0.2.11.0 adds ISBN retrieval from an edition ID; version 17.0.2.12.0 adds overwrite rules and chatter logs; version 17.0.2.13.0 combines ISBN and Open Library ID lookup; version 17.0.2.14.0 creates missing library categories for Open Library subjects during autofill; version 17.0.2.15.0 removes category colors; version 17.0.2.16.0 adds estimated processing times to refresh jobs; version 17.0.2.17.0 adds author photos from Open Library and a kanban view; version 17.0.2.18.0 imports additional author and edition metadata; version 17.0.2.19.0 commits refresh progress per job and requeues stale jobs; version 17.0.2.20.0 refreshes the dashboard and catalogue visual style.
- **RNF-05 Demo data.** 46 authors and 67 books from the supplied Open Library export (Open Library IDs for all, ISBNs where available) and 54 demo members, all using `@example.com` email addresses so test notices cannot reach real mailboxes. Three demo membership types (*Básica*, *Estándar* and *Premium*) with different interest rates and no tax by default are assigned randomly to the demo members. `data/library_loan_demo.xml` adds 270 coherent loans dated 2026-01-01 to 2026-11-26 (198 returned, 54 cancelled, 18 ongoing, 9 overdue) covering every book and member, with book states derived from each book's latest loan and notice marks filled so cron does not queue demo emails. Loaded only in databases created with demo data.
- **RNF-06 Secrets.** Neither the Gemini key nor `odoo.conf` is stored in the repository.
- **RNF-07 Performance.** Counters (loans per book and per member, books per author, memberships per contact) are computed with one grouped query per batch, not one query per record.
- **RNF-08 External services.** Every request to Open Library or Gemini uses the `requests` library with a 30-second timeout, and every failure becomes a message for the user instead of a traceback. Queued Open Library refreshes add a one-second pause before each request.

## 14. Known limitations

Current behaviours worth knowing about. They are not requirements: they are open points that a future version may change.

1. **A draft loan does not reserve the book.** Several draft loans can exist for the same book; only the first one to be confirmed will succeed and the rest will fail on confirmation. To wait for a book, use an explicit *Reservation*; the loan is created when the librarian presses *Fulfill*, not when the book returns (RF-RES-05).
2. **A contact can end up with more than one member record.** The *Create library member* action prevents it, but there is no database constraint that stops it by other means.
3. **“Today” is not the same everywhere.** The home dashboard computes overdue loans with the browser's date, the server with the user's time zone and the statistics with the database date. Near midnight they can differ by a day.
4. **Reactivation depends on the cause.** A suspension for an overdue loan or a lost book only ends when a librarian presses *Activate*; suspensions for unpaid late fees or membership fees are reactivated automatically when the invoices are paid, if no other cause remains. The grace period only delays when the suspension starts.
5. **Loan email notices are marked when queued**, not when delivered. If the mail server fails afterwards, the due-soon and overdue notices are not retried by the module; changing the due date is what re-arms them. Suspension and reactivation notice emails are also queued at the time of the status change but are not tracked with a per-member timestamp; if a member changes status again later, a new notice may be queued.
6. **No record rules or multi-company.** All users with access see all records.
7. **ISBN uniqueness is textual.** Two books can coexist with the same ISBN written with and without hyphens; the autofill normalises the ISBN of the book being edited and only compares normalised values.
8. **Book autofill depends on Open Library.** Its metadata can be incomplete or differ from the printed edition (for example the publication year); descriptions may be missing.
9. **Some loan rules live only in the form.** The read-only fields of RF-PRE-06 and the `available` books offered by RF-PRE-05 are interface rules: a user with write access can still change those fields through RPC or an import. Confirming a loan does validate the member and the book.
10. **Refreshes overwrite manual edits.** Autofill and queued refreshes replace any local value for which Open Library returns data, and replace the book's categories with up to three Open Library subjects. The chatter note lists which fields changed, not their previous values.
11. **The refresh queue is slow on purpose.** Ten jobs per minute and a pause before each request mean that refreshing a large catalogue takes a long time; the estimated time is only approximate.
12. **Reminders only match the exact target day.** The due-soon job looks for loans due exactly the configured number of days ahead. If the daily job is disabled or misses that day, the reminder is not sent later; it can only be re-armed by changing the due date.

Planned lines of evolution (see the README *Roadmap*): temporary suspensions, record rules and multi-company, and more translations.

## 15. Glossary

| Term | Meaning |
|---|---|
| **Member** | A person registered in the library (`library.member`), linked to a contact. |
| **Contact** | An Odoo `res.partner` record holding the personal data. |
| **Ongoing loan** | A loan that has been confirmed and not yet returned (`ongoing`). |
| **Overdue** | An ongoing loan whose due date is before today. |
| **Suspended** | A member who cannot start new loans. Overdue-loan and lost-book suspensions require a librarian; fee suspensions end automatically when the debt is settled. |
| **Membership type** | A reusable definition (`library.membership.type`) of the monthly fee, optional sales tax, monthly loan limit, grace days and late interest. |
| **Membership fee** | A monthly charge (`library.membership.payment`) for one member, with its optional invoice and accumulated interest. |
| **Chatter** | The history of messages and changes that Odoo shows on a record's form. |
| **Scheduled job** | A periodic automatic action in Odoo (`ir.cron`). |
| **Open Library ID** | Identifier of a work (`OL…W`), an edition (`OL…M`) or an author (`OL…A`) in Open Library. |
| **Refresh job** | A queued request (`library.metadata.refresh`) to refresh one book or author from Open Library in the background. |
| **Initial** | First letter of a title or name (`A`–`Z`, or `#`), used by the side filter panel. |
| **Reservation** | A waiting-list entry (`library.reservation`) for one book and one member. |

---

## Appendix A. Code map

Where each group of requirements lives, so a change can start from the right files. Paths are relative to the module root. Method names are the real ones in the code.

| Area (IDs) | Business logic | Views / data | Tests |
|---|---|---|---|
| **Security** (`RF-SEG`) | `security/library_security.xml` (groups, default users), `security/ir.model.access.csv` (access rights). Group checks in `models/res_partner.py` (field `groups=`) and `models/book.py` (`action_suggest_categories`, `_check_isbn_access`) and `models/author.py` (`action_fill_from_openlibrary`, `action_queue_openlibrary_refresh`). The queue model only has a read-only librarian line in the access file; reservations have a read-only reader line and a full librarian line. | `groups=` attributes in `views/*.xml`; *Reservations* and *Open Library Queue* menus in `views/library_menus.xml` | `tests/test_ai.py`, `tests/test_isbn.py`, `tests/test_reservation.py` (reader vs librarian) |
| **Data integrity** (`RF-DAT`) | `ondelete='restrict'` on `author_id` (`models/book.py`), `book_id` and `member_id` (`models/loan.py` and `models/reservation.py`), `partner_id` (`models/member.py`), and `ondelete='cascade'` on `book_id` and `author_id` (`models/metadata_refresh.py`) | — | per model |
| **Books** (`RF-LIB`) | `models/book.py`: `_sql_constraints` (ISBN, title + author), `_check_publication_year`, `action_borrow`, `action_return`, `action_mark_lost` (cancels and notifies the waiting queue), `action_recover`, `action_view_loans`, `action_view_reservations`, `_compute_loan_count`, `_compute_reservation_count`, `_compute_name_initial` (helper in `models/name_initial.py`) | `views/library_book_views.xml` (kanban, list, form, reservations smart button and side panel) | `tests/test_book.py`, `tests/test_name_initial.py`, `tests/test_reservation.py` |
| **Authors and categories** (`RF-AUT`) | `models/author.py`: Open Library search/fetch (`_search_open_library_author_key`, `_fetch_open_library_author`, `_fetch_open_library_author_photo`, `_openlibrary_date`), `_apply_openlibrary_data`, `action_fill_from_openlibrary`, `_sql_constraints`, `_check_birth_date`, `_compute_book_count`, `_compute_total_pages`, `action_view_author_books`, `action_print_report`. Categories: `models/category.py` | `views/library_author_views.xml` (including chatter), `views/library_category_views.xml` | `tests/test_author.py` (print button only) |
| **Members** (`RF-SOC`) | `models/member.py`: `create` (assigns the number), `models/res_partner.py` (unique inherited VAT check), `_compute_display_name`, `_has_active_membership`, `action_suspend` (with reason), `_send_suspension_email`, `action_activate`, `_send_activation_email`, `_send_membership_cancelled_email`, `action_cancel_membership`, `_send_membership_resubscribed_email`, `action_renew_membership`, `action_view_loans`, `_compute_late_fee_counts`, `_compute_monthly_loan_count`, `_compute_membership_payments`, `action_view_membership_payments`, `_sql_constraints` (unique number). Automatic suspension: `models/loan.py::_suspend_member`, `models/book.py::action_mark_lost` and `models/membership_payment.py::_suspend_unpaid_members` | `views/library_member_views.xml`, `data/library_sequence.xml`, `data/library_mail_template.xml` (suspension, reactivation, cancellation, re-subscription and renewal notices) | `tests/test_member.py`, `tests/test_loan.py`, `tests/test_membership.py` |
| **Membership types and fees** (`RF-SOC-13`–`RF-SOC-25`) | `models/membership_type.py`: type fields (including the optional sales tax), value constraints and member counter; `models/membership_payment.py`: monthly generation, renewal notice email, daily interest, invoice creation/update, paid detection, reactivation and suspension; `models/loan.py::_check_monthly_loan_limit` and `::_check_ongoing_loan_limit`; monthly and ongoing loan counters in `models/member.py` | `views/library_membership_type_views.xml`, `views/library_membership_payment_views.xml`, *Membership Fees* menu, *Membership Types* under *Others*, membership page and smart button in the member form, `data/library_membership_sequence.xml`, `data/library_membership_account.xml`, `data/library_membership_cron.xml` | `tests/test_membership.py` |
| **Contacts** (`RF-CON`) | `models/res_partner.py`: `_compute_library_member_count`, `action_view_library_member`, `action_create_library_member` | `views/library_partner_views.xml` (smart button, *Library* tab, server action) | `tests/test_partner.py` |
| **Loans** (`RF-PRE`) | `models/loan.py`: `_compute_days_overdue`, `_compute_calendar_display_name`, `_check_dates`, `_unlink_only_draft`, `create` (assigns the reference), `write` (clears both notice marks), `action_confirm`, `action_renew` (rejects renewals with waiting reservations), `action_return` (notifies the first reservation), `action_cancel` (also releases the book and notifies) | `views/library_loan_view.xml` (form, list and state search panel; the old bar calendar is inactive), `data/library_loan_sequence.xml` | `tests/test_loan.py`, `tests/test_reservation.py`, `tests/test_state_search_panel.py` |
| **Reservations** (`RF-RES`) | `models/reservation.py`: FIFO `_order`, `_compute_reservation_label`, `_compute_queue_position`, member and duplicate constraints, `_notify_first_for_book`, `action_confirm`, `action_make_available`, `_send_available_email`, `action_fulfill` (creates/reuses the loan through `loan.action_confirm`), `action_cancel` (promotes and notifies the next reservation when the book is available), `_cancel_waiting_for_lost_book`, `_compute_waiting_count`, `_compute_expected_available_date`, lost-book, ongoing-loan, non-borrower and draft-only-delete constraints; book smart button in `models/book.py`; return and renewal hooks in `models/loan.py` | `views/library_reservation_views.xml` (tree, form, search with state panel and action), *Reservations* menu in `views/library_menus.xml`, `security/ir.model.access.csv`, `data/library_mail_template.xml` (available and lost-book notices) | `tests/test_reservation.py`, `tests/test_state_search_panel.py` |
| **Late fees** (`RF-MUL`) | `models/late_fee.py`: settings snapshots and amount computation, cron creation/update, finalization hooks, paid/unpaid actions, member reactivation and draft invoice creation; hooks in `models/loan.py` and `models/book.py`; suspension reason in `models/member.py`; security group gains invoicing rights | `views/library_late_fee_views.xml` (state search panel included), `views/library_late_fee_account.xml` account, `data/library_late_fee_sequence.xml`, `data/library_late_fee_cron.xml`, smart buttons in loan and member forms, *Late Fees* menu, invoice button | `tests/test_late_fee.py`, `tests/test_loan.py`, `tests/test_state_search_panel.py` |

| **Loan calendar events** (`RF-PRE-17`) | `models/loan_event.py`: SQL view with one row per `loan_date`, `due_date` and `return_date`; `_compute_event_label`, `_compute_color_index`, `_compute_is_hatched`, `action_open_loan`; read-only ACLs | `views/library_loan_event_view.xml` (calendar with `js_class="library_loan_event_calendar"`, list, form, search and action), `static/src/views/loan_event_calendar/` (custom controller, background-cell renderers and day-event dialog), `static/src/scss/library_loan_calendar.scss`, `static/src/dashboard/dashboard.js` (loan counters and filtered-list shortcuts) | `tests/test_loan_event.py` |
| **Scheduled jobs** (`RF-CRON`) | `models/loan.py`: `_cron_send_due_soon_emails`, `_cron_send_overdue_emails`, `_cron_suspend_overdue_members`, `_suspend_member`; suspension/reactivation notice emails in `models/member.py::_send_suspension_email`, `_send_activation_email`; queue job in `models/metadata_refresh.py::_cron_process_pending`; membership job in `models/membership_payment.py::_cron_process_membership_payments` | `data/library_cron.xml` (the three daily jobs, `numbercall = -1`), `data/library_late_fee_cron.xml` (late fee job), `data/library_membership_cron.xml` (membership fee job), `data/library_mail_template.xml` (due-soon, overdue, suspension, reactivation and reservation notices), `data/library_metadata_refresh_cron.xml` (queue job, every minute) | `tests/test_loan.py` (daily jobs only), `tests/test_membership.py` |
| **Settings** (`RF-SET`) | `models/res_config_settings.py` (`config_parameter` fields and constraints), `models/loan.py` (`_get_int_setting`, `_default_due_date`, reminder in `_cron_send_due_soon_emails`, renewal period/maximum in `action_renew`, grace in `_cron_suspend_overdue_members`), `models/late_fee.py` (fee settings) | `views/res_config_settings_views.xml` | `tests/test_settings.py` (defaults, persistence, validation and invalid values), `tests/test_loan.py` (reminder and renewal behaviour), `tests/test_late_fee.py` (rate, cap and grace) |
| **AI suggestion** (`RF-IA`) | `models/book.py::action_suggest_categories` (key and model lookup, prompt, HTTP call, error handling and matching all live in this one method) | Button in `views/library_book_views.xml` | `tests/test_ai.py` |
| **Book autofill** (`RF-ISBN`) | `models/book.py`: `_normalize_isbn`, `_normalize_openlibrary_book_key`, `_is_valid_isbn`, `_extract_publication_year`, `_check_isbn_access`, `_get_or_create_author`, `_fetch_open_library_data`, `_fetch_open_library_record`, `_prepare_openlibrary_key_data`, `_fetch_cover_image`, `_merge_openlibrary_book_data`, `_prepare_isbn_values`, `_openlibrary_changed_values`, `_openlibrary_local_fields_without_source`, `_post_openlibrary_refresh_note`, `_openlibrary_lookup_failure`, `action_fill_from_isbn`; author API helpers and unique key in `models/author.py` | Button and Open Library ID field and chatter in `views/library_book_views.xml`; author identifier in `views/library_author_views.xml` | `tests/test_isbn.py` (ISBN lookup only) |
| **Bulk Open Library refresh** (`RF-ISBN-14/15`, `RF-AUT-06`) | `models/metadata_refresh.py` (queue model, `_cron_process_pending`, `_process_refresh_job`, `_compute_estimated_at`), `models/book.py::action_queue_openlibrary_refresh`, `models/author.py::action_queue_openlibrary_refresh` | List buttons in book/author views; queue view and cron in `views/library_metadata_refresh_views.xml`, `data/library_metadata_refresh_cron.xml` | none (not covered) |
| **Dashboard** (`RF-PAN`) | `static/src/dashboard/dashboard.js` (five card sections, batched counters, permission checks, theme selection), `static/src/js/library_theme_service.js` (theme registry, persistence and body class) | `static/src/dashboard/dashboard.xml` (stacked sections with a responsive card row), `dashboard.scss`, `static/src/scss/library_theme.scss`, `views/library_dashboard_views.xml` | none (JavaScript is not covered) |
| **Empty-value display** (`RF-AUT`, `RF-RES-11`) | `static/src/fields/na_field.js` (widgets `library_na_char`, `library_na_integer`, `library_na_text`, `library_na_date`) | `static/src/fields/na_field.xml`; used in `views/library_author_views.xml` and `views/library_reservation_views.xml` | none (JavaScript is not covered) |
| **Emails recipient column** (`RF-RES-12`) | `views/mail_views.xml` | `data/library_mail_template.xml` (notices whose recipient is shown) | — |
| **Statistics** (`RF-EST`) | `models/loan_report.py`: `_query` (the SQL view, including the rankings) and `init` | `views/library_report_views.xml`, `views/library_menus.xml` | `tests/test_report.py` |
| **PDF report** (`RF-INF`) | `models/author.py::action_print_report` | `report/library_author_report.xml` | — |
| **Non-functional** (`RNF`) | Translations: `i18n/es.po`. Counters: `_read_group` in `models/book.py`, `author.py`, `member.py` and `res_partner.py` | Demo data: `data/library_author_demo.xml`, `library_book_demo.xml`, `library_member_demo.xml`, `library_loan_demo.xml` | all |

### Changes that touch several places

- **A new loan status** (as `lost` was): the `Selection` in `models/loan.py`; the status lists inside the SQL of `models/loan_report.py` (the `IN ('ongoing', 'returned', 'lost')` appears in **three** places, and `loan_state` has its own `Selection`); badge, alert and filter in `views/library_loan_view.xml`; a migration if existing data must change; tests; `i18n/es.po`; this document.
- **A new waiting-list model**: define the FIFO `_order` and state selection in `models/reservation.py`, register it in `models/__init__.py`, add ACLs in `security/ir.model.access.csv`, add tree/form/search/action in `views/library_reservation_views.xml` and load it in `__manifest__.py` before `views/library_menus.xml`, hook the state changes into the relevant loan/book actions, add the notice to `data/library_mail_template.xml` with the explicit admin `email_from` and `force_send=False`, then update `i18n/es.po`, this document and the tests.
- **A new setting**: a field with `config_parameter` in `models/res_config_settings.py`, a `<setting>` element in `views/res_config_settings_views.xml`, the read in the place it applies (fall back to the default, as `models/loan.py::_get_int_setting` does), a test in `tests/test_settings.py`, `i18n/es.po` and this document.
- **A new user-visible text**: add it in English in the code and add its translation to `i18n/es.po`. Keys that already exist in other Odoo modules can collide in the dashboard's JavaScript, so dashboard cards use a dedicated string per section (for example *Pending reservations* or *Unpaid late fees*). Make sure the entry carries both the `#. odoo-javascript` comment and a `code:` occurrence (for example `code:addons/library_manager/static/src/dashboard/dashboard.js:0`); without them Odoo treats the entry as a model/selection translation and the web client never loads it, so the text stays in English.
- **A new external API call**: keep the request in the model, set a timeout, catch `requests.exceptions.Timeout` and `RequestException`, turn HTTP and parsing errors into `UserError`, and test every branch with `unittest.mock.patch` (see `tests/test_ai.py` and `tests/test_isbn.py`).
- **A new field filled by Open Library**: map it in `models/book.py::_prepare_isbn_values`, add its label to `_openlibrary_field_labels`, add it to the local values in `_openlibrary_local_fields_without_source` and to the unsaved-book `create_values` in `action_fill_from_isbn`; then add tests, `i18n/es.po` and this document. Author fields follow the same path in `models/author.py::_apply_openlibrary_data`.
- **A new field on the member**: avoid labels equal to those of `res.partner` (Odoo warns about duplicated labels because of the `_inherits`; “Contact” and “Notes” had to be renamed for that reason).

### Pitfalls already hit

- **A cron without `numbercall = -1` runs only once** in Odoo 17 and then deactivates itself.
- **Tests must not compare translated text.** Once `es.po` exists, the test user may see Spanish; compare states or types of exception instead.
- **`display_name` is translated**, so its compute declares `@api.depends_context('lang')`; without it, the cache mixes languages.
- **Tests that simulate Gemini failures mute the module logger** (`mute_logger`) to keep the log clean.
- **Queue jobs commit on their own cursor** (`models/metadata_refresh.py::_process_refresh_job`), so a `TransactionCase` cannot roll their effects back.
- **A member suspended by a late loan is suspended again the next day** if a librarian reactivates them before the book is returned; this is intended (RF-SOC-08).
