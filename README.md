# Odoo Developer Assessment

Two Odoo 19 modules built for the Odoo Developer technical assessment.

| Module | Exercise | Needs | Status |
|---|---|---|---|
| `azk_odoo_partner_monitor` | 1. Odoo Partner Monitor | Odoo 19 | Done: all parts of the specification |
| `azk_dynamic_trial_balance` | 2. Dynamic Trial Balance | Odoo 19 **Enterprise** (Accounting app) | Done: all parts of the specification |

Exercise 3 (POS Enhancements) is not part of this submission. The assessment asks for two of the three exercises.

## Installation

1. Install Odoo 19 and PostgreSQL 13 or newer. For PDF exports, also install [wkhtmltopdf](https://wkhtmltopdf.org/) 0.12.6, as for any Odoo server that prints PDFs (on Windows: `winget install --id wkhtmltopdf.wkhtmltox`).
2. Copy `odoo.conf.example` to `odoo.conf`. Set the database password, and add this repository's `addons` folder to `addons_path`.
3. From the Odoo source folder, create a database and install the modules:

   ```
   python -m odoo -c /path/to/odoo.conf -d <database> --with-demo -i azk_odoo_partner_monitor,azk_dynamic_trial_balance
   ```

4. Start Odoo with `python -m odoo -c /path/to/odoo.conf -d <database>`, open <http://127.0.0.1:8069> and log in as `admin` / `admin`. The first page load is slow while Odoo builds its JavaScript and CSS files.

### PostgreSQL 19 on Windows

With Odoo's default settings, creating a database can fail with:

```
collations with different collate and ctype values are not supported on this platform
```

Odoo asks for `C` sorting but keeps the Windows language for letter handling, and PostgreSQL 19 on Windows does not accept the two being different. Create a template database once, as Odoo's database user:

```sql
CREATE DATABASE odoo_template TEMPLATE template0 ENCODING 'UTF8'
    LOCALE_PROVIDER builtin BUILTIN_LOCALE 'C.UTF-8' LOCALE 'C';
```

Then add `db_template = odoo_template` to `odoo.conf`.

## Odoo Partner Monitor

### Roles

| Role | Can do |
|---|---|
| User: Read only | See all data |
| Administrator | Also create, edit and delete. The status history can be added to, but not edited or deleted |

The `admin` user is an administrator by default. Other users get a role under Settings > Users.

### Data model

| Model | Content |
|---|---|
| `azk_odoo_partner_monitor.country` | Countries listed on the website |
| `azk_odoo_partner_monitor.partner` | Partners, with their current status and figures |
| `azk_odoo_partner_monitor.status.history` | One row per status change |
| `azk_odoo_partner_monitor.reference` | Client references, including removed ones |

Additions to the specification:

- **`odoo_id`** on countries and partners: the number used in odoo.com links. Records are matched by it, because names can change.
- **`active`** on partners: a partner that leaves the website is archived, so its history is kept.

### Reading the website

The `scraper` package reads <https://www.odoo.com/partners> with `requests` and BeautifulSoup. It is plain Python, independent of Odoo:

- `scraper/client.py` downloads pages: an honest User-Agent, a pause between requests, and retries with growing pauses on temporary errors (429 and 5xx), following `Retry-After`.
- `scraper/parsers.py` turns the HTML into plain data. It raises `ParseError` when a page does not have the expected structure, rather than returning an empty result that would look like every partner had left.

**Empty countries (section 3.2).** For a country without partners, the website shows partners from all countries instead. Their links lack the `?country_id=` parameter, so they are ignored, and only the first page is read: that fallback page has a pager covering every partner.

**`robots.txt`.** Links containing `?country_id=` are disallowed. The scraper reads that parameter from the links on the page, but never requests a link with a query string; the same partner pages load without it.

**Assumptions.** The pages are requested in English. The percentage next to the star rating is taken as the retention rate, because it has no label.

To try it without Odoo, from the module's folder:

```
python -m scraper countries
python -m scraper country 64
python -m scraper partner https://www.odoo.com/partners/roayatec-17207720
```

### Saving data and tracking history

| On the website | In Odoo |
|---|---|
| New country / partner | Created. A new partner gets today as `first_seen_on` and an "initial" history row |
| Country no longer listed | Archived, with its partners |
| Partner no longer listed | Archived, so its history is kept |
| Partner changes status | Updated, with a "promoted" or "demoted" history row |
| Partner listed under another country | Moved, and unarchived if needed |
| New reference | Added as listed (`is_active`), with `added_on` |
| Reference no longer listed | Kept, with `is_active` unset and `removed_on` |
| Removed reference listed again | A new record, so both listing periods stay visible |

Status history rows are created in the partner's `create` and `write` methods, so every status change is recorded, including manual edits. Only values that actually changed are written.

**Safety rules.** Partners are archived, and references marked as removed, only when the number read equals the number announced by the website. Otherwise the result may be incomplete: nothing is removed and the record is flagged to be read again. A country list with fewer than half of the known countries is refused.

**Validation flags (section 3.1).** `to_reprocess_partners` is set on a country whose announced partner count differs from the partners saved. `to_reprocess_references` is set on a partner whose figures changed, or whose saved references differ from the announced count.

**Buttons.** Administrators can run each step by hand: *Update Country List* (countries list), *Sync Partners* (country form) and *Sync References* (partner form).

### Scheduled jobs

| Job | When | What it does |
|---|---|---|
| Partner Monitor: Daily Sync | Every day at 02:00 | Updates the country list, queues every active country, and starts the next job |
| Partner Monitor: Read Queued Countries | Started by the daily job; every 10 minutes as a fallback | Reads queued countries one at a time, then starts the next job |
| Partner Monitor: Read Queued Partner Pages | Started when no country is queued; every 10 minutes as a fallback | Reads queued partner pages one at a time, then closes the run |

*Synchronization > Sync Runs* shows each run: countries and partner pages read and still left, and its errors. Administrators can start a run with *Start Sync Now*; while a run is going, the button refuses, so countries are never queued twice. *Synchronization > Sync Errors* lists every problem with its technical details. Errors are also written to the server log.

### Configuration

*Partner Monitor > Configuration > Settings > Notify on Sync Problems*: the user who receives a message when a run finishes with errors. The message is posted as an internal note on the user's contact (Odoo keeps a user's chatter there) with the user as recipient, so it also reaches their inbox. By default it is the administrator who installed the module.

