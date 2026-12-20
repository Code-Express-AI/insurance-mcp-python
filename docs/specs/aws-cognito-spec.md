# AWS, Neon and Cognito sign-in specification

How to host this server for free: first the database on Neon and the server on AWS, with the named tokens it has now. Then people sign in through Amazon Cognito instead of sharing a token. Sign-in comes in two steps: ordinary OAuth with one registered client, then client ID metadata documents (CIMD), so clients don't need registering one by one.

It builds on [spec.md](spec.md) (decision 4), [server-spec.md](server-spec.md) (decision 5) and [database-spec.md](database-spec.md) (decisions 14 and 15). Hosting stays optional: the quickstart keeps running locally, free, with named tokens.

**Status key:** Open (not discussed yet) · Proposed (Claude's suggestion, awaiting Liam) · Agreed (signed off by Liam)

**Most of this is still to be signed off, and no code is written.** AWS facts were checked on 2026-12-16 against the pages linked below. Nothing has been run against a real AWS account.

## Decision summary

| # | Decision | Status |
|---|----------|--------|
| 1 | Order of work: hosting first, sign-in second, all of it free | Agreed (Liam, 2026-12-16) |
| 2 | Ordinary OAuth: one registered client | Agreed (Liam, 2026-12-20) |
| 3 | CIMD: an allow-list of client URLs | Agreed (Liam, 2026-12-20) |
| 4 | What the server checks in each token | Agreed (Liam, 2026-12-20) |
| 5 | Which customers a signed-in person sees | Agreed (Liam, 2026-12-20) |
| 6 | Local tokens and Cognito in the same code | Agreed (Liam, 2026-12-20) |
| 7 | Database on Neon's free plan, with no firewall rules | Agreed (Liam, 2026-12-16) |
| 8 | Where the server runs: AWS Lambda | Agreed (Liam, 2026-12-16) |
| 9 | What changes in the server when it's hosted | Agreed (Liam, 2026-12-16) |

## 1. Order of work: hosting first, sign-in second, all of it free

1. **Hosting:** the database on Neon and the server on AWS, over HTTPS. Copilot and Claude Code on your own machine connect with a named bearer token, as they do now.
2. **Sign-in:** Cognito, with ordinary OAuth and then CIMD (decisions 2 to 6).

**It has to be free to follow with a brand-new AWS account** (Liam, 2026-12-16). Use services that cost nothing where we can, and AWS's new-customer credit only where there's no way around it. The guide says plainly which is which, and ends with a clean-up step.

- **The credit:** $100 at sign-up, and up to $100 more for completing set tasks. AWS says most new customers don't need a credit card, but some may be asked for one.
- **The guide tells readers to choose the Free account plan.** It can't charge them: after six months, or when the credit runs out, the account closes. On the paid plan they pay once the credit is gone. ([AWS's comparison](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html))
- **Existing AWS customers** don't get the credit, so this stays an optional extra, not the main path.

**Sign-in can be tested before hosting is finished.** Cognito accepts `http://localhost` as the resource a token is for, so the test at the end of this page needs only a user pool.

## 2. Ordinary OAuth: one registered client

The server is an OAuth **resource server**: it never sees a password or issues a token. It only checks tokens that Cognito issued.

