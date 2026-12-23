# Odoo Library Manager

Odoo 17 module to manage a small library: books, authors, categories, members, memberships, loans, reservations, late fees, statistics and a PDF report. Includes an OWL dashboard, optional Gemini category suggestions and Open Library metadata autofill.

Built as a learning project for Odoo development (ORM, views, security, inheritance, OWL, QWeb, tests).

## Screenshots

<table>
  <tr>
    <td align="center"><strong>Apps</strong><br><img src="static/description/library_manager_apps.png" alt="Apps" width="480" height="240"></td>
    <td align="center"><strong>Dashboard</strong><br><img src="static/description/library_manager_dashboard.png" alt="Dashboard" width="480" height="240"></td>
  </tr>
  <tr>
    <td align="center"><strong>Books</strong><br><img src="static/description/library_manager_books.png" alt="Books list" width="480" height="240"></td>
    <td align="center"><strong>Book form</strong><br><img src="static/description/library_manager_books_form.png" alt="Book form" width="480" height="240"></td>
  </tr>
  <tr>
    <td align="center"><strong>Authors</strong><br><img src="static/description/library_manager_authors.png" alt="Authors" width="480" height="240"></td>
    <td align="center"><strong>Author form</strong><br><img src="static/description/library_manager_authors_form.png" alt="Author form" width="480" height="240"></td>
  </tr>
  <tr>
    <td align="center"><strong>Members</strong><br><img src="static/description/library_manager_members.png" alt="Members list" width="480" height="240"></td>
    <td align="center"><strong>Member form</strong><br><img src="static/description/library_manager_members_form.png" alt="Member form" width="480" height="240"></td>
  </tr>
  <tr>
    <td align="center"><strong>Memberships and Fines</strong><br><img src="static/description/library_manager_memberships_fines.png" alt="Memberships and Fines" width="480" height="240"></td>
    <td align="center"><strong>Calendar</strong><br><img src="static/description/library_manager_calendar.png" alt="Loan calendar" width="480" height="240"></td>
  </tr>
  <tr>
    <td align="center"><strong>Statistics</strong><br><img src="static/description/library_manager_statistics.png" alt="Statistics" width="480" height="240"></td>
    <td align="center"><strong>Settings</strong><br><img src="static/description/library_manager_configs.png" alt="Settings" width="480" height="240"></td>
  </tr>
</table>

## Features

- **Books**: ISBN/Open Library ID, metadata, cover, categories, status (`available` / `borrowed` / `lost`), kanban/tree/form views, search panels, loans/reservations smart buttons, and *Mark as Lost* / *Recover* actions.
- **Open Library autofill**: refresh book or author metadata by ISBN or Open Library ID (`OL…M`/`OL…W`). Librarians can also queue bulk refreshes; jobs run in background and log results in chatter/queue.
- **AI category suggestion**: Gemini suggests up to 3 existing categories from book data. Optional and librarian-only.
- **Authors**: photo, biography, dates, links, Open Library ID, book/page counters, author PDF report and chatter.
- **Categories**: simple tags (`Many2many` with books).
- **Members**: linked to `res.partner` via `_inherits` (DNI/NIF uses `vat`, unique among members). States: `active`, `suspended`, `cancelled`. New members default to the **Free** membership type.
  - *Suspend* / *Activate*: manual suspension/reactivation. *Activate* only works for suspended members.
  - *Cancel Membership*: marks the member as cancelled, removes the type, keeps the previous type/end date, stops future fees and queues a notice. Pending debts remain payable.
  - *Renew Membership*: only for cancelled members; restores the previous type (or *Free*), reactivates the member and queues a notice.
  - Cancelled members cannot borrow or reserve; automatic debt payments do not reactivate them.
- **Membership types and fees**: configurable monthly fee, optional sales tax, monthly loan limit, maximum ongoing loans, grace days and late-interest rate. A daily cron creates monthly fees/invoices for payable types, applies interest, suspends for unpaid overdue fees after grace, and reactivates suspended members when debts are settled (not cancelled members).
- **Loans**: sequence `LN0001`, draft/ongoing/returned/cancelled/lost workflow, due date from settings, renewals, overdue calculation and date constraints. Confirm requires an active member with a membership type and respects both the monthly and simultaneous loan limits.
- **Reservations**: FIFO queue per borrowed book (`draft → pending → available → fulfilled/cancelled`). Only active members with a membership type can reserve; first waiting member is notified on return/cancel promotion; fulfil creates/reuses the loan.
- **Late fees**: one fee per overdue loan (`MF00001`), daily amount update, cap/grace from settings, paid/unpaid control and draft invoice creation (`LMFINE`).
- **Dashboard / calendar / statistics**: OWL home dashboard with themed cards, calendar view for loan events, and SQL-report graph/pivot statistics.
- **Background music**: optional Lofi Girl YouTube live player with a mute/unmute quarter-circle corner button whose fill grows from the bottom-right corner with the volume (adjustable with the mouse wheel) and pulses gently while sound is on (halo intensity follows the volume), plus a subtle hint on the dashboard; active only while Library Manager is the current app.
- **Settings**: Gemini key/model, loan period, grace/reminder/renewal rules, and late-fee parameters.
- **Security**: `Library: Reader` (read) and `Library: Librarian` (full access).
- **Demo data**: sample authors/books/members/types/loans for testing.

## Email notifications

Daily jobs queue due-soon and overdue loan emails. Suspension/reactivation/cancellation/renewal notices are queued on the relevant member action or automatic process. Reservation notices are sent when a book becomes available or a lost book cancels the queue.

Configure an outgoing mail server and mail queue in Odoo. Notices use the admin sender; members without email are skipped (state changes still apply).

## Structure

```text
library_manager/
├── __manifest__.py
├── models/      book, author, category, member, loan, reservation, fees, settings, reports...
├── views/       form/tree/kanban/search/calendar/dashboard views and menus
├── report/      QWeb PDF
├── security/    groups and access rules
├── data/        sequences, cron jobs, mail templates, demo data
├── i18n/        es.po
├── static/src/  OWL dashboard, widgets, JS/SCSS
├── docs/        functional specification
└── tests/       TransactionCase tests
```

## Installation

Requires Odoo 17 and PostgreSQL. Add this addon to `addons_path` and install `requests` in Odoo's Python environment.

```bash
# Install / update
odoo -d YOUR_DB -u library_manager --stop-after-init

# Tests
odoo -d test_library -i library_manager --test-enable --test-tags /library_manager --stop-after-init
```

Restart Odoo after Python changes; hard-refresh the browser after JS changes.

## Enable the AI suggestion

1. Create a Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey).
2. In Odoo open **Settings > Library** and set **Gemini API Key** (optional: **Gemini Model**, default `gemini-3.5-flash-lite`).
3. Open a book and click **Suggest Categories (AI)**.

Notes: book title/author/year/description are sent to Google; only existing categories are added; librarians only; key is stored in `ir.config_parameter` and must not be committed.

## Autofill from Open Library

1. Enter an ISBN or Open Library ID on the book.
2. Click **Update data from Open Library**.

The action validates ISBNs, fetches Open Library data, updates supported fields/categories/cover when available, and logs changes in chatter. Authors can be refreshed from their form with **Autofill from Open Library**. Librarians only; no API key required.

## Notes

- Target: **Odoo 17.0**.
- License: LGPL-3.
- Keep `odoo.conf` secrets out of version control.
