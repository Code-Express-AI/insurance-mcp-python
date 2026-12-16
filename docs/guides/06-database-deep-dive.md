# Guide 6: database deep dive

This is the guide for [video 6 on YouTube](https://www.youtube.com/watch?v=2cT9HTYrKJc) (video 5 calls it appendix B): row-level security, so each AI assistant sees only its own customers, and an audit log that shows when someone has tampered with it.

You need the [quickstart](../../README.md#quickstart-part-1-mcp) done. The table diagram, the database settings and more attacks to try are in the [database reference](database-reference.md).

## Give each client its own token

The quickstart uses one token, `local`, for everything. Give each AI assistant its own, and the database can tell them apart.

**1. Make the tokens.** This prints a new random one. Run it once for each client:

```bash
uv run python -m insurance_mcp.auth
```

**2. Add them to `.env`,** as `name:token` pairs on one line, separated by commas with no spaces:

```text
MCP_TOKENS=local:<token 1>,claude:<token 2>,copilot:<token 3>,inspector:<token 4>
```

Use these names exactly: the database looks them up to decide which customers each one sees. `local` can keep the token it has. Leave out `inspector` if you don't use [MCP Inspector](appendix-a-server-security.md#optional-call-a-tool-from-mcp-inspector).

**3. Don't forget to update the clients.** Until you do, they still send the `local` token and see everything. Stop the server (`Ctrl+C`), then:

- **Claude Code:** from the repository folder, remove the server and register it again with the `claude` token:

  ```bash
  claude mcp remove insurance
  claude mcp add --transport http insurance http://localhost:8000/mcp --header "Authorization: Bearer <claude token>"
  ```

- **Copilot:** in VS Code, run **MCP: Open User Configuration** and choose **Copilot Global**. That opens `mcp-config.json`: replace the token after `Bearer ` with the `copilot` token.

**4. Restart everything.** The server reads `.env` only when it starts:

```bash
uv run python -m insurance_mcp.main
```

Then restart `insurance` in VS Code (**MCP: List Servers**, `insurance`, **Restart Server**), and start a new Claude Code session.

## Ask both the same question

| Ask Claude Code and Copilot | Claude Code | Copilot |
|---|---|---|
| "Find the customer called Wendell Pryce." (Oklahoma) | Found | Nothing |
| "Find the customer called Lucia Benavidez." (New Mexico) | Nothing | Found |
| "Show me the claim history for Maria Garcia." (Texas) | Found | Found |

"Nothing" is an empty result, not an error. To a caller, a customer it can't see doesn't exist.

## Row-level security

Each caller sees only the customers in its own states, along with their policies, claims and notes:

| Caller | States |
|---|---|
| `local` | TX, CO, OK, NM, AZ |
| `claude` | TX, CO, OK |
| `copilot` | TX, CO, NM |
| `inspector` | TX, CO, AZ |

**The policy** is in [`060_row_security.sql`](../../sql/060_row_security.sql). PostgreSQL adds it to every query the functions run, so no function can forget the check:

```sql
alter table insurance.customers enable row level security;
...
create policy callers_states on insurance.customers for select to mcp_owner
    using (customers.state in (
        select cs.state from insurance.caller_states as cs
        where cs.caller_key = current_setting('mcp.caller_key', true)
    ));
```

The tables below `customers` (policies, claims, notes and so on) have policies too: you see a row only if you can see the row it belongs to.

**The caller** is set in [`db.py`](../../server/src/insurance_mcp/db.py), from the name of the bearer token, just before each function runs:

```python
async def call_function(...):
    ...
    async with pool.connection() as conn, conn.transaction():
        await conn.execute("select set_config('mcp.caller_key', %s, true)", [caller])
        cursor = await conn.execute(query, list(arguments.values()))
```

`true` means the setting ends with the transaction, so it's gone before the connection goes back to the pool.

**Using your own token names?** A name that isn't in `caller_states` sees no customers at all. As the admin, add a row per state:

```sql
insert into insurance.caller_states (caller_key, state) values ('my-client', 'TX'), ('my-client', 'AZ');
```

Reloading the data keeps these rows. `setup_db` rebuilds the database, so add them again after running it.

**The honest limit:** the database trusts the server to say who's calling. Anyone with the `mcp_reader` password can connect directly and set any caller they like, so keep that password as secret as the tokens.

## The audit log

Every tool call is recorded in `insurance.audit_log`, and the `caller` column now says `claude` or `copilot` instead of `local`. [`050_audit.sql`](../../sql/050_audit.sql) protects it in three ways:

1. **Only one function can add rows:** `mcp.write_audit`. No role is granted `update` or `delete`.
2. **Triggers block `update`, `delete` and `truncate` for everyone,** the admin included.
3. **A hash chain:** each row stores a checksum (a hash) of its own data plus the previous row's hash, so a changed row no longer matches.

**The honest limit:** it's tamper-evident, not tamper-proof. The admin can switch the triggers off, change a row and recompute every hash after it, or delete the newest rows. To catch that too, keep a copy of the latest hash somewhere the admin can't reach.

## Connect a database tool

The video uses [DBeaver Community](https://dbeaver.io/download/), which is free and runs on Windows, macOS and Linux. Microsoft's [PostgreSQL extension](https://marketplace.visualstudio.com/items?itemName=ms-ossdata.vscode-pgsql) for VS Code works too.

Make two connections, both to host `127.0.0.1`, port `5432`, database `insurance`:

| Connection | User | Password, from `.env` |
|---|---|---|
| Admin | `postgres` | The one in `ADMIN_DATABASE_URL` |
| `mcp_reader` | `mcp_reader` | The one in `READER_DATABASE_URL` |

**Prefer the command line?** `psql` is already in the Docker container, and doesn't ask for a password there. Type `\q` to leave:

```bash
docker compose exec db psql -U postgres -d insurance     # the admin connection
docker compose exec db psql -U mcp_reader -d insurance   # the mcp_reader connection
```

**Keep AI out of the admin connection.** The VS Code extension can give Copilot tools that run SQL on your connections. As `postgres`, that's full rights to every table, around every check in this repo.

## The SQL statements

Use the admin connection, except where it says `mcp_reader`. Ask your assistants a question or two first, so the audit log has some rows.

**Which caller sees which states:**

```sql
select * from insurance.caller_states;

select caller_key, count(*) from insurance.caller_states
group by caller_key;
```

**The audit log, oldest and latest rows:**

```sql
select * from insurance.audit_log order by occurred_at asc limit 5;

select * from insurance.audit_log order by occurred_at desc limit 5;
```

**Try to change a row:**

```sql
update insurance.audit_log set caller = 'claude' where id = 1;   -- ERROR: append-only: UPDATE is not allowed
```

**Switch the trigger off, and the hash chain still catches the change.** The `rollback` undoes everything. If your oldest row's caller is already `claude`, put another name in the `update`, or nothing changes and there's nothing to catch:

```sql
begin;
select insurance.verify_audit_log();          -- null: intact
alter table insurance.audit_log disable trigger audit_log_no_update_or_delete;
update insurance.audit_log set caller = 'claude'
  where id = (select min(id) from insurance.audit_log);
alter table insurance.audit_log enable trigger audit_log_no_update_or_delete;
select insurance.verify_audit_log();          -- the id of the row you changed
rollback;
```

**As `mcp_reader`, read a table directly:**

```sql
select * from insurance.claims;               -- ERROR: permission denied for schema insurance
```

**Run this on your own database: every function anyone can call.** On this one it returns no rows:

```sql
select p.oid::regprocedure
from pg_proc p join pg_namespace n on n.oid = p.pronamespace
where n.nspname not in ('pg_catalog', 'information_schema')
  and has_function_privilege('public', p.oid, 'EXECUTE')
  and not exists (select from pg_depend d      -- skip functions that belong to an extension
    where d.classid = 'pg_proc'::regclass
      and d.objid = p.oid and d.deptype = 'e');
```
