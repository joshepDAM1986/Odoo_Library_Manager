# Odoo Library Manager

Odoo 17 module to manage a small library: books, authors, categories, members and loans, with an OWL home dashboard, a PDF report, an optional AI category suggestion and book metadata autofill from Open Library.

Built as a learning project to practise Odoo development (ORM, views, security, inheritance, OWL, QWeb and testing).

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

- **Books**: title, ISBN, optional Open Library work/edition ID, publication year and first publication year, publisher, publication place, language, physical format, Dewey / Library of Congress classification, pages, author, categories, cover image and status (available / borrowed / lost).
  - Editorial-style kanban view with cover-led cards and a colour status label, plus refined list and form views.
  - Side filter panel (initial letter of the title and status, with counters) to browse large catalogs. Authors and members have a similar panel by initial letter (members also by status), and loans, reservations and late fees have a status panel with counters.
  - *Mark as Lost* / *Recover* buttons with validation, loans smart button and chatter tracking. Borrow / Return are done through loans.
- **AI category suggestion**: a button asks the Google Gemini API to pick up to three **existing** categories from the book title, author, year and description (see [Enable the AI suggestion](#enable-the-ai-suggestion)).
- **Book autofill (Open Library)**: enter an ISBN or an Open Library ID (`OL…M` edition or `OL…W` work), then use **Autofill from ISBN or Open Library ID** in the book form's top header. It refreshes supported book fields and author metadata whenever Open Library has usable data. Librarians can queue a refresh for selected books from the list view.
- **Authors**: photo, biography, birth and death dates, alternate names, external links, Open Library ID, book counter (smart button), total pages written, an **Autofill from Open Library** button and a **Print PDF** button for the author sheet. List and kanban views show author photos when available; autofill downloads the photo by Open Library ID and keeps manually added photos when Open Library has none. The author form includes chatter for refresh history, and librarians can queue refreshes for selected authors from the list view.
- **Categories**: plain tags, many-to-many with books.
- **Members**: each member is linked to a contact (`res.partner`) through delegation inheritance (`_inherits`), so the member's **DNI/NIF is the contact's Tax ID (`vat`)** and is unique among library members. Demo members include fictitious DNI values with valid check letters. An existing contact can be turned into a member from the contact list/form (*Action > Create library member*) without duplicating it; enter the DNI/NIF on the contact first or on the member form afterwards. New members must have a membership type, with **Free** selected by default; the librarian can choose a paid type or cancel the membership later. The form also provides status (active / suspended / cancelled) with Suspend / Activate buttons, a **Cancel Membership** button that marks the member as *Cancelled*, removes the membership type and queues a cancellation notice email, and a **Renew Membership** button that restores the previous type (or *Free*), returns the member to *Active* and queues a renewal notice email. *Activate* only applies to suspended members, so paying an old debt cannot reactivate a cancelled member. The form also provides archiving, loans and membership-fee smart buttons, and suspended members shown as *(Suspended)* in every dropdown. When a member is suspended (manually or automatically), reactivated or unsubscribed, a notice email is queued if the member has an email address.
- **Membership types and monthly fees**: configurable types with a monthly fee, an optional sales tax, a monthly loan limit, suspension grace days, a daily late-interest rate and a description, managed in *Others > Membership Types*. The **Free** type is available in every database with no monthly fee and a limit of one loan per month. A daily job creates one fee (`MC00001`) per active member with a paid type and calendar month, due at the end of the month, and a draft customer invoice with the `LMMEMB` income account; when the fee is created, a renewal notice email is queued for the member. Unpaid fees accumulate daily interest. After the type's grace days the member is suspended for non-payment; when the invoice is paid the fee is marked paid and the member is reactivated automatically unless another cause keeps them suspended. *Membership Fees* (shown as *Membresía* in Spanish) is its own top-bar tab right after *Members*, and the member form has a *Membership* page and a smart button showing the unpaid amount.
- **Contacts (`res.partner`) extended** with `_inherit` and an XPath view inheritance: smart button and *Library* tab showing the contact's memberships.
- **Loans**: automatic reference (`LN0001`), book, member, loan / due / return dates (due date defaults to the configured loan period, 14 days by default) and status (draft / ongoing / returned / cancelled / lost).
  - *Confirm* checks that the member is active and still has a membership type, that the monthly loan limit of that type has not been reached, and borrows the book. A cancelled member or a member without a membership type cannot borrow. The limit counts ongoing, returned and lost loans dated in the current calendar month; drafts and cancelled loans do not count, and 0 means unlimited.
  - *Return* gives the book back and stores the return date.
  - *Cancel* releases the book if the loan was ongoing.
  - *Lost*: marking a book as lost closes its ongoing loan as `lost` (final state, kept as history of who had it). The book cannot then be returned or cancelled through that loan.
  - *Renew* button for ongoing loans: extends the due date by the configured renewal period, up to a configurable maximum, logs the change in the chatter and re-arms both email notices.
  - Date constraints: the due date and the return date cannot be earlier than the loan date (the same date is allowed).
  - Only draft loans can be deleted (`@api.ondelete`); the rest are history.
  - Computed *days overdue*, overdue warning in the form, and filters for each status plus *Overdue* in the list.
  - A daily scheduled job queues one overdue email per loan for members with an email address. Another daily job queues a *due soon* reminder a configurable number of days before the deadline. Changing the due date re-arms both notices.
  - Another daily job **suspends members with an overdue loan** (even without an email), and marking a book as lost suspends the member who had it. The reason is logged in the member's chatter, and a suspension notice email is queued when the member has an email address (manual suspensions also send this notice). A suspended member cannot borrow but can still return books.
  - **Reactivation after an overdue loan or a lost book is manual** (*Activate* button): recovering a book does not reactivate the member, since a replacement copy does not forgive the member. When a member is reactivated, a notice email is queued if they have an email address. If a member is reactivated while still holding an overdue loan, the next run suspends them again. Suspensions caused by unpaid late fees or membership fees are reactivated automatically once those debts are settled, provided no other cause keeps the member suspended.
- **Reservations (waiting list)**: a FIFO queue per book (`draft → pending → available → fulfilled`, or `cancelled`) with the position shown in the list and form. Only librarians can create them, for active members with a membership type, and only for a book that is currently on loan (the form only offers `borrowed` books; a returned, available or lost book cannot be reserved); a member cannot wait twice for the same book, and the member who currently has the book on loan cannot reserve it (they can renew it while nobody is waiting). New reservations start as `draft` and may be deleted until *Confirm Reservation* moves them to `pending`; once confirmed they stay in the history and cannot be deleted (cancel one instead). Returning a book notifies only the first `pending` reservation by email and marks it `available`; the same promotion happens when a loan is cancelled or the reservation at the head of the queue is cancelled while the book is available. *Fulfill Reservation* then creates the loan automatically for that member with the configured loan period, borrows the book and marks the reservation `fulfilled` (an ongoing loan already created by hand is reused instead). *Confirm Reservation* saves a new reservation without using Odoo's default save icon. The form shows, as soon as the book is chosen, how many people are waiting and the estimated date it will be back (the ongoing loan's due date, or today if it is already available; `NA` when the book is lost). Marking the book as lost cancels every waiting reservation and emails everyone affected; lost books cannot be reserved. While any reservation for that book is `pending` or `available`, the loan cannot be renewed. The book form has a *Reservations* smart button, and the *Reservations* menu lives under *Loans*.
- **Late fees**: one fee per loan, with reference `MF00001`, automatically created and updated by a daily cron while the loan is overdue. The amount is `days late × rate per day`, with a configurable grace period and an optional cap. The settings used at creation time are stored on the fee, so later changes to settings do not alter existing fees. Returning, cancelling or losing the book freezes the count; a paid fee is never modified. *Mark as Paid* / *Mark as Unpaid* buttons control the `unpaid → paid` status and record the date and user. An unpaid fee keeps the member suspended after the book is returned; paying all fees reactivates the member unless there is still an overdue loan or a manual suspension. *Create Invoice* generates a draft customer invoice using the configured sales journal and the `LMFINE` income account, with `days late × rate per day` as a single line. `contacts` and `account` are declared dependencies, so installing the module installs invoicing automatically.
- **PDF report** (QWeb): author sheet with their books.
- **Loan calendar**: the *Calendar* item under the *Loans* dropdown opens a calendar with no bars or chips: the relevant days are painted directly in the day cell. **Loan start** is blue, **expected end** is solid orange while it is still pending, and **overdue** deadlines are red. When a book comes back, only its **return date** is marked in green (*Devolución*): if it was returned on time the due date disappears, and if it was returned late the due date stays red as evidence of the delay. Cancelled or lost loans use grey. When a date has events of different categories (for example a start and a due date) the whole cell turns **purple** to signal several events, instead of applying a priority. A legend above the calendar identifies every colour. Clicking a coloured day opens a dialog listing its events with their status; clicking an event row opens the original loan. The small calendar on the right tints every day with events with the same palette.
- **Home dashboard** (OWL client action, with SCSS): counters for books, members, loans, reservations (including draft and cancelled) and late fees (unpaid and paid). The hero includes a *Discover a book* carousel of available books (cover, title and author) with previous/next arrows, a slide animation and a link to open the book form. It picks a random selection of up to 12 available books on each load and advances automatically every 6 seconds, pausing while the carousel is hovered or focused; when it reaches the last book it loads another random batch with books not currently shown. Sections are stacked and each one lays its cards out in a responsive row (one row per section on desktop, two columns on tablet and mobile), keeping the original editorial look. Each card opens the matching list, already filtered. Four user-selectable themes (*Editorial*, *Ocean*, *Desert*, *Forest*) can be switched with buttons in the dashboard header; the choice is remembered in the browser and reapplied on the next backend load, affecting the dashboard and library views.
- **Statistics** (read-only SQL-view model `library.loan.report`, graph and pivot views): loans per month, most borrowed books, most read authors, most active readers, loans by status and a pivot analysis. Popularity reports default to the top 5 and offer Top 5 / 10 / 20 filters.
- **Menus** as top-bar tabs: Home, Books, Authors, Members, *Membership* (membership fees), *Late Fees*, a *Loans* dropdown (*Loans*, *Calendar* and *Reservations*), Statistics and an Others dropdown (Categories and, for librarians, Membership Types and Open Library Queue).
- **Settings screen** (*Settings > Library*): Gemini API key and model, default loan period, days of grace before suspending, days ahead for the due-soon reminder, renewal period and maximum renewals, late fee per day, late fee grace days and maximum late fee per loan. The key and model keep the same system-parameter names, so existing installations need no migration.
- **Security**: two groups, *Library: Reader* (read only) and *Library: Librarian* (full access, includes contact management and invoicing).
- **Demo data**: 46 authors and 67 books from the supplied Open Library export (all with Open Library IDs; ISBNs where available), plus 54 demo members, all with `@example.com` email addresses so test notices never reach real mailboxes, three demo membership types (*Básica*, *Estándar* and *Premium*) with different interest rates randomly assigned to the demo members, and 270 demo loans dated 1 January–26 November 2026 (198 returned, 54 cancelled, 18 ongoing, 9 of them overdue) covering every book and member so the statistics have data. It is only loaded in databases created with demo data.

## Email notifications

### Overdue loans

Odoo checks overdue loans once a day. When an ongoing loan has passed its due date (the day after the deadline), it queues one email for the member, provided the member has an email address. The email does not wait for the grace period: the grace period only delays the automatic suspension (*Settings > Library*). A loan remains in the `ongoing` state; overdue is determined from its due date. The notification timestamp is stored on the loan so the daily job does not send duplicates (it is reset if the due date changes). The scheduled action is defined with `numbercall = -1`; without it Odoo 17 would run it once and then deactivate it. The email template is written in English and rendered in the member's language, so it can be translated like the rest of the module.

### Due soon reminder

A second daily job queues a reminder for ongoing loans whose due date falls exactly the configured number of days ahead (*Settings > Library*, default 3 days). Each loan gets one reminder; changing the due date re-arms it. Members without an email are skipped and can be reminded later if an address is added. Setting the period to 0 sends the reminder on the due date itself, before the late notice starts the next day.

### Membership suspension and reactivation

When a member is suspended, either manually with the *Suspend* button or automatically (because of an overdue loan after the grace period, because a borrowed book was marked as lost, or because the monthly membership fee is unpaid after the type's grace days), Odoo queues a suspension notice email if the member has an email address. When a member is reactivated with the *Activate* button, or automatically when a late fee or membership fee invoice is paid, Odoo queues a reactivation notice email if the member has an email address. The status change itself still happens even when the member has no email.

A librarian can cancel a membership with the *Cancel Membership* button. It sets the member status to *Cancelled*, clears the membership type and stores the membership end date, so the daily job stops generating new fees, and queues a cancellation notice email. Pending fees and their invoices are kept. A cancelled member cannot borrow or join a waiting list, and no automatic payment or late-fee reactivation returns them to *Active*: only *Renew Membership* does.

### Reservations

When a loan is returned, Odoo queues one email for the first pending reservation of that book and marks it `available`. The remaining reservations stay `pending`. The notice does not send if the member has no email address, but the reservation still becomes `available`. There is no cron for this notice: it is queued at the moment of the return.

Configure an outgoing mail server in Odoo (Settings > Technical > Outgoing Mail Servers) and make sure the mail queue is running. Overdue notices for loans without a member email are skipped and can be sent later if an address is added. Suspension and reactivation notices are only sent at the time of the status change, so members without an email address are not notified by email. All nine notices (due soon, overdue, suspension, reactivation, membership cancelled, membership renewed with a new fee, membership re-subscribed with the Renew Membership button, reservation available and reservation cancelled when a book is lost) use the admin user's email address as sender, so they never appear as sent by *OdooBot* even though the daily jobs run as the superuser. The *Emails* list (Settings > Technical > Emails) has an extra **To** column showing the recipient address, so you can check or resend messages without opening each one.

## Structure

```
library_manager/
├── __manifest__.py
├── models/        author, book, category, member, membership_type, membership_payment, loan, late_fee, reservation, res_partner, loan_report (SQL view), metadata_refresh (Open Library queue), name_initial (helper), res_config_settings
├── views/         views (incl. kanban, loan calendar, reservations and res.partner inheritance), actions and menus
├── report/        QWeb PDF report
├── security/      groups and access rules
├── data/          sequences, late fee and membership income accounts, scheduled jobs (due-soon and overdue emails, suspensions, late fees, membership fees, Open Library queue), mail templates and demo data
├── i18n/          translations (Spanish: `es.po`)
├── static/src/    dashboard (OWL component, template, styles), fields ("NA" field widgets), js (theme service) and scss (theme styles)
├── docs/          functional specification
└── tests/         automated tests
```

## Concepts practised

- Relations: `Many2one`, `One2many`, `Many2many`.
- Computed and related fields, `@api.depends`, `@api.constrains`, SQL constraints.
- Inheritance: `_inherit` (mixins such as `mail.thread`, and extending `res.partner`), `_inherits` (delegation to `res.partner`) and view inheritance with XPath.
- `ir.sequence`, `@api.model_create_multi`, `@api.ondelete`, status workflows with buttons.
- Odoo 17 view syntax (`<tree>`, `invisible="state != 'draft'"`, no `attrs`), kanban, search views, search panel and chatter.
- Security groups and `ir.model.access.csv`.
- OWL 2 client action with the `orm` and `action` services, custom field widgets, and SCSS.
- QWeb PDF reports.
- Reporting with a SQL-view model (`_auto = False`), graph and pivot views, window functions (`ROW_NUMBER`) for top-N rankings.
- `TransactionCase` tests, including mocking an external API.
- Calling an external API with the key stored in `ir.config_parameter`.
- A standard Odoo settings screen (`res.config.settings`) with `config_parameter` fields and the *Settings* app block.
- A public API without a key (Open Library), ISBN-10/13 check-digit validation, downloading an image and a background job queue processed by a cron.

From an author form, librarians can use **Autofill from Open Library** in the header to refresh the author's name, birth and death dates, biography, alternate names, external links and photo when available. It uses the saved Open Library ID or searches for an exact normalized author name or alias; if the search is ambiguous, enter the correct ID on the author record and retry.

To refresh existing records, select books or authors in their list views and use **Queue Open Library Refresh**. You can select all books from the list view. Records that already have a queued or processing job are not queued twice. The background job processes up to ten records per minute, pausing one second before each Open Library request, and saves each job's progress independently, so the current record appears as **Processing** while its Open Library requests run. Results and failures appear under **Library > Others > Open Library Queue**, along with an estimated processing time for queued jobs. The estimate uses the cron's next run, queue position, and recent average processing duration, so it can change with network and API response times. Jobs that remain in progress for over ten minutes are automatically requeued. Book and author refreshes replace changed local metadata whenever Open Library returns a value, and make no write when the value already matches. Existing values are kept when Open Library has no usable value; the refresh records those fields in the record chatter. Books without an ISBN or Open Library ID are skipped.

## Installation and development

This repository contains the addon only; it does not include an Odoo server, PostgreSQL instance, or Docker Compose configuration. Use an Odoo 17.0 installation and PostgreSQL, and make sure the parent directory of `library_manager` is included in Odoo's `addons_path`. Install the Python dependency declared by the manifest (`requests`) in the Python environment used by Odoo.

Restart the Odoo service after Python changes, then update the module from Apps or with:

```bash
odoo -d YOUR_DB -u library_manager --stop-after-init
```

Use `-i library_manager` instead of `-u` for a first CLI installation. Enable demo data when creating the database if you want the sample catalog and members. After changing JavaScript, hard-refresh the browser (Ctrl+Shift+R).

To run the automated suite, use a separate test database:

```bash
odoo -d test_library -i library_manager \
    --test-enable --test-tags /library_manager --stop-after-init
```

Once `test_library` exists, use `-u` instead of `-i`. The tests that simulate API failures mute the module's logger.

## Enable the AI suggestion

The feature uses the **Google Gemini API** (REST `generateContent`). It is optional: without a key the button shows a clear message and nothing else is affected.

1. Create a Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey).
2. In Odoo, open **Settings > Library**.
3. Paste the key in **Gemini API Key** and save.
4. Optional: set **Gemini Model** to choose another model. The default is `gemini-3.5-flash-lite`; check in [Google's model list](https://ai.google.dev/gemini-api/docs/models) and [pricing](https://ai.google.dev/gemini-api/docs/pricing) that it is available for your project.
5. Open a book and press **Suggest Categories (AI)**.

The screen stores the values in the existing system parameters (`library_manager.gemini_api_key` and `library_manager.gemini_model`), so they can also be edited from *Settings > Technical > System Parameters*.

Notes:

- The book title, author, year and description are sent to Google when the button is pressed. The model can only choose among the categories that already exist in Odoo, and matches are **added** without removing the book's current categories.
- Only librarians can use the feature: the button is hidden for readers and the server also checks the group, so it cannot be triggered through RPC.
- The key is sent in the `x-goog-api-key` header (never in the URL) and must never be committed to Git.
- Free-tier usage is limited, and Google's terms for unpaid usage allow submitted content to be used to improve its products. Do not use it with real customer data.
- HTTP 404 usually means the model is not available for your key (change **Gemini Model** in *Settings > Library*); HTTP 429 means a quota or rate limit was reached.

## Autofill from ISBN or Open Library ID

The **Autofill from ISBN or Open Library ID** button in the book form's top header completes a book from [Open Library](https://openlibrary.org/). It needs no key or configuration. Open Library has separate identifiers for a work (`OL…W`) and a specific edition (`OL…M`); the field accepts either one.

1. Open a book (or press *New*).
2. Enter either an ISBN or the Open Library ID in its field.
3. Press **Autofill from ISBN or Open Library ID** in the form header.

When both fields are filled, the ISBN is queried first. If Open Library finds it, the matching edition/work record supplements any missing metadata; if not, lookup falls back to the Open Library ID. ISBN lookup validates its check digit (ISBN-10 or ISBN-13) and stores the corresponding edition ID when returned. Edition-ID lookup also fills an ISBN when Open Library provides a valid one and no other book already uses it. A work ID can represent many editions, so it does not choose an arbitrary edition ISBN. The action refreshes supported metadata including title, identifiers, author, edition and first publication years, publisher, publication place, language, format, classification, pages, description, cover and subjects. It uses at most the first three subjects, reuses matching categories or creates missing ones, and replaces the book's previous categories with that set. For a new unsaved book it creates the record with the fetched title and reopens the form. If Open Library provides an author record, the matching author's details and photo are refreshed when available. A chatter note lists changed values and local fields retained because the source had no usable data.

Notes:

- Only librarians can use it: the button is hidden for readers and the server checks the group too.
- The Open Library ID can be shared by multiple book records, which lets separate physical copies reference the same work.
- The author is matched by Open Library ID first, then by normalized name and returned aliases; it is created only when there is no match. If several local authors match, autofill stops with an explanation instead of creating another ambiguous duplicate; resolve the duplicate author records and retry. Only the first author is used, because a book stores a single author.
- For an existing author whose name does not match Open Library's name or aliases, enter the author's Open Library ID in the author form once. Future ISBN autofills will match that record by ID.
- The cover is downloaded when it is an image of at most 5 MB. If the download fails, the rest of the data is still filled and the notification warns about it.
- Open Library is a free service without availability guarantees, and its data may be incomplete or differ from the printed edition. The ISBN endpoint does not return a description; a work ID may provide one.

## Roadmap

- Timed suspensions that expire by themselves.
- Record rules / multi-company support.
- Translations to other languages. The source strings are in English; export a template with `odoo --modules=library_manager --i18n-export=xx.po -l xx_XX`.

## Notes

- Target version: **Odoo 17.0**. Syntax differs from other versions (for example, list views are `<list>` from Odoo 18).
- License: LGPL-3.
- Keep `odoo.conf` (with its `admin_passwd`) outside the module and out of version control; use an `odoo.conf.example` as a template.
