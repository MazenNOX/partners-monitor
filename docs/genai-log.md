# AI Prompt Log

**Tool:** Claude Code (model: Claude Opus 5.5)

Prompts are lightly edited for clarity, and personal details are removed. Short confirmations are left out. Outputs are summarised, with the main results and the problems found along the way.

## Planning

### Prompt 1

> Can you explain what this assessment is asking for, in simple terms?

**Output:** a plain-language summary of the three exercises and the submission rules, plus a list of unclear points: the "original specification" and the mockup are missing from the PDF, and no Odoo version is given for exercises 1 and 2.

### Prompt 2

> I know Python and JavaScript, and I have Odoo 19 Enterprise in this folder. Let's go with the first and second exercises.

**Output:** research before any code was written.

- **Partners website:** 4,594 partners in 169 countries on about 331 list pages. The list pages already contain status, project sizes and reference counts. Only reference names need the partner's own page.
- **Empty-country problem confirmed:** an empty country returned 20 partners from other countries, and none of their links contained `?country_id=`.
- **`robots.txt`:** links containing `?country_id=` are disallowed, but the same partner page loads without that parameter.
- **Odoo's Trial Balance:** it lacks account prefixes, a level limit, a currency breakdown, and full debit/credit columns for the opening and closing balances.

### Prompt 3

> I only have this PDF. Please make a plan for both exercises, split into sprints, so I can check each one and see how it is implemented and how it works. I'm more familiar with Django than with Odoo, so please keep that in mind.

**Output:** an 11-sprint plan (0 to 10), with the design options considered, the assumptions and the risks. Main decisions:

| Topic | Decision | Reason |
|---|---|---|
| Scraping | Small batches, using database flags as the queue | Continues after an interruption without extra services |
| Dashboard | A small custom component | The built-in board has no shared filters or Top 5 / Bottom 5 |
| Trial balance | A new report that inherits Odoo's own logic | Keeps the standard look and leaves the original report untouched |

## Sprint 0: Setup

### Prompt 4

> Let's start. PostgreSQL is installed and Odoo is extracted.

**Output:** a Python virtual environment, local configuration, this repository and two empty modules. The plan first used Docker; that was dropped because PostgreSQL was already installed locally.

**Mistake found and fixed:** the generated script wrote a broken `addons_path`, because Python read `\a` in a Windows path as a control character. It was caught by printing the file, then corrected and checked by asking Odoo to find both modules.

### Prompt 5

> I created the database role. What is the author name for, and what do you suggest?

**Output:** an explanation of the manifest's `author` field, and the name added to both modules. Then the first installation.

**Problem found and fixed:** the first install failed because PostgreSQL 19 on Windows rejects the locale combination Odoo uses for new databases. The cause was confirmed by reading Odoo's `_create_empty_database` and the locale of the failed database. The fix is a template database plus Odoo's own `db_template` setting, with no change to Odoo's code. The second install finished without warnings, and both modules were checked in the browser.

## Sprint 1: Models and screens

### Prompt 6

> Go ahead with Sprint 1.

**Output:** the four models, two roles, the screens and menus, and 13 tests. The tests were written first and failed because the models did not exist yet. Then the models were added until they passed.

Design decisions:

| Decision | Reason |
|---|---|
| Match records by the website's own ID | Names can change or repeat |
| `change_type` is computed from the two statuses | It can never contradict them |
| The history cannot be edited, even by administrators | It is a log |

**Problem found and fixed:** a check in the browser showed cut-off column titles in the partner list, so they were shortened.

## Sprint 2: Reading the website

### Prompt 7

> Commit Sprint 1 and start Sprint 2.

**Output:** the `scraper` package (a polite HTTP client and HTML parsers), a command to try it, and 25 new tests. Before writing the parser, saved pages were studied to find stable markers: the status comes from a CSS class (`bg_gold`, `bg_silver`, `bg_ready`), not from translated text. The tests were written first, using trimmed copies of real pages and exact values read from those pages.

**Findings that shaped the code:**

- The empty-country fallback page has a pager of 230 pages, covering every partner. The scraper stops after the first page when none of the partners belong to the country.
- Some partners have no star rating, so their retention rate is empty instead of zero.
- The country list contains an "All Countries" item and industry filters, so only links of the exact form `/partners/country/<id>` with a count are used.
- The site accepts an honest User-Agent, so the scraper does not pretend to be a browser.