### Dashboard

*Partner Monitor > Dashboard* is the module's first page.

- **Filters:** status (Gold, Silver, Ready), country (several can be picked) and year first seen. They apply to every figure and chart, and are kept when opening a list and coming back.
- **Key figures:** active partners, partners per status, countries, client references listed, and promotions and demotions in the last 30 days. Each opens the records behind it.
- **Active partners by country:** Top 5 and Bottom 5 countries, one horizontal bar per country, stacked by status.
- **Project size distribution:** the same Top 5 and Bottom 5 countries, stacked by average project size: < 5, 5-10, 11-25 and 25+ users.
- **Every chart** has a tooltip, counts printed on the segments, a legend, a table view, and a click on a segment that opens those partners.

The figures come from one method, `get_dashboard_data`, which runs a few grouped queries. The page is an OWL component (`static/src/dashboard`) with Chart.js, the charting library Odoo ships. Status and project size are ordered scales, so each uses a single hue in lightness steps, blue and orange respectively, and both have separate light and dark mode steps checked for contrast against the card surface.

Choices made where the specification is open:

- The Bottom 5 are the countries with the fewest partners among those with at least one. Equal counts are ordered by name.
- Project size groups: under 5; 5 to 10; over 10 up to 25; over 25. A partner showing "0 users" is in "< 5".
- "Year first seen" is the year this module first saw the partner (`first_seen_on`).

### Reports

*Partner Monitor > Reporting* has pivot and graph analyses of partners (country by status), status changes (month by promotion or demotion) and references (country by listed or removed). The partner, status change and reference lists can also switch to pivot and graph views, and partners can be grouped by year first seen and by project size.

## Resilient architecture

Reading the whole directory takes hours: about 330 list pages, and about 4,600 partner pages the first time. Long-running server actions in Odoo get stopped, so the design assumes any job can be interrupted at any moment.

**1. Resilience to interruptions.** The work is split into small units: one country, or one partner page. Each unit runs inside a savepoint. After each unit, the job commits and reports its progress with Odoo 19's `ir.cron._commit_progress()`. When the job's time is up, it returns. Odoo then reschedules it at once as "partially done". An interruption loses at most the unit in progress, and the savepoint guarantees that unit was not half-saved. If a job is interrupted before it could reschedule itself, its 10-minute schedule starts it again; with an empty queue, that check is a single query.