1. A Cognito user pool with **managed login** (Cognito's own sign-in pages) on the **Essentials** plan, the default. Managed login is needed because only it puts the resource into the token.
2. A **resource server** in the pool whose identifier is the MCP server's URL, with one scope, `mcp.read` (Liam, 2026-12-20). Cognito writes it in the token with the identifier in front: `https://…/mcp/mcp.read`.
3. One **app client**: public (no secret), authorization code grant with PKCE.
4. The MCP server tells clients where to sign in, with protected resource metadata (RFC 9728) and a `WWW-Authenticate` header on each `401`.
5. The client is given the app client's ID. In Claude Code that's `claude mcp add --client-id`, with `--callback-port` if a fixed port is needed.

**Agreed (Liam, 2026-12-20): points 1 to 4 as above; point 5 only as a fallback.** Both clients chose CIMD by themselves in the 17 Dec tests, so the video goes straight to CIMD and never shows a client ID being typed in. The guide keeps two lines: if a client can't use CIMD, give it the app client's ID with `--client-id`.

**The catch, which leads to step two:** every new AI client has to be registered, or share an ID.

## 3. CIMD: an allow-list of client URLs

With CIMD, the client's ID is a URL, and the JSON document at that URL describes the client. Cognito fetches it during sign-in. Nothing is registered per client.

- **One CIMD policy,** pointing at the app client from decision 2. It caps what any CIMD client can get: no scope or grant type beyond the app client's own.
- **Exact URLs, no wildcards.** Cognito refuses `https://*`, but allows patterns such as `https://*.example.com/client.json`, which would let in anyone who controls a subdomain. Two exact URLs are enough:
  - Claude Code: `https://claude.ai/oauth/claude-code-client-metadata`
  - VS Code: `https://vscode.dev/oauth/client-metadata.json`
- **No server code should change.** The tokens have the same issuer, audience and scope either way. This holds only if the server doesn't check the token's `client_id` against a fixed value (decision 4).

**Limits to be honest about:**

- **ChatGPT is refused.** Its document asks for `private_key_jwt`, and Cognito only accepts `none`. It needs its own registered app client.
- **Cognito's discovery document left out `none`** from its sign-in methods for the token endpoint, so some clients may skip CIMD or fail. An answer on AWS re:Post in early December said the fix was rolling out within one to two weeks. Check the region we use.
- **CIMD identifies the client's web address, not the program.** Any program on your machine can send Claude Code's URL as its ID, because the redirect goes to `localhost`. The person still has to sign in.
- **Documents are cached for at least a day,** so a client's changes don't show up at once.
- **CIMD is still an IETF draft.** The MCP specification recommends it, and keeps dynamic client registration only as a deprecated fallback.

**Agreed (Liam, 2026-12-20), as written.** The video and the guide both say, in one sentence, that the allow-list names an address, not a program: what protects the data is that a person has to sign in.

## 4. What the server checks in each token

Replace `caller_for` in `auth.py` with a JWT check, using PyJWT (already installed as a dependency of the MCP SDK; it would become a direct one):

| Claim | Check |
|---|---|
| Signature | Against the user pool's published keys, `RS256` only |
| `iss` | This user pool |
| `aud` | This MCP server's URL. **The most important one:** without it, the server accepts a token issued for any other service in the same pool. Cognito only adds `aud` when the client asked for a resource, so a missing `aud` is refused too. |
| `exp` | Not expired |
| `token_use` | `access`, so an ID token is refused |
| `scope` | Contains `mcp.read` |

Every failure gets the same `401`, and tokens are never logged.

**Agreed (Liam, 2026-12-20): the six checks above, in our own `caller_for`, not the SDK's `TokenVerifier`.** The SDK's verifier is only an interface: we'd write the same PyJWT check either way. What it adds is plumbing, and it runs inside `/mcp`, after our rate limiter, which needs the caller first. So:

- `caller_for` becomes a PyJWT check, with PyJWT's key client fetching and caching the pool's signing keys (one extra call after a cold start).
- The SDK's helper serves `/.well-known/oauth-protected-resource`. Our existing `401` gets the `WWW-Authenticate` header.
- PyJWT becomes a direct dependency. `client_id` isn't checked, so CIMD keeps working (decision 3).

## 5. Which customers a signed-in person sees

The caller key becomes the token's `sub`, a stable ID that never changes, with rows in `insurance.caller_states` for each person. Never the email address, which can change. The policies and functions stay as they are.

**Agreed (Liam, 2026-12-20): the caller key is `sub`.** Not the username either: a deleted username can be created again for someone else, who would then see the first person's customers. The cost is one extra step for each person: create the user in Cognito first, then copy their `sub` into `caller_states`.

**What improves:** today a token names a client (`claude`). Now it names a person. Two people using the same assistant get different answers to the same question.

- **The audit log gets a `caller_key` column** next to the readable name, as server-spec decision 5 already says. The hash must cover the new column too.
- **Rejected for now: one key per Cognito group** (`cognito:groups`). It suits a real company, but the server would have to choose when someone is in two groups.

**Agreed (Liam, 2026-12-20), all of it:**

- **People sign in with a username, not an email address.** With email sign-in the token's `username` is the same random ID as `sub`, so the audit log would have nothing readable.
- **`caller` holds the readable name** (the token's `username`, or the token's name with named tokens) **and `caller_key` holds what row-level security used** (`sub`, or the same name again). The hash covers both. The rate limiter counts by `caller_key`.
- **No upgrade path for existing databases.** Nobody else has a hosted database yet: drop it and run `setup_db` again.

## 6. Local tokens and Cognito in the same code

Named tokens stay the default. Setting the user pool in `.env` switches the server to Cognito, and named tokens are then refused. One or the other, never both, so a forgotten local token can't open a hosted server.

**Agreed (Liam, 2026-12-20):**

- **Two new settings, both needed for Cognito:** `COGNITO_USER_POOL_ID` (for example `eu-north-1_H5lhA7Crw`: the region is at the front, so the server works out the issuer and the keys' address from it) and `MCP_SERVER_URL` (the function URL with `/mcp` at the end: what `aud` must be, and what the metadata page publishes). Its own setting, not built from `ALLOWED_HOSTS`, because it's the most important check.
- **`MCP_TOKENS` and `COGNITO_USER_POOL_ID` together stop the server from starting,** with a clear error, rather than one being quietly ignored. On Lambda, the guide deletes `MCP_TOKENS` and adds the two new settings.
- **Only one of the two Cognito settings also stops it.** No half-configured sign-in.
- The quickstart doesn't change.

## 7. Database on Neon's free plan, with no firewall rules

As in [database-spec.md](database-spec.md), decision 14: the direct connection, TLS with channel binding (`sslmode=require&channel_binding=require`), and long random passwords.

**No firewall rules, and the guide says so.** The aim was to accept connections only from the MCP server and your own laptop. Neon's version of that, [IP Allow](https://neon.com/docs/introduction/ip-allow), needs its paid Scale plan, and a Lambda function has no fixed address to allow without extra paid networking. Draft paragraph for the guide:

> **Anyone can try to connect to this database.** Neon's free plan has no firewall, so what protects it is TLS, two long random passwords, and the lockdown you already have: someone with the `mcp_reader` password still can't read a table. The admin password is the one to guard, because it opens everything: it stays on your laptop and never goes to AWS. In production, add a firewall: Neon's IP Allow on a paid plan, or a PostgreSQL database inside your own private network, such as Amazon RDS.

**Rejected:** Amazon RDS. Its firewall could allow exactly the MCP server and one laptop, but it uses up the credit every hour it runs, and adds networking to explain.

**To check before writing the guide:**

- **The `mcp_reader` password.** `setup_db.py` sends it already hashed, to keep it out of the logs. Neon has been [reported](https://community.retool.com/t/managed-retool-database-securely-initialize-a-custom-postgresql-role-password-neon-http-400/67703) to accept only plain-text passwords, so this step may fail and need a small change.
- **Create `mcp_reader` with our SQL, never in Neon's console.** By default, roles made there join a role that can bypass row-level security.
- **`channel_binding=require`** for the `mcp_reader` login, on your own machine and inside the container. The admin login connected this way from macOS on 2026-12-17.
- **Storage.** The free plan has 1 GB per project. Measure the full data with every note embedded.
- **The first call after a quiet spell.** Neon's free plan suspends the database after 5 minutes.

## 8. Where the server runs: AWS Lambda

**Agreed (Liam, 2026-12-16):** one Lambda function, built from a container image, with a **function URL** (an HTTPS address that AWS provides, with its certificate). AWS's [Lambda Web Adapter](https://github.com/awslabs/aws-lambda-web-adapter) starts our FastAPI server inside it, so the code stays an ordinary web server.

- **Free at our traffic.** Every month includes 1 million requests and 400,000 GB-seconds, which is about 55 hours of running time with 2 GB of memory.
- **The image is the one possible charge.** New customers get 500 MB of private image storage free for a year. After that, or above that, it's about $0.10 per GB a month. Ours is 227 MB to upload (arm64, measured 2026-12-16), so one copy fits. Old copies count too, so delete them.
- **It suits the server we have.** It's already stateless: no request depends on an earlier one.
- **The function URL is public to AWS** (auth type `NONE`), because our own bearer token check decides who gets in. Every request still runs the function, even one that gets `401`, so the guide sets a billing alert.

**Limits to be honest about:**

- **The first call after a quiet spell is slow,** because Lambda starts the container and Neon wakes the database. A first RAG search also loads the model. Measure all three.
- **Rate limits are counted in each running copy,** and Lambda can run several. The limit becomes approximate. Cap the number of copies if the account's quota allows it.
- **You can't choose the TLS version on a function URL.** Test that TLS 1.0 and 1.1 are refused before the guide says "TLS 1.2 or newer". AWS's documentation doesn't say it for function URLs.

**First deployment, measured on 2026-12-16** (2 GB of memory, function in Stockholm, test database in Ohio, so the database times are worse than they will be):

- The very first request took 24 seconds. The first search that uses the embedding model took another 19. After that, ordinary calls took 1.5 to 2 seconds and searches 1.5 to 2.2.
- **A normal cold start takes 4.5 seconds,** measured after 20 quiet minutes, and the first search after it 2.2 seconds. The slow first run was Lambda reading a new image for the first time: our packages took about 20 seconds to load, against 0.75 on a laptop. So after each new image, open `/health` and run one search before anyone uses it. SnapStart isn't needed.
- A wrong `Host` header gets `403` from AWS, before it reaches our server.
- TLS 1.0 and 1.1 are refused, 1.2 works, and plain HTTP gets no answer. TLS 1.3 wasn't tested.
- No token gets `401`, a browser origin gets `403`, and repeated wrong tokens get `429`, even with a faked address in each request.

**Rejected:**

- **ECS Express Mode:** its load balancer and container use up the credit even when idle. It's the fallback if Lambda doesn't work out in testing.
- **App Runner:** closed to new customers.
- **Lambda Web Functions,** the newer option for web servers: Node.js only for now.

## 9. What changes in the server when it's hosted

- **A Dockerfile,** with the embedding model inside the image. `embeddings.py` finds the model from its own location, so the image must keep the repository's layout or set the folder. Lambda's file system is read-only apart from `/tmp`.
- **The real client address.** The adapter passes requests on from inside the container, so they would all seem to come from one address, and one person guessing tokens would lock everyone out. Read the address AWS reports, and never one the caller can write.
- **`ALLOWED_HOSTS`** gets the function URL's host name.
- **New tokens.** The example token is public, so the hosted server must refuse to start with it.
- **Secrets.** The server gets only `READER_DATABASE_URL` and `MCP_TOKENS`, as encrypted environment variables. The admin connection string never goes to AWS. AWS Secrets Manager is the production choice, but it costs money.

- **Check each database connection before using it** (Agreed, Liam, 2026-12-16). Neon closes its connections when it goes to sleep, after 5 quiet minutes, and the server only finds out when the next call fails. Tested on 2026-12-16 with a local database that dropped its connections: the first call afterwards got "The database could not complete this request", and the next one worked. The fix is one setting on the pool in `db.py`, `check=AsyncConnectionPool.check_connection`, at the cost of one extra round trip to the database per connection used.

## Test the sign-in design before signing it off

With the server on your own machine and one Cognito user pool. These answers decide whether decisions 2 to 5 hold:

1. Sign in from Claude Code with `--client-id`. Is `aud` in the token exactly the server's URL?
2. Remove the client ID, add a CIMD policy, and sign in again. Is `aud` still there? AWS's pages describe CIMD and resource binding separately, and never say outright that they work together. One [published walkthrough](https://dev.to/sascha-ms/letting-ai-assistants-into-your-mcp-server-without-app-client-sprawl-27ad) says they do.
   - **Passed, 2026-12-17:** Claude Code signed in by CIMD to a real user pool in Stockholm. `aud` was exactly the server's URL, `client_id` was Claude Code's document URL, and every check in decision 4 passed. Claude Code's document lists `http://localhost/callback` without a port, and Cognito accepted a random one.
3. Does the same work in VS Code with Copilot?
   - **Yes, 2026-12-17,** with the real user pool and VS Code 1.151.0.
4. Does a token for a different resource in the same pool get `401`?
5. Does a client whose URL isn't in the policy get refused?
   - **Yes, 2026-12-17.** So are a redirect address that isn't in the client's document, and a resource the pool doesn't know.
6. Which readable name does the access token carry for the audit log?
   - **None, if people sign in with their email address (2026-12-17).** `username` is then the same random ID as `sub`, and there's no email in the token. With a pool where people sign in with a username, the token's `username` is that name (tested the same day with `liam`). **Proposed:** use usernames, show `username` in the audit log, and keep `sub` as the caller key.
7. **On Lambda, do Claude Code and VS Code start the sign-in without `WWW-Authenticate`?** A function URL renames that header on a `401` to `x-amzn-Remapped-www-authenticate` (seen on our own deployment, 2026-12-16), so clients never see it. [The MCP specification's fallback](https://modelcontextprotocol.io/seps/985-align-oauth-20-protected-resource-metadata-with-rf) is for the client to look for the metadata at `/.well-known/oauth-protected-resource`. Test it on your own machine first, with a server that leaves the header out, then on Lambda. If either client needs the header, put something in front of the function that can send it, such as Amazon API Gateway.
   - **Passed on our own machine, 2026-12-17,** with a stand-in for Cognito: Claude Code 2.1.347 and VS Code 1.151.0 both found the metadata without the header, chose CIMD by themselves, and asked for a token for the server's URL.
   - **Passed on Lambda the same day,** with the real user pool and a throwaway function. The header arrived renamed, and both clients still signed in. So sign-in needs nothing in front of the function.

## Sources

- [Cognito: client ID metadata documents](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-client-id-metadata.html)
- [Cognito: resource binding](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-define-resource-servers.html#cognito-user-pools-resource-binding)
- [Cognito: the authorize endpoint](https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html)
- [AWS re:Post: `none` missing from the discovery document](https://repost.aws/questions/QUluNP4YJpRPaPPhaigWuNtg/cognito-oidc-discovery-omits-none-from-token-endpoint-auth-methods-supported-when-cimd-is-enabled)
- [AWS re:Post: ChatGPT's document is refused](https://repost.aws/questions/QUHA7_xyNPRbabazb52Osokg/cognito-cimd-accept-public-clients-that-list-none-in-token-endpoint-auth-methods-supported-advertise-none-return-iss-rfc-9207)
- [Lambda pricing](https://aws.amazon.com/lambda/pricing/), [function URLs](https://docs.aws.amazon.com/lambda/latest/dg/urls-configuration.html) and [ECR pricing](https://aws.amazon.com/ecr/pricing/)
- [Neon plans](https://neon.com/docs/introduction/plans)
- [ECS Express Mode](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/express-service-overview.html) and [App Runner's closure](https://docs.aws.amazon.com/apprunner/latest/dg/apprunner-availability-change.html)
- [MCP specification: client registration](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization/client-registration)