**Mistake found and fixed:** a quick check counted cards containing the text "0 Reference", which also matched "80 References". The parser reads numbers with regular expressions instead, and the tests include partners with 0, 1, 2 and 80 references.

## Sprint 3: Saving data and tracking history

### Prompt 8

> Commit Sprint 2 and start Sprint 3.

**Output:** sync methods on the country and partner models, the status history recorded in the partner's `create` and `write`, three buttons, and 26 tests written before the code. Checked end to end in the browser against the live website: 169 countries, Andorra's 2 partners, and 17 references for one of them. A manual status change and the next sync produced "promoted", then "demoted", history rows.

Design decisions:

| Decision | Reason |
|---|---|
| History is recorded in the model's `create` and `write` | No code path can forget it, including manual edits |
| Only changed values are written | Unchanged partners are not rewritten every day |
| Archive or remove only when counts match the website | A half-loaded page must never delete data |
| Refuse a country list with fewer than half the known countries | More likely a broken page than a real change |
| A removed reference that returns gets a new record | Both listing periods stay visible |

**Problems found and fixed:**

- **Reference listed again.** The test failed with a unique index violation. Odoo inserts new rows immediately but delays updates, so the old row was still "listed" in the database. Fixed by sending the removals to the database (`flush_model`) before inserting.
- **Country list button.** It crashed in the browser even though its unit test passed, because the web client passes the (empty) selection to list buttons. The test now calls the method through `call_kw`, the way the web client does. It was confirmed to fail without the fix.
- **Hanging test runs.** Twice, a test run waited minutes before exiting. The cause was a browser tab left open on the same port: its live connection kept the test server alive. Test runs now use their own port.

**Mistake found and fixed:** a `git stash` meant to set aside one line also set aside all of the file's uncommitted changes. They were restored from the stash before continuing, and the before/after check was redone by editing the line instead.

## Sprint 4: Scheduled jobs and recovery

### Prompt 9

> Commit Sprint 3 and start Sprint 4.

**Output:** three scheduled jobs, run and error logs, the notification, a settings page, and 23 tests written before the code. Odoo 19's job runner (`ir.cron._run_job`) was read first, to design around its progress API: `_commit_progress` saves the work done so far, and a job that reports remaining work is rescheduled at once.

The tests replace the website and Odoo's progress call, so they can simulate a job running out of time half-way and check that the next run continues without repeating work.

**Live check:** the jobs ran on a test database against the live website. The server was killed after 19 countries. After the restart, the job continued with the 20th and read none of the first 19 again.

**Problems found by the live check and fixed:**

- **Two jobs collided.** The country job was already due and started one second before the daily job finished queuing countries. PostgreSQL rejected the second update of the same row ("could not serialize access due to concurrent update"). The job recovered by itself, but the error was counted as a failure. Serialization failures now end the job step without being counted, so Odoo reruns it with fresh data. A test covers it.
- **Empty setting.** The default user to notify was set by an install hook, so databases that already had the module showed an empty setting. The default is now set from a data file on install and on every upgrade, only when no user is chosen.
- **Settings action.** Odoo 19 rejects `target="inline"` on the settings action, so it was removed, following Odoo's own Fleet module.

**Mistake found and fixed:** one test expected a run with an error and nothing read to end as "Done with Errors". By the rule it was testing, that is "Failed". The test now reads two countries first.

### Prompt 10

> The sync run says "Running" but the screen looks empty. *(with a screenshot)*

**Output:** the database showed the run was working: 120 of 169 countries read, no errors, and partner pages waiting for the countries to finish. The only table on the screen was the error list, without a title, so "no errors" looked like "no progress". The run screen now shows the countries and partner pages still left, and has a titled Errors section that says "No errors so far".

**Problem found and fixed:** the instructions said to press *Start Sync Now* right after upgrading, but the hourly job had already started a run. The button closed it and queued every country again, about 330 extra requests. The button now refuses while a run is going. A test covers it.

### Prompt 11

> Fix the resume delay now, then start Sprint 5.

**Context:** after a restart, the partner page job waited for its hourly slot instead of resuming. It had been interrupted in its first step, before it could reschedule itself. A database check had first seemed to show an empty queue; the generated SQL showed Odoo counts an empty `failed_attempts` as 0, and the queue was in fact full.

