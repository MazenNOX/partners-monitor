# Odoo Developer Assessment

Two Odoo 19 modules built for the Odoo Developer technical assessment.

| Module | Exercise | Needs | Status |
|---|---|---|---|
| `azk_odoo_partner_monitor` | 1. Odoo Partner Monitor | Odoo 19 | Empty module, features pending |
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

## Documentation

- [AI prompt log](docs/genai-log.md): the prompts used and what came out of them.
