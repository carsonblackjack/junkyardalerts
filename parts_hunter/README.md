# Parts Hunter connector

A read-only MCP server that lets the "Yard Watch Parts Hunter" Claude Project
look up donor cars by yard and row. It runs inside the website at
`https://yard-watch.com/mcp`.

## Tools

| Tool | Inputs | Returns |
| --- | --- | --- |
| `list_yards` | none | yard_id, name, city, chain, cars_on_lot, last_scrape_at |
| `search_inventory` | `yard_id`, `vehicles` (1-25 of `{make, model, year_min, year_max}`), optional `set_after` (YYYY-MM-DD) | cars sorted by row: vehicle_id, year, make, model, row, first_seen, days_out, entries matched; a per-entry summary with `did_you_mean` / `also_stored_as` hints; last_scrape_at |
| `get_vehicle` | `vehicle_id` | the full stored record |

Make and model matching ignores case and punctuation ("crv" = "CR-V" = "Cr-v").
Common make nicknames work (Chevy, VW, Mercedes).

## Safety

- Every request needs `Authorization: Bearer <MCP_API_KEY>`. If `MCP_API_KEY`
  isn't set, `/mcp` answers 503 and nothing is exposed.
- The database connection is opened read-only (Postgres
  `default_transaction_read_only`, SQLite `mode=ro`). Set `MCP_DATABASE_URL` to
  a SELECT-only login for a second layer.
- No raw SQL. Only the three tools.
- 120 requests per minute per key; wrong keys are limited per address.
- Every call is logged to the Render logs with a `[parts-hunter]` prefix.

## Setup

1. Make a key (run once, keep it private):
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`
2. Render, yardwatch-web, Environment: add `MCP_API_KEY` with that value. Save.
3. Claude, Customize, Connectors, Add custom connector:
   URL `https://yard-watch.com/mcp`, sign-in method **API key**, send as
   **Authorization: Bearer**, paste the key.
4. Turn the connector on in the "Yard Watch Parts Hunter" Project and paste the
   Project instructions from the build spec.

### Optional: SELECT-only database login

In Render's Postgres shell (PSQL command on the database page):

```sql
CREATE ROLE yardwatch_reader LOGIN PASSWORD 'pick-a-long-random-password';
GRANT USAGE ON SCHEMA public TO yardwatch_reader;
GRANT SELECT ON vehicles, yard_sync TO yardwatch_reader;
```

Then set `MCP_DATABASE_URL` to the database's internal URL with
`yardwatch_reader` and that password in place of the normal user and password.

## Local testing

`python run_web.py` runs only the website. To run the site with the connector:

```
set MCP_API_KEY=localtest
python -m uvicorn run_web:app --port 5055
```
