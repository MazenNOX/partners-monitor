# Odoo Developer Assessment

Two Odoo 19 modules built for the Odoo Developer technical assessment.

| Module | Exercise | Needs | Status |
|---|---|---|---|
| `azk_odoo_partner_monitor` | 1. Odoo Partner Monitor | Odoo 19 | In progress: models, screens, website reader and history tracking done. Scheduled jobs, error notifications, reports and dashboard pending |
| `azk_dynamic_trial_balance` | 2. Dynamic Trial Balance | Odoo 19 **Enterprise** (`account_reports`) | Empty module, features pending |

Exercise 3 (POS Enhancements) is not part of this submission. The assessment asks for two of the three exercises.

## Installation

1. Install Odoo 19 and PostgreSQL 13 or newer.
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

## Tests

```
python -m odoo -c /path/to/odoo.conf -d <test database> -i azk_odoo_partner_monitor -u azk_odoo_partner_monitor --test-tags /azk_odoo_partner_monitor --stop-after-init
```

The tests cover the database rules, the computed fields, the partner form and the access rights of each role. The scraper tests use pages saved from odoo.com (see `tests/fixtures`) and a fake clock, so they run offline and instantly.

## Documentation

- [AI prompt log](docs/genai-log.md): the prompts used and what came out of them.
