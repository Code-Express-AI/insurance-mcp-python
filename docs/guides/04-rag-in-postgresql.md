# Guide 4: RAG in PostgreSQL

This is the guide for [video 4 on YouTube](https://www.youtube.com/watch?v=ULcKjwzSKJs).

**RAG**, retrieval-augmented generation: the server finds the text that's closest in meaning to the question, and the AI assistant writes its answer from it. In this video you build a RAG tool of your own, with the same skill as [guide 3](03-add-a-tool.md), and everything it needs lives in the PostgreSQL you already have: no separate vector database.

## Ask the opening question yourself

"Can you find any claims where the car was hit while parked at a supermarket?" None of the claims it finds says "supermarket": they say Kroger, Safeway or a grocery store. The quickstart only embedded the booklets, so run the full embed first:

```bash
uv run python -m insurance_database.embed
```

The accident descriptions take about a minute, and that's all this question needs. The adjusters' notes take a few minutes on a fast laptop, and 15 or more on an older one, with the fans running loud. Stopping it with `Ctrl+C` is fine: run it again and it carries on where it stopped.

## What you'll build

The policy booklets say what a customer is covered for. The [adjusters' manual](../../database/src/insurance_database/adjusters_manual.md) says how staff handle a claim. (An **adjuster** is the person at the insurer who investigates and settles a claim.) It's already in the repo, but nothing searches it yet. One prompt adds:

- **one table**, `adjuster_manual_chunks`, with the manual's sections and their embeddings,
- **one function**, `mcp.search_adjuster_manual`, the only way to read it,
- **one tool**, `search_adjuster_manual`.

Carry on in the same copy as video 3: your `get_customer_with_policies` tool stays.

## Before you begin: if you get stuck

Your code will look a bit different from the video: the AI writes it fresh each time. If you get stuck, compare with the [`video-4-done`](https://github.com/Code-Express-AI/insurance-mcp-python/tree/video-4-done) branch, which has the finished table, function and tool, and passes every test. It's built on `video-3-done`, so it has video 3's tool too, and you lose nothing by switching. Or switch to it and carry on from there. `git stash -u` puts your own changes aside first, new files included, so the switch doesn't refuse. `git pull` gets the latest copy of the branch:

```bash
git fetch
git stash -u
git switch video-4-done
git pull
uv run python -m insurance_database.update_db
uv run python -m insurance_database.embed --booklets-only
```

Then restart the server, and reconnect your assistant (see [load it](#load-it)). If the database still seems wrong, rebuild it with `uv run python -m insurance_database.setup_db`, then run the embed command again. If you forked the repository, your fork may not have the branch: GitHub copies only `main` unless you untick that box when you fork.

## Build it

The skill comes with the repo, so there's nothing to install. It's the same one as in guide 3, and its step 3 covers text to search by meaning. You can [read it here](../../skills/add-an-insurance-tool.md).

1. **In GitHub Copilot:** open the repository folder in VS Code, open the Chat view, and choose **Agent** mode. **In Claude Code:** start it with `claude` in a terminal in the repository folder.
2. Ask:
   > Use the add-an-insurance-tool skill to add a new tool called search_adjuster_manual. It should search the adjusters' manual in database/src/insurance_database/adjusters_manual.md by meaning, from a new table called adjuster_manual_chunks that the embed command loads, and return the closest sections with their headings. Copy how search_policy_wording works. Its description should tell the model to use it for how staff handle a claim, and search_policy_wording for what a customer is covered for.

   In Claude Code you can also type `/add-an-insurance-tool` followed by the request.

   **Why so precise?** To write a good prompt, you need to know the business and the tools you already have. The last sentence matters most: the two search tools look alike to the model, so the description is all it has to choose between them.
3. It shows its plan first, and waits. Read it, then tell it to go ahead.
4. It writes the table, the code that loads the manual, the function, the grant, the Python tool and the tests, then runs the checks. Allow the commands when it asks.
5. It ends with the new SQL function, its grant, and a list to check. Read them: the AI wrote the function and the tests, so they can share a mistake.

Tested with Claude Code on November 22, 2026, with Opus 5.5 at medium effort, in the same copy as video 3. The code passed every test, including the ones that use the real model, and worked first time.

## Embeddings: a text becomes 384 numbers

- **An embedding** is a list of 384 numbers that stands for what a text is about. Texts that mean similar things land close together, with nobody labeling them.
- **The question becomes 384 numbers too,** made by the same model, and the search takes the closest texts. That's how Kroger matches "supermarket".
- **The map in the video is squashed** from 384 dimensions to 2. The search uses all 384.

## What it built: the three things RAG adds

The rest (`security definer`, `search_path`, the grant, the audit log) is the same as video 3. To see the finished code, or to check what your assistant wrote, compare your copy with the branch:

```bash
git fetch
git diff origin/video-4-done --stat
```

The list includes any differences in your video 3 tool too, since your assistant wrote its own version of that as well.

**1. The table** (`sql/070_added_tables.sql`). The embedding is just a column next to its text. That's pgvector. It's 384 because that's what the model makes: change the model, change the column.

```sql
create table if not exists insurance.adjuster_manual_chunks (
    id        bigint generated always as identity primary key,
    heading   text not null unique,
    content   text not null,
    embedding public.vector(384) not null
);
```

**2. The loader** (`database/src/insurance_database/embed.py`). It splits the manual at its `## ` headings, one section per row, embeds each section and inserts it: once, in seconds. That's the simplest split there is, because the manual is clean markdown. Your PDFs will need more work.

**3. The search** (`server/src/insurance_mcp/tools.py`, then `sql/080_mcp_functions.sql`). The tool turns the question into 384 numbers with the same model, or they couldn't be compared, then makes one database call. The function sorts by pgvector's `<=>`, the distance in meaning, closest first:

```sql
create function mcp.search_adjuster_manual(
    p_embedding real[],
    p_limit     integer default 5
)
...
    v_query public.vector := insurance.to_vector(p_embedding);
...
    order by m.embedding operator(public.<=>) v_query, m.heading
    limit least(greatest(coalesce(p_limit, 5), 1), 50);
```

`operator(public.<=>)` is `<=>` written in full, because the function's `search_path` is empty. `insurance.to_vector` refuses anything that isn't exactly 384 numbers.

What to check in each file:

| File | Check |
|---|---|
| `sql/070_added_tables.sql` | `grant select` to `mcp_owner` only, never to `mcp_reader`. No row-level security: the manual holds no customer data |
| `database/src/insurance_database/embed.py` | The loader is called from `embed_everything`, so `--booklets-only` loads it too |
| `sql/080_mcp_functions.sql` | `security definer`, `set search_path = ''`, the query through `insurance.to_vector`, a row limit, one `grant execute` to `mcp_reader` |
| `server/src/insurance_mcp/tools.py` | The tool is in `TOOLS`, and its docstring tells it apart from `search_policy_wording` |
| `tests/` | The new grant and tool are in the lists, with test rows in `fake_embeddings`, and the existing tests weren't weakened |

## Load it

In a terminal in the repository folder:

1. Stop the MCP server (`Ctrl+C`).
2. Load the new table and function. There's no rebuild: the data, the claim embeddings and the audit log stay. It runs in one transaction, so if the SQL has a mistake, it tells you and nothing changes.
   ```bash
   uv run python -m insurance_database.update_db
   ```
3. Load the manual. This embeds its 19 sections in a second or two, and skips the booklets if they're already loaded:
   ```bash
   uv run python -m insurance_database.embed --booklets-only
   ```
4. Start the server again:
   ```bash
   uv run python -m insurance_mcp.main
   ```
5. Make the assistant see the new tool. In Copilot, run **MCP: List Servers**, choose `insurance`, then **Restart Server**. In Claude Code, run `/mcp` and reconnect `insurance`.

## Try it

In a new chat:

> A customer reports a hit-and-run. What should I do?

The assistant should call `search_adjuster_manual`, and answer from the manual's "Hit-and-run claims" section: a police report within 24 hours, store camera footage, photos of the damage, and a check of the booklet for collision coverage. It may search the booklets with `search_policy_wording` too, because the manual says to check them: that's right. No words need to match: "the other driver drove off without stopping" finds the same section.

**Check it used your tool.** The server's terminal shows a `Tool call:` line with `tool=search_adjuster_manual`. The audit log records the question, not 384 numbers:

```bash
docker compose exec db psql -U postgres -d insurance -c "select occurred_at, tool_name, arguments, rows_returned from insurance.audit_log order by id desc limit 5"
```

To call the tool by hand and see exactly what the search returns, use [MCP Inspector](appendix-a-server-security.md#optional-call-a-tool-from-mcp-inspector) (optional).

## The model

[all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2), on Hugging Face:

- **90 MB, free, runs on your CPU,** with no API key. The text never leaves your machine, so personal data isn't sent to an embeddings API.
- **384 numbers:** the `vector(384)` in the table.
- **It reads about 256 word pieces (tokens)** of each text and silently ignores the rest: one more reason to split. A test checks every section, in every markdown file in the database package, is under the limit (`uv run pytest -m embedding_model`).
- **Why this one:** we tested four small models on our own data, and it found the right claims most often, and was the fastest ([the spec, decision 11](../specs/spec.md#11-rag-extension)).
- **It's trained on English.** For French, German or Spanish text, look for a multilingual model. Whatever you pick, test it on your own text.

## Why PostgreSQL: you probably don't need a vector database

> Maria Garcia has a chip in her windshield. How should I handle her claim?

The assistant should use at least three tools: her policy (an exact lookup: Full coverage, a $500 deductible), the manual (how to handle a glass claim) and the booklet (what she pays). A chip repair costs her nothing; a new windshield costs her the $500. The model chooses what to search and when, so check the audit log for the order it used: if it searched the booklets before looking up her coverage level, it may have quoted the wrong booklet.

What having it all in one database gives you:

1. **Meaning and plain SQL filters in one query.** The claim search narrows by claim type, status, period and reserve (the expected total cost of the claim), each an ordinary `where` condition. That's **filtered vector search**. Ask for "only the collisions" and the model passes `claim_type: "collision"`, which takes out the hail and theft claims that are close in meaning. From `mcp.search_claim_text` in [sql/080_mcp_functions.sql](../../sql/080_mcp_functions.sql):
   ```sql
   where c.embedding is not null
     and (p_claim_type is null or c.claim_type = p_claim_type)
   ...
   order by c.embedding operator(public.<=>) v_query, c.claim_number
   ```
2. **Exact lookups and searches by meaning in one answer,** with the same permissions and the same audit log, as Maria Garcia's question shows.
3. **One copy of your data.** A separate vector database is a second copy of the text to keep in step: one more data island.
4. **The security you've already built covers it.** The new table got the same locked-down login, the same functions-only access and the same audit log, with nothing to rebuild. The server's login can't read it; only the function can:
   ```bash
   docker compose exec db psql -U mcp_reader -d insurance -c "select heading from insurance.adjuster_manual_chunks limit 5;"
   ```
   You should get permission denied. If you get headings, the assistant granted the table to `mcp_reader`, and `uv run pytest` fails too.

**The honest limit.** Our 90,000 claims and notes are nothing. [Ring](https://aws.amazon.com/blogs/database/rings-billion-scale-semantic-video-search-with-amazon-rds-for-postgresql-and-pgvector/) searches over 100 billion embeddings with pgvector on Amazon RDS, and [Earth Index](https://docs.vectorchord.ai/vectorchord/customer-stories/earthgenome.html) 3.2 billion satellite map tiles in PostgreSQL with the VectorChord extension. That took real engineering. If you outgrow it, there are specialized vector databases, such as Pinecone and Milvus. Pinecone itself now has search that runs inside PostgreSQL: [pg_pinecone](https://www.pinecone.io/blog/introducing-pg-pinecone/), released in October 2026.

## What RAG isn't for

Counts, amounts and exact lookups are SQL questions, and the exact tools answer them. Ask "How many claims were reported last month?", and the assistant uses `count_claims_by_month`, not a search.

## The RAG tools

| Tool | What it does | Try |
|---|---|---|
| `search_claim_text` | Finds claims whose accident descriptions, or whose adjusters' notes, are closest in meaning, with the filters above. | "Which claims have notes about a neck injury?" |
| `find_similar_claims` | Finds claims whose descriptions are most like one claim's. It compares the stored embeddings, so it doesn't need the model. | "Find claims similar to CLM-1037552, and tell me how they were settled." |
| `search_policy_wording` | Finds the sections of the policy booklets that answer a question, for one coverage level or all three. | "What do I pay to fix a chip in my windshield?" |
| `search_adjuster_manual` | The one you built: the sections of the adjusters' manual that say how to handle a claim. | "A customer reports a hit-and-run. What should I do?" |

## What to watch for

- **Wording matters.** The model is small. "Find claims where the car was hit while parked at a supermarket" works much better than "hit while parked at a supermarket". If a search looks poor, ask again in a full sentence.
- **The same story can come back several times.** The claim text is built from templates with a different street or store each time. Real claim text is far more varied.
- **Results are redacted like everything else.** Phone numbers and emails in the text come back as `[phone]` and `[email]`, and the customer's street address as `[address]`. The embeddings are made from this redacted text too.
- **Every search is exact, with no vector index.** That's fast enough for 100,000 texts. At millions of rows, see the honest limits in [guide 5](05-using-your-own-data.md#search-by-meaning-rag).

## If something goes wrong

| What you see | Why, and the fix |
|---|---|
| The assistant says "Run the embed command first." | The table is empty. Run [load it](#load-it), step 3. If it still says so, the loader isn't called from `embed_everything`. |
| "The database could not complete this request." | The real error is in the server's terminal, after `The database call for search_adjuster_manual failed`. `permission denied for function`: the grant is missing, or its argument types don't match the function's. `does not exist`: `update_db` hasn't run since you added it. |
| `update_db` says `... has an error, so nothing changed` | A typo in the SQL. The message below it names the problem. |
| The assistant uses `search_policy_wording` for the hit-and-run question | The server wasn't restarted or reconnected ([load it](#load-it)), or the new tool's description doesn't say when to use it. Start a new chat too. |
| `Unknown tool: search_adjuster_manual` | The tool isn't in `TOOLS`, or the server is still running the old code. Restart it. |
| The supermarket question finds nothing | The claims aren't embedded yet: run the [full embed](#ask-the-opening-question-yourself). |

More problems and their fixes are in [guide 1](01-quickstart-help.md).

## Further reading: picking an embedding model

all-MiniLM-L6-v2 suits this repo because the text is short, plain English, and must stay on your machine. Your text may need something else:

- **How long is each text?** A model silently drops anything past its limit, so split long documents into chunks.
- **What kind of text is it?** Scientific papers, legal text and code have their own models.
- **Which languages?** An English-only model like ours can't match a Spanish note to an English question.
- **Can the text leave your machine?** A hosted API sees every text you embed, personal data included.
- **How many numbers?** More can capture more, but cost storage and speed. pgvector indexes up to 2,000.
- **Does it find your answers?** Shortlist from the [MTEB leaderboard](https://huggingface.co/spaces/mteb/leaderboard), then test on 20 or so of your own questions.
- **Could you switch later?** Changing model means embedding everything again.

## Summary

RAG in four steps: split the text, embed it, store it, and search it by meaning when a question comes in. With pgvector, the embeddings are a column in the PostgreSQL you already have, so one query mixes meaning with plain SQL filters, one answer mixes exact lookups with searches, and a new table of text gets the same permissions and audit log as everything else, with nothing to rebuild. A separate vector database is for when you outgrow that.
