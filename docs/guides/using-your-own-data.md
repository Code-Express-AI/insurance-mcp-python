# Using this with your own data

This project stands in for a common real situation: a company wants its AI assistants to answer questions from data it already has. This page explains how to do that safely with the same design. What the design can't protect against is in [guide 5's honest limits](05-prompt-injection.md#honest-limits).

It's a pointer, not a build. Nothing on this page is in the code.

## Never point it at the live database

The live database is the one the business runs on: policies are sold, claims are opened and payments are made in it, all day. (Its technical name is the **OLTP** database, for online transaction processing.) AI questions can be slow and unpredictable, and the live system must never be at the mercy of them.

## Use a read-only data warehouse

Instead, copy the data the assistants need into a **read-only data warehouse**: a separate PostgreSQL database, loaded on a schedule (for example nightly) from the live system, and used only for reading. That's what this project's database is:

- **The data generator stands in for the nightly load.** In a real company, an **ETL** job (extract, transform, load) would fill these tables from the live system instead.
- **Copy only the tables and columns the tools need.** Data that isn't in the warehouse can't leak from it. Our database has no Social Security numbers or bank details, because no question needs them.
- **Nothing reads back into the live system.** Even if every layer failed, only a copy would be exposed.

## What you add to the warehouse

The warehouse tables stay as they are, apart from switching on row-level security. On top of them you add the same pieces this project has:

1. **The two roles:** `mcp_owner`, which owns the functions and only has `SELECT` on the tables, and `mcp_reader`, which the server logs in as and which can only run the functions it's granted. See `sql/010_roles.sql` and `sql/030_permissions.sql`.
2. **One `mcp` function per question,** with fixed columns, a row limit, and masking on anything sensitive. See `sql/080_mcp_functions.sql`.
3. **The audit log,** append-only and hash-chained. See `sql/050_audit.sql`.
4. **Row-level security,** if different callers should see different rows: a table that maps each caller to what it may see, and a policy on each table with customer data. Switching it on (`alter table ... enable row level security`) is the one change to the warehouse tables themselves. See `sql/060_row_security.sql`.
5. **One tool per function** in the server, with its arguments checked. See `server/src/insurance_mcp/tools.py`.

The lockdown tests in `tests/database/` check the system catalogs, so they also check functions you add: each one must be `SECURITY DEFINER`, set its `search_path` and be owned by `mcp_owner`.

**On a big table, check the searches are fast.** Our name search uses `ILIKE '%name%'`, which reads the whole table. On our 12,000 customers that takes a few milliseconds. On millions, add a trigram index with the `pg_trgm` extension.

## For staff, consider a front end you build yourself

A general-purpose assistant such as Copilot or Claude Code may also have tools that can send data out, such as web fetch or email. Together with private data and untrusted text, that's the **lethal trifecta** (see [guide 5](05-prompt-injection.md)). A front end with a fixed set of tools, which never loads remote images, closes it by design. It then becomes the thing to keep closed: a feature like "email this report" opens it again. This project doesn't build one.