**Output:** the two queue jobs now run every 10 minutes as a fallback. Because scheduled jobs are never overwritten by an upgrade (`noupdate`), a one-time upgrade script (`migrations/19.0.1.1.0/post-migrate.py`) changes existing databases, unless the schedule was changed by hand. Three tests were written first, including one that runs the upgrade script.

## Sprint 5: Reports and dashboard

Continued from prompt 11.

**Output:** the dashboard, pivot and graph reports, a stored project size field, and 15 tests. The numbers are computed in one Python method with grouped queries, and the page only draws them. Tests for the numbers were written first.

**Chart design.** A data visualisation guideline was followed:

- Status and project size are ordered scales, so each got a single hue in lightness steps instead of unrelated colours.
- Every colour step was validated by a script, for both themes, against the exact card surfaces measured from Odoo: lightness order, distinct steps, and contrast.
- The ink of the counts printed on each segment was chosen by contrast.

**Checked in the browser** on a test database with real data, in light and dark mode: filters, the table view, opening the partners behind a segment, and coming back with the filters kept.

**Problems found and fixed:**

- **Styles.** They did not compile: Sass read the CSS `min(100%, 30rem)` as its own function, which cannot mix % and rem. All unit tests had passed, because styles are only compiled when a page loads. Fixed with `unquote()`, and a test now compiles the backend styles.
- **Dark mode test.** Setting the theme cookie had no effect; reading `web_enterprise` showed the user's own theme preference wins, so the test user's preference was used instead.

