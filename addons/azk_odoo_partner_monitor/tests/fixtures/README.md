# Test pages

Pages saved from <https://www.odoo.com/partners> on 4 and 5 December 2026. They let the scraper tests run offline, against real HTML.

To keep them small, only the `<main>` part of each page was kept. Scripts, styles, images, forms and contact details were removed. Nothing the parser reads was changed.

| File | Page | Why it is here |
|---|---|---|
| `countries.html` | `/partners` | The country filter with partner counts |
| `country_egypt_page_1.html` | Egypt, page 1 | Gold partners and a pager with 11 pages |
| `country_egypt_page_2.html` | Egypt, page 2 | Silver partners |
| `country_egypt_page_11.html` | Egypt, last page | Partners without a rating, and with 0 or 1 reference |
| `country_empty.html` | Netherlands Antilles | A country with no partners: the website shows unrelated ones |
| `partner_gold.html` | RoayaTec | 135 references |
| `partner_silver.html` | HNG Business Solutions | 69 references, many with Arabic names |
| `partner_no_references.html` | B-Connect | No references section |

When the website changes, save the pages again, trim them the same way, and update the expected values in the tests.