**2. Recovering without repeating completed work.** The queue is stored in the database: the `to_reprocess_partners` flag on countries and the `to_reprocess_references` flag on partners. A unit clears its flag in the same commit that saves its data. After a crash or restart, the jobs pick up the flags that are still set. This was checked live: the server was killed after 19 countries, and after the restart it continued with the 20th, without reading any of the first 19 again.

**3. Fetching only what changed.** The country list pages already contain each partner's status, figures and reference count, so they are read every day. A partner's own page is needed only for the reference names. It is read only when the partner's figures change, when its saved references do not match the announced count, or when it has not been read for 30 days (which catches one reference replacing another).

**Failures.**
- A failing unit is logged, counted and skipped; the job continues with the next one.
- After 3 unsuccessful attempts, a unit is left for the next daily run.
- A count that never matches the website after 3 attempts is reported as an error (section 3.1).
- Serialization failures (another transaction changed the same rows) are not counted as failures: the job stops and Odoo runs it again with fresh data.
- Only one page is requested at a time: the partner job waits until no country is queued.
- A run that ends with errors notifies the configured user.

## Dynamic Trial Balance

The module depends on `accountant`, the Enterprise Accounting app. That app brings `account_reports`, Odoo's report engine, and gives accounting users the *Reporting > Ledgers* menu, where this report sits next to Odoo's own Trial Balance.

### Options

*Accounting > Reporting > Dynamic Trial Balance* opens a form (a transient model) with:

| Option | Meaning |
|---|---|
| Start Date, End Date | The period. Default: start of the fiscal year to today |
| Posted Entries | Always included |
| Include Unposted Entries | Adds draft entries; cancelled entries are never included |
| Hierarchy and Subtotals | Accounts under their account groups, with subtotals |
| Hierarchy Only Parents | Only the account groups, down to *Account Level Up To* (1 to 5), which is shown only with this option |
| Accounts | Account code prefixes, entered as tags; empty means all accounts |
| Journals, Analytic Accounts | Several can be chosen; empty means all |
| Skip Zero Balance | Hides accounts with no initial balance and no movement |
| Show Amount Currency | One line per account and transaction currency |

The help texts are the ones given in the specification.

Choices made where the specification is open:

- **Dates.** The field list has no dates, but a trial balance needs a period, so *Start Date* and *End Date* were added.
- **Journals and Analytic Accounts.** Several can be chosen: the help text says "select specific journals", and Odoo's own report works that way.
- **Hierarchy modes.** *Hierarchy and Subtotals* and *Hierarchy Only Parents* are exclusive: one shows the accounts and the other hides them. Ticking one unticks the other.

### The report

The report is an `account.report` record (`data/dynamic_trial_balance_report.xml`) using Odoo's Trial Balance engine through a handler that inherits Odoo's Trial Balance handler. For each account it shows debit, credit and balance for the initial balance, the period, and the end balance.

The handler changes two things in Odoo's Trial Balance:

- The initial and end sections have debit, credit and balance columns, instead of a single balance.
- The end columns are computed as initial plus period, column by column. Odoo's own step expects a single balance column in the initial section, and would count the opening amounts twice with three.

Debit and credit of the initial and end balances are totals: everything recorded on each side, as Odoo computes them. Their difference is the balance.

**Preview** opens the report in Odoo's report view, with the dates, unposted entries, journals, analytic accounts and *Skip Zero Balance* passed as report options. The view keeps Odoo's search, filters and drill-down to journal items. It is a stored action (`/odoo/dynamic-trial-balance`), so reloading the page keeps the report.

### Options in detail

The report's own options are kept in `options['azk_dtb']` and applied in the handler's line post-processing, in this order:

1. **Account prefixes.** Accounts whose code does not start with one of the prefixes are removed, with their sub-lines.
2. **Skip Zero Balance.** Accounts whose nine figures are all zero are removed.
3. **Total.** The total is recomputed from the remaining accounts.
4. **Hierarchy.** The account group hierarchy is built with Odoo's `_create_hierarchy`, after the filters, so group subtotals only add up the accounts shown.
5. **Only parents.** With *Hierarchy Only Parents*, the account lines and the groups deeper than the chosen level are removed.

Prefixes are matched against the accounts displayed. Last year's income and expenses appear only under *Undistributed Profits/Losses*, exactly as in the full report.

*Show Amount Currency* opens a variant of the report, *Dynamic Trial Balance by Currency*:

- Each account is grouped by transaction currency.
- A fourth column, *Amount Currency*, sums the amounts in each line's own currency and shows them with that currency's symbol.
- The amount is left empty on account and total lines, because different currencies cannot be added up.

