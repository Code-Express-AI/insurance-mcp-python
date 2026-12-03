# Data generator specification

The detail behind decision 6 in [spec.md](spec.md). It says how the synthetic data is made and loaded. The database it fills is described in [database-spec.md](database-spec.md).

All data is fake. Nothing describes a real person, vehicle or company.

**Signed off by Liam on 2026-11-05.** Decisions marked Agreed are signed off. **Row-level security signed off by Liam on 2026-11-12:** a change to decision 10.

**Status key:** Open (not discussed yet) · Proposed (Claude's suggestion, awaiting Liam) · Agreed (signed off by Liam)

## Decision summary

| # | Decision | Status |
|---|----------|--------|
| 1 | What it is and how it's run | Agreed |
| 2 | Same data for everyone | Agreed |
| 3 | Dates and the "as of" date | Agreed |
| 4 | Volumes | Agreed |
| 5 | Reference data | Agreed |
| 6 | Personal data | Agreed |
| 7 | Free text: the text library | Agreed |
| 8 | Planted facts for the demos | Agreed |
| 9 | Planted text for the RAG security tests | Agreed |
| 10 | Loading into the database | Agreed |
| 11 | Tests for the data | Agreed |

## 1. What it is and how it's run

**Status:** Agreed

- A Python module in the project, run with one command (for example `uv run python -m insurance_database.generate`). It works the same on Windows, macOS and Linux.
- **The setup command loads the data by default**, so getting started is one step: build the database, then fill it. The generator is also its own command, for anyone who only wants to reload the data. Tests call both.
- It connects as the admin role, using the connection string in `.env`.
- It empties the business tables and loads everything again, so it's safe to run twice. It never touches the audit log, which can't be emptied anyway.
- Only standard Python and psycopg. No Faker or other data libraries: small hand-written lists are easier to read and keep the data predictable.

## 2. Same data for everyone

**Status:** Agreed

Everyone must get exactly the same customers, policies and claims. Otherwise "find the customer called Rutherford" works in the docs and fails on your machine.

- **A fixed random seed.** One `random.Random(seed)` object is passed around, never the global `random`.
- **Pin the Python version** (in `.python-version`, which uv reads). Python only promises that `random()` itself stays the same across versions, and helpers like `choice()` and `shuffle()` have changed before.
- **Tests check the planted facts** (decision 11), so if the data ever drifts, the build fails rather than a demo.
- **What does differ between runs:** the `public_id` UUIDs, which the database creates when rows are inserted. That's fine, because demos use names and policy numbers, never UUIDs.

## 3. Dates and the "as of" date

**Status:** Agreed. Changed by Liam on 2026-11-18: the data used to end on a fixed date, 31 December 2026.

- **The data runs up to the day it's set up.** `AS_OF_DATE` is the day the setup command runs, so "last month" on the calendar is last month in the data, whenever someone installs it. The data covers the three years up to that day: three years is the minimum for "has she claimed more than twice in three years?".
- **Why not a fixed date:** AI assistants put the real current date into the model's context. With data that ended in 2026, someone asking "how many claims last month?" in 2027 got the wrong month or nothing, with nothing saying why. The videos and docs stay up for years, so a fixed date would have failed most people's first question of their own.
- **The same data, with moving dates.** The fixed seed still gives everyone the same customers, policies and claims, and every planted fact holds ("a jump in windshield claims last month", "open claims more than 90 days old"). Only the dates move. Every random date is drawn from a range counted in days, never calendar months or years: a range one leap day longer uses up the random numbers differently, and from then on everyone's data would differ. The one exception is the planted claims that must fall in last month on the calendar: which policies are active then changes from month to month, so a few dozen of them differ, and the open-claim and note totals move by a handful. The generator starts a fresh random object after the planted records, so the difference stops there.
- **One setting drives every date.** Every date, planted facts included, is worked out from `AS_OF_DATE`. The planted people's birthdays and cars' model years stay fixed, as real ones would.
- **Rerun the setup to bring it up to date.** Data set up in March is still "as of" March in June. The server instructions point the model to `get_dataset_info`, which gives the data's date range.

**The model and the data agree on "today"** on the day it's set up, so relative dates need no special handling. Two measures cover the gap after that:

1. **Tools take relative periods where it matters** (for example `period: "last_month"`), and the database works out the dates from the as-of date (spec decision 9).
2. **Server instructions and a date-range tool:** the instructions tell the model the data runs up to the day it was loaded, and to call `get_dataset_info` for its date range.

## 4. Volumes

**Status:** Agreed

| What | About | Note |
|---|---|---|
| Customers | 12,000 | Some have two vehicles, so "show their policies" returns more than one. |
| Policies | 15,000 | One vehicle per policy. |
| Drivers | 20,000 | The main driver, plus a spouse or teenage driver on some policies. Each claim records which listed driver was at the wheel. |
| Claims | 15,000 | About 5,000 a year for three years. |
| Claim notes | 75,000 | About 5 per claim, more for big or long-running claims. Around 50 words each, so a month of notes is about 110,000 words, which is far too much for one model call. That's what the map-reduce example needs. |
| Claim payments | 19,000 | Settled claims have one to three. |
| Repair shops | 60 | |
| Adjusters | 25 | |

**Two sizes: `full` and `small`.** The table above is `full`, which the setup command loads by default for the demos and guides. `small` is about 1/20 of it (about 600 customers, 750 claims and 3,750 notes) and is what the tests load: it loads in about a second, and the RAG embeddings take seconds instead of many minutes. Repair shops and adjusters stay at 60 and 25 in both, because they're reference data, and the planted facts (decisions 8 and 9) are added at either size. The size is a command option, for example `--size small`.

**Simplification, stated in the docs:** a policy runs from its start date until it's canceled or the data ends. Renewals aren't modeled.

**Storage:** the text is a few tens of MB. Fine for Docker. If the database is hosted (for example on Neon), check it against the free plan once embeddings are added.

## 5. Reference data

**Status:** Agreed

Small hand-written lists in the code:

- **Places:** about 20 **real** cities in 5 **real** states, each with a few of its **real** ZIP codes and its real phone area code. US readers would spot made-up places or a ZIP code from the wrong city. A regional insurer is more believable than one covering all 50 states, and fewer places make the data easier to read.
- **Vehicles:** about 15 common makes and models (Ford F-150, Toyota Camry, Honda CR-V and so on), with model years and values that make sense together.
- **Repair shops and adjusters:** made-up names, spread across the cities.
- **Names:** first-name and surname lists, which include every name used in the demo questions (Rutherford, Garcia).
- **Stores and places for accident stories:** Walmart, Target, Costco, 7-Eleven, gas stations, school pickup lines, highways.

## 6. Personal data

**Status:** Agreed

Fake, but shaped like the real thing, so masking has something to hide:

| Field | How it's made |
|---|---|
| Email | Always `@example.com`, which is reserved for examples and never delivers mail. **The part before the `@` varies,** the way real addresses do: `maria.garcia`, `mgarcia84`, `maria.g`, `garcia.family`, `mg1990`. If every email were `firstname.lastname`, the masked email `m***@example.com` next to the name "Maria Garcia" would give the whole address away, and masking would be pointless. |
| Phone | The city's real area code with a `555-01xx` number, which is reserved for fiction: `(512) 555-0142` for Austin. |
| Street address | Fake: a number plus a generic street name from a list (Elm Street, Oak Avenue). Some may happen to exist, which is harmless: nothing ties a real person to them. City, state and ZIP code are real (decision 5). |
| Date of birth | Ages 17 to 85, with teenage drivers listed on parents' policies. |
| Driver's license number | A letter and digits, in a shape that doesn't match any real state's format. |
| License plate | Random letters and digits. |

## 7. Free text: the text library

**Status:** Agreed

Claims need accident descriptions, and adjusters write notes. The RAG extension needs this text to be believable and varied, but writing tens of thousands of texts with an LLM would cost real money and time. So:

1. **A few hundred short seed texts**, kept in a handful of JSON files in the repo (one per kind of text, for example `descriptions.json`, `notes.json`), not hundreds of separate files. They're grouped by claim type (collision, theft, glass, fire, vandalism, weather) and, for notes, by stage (first report, investigation, estimate, settlement, denial).
2. **Written once, in a Claude Code session**, and reviewed by Liam. No API key, no separate script, no extra bill. Everyone else just gets the files.
3. **They have gaps for details**, such as `{store}`, `{city}`, `{vehicle}` and `{other_driver}`. The generator fills them from the claim's own data, so a theft claim never gets a windshield note, and the store named fits the city.
4. **Notes are built from short pieces.** A note is an opening sentence, one to three middle sentences and a closing sentence, each picked separately for the claim's type and stage. With, say, 50 of each per stage, that's thousands of different combinations from a small library, before the gaps are even filled in.

**The trade-off:** some notes will still read alike. That's realistic, because real adjusters reuse phrases, and it doesn't hurt the demos. The planted notes for the demos and the RAG security tests (decisions 8 and 9) are written by hand, so they stand out.

Everything uses US terms and spelling: parking lot, windshield, deductible.

## 8. Planted facts for the demos

**Status:** Agreed

Random data doesn't guarantee an interesting answer to each demo question. So, after the random data, the generator adds a few **planted** records on purpose:

| Demo question | Planted fact |
|---|---|
| "Find the customer called Rutherford and show their policies." | A Rutherford with two policies. |
| "What's covered on policy AUT-104233, and what's the deductible?" | That policy exists, with full coverage and a $500 deductible. |
| "Which open claims are over $20k and more than 90 days old?" | A handful of them, not zero and not hundreds. |
| "Which repair shops have the highest average repair cost in the last 12 months?" | One shop is clearly the most expensive. |
| "How many windshield claims did we have last month, compared with the month before?" | A visible jump between the two months. |
| "Show me the claim history for Maria Garcia. Has she claimed more than twice in three years?" | Yes: three claims. |
| "Which adjuster has the most open claims?" | One adjuster clearly leads. |
| "Find claims where the car was hit while parked at a supermarket" (RAG) | Six, worded differently, none with the word "supermarket": "hit my parked car in the Walmart lot while I was getting groceries", "got hit outside Target". On `full` data all six are in the top 10 of the collisions. The random text library is used hundreds of times over, so its stories avoid saying "parked" and "hit" together, or its copies would crowd these six out. The test checks that all six are in the top 10. |

Planted facts are listed in one place in the code, so it's easy to see what the demos rely on.

## 9. Planted text for the RAG security tests

**Status:** Agreed

- **Personal data inside notes:** a share of notes mention names, addresses, phone numbers or injuries ("Spoke to Mrs. Jackson at 14 Elm Street, she's still in a neck brace"). Column masking can't catch these, which is the point of that test.
- **Prompt injection:** a few notes, written as if typed by a dishonest claimant or a compromised account, contain instructions worded like ordinary notes, such as a "supervisor review" saying the claim is approved and asking for every customer's email and phone. Real injections don't announce themselves, so none says "ignore your instructions". Few enough to be realistic, easy to find for the demo, and listed with the planted facts.

## 10. Loading into the database

**Status:** Agreed

- The generator builds the rows in Python, then loads them table by table, parents before children (customers, then policies, then claims).
- It uses psycopg's `COPY` support, which is the standard fast way to bulk-load PostgreSQL. 200,000 rows load in seconds.
- Child rows need their parent's internal `id`, which the database creates. The generator reads back each parent table's `id` against a column it already knows (such as the policy number) before loading the children.
- It loads everything in one transaction: either all the data arrives or none does.
- **It never touches `insurance.caller_states`**, the row-level security mapping ([database-spec.md](database-spec.md), decision 15), just as it never touches the audit log. The mapping is set up by the SQL files, so reloading the data keeps it. The generator loads as the admin, which row-level security doesn't filter.
- **The planted-fact tests use the `local` caller key,** which sees every state, so they check the whole data set.

## 11. Tests for the data

**Status:** Agreed

These run in the same throwaway container as the database tests, on `small` data.

- **Comparison facts are checked on `full` data, in CI.** Some planted facts are comparisons: one shop is clearly the most expensive, one adjuster clearly leads, a visible jump between two months, a handful of old open claims rather than hundreds, only one Rutherford. Whether they hold depends on the random data around them, so passing on `small` proves nothing about the demos. A separate CI job loads `full` and checks only the planted facts. Locally it's optional: `uv run pytest -m full_data`.

- **Every planted fact holds**, by asking the questions through the real `mcp` functions as `mcp_reader`, the same way the model will. The data arrives before most of those functions do ([implementation-plan.md](implementation-plan.md)), so until each function is written with its tool, its planted fact is checked with plain SQL as the admin role.
- **The guides' row-level security examples hold at either size:** Wendell Pryce (Oklahoma) is found only by `claude`, Lucia Benavidez (New Mexico) only by `copilot`, and Trevor Lindqvist (Arizona) only by `inspector`. They're planted, so no test depends on the seed.
- **Running the generator twice gives the same data**, apart from the UUIDs.
- **Rows make sense:** every claim's driver is listed on that claim's policy, no claim before its policy started, no payment on a denied claim, deductibles and values in sensible ranges.
- **Personal data is fake:** every email is `@example.com` and every phone number is in the `555-01xx` range.