**Mistake found and fixed:** two expected numbers in a new test were wrong (9 Gold partners, not 8, after the test's two status changes). They were corrected before the code was written.

## Sprint 6: Trial balance options and demo data

### Prompt 12

> Start Exercise 2.

**Output:** the options form, the account prefix tags, the demo dataset, a menu next to Odoo's Trial Balance, and 19 tests written before the code. Odoo's chart template helper, accounting groups, test base class and demo loading were read first.

Design decisions:

| Decision | Reason |
|---|---|
| Demo data created in Python, not XML | Account IDs depend on the company |
| Demo entries dated last year and the year before | All entries are in the past and can be posted, and the year shows only this data |
| The help texts are tested word for word | The specification gives them exactly |
| One dictionary (`_get_report_filters`) carries the options | Preview, PDF and Excel will all read the same values |

**Checks:**

- The expected figures, worked out by hand from the eleven entries, were compared with Odoo's own Trial Balance on the same data; every line matched.
- The module was installed on a brand-new database and upgraded on an existing one, and the tests passed on both.

**Problems found and fixed:**

- **Demo tests skipped.** On the upgraded test database the demo tests were skipped. Odoo loads demo files only on first install, so a one-time upgrade script now creates the data on databases that already had the module.
- **Menu invisible.** A browser check found the menu missing: the administrator had Invoicing rights only. The module now depends on the Accounting app (`accountant`), which brings the report engine and the accounting reports menu. Upgrading installed it automatically.

## Sprint 7: Calculation and preview

### Prompt 13

> Commit Sprint 6, then continue with the remaining sprints, writing study notes for each.

**Output:** the report definition, a handler inheriting Odoo's Trial Balance handler, the Preview button, and 9 tests written before the code. The demo data was refactored into one `_create_dataset(company)` method, so the tests create exactly the dataset of the README table in a fresh test company.

Odoo's report pipeline was read first. The custom handler's post-processing runs after the account hierarchy is built and before values are formatted, so it is the one place where the end columns can be corrected for accounts, groups and the total.

**Checks:**

- All figures matched the expected table on the first run.
- The end-balance correction was then switched off on purpose: 6 of the 28 tests failed, confirming that Odoo's own step would count the opening amounts twice with three initial columns. With the correction restored, all tests passed.
- In the browser, the preview showed the nine columns and the same figures as the table, with Odoo's search, filters and drill-down.

## Sprint 8: The special options

Continued from prompt 13.

**Output:** account prefixes, both hierarchy modes with levels, skip zero balance, the amount currency variant, and the preview's filter bar. 14 tests were written before the code.

Odoo's report pipeline, variant mechanism, value formatting and filter components were read first.

The main design decision was to apply the options in the handler's line post-processing, building the account hierarchy after the filters, so that group subtotals and the total only add up the accounts shown. Amount currency uses Odoo's report variant mechanism: a second report grouped by account and currency, with its own small engine summing the amounts in each currency.

**Problems found in the browser and fixed:**

- **Preview after a reload.** It failed, because the Preview action existed only in memory. It is now a stored action with its own path, checked by a test.
- **Prefixes typed in the preview.** They were not applied, because Odoo's dropdown does not emit a change event on Tab. Enter and an Apply button now apply them.
- **Currency variant subtotals.** The variant adds subtotal lines per account that carry the same "total" marker as the report total. A first fix assumed the report total has no parent line; new tests proved it does (the report line), so the rule became "a total whose parent is not an account".
- **Currency symbols.** They only show on multi-currency reports, so the variant marks itself as one.

## Sprint 9: PDF and Excel

Continued from prompt 13.

**Output:** PDF and XLSX buttons on the form, a PDF header block with the period and the report options, and 8 tests written before the code.

Odoo's export code was read first. The PDF is an HTML page printed by wkhtmltopdf, and Odoo calls the program directly even in tests, so the tests check that HTML page. The Excel test generates the real file and reads it back with openpyxl.

**Problems found and fixed:**

- **Excel layout.** Odoo 19 writes the account code and name in separate columns. The first Excel tests assumed one column and failed although the numbers were right; they now read rows by content.
- **PDF in the browser.** It failed because wkhtmltopdf is not installed on the development machine (the server traceback shows `FileNotFoundError`). Odoo's own Trial Balance PDF fails the same way there, so this is an environment requirement, documented in the README.

## Sprint 10: Final checks and review

Continued from prompt 13.

**Output:** a clean install, an independent review, fixes for the review's confirmed findings, and the README's testing, status and assumptions sections.

- **Clean install.** Both modules were installed with demo data on a new database, following the README, and all tests passed there.
- **Independent review.** A separate AI agent reviewed the code against the assessment PDF and Odoo's source. It was given the code, not my conclusions. Each of its 11 findings was checked against Odoo's source, and with a test or an experiment, before anything was changed.

**Confirmed and fixed (each with a test that fails when the fix is switched off):**

- **Job time limit.** Odoo calls a job at least ten times per run, so a run could exceed Odoo's 120-second limit, and on a server without workers that restarts the whole server. Jobs now check the time before each unit, and each unit has 60 seconds.
- **Pause between requests.** Each job run made a new client, so the pause was lost from one run to the next. One pacer is now shared by the server process.
- **Access.** The sync buttons were hidden from read-only users, but the methods could still be called directly. The server now checks the right to change the data first.
- **References of archived partners** were still counted as listed in the reference reports. They are now marked removed when their partner is archived.
- **Start Sync Now.** A new run is saved before the website is read, and the button warns when Odoo has switched the daily job off.
- **Preview with journal groups.** The report screen selected the first journal group instead of the chosen journals. The preview now asks Odoo not to reset them, as Odoo's own links do.

**Not changed:**

- **Demo data skipped for a company with a country.** Not reproduced: a new database whose company is in Egypt got the demo data, because Odoo's accounting demo gives the main company a chart of accounts first.
- **Gross initial and end debit and credit.** Kept as Odoo computes them, and stated in the README's assumptions.
- **Announced counts read once a day, and upgrade scripts.** Documented in the README's status section.
- **Preview reload.** Checked in the browser: a reload brings back the form's options, not later filter-bar changes. This is how Odoo treats any report opened with given options, so it is documented rather than changed.

**Found while checking the PDF:** with Odoo's *totals below sections* company setting (on by default here), an opened group shows its figures on a "Total <group>" line under it, and the group line stays empty. Odoo adds those lines before the handler builds the groups, so the subtotals were invisible on screen and in the PDF, and only the Excel file had them. The handler now adds the group total lines, and the deepest groups of *Hierarchy Only Parents* are shown closed. The tests had only checked the figures in the report data, not what the screen shows; two tests now cover the display.

**Also found:** the Partner Monitor tests ran while modules were still loading. On a test database that also had Accounting, creating users failed on a column Accounting adds. The tests now run after loading, like the trial balance tests.