The preview's filter bar is Odoo's, extended with an *Accounts* button (prefixes) and a *Hierarchy* button (mode and level). The variant switcher, *Hide lines at 0*, *Posted Entries*, journals, analytic accounts and dates are Odoo's own filters.

### PDF and Excel

The form's *PDF* and *XLSX* buttons, like the preview's, use Odoo's report export with the same options, so the files show the same lines as the screen.

- **PDF.** The header shows the company and the report title. A header block (`views/pdf_export_templates.xml`) adds the period in words ("From ... to ..."), the account prefixes and the hierarchy mode, followed by Odoo's usual filters. Landscape and paging are Odoo's.
- **XLSX.** The workbook has the section headings over Debit, Credit and Balance, the account code and name in two columns, and numbers written as numbers with a `#,##0.00` format. Group levels are kept as cell indentation.

### Demo data

On a database with demo data, the module adds a known dataset to the main company:

- **Account groups.** Three branches go five levels deep, for example *1 Assets > 10 Current Assets > 101 Cash and Bank > 1014 Bank and Payments > 10140 Bank Accounts*.
- **Two departments** as analytic accounts.
- **EUR and GBP rates.**
- **Eleven journal entries:**
  - in the year before last (opening balances) and last year (the activity);
  - in three journals and three currencies;
  - 8 posted, 2 draft and 1 cancelled;
  - with one analytic distribution split 60/40.

The data is created by `models/demo.py` through the ORM, because account IDs depend on the company. Databases that installed the module before the demo data existed get it from a one-time upgrade script.

Expected trial balance for last year (2025 when installed in 2026), posted entries only. Odoo's own Trial Balance gives the same figures.

| Account | Initial balance | Debit | Credit | End balance |
|---|---:|---:|---:|---:|
| 101401 Bank | 48,000 | 8,000 | 4,000 | 52,000 |
| 121000 Account Receivable | 12,000 | 5,500 | 8,000 | 9,500 |
| 211000 Account Payable | 0 | 0 | 2,500 | -2,500 |
| 301000 Capital | -50,000 | 0 | 0 | -50,000 |
| 400000 Product Sales | 0 | 0 | 5,500 | -5,500 |
| 611000 Purchase of Equipments | 0 | 2,500 | 0 | 2,500 |
| 612000 Rent | 0 | 1,000 | 0 | 1,000 |
| 630000 Salary Expenses | 0 | 3,000 | 0 | 3,000 |
| 999999 Undistributed Profits/Losses | -10,000 | 0 | 0 | -10,000 |
| **Total** | **0** | **20,000** | **20,000** | **0** |

The previous year's income and expenses (12,000 of sales, 2,000 of rent) appear in the initial balance of *Undistributed Profits/Losses*, as in Odoo's own report. With *Include Unposted Entries*, Account Receivable and Product Sales each move by 1,100 more, and Expenses and Account Payable by 500. The cancelled entry never appears.

## Tests

```
python -m odoo -c /path/to/odoo.conf -d <test database> -i azk_odoo_partner_monitor -u azk_odoo_partner_monitor --test-tags /azk_odoo_partner_monitor --stop-after-init
```

The tests cover the database rules, the computed fields, the partner form, the access rights of each role, the synchronisation rules, the scheduled jobs (including an interrupted job that continues without repeating work), the dashboard figures and the upgrade script. One test compiles the backend styles, because a style error would otherwise only show in the browser.

For the Dynamic Trial Balance, the tests cover the form's defaults, rules and help texts, the access rights, and the demo dataset (its structure, its known bank balances, and that creating it twice changes nothing). The report tests create the demo dataset in the test company and compare every figure with the table above: posted entries, unposted entries, journal and analytic filters, a shorter period, and that every line adds up (end = initial + period, balance = debit - credit). The option tests cover prefixes, zero lines, both hierarchy modes and levels, prefixes with hierarchy, and the currency variant (currency lines, symbols, totals). The export tests read the generated Excel file back (headings, numbers and formats, indentation, only-parent groups, currency amounts) and check the HTML page that becomes the PDF (company, period, options, headings, a known figure); the PDF file itself requires wkhtmltopdf. The scraper tests use pages saved from odoo.com (see `tests/fixtures`) and a fake clock, so they run offline and instantly.

## Documentation

- [AI prompt log](docs/genai-log.md): the prompts used and what came out of them.
