# Guide 7: deploying to the cloud

## Document scope

This is the guide for [video 7 on YouTube](https://www.youtube.com/watch?v=6GJ-5vV_nPM), where we deploy the MCP server to the cloud. It's in two parts:

1. **The database,** deployed to [Neon](#neon).
2. **The MCP server,** deployed to [AWS](#aws) as a Lambda function. Clients connect with bearer tokens, as they do now in your local setup. Signing in with OAuth is covered in guide 8, but you'll need to complete the setup in this guide first.

We recommend the [quickstart](../../README.md#quickstart-part-1-mcp) and the other guides first, because they explain what you're deploying. But you can also jump straight in: clone the repo and deploy.

**We use the Neon and AWS consoles wherever we can,** and go through them step by step. You could do most of this with a list of commands, but it's easy to paste those in without knowing what they do. Clicking through the console takes a little longer, but you see what you're creating, how the pieces fit together, and where to look when something goes wrong.

## Before you start

> **Run every command in this guide from the project folder,** `insurance-mcp-python`. Otherwise they won't find the project's files. They all work on macOS, Linux and Windows (PowerShell), unless we say otherwise.

If you haven't done the quickstart, install the [prerequisite software](../../README.md#try-it-for-free), then get the code and copy the settings:

```bash
git clone https://github.com/Code-Express-AI/insurance-mcp-python.git
cd insurance-mcp-python
cp .env.example .env
```

The commands that build the cloud database read its two connection strings from a file called `.env.cloud`. Make it by copying the example. Don't fill in the example itself, because that one is in git:

```bash
cp .env.cloud.example .env.cloud
```

`.env.cloud` is in `.gitignore`, so git won't check in your passwords by mistake. Your `.env`, which is also git-ignored, doesn't change, so your local setup keeps working. The commands below that need the cloud database say so with `--env-file .env.cloud`.

Once the deployment is complete, we advise storing the passwords in a password manager and deleting `.env.cloud`, in case you upload it to git by mistake.

## Neon

[Neon](https://neon.com/) hosts PostgreSQL in the cloud, so the database needs no server of your own. The [free plan](https://neon.com/docs/introduction/plans) is enough for this project.

Neon doesn't sponsor us. We just like what they offer, and the free plan is generous: 1 GB of storage for each project, and up to 20 GB in total (checked in December 2026).

### 1. Create the project

Sign up at [neon.com](https://neon.com/), then click **New project**:

- **Project name:** `insurance-mcp`
- **Region:** the one nearest to you. If you already have an AWS account, choose the one nearest to your AWS region instead, because the MCP server will run there.
- **Services:** leave only **Postgres database** switched on.

![Neon's Create project dialog, with the project name and the Postgres database option highlighted](images/07-neon-create-project.png)

Click **Create project**. Neon then offers a prompt for your coding agent: ignore it, and just click **Go to project**.

### 2. Find the connection string

1. Click **Connect**.
2. Switch **Connection pooling** off.
3. Leave this window open: you'll copy the connection string in step 4.

![Neon's Connect window, with the Connect button and the Connection pooling switch highlighted](images/07-neon-connect.png)

**Why no connection pooling?** A pool keeps a few database connections open and reuses them, because opening a new one for every request is slow. Our MCP server already has its own pool, so it doesn't need a second one in front of the database. Neon's is meant for apps that open a lot of connections.

### 3. Make a password for `mcp_reader`

```bash
uv run python -c "import secrets; print(secrets.token_urlsafe(24))"
```

### 4. Fill in the two connection strings

In Neon's **Connect** window, click **Copy snippet**. This copies the whole connection string, including the admin password.

![The bottom of Neon's Connect window, with Copy snippet highlighted](images/07-neon-copy-snippet.png)

In `.env.cloud`, paste it after the `=` on **both** lines, replacing what's there. Then, on the `READER_DATABASE_URL` line only, change the login:

1. Replace `neondb_owner` with `mcp_reader`.
2. Replace the password, between the `:` and the `@`, with the one from step 3.

The two lines should now look like this, with no spaces or quotes:

```text
ADMIN_DATABASE_URL=postgresql://neondb_owner:ADMIN_PASSWORD@HOST/neondb?sslmode=require&channel_binding=require
READER_DATABASE_URL=postgresql://mcp_reader:READER_PASSWORD@HOST/neondb?sslmode=require&channel_binding=require
```

### 5. Build the database

**First, create the database and load the data.** This takes up to a minute:

```bash
uv run --env-file .env.cloud python -m insurance_database.setup_db --plain-password
```

It creates the tables, the functions and the `mcp_reader` login, then loads the made-up insurance data: about 12,000 customers, 15,000 policies, 15,000 claims and 76,000 adjusters' notes. At the end it logs in once as `mcp_reader`, to check your second connection string. If all is well, it says `Database ready.`

`--plain-password` is needed because Neon doesn't accept a password that's already hashed, which is how we normally send it. The connection is still encrypted.

If uv prints `Failed to parse environment file`, stop and fix `.env.cloud` first. Otherwise the command uses your local database instead.

**Then, load the policy booklets.** This usually takes a few seconds, or longer the first time, when it downloads the embedding model (90 MB):

```bash
uv run --env-file .env.cloud python -m insurance_database.embed --booklets-only
```

The booklets say what each type of policy covers. The command splits them into 37 sections and stores an embedding for each one: a list of numbers that stands for what the text means. That's how the assistant finds the right section for a question like "Am I covered for flood damage?" It's all this guide needs.

**Optional: search the claims by meaning too.** This is the big one, at around 15 minutes, depending on your computer and internet connection. It does the same for every claim and adjuster's note, more than 90,000 texts:

```bash
uv run --env-file .env.cloud python -m insurance_database.embed
```

Only this kind of question needs it: "Find claims where the car was hit while parked at a supermarket." You can stop it at any time with `Ctrl+C`: run it again and it carries on where it left off. The whole database is then about 230 MB, well inside Neon's free 1 GB.

### 6. Check that it's locked down

In Neon, open **SQL Editor** and check that the database is `neondb`. Paste in each query below and click **Run**.

![Neon's SQL Editor, with the menu item, the neondb database and the Run button highlighted](images/07-neon-sql-editor.png)

You're the admin here, so you can ask what the server's login, `mcp_reader`, is allowed to do.

**Which functions can it run?** All 14, so every row says `t` (true): one function for each of the 13 tools, and one that writes the audit log.

```sql
select p.proname as function,
       has_function_privilege('mcp_reader', p.oid, 'execute') as reader_can_run
from pg_proc p
where p.pronamespace = 'mcp'::regnamespace
order by p.proname;
```

**Which tables can it read?** None, so every row says `f` (false):

```sql
select c.relname as table_name,
       has_table_privilege('mcp_reader', c.oid, 'select') as reader_can_read
from pg_class c
where c.relnamespace = 'insurance'::regnamespace and c.relkind = 'r'
order by c.relname;
```

Now open **Tables**. The `insurance` schema has all the tables, and an **RLS** badge marks the ones with row-level security. The `mcp` schema looks empty, because it contains only functions, and this page doesn't show those.

The database is done. You can now close the Neon tab in your browser.

## AWS

The server runs on [AWS Lambda](https://aws.amazon.com/lambda/), which starts it when a request comes in and stops it when things go quiet. You pack the server into a container image, upload the image, and create a Lambda function from it.

You need Docker running, as in the quickstart.

### 1. Create an AWS account

Sign up at [aws.amazon.com/free](https://aws.amazon.com/free/) and choose the **Free** plan. AWS may ask for a card and make a $1 check (Jeff's wedding was expensive: you're donating to a good cause, and he needs it). You get $100 of credit, and the plan ends after six months or when the credit runs out, whichever comes first. It can't charge you.

Already have an AWS account? You don't get the credit, so check the prices first. At this size, the cost should be close to nothing.

Then protect the account:

- **Turn on multi-factor authentication (MFA)** for your AWS sign-in. This login controls everything else.
- **Add a billing alert.** In the AWS console, search for **Budgets**, then **Create budget** > **Use a template (simplified)** > **Zero spend budget**. Enter your email address and click **Create budget**.

> **The alert sends an email. It doesn't stop anything.** It also counts the cost after credits, so it's likely to stay quiet while your credit is paying. Check the credit left on the console's home page now and then. If you're worried about unexpected bills later on, the end of this guide shows how to [remove everything](#remove-everything).

### 2. Install the AWS command line and sign in

- **macOS:** `brew install awscli`
- **Windows:** `winget install Amazon.AWSCLI`, then open a new terminal
- **Linux:** follow [AWS's instructions](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)

Then sign in:

```bash
aws login
```

1. **AWS Region:** type your own region. To find it, open **Lambda** in the AWS console and look in the address bar for `region=`, for example `region=eu-north-1`. Don't accept the suggested `us-east-1` unless it's yours.

   ![The address bar of the Lambda page, with region=eu-north-1 highlighted](images/07-aws-region.png)

2. Your browser opens. There's no **Continue** button: click the name of your project, for example **New Project**.

   ![The AWS sign-ins page, with the project name New Project highlighted](images/07-aws-sign-in.png)

   When you see this message, close the tab and go back to the terminal:

   ![Your credentials have been shared successfully and can be used until your session expires. You can now close this tab.](images/07-aws-sign-in-done.png)

3. **Configure AWS skills and the AWS MCP server for your AI coding agent(s)?** Answer `n`. This guide doesn't need them.

You can use any terminal from now on: your sign-in is saved on your computer until it expires. If a command later says it has expired, run `aws login` again.

### 3. Create a place for the image

Lambda runs your server from a container image, and AWS keeps those images in its **Elastic Container Registry** (ECR). Create a repository there, which is a folder for the image:

1. In the AWS console, type `ecr` in the search box and choose **Elastic Container Registry**.

   ![The AWS search box with ecr typed in, and Elastic Container Registry highlighted in the results](images/07-aws-search-ecr.png)

2. Under **Create a repository**, click **Create**.

   ![The Create a repository box, with the Create button highlighted](images/07-aws-ecr-create.png)

3. **Repository name:** `insurance-mcp`

   ![The Create a private repository page, with the repository name insurance-mcp highlighted](images/07-aws-repository-name.png)

4. Leave the other settings as they are, scroll down and click **Create**.

   ![The bottom of the page, with the Create button highlighted](images/07-aws-repository-create.png)

5. You should see this message, and your repository in the list:

   ![Successfully created private repository, insurance-mcp](images/07-aws-repository-created.png)

6. Click the copy button next to its **URI**, and make a note of it: that's the address you'll upload the image to.

   ![The new repository in the list, with the copy button next to its URI highlighted](images/07-aws-repository-uri.png)

It looks like this:

```text
ACCOUNT_NUMBER.dkr.ecr.REGION.amazonaws.com/insurance-mcp
```

### 4. Build and upload the image

Build it from the project folder. Don't miss the `.` at the end: it tells Docker to build from this folder.

```bash
docker buildx build --provenance=false -t insurance-mcp .
```

The [`Dockerfile`](../../Dockerfile) puts in the server and the embedding model. The database tools and your `.env` files stay out.

Now sign Docker in to AWS, give the image its AWS name, and upload it. Replace `ACCOUNT_NUMBER` and `REGION` with your own (3 commands):

```bash
aws ecr get-login-password --region REGION | docker login --username AWS --password-stdin ACCOUNT_NUMBER.dkr.ecr.REGION.amazonaws.com
docker tag insurance-mcp ACCOUNT_NUMBER.dkr.ecr.REGION.amazonaws.com/insurance-mcp:latest
docker push ACCOUNT_NUMBER.dkr.ecr.REGION.amazonaws.com/insurance-mcp:latest
```

The last command uploads about 220 MB, so it can take a few minutes.

**What have you just done?** The image is your server in a box: Python, the code and the embedding model, all packed together. It was only on your machine, and now there's a copy in ECR, which stores images much as GitHub stores code. Nothing is running yet. In the next step, you create a Lambda function from that image, and Lambda is what runs it.

Uploading a new image later doesn't change the running server, until you [tell Lambda to use it](#updating-the-server).

### 5. Create the function

First, check which kind of processor your image was built for. You'll need the answer in a moment:

```bash
docker version --format "{{.Server.Arch}}"
```

**Choose the image**

1. In the AWS console, type `lambda` in the search box and choose **Lambda**.

   ![The search results, with Lambda highlighted](images/07-aws-search-lambda.png)

2. Click **Create an Event Function**.

   ![The Lambda page, with the Create an Event Function button highlighted](images/07-aws-lambda-create.png)

3. Choose **Container image**, enter the name `insurance-mcp`, and click **Browse images**.

   ![The Create Event Function page, with Container image, the function name and Browse images highlighted](images/07-aws-function-image.png)

4. Choose the `insurance-mcp` repository, then the image tagged `latest`, and click **Select image**.

   ![The Select container image window, with the repository, the latest image and Select image highlighted](images/07-aws-select-image.png)

**Choose the processor**

5. Open **Additional settings**, at the bottom of the page.
6. **ARM64 architecture:** switch it on if the command above printed `arm64`. Leave it off if it printed `amd64`.

**Limit what the server can do in AWS**

7. Switch on **Custom execution role**. A role is the set of permissions the server has inside your AWS account.
8. Choose **Create new role**, and keep the name AWS suggests.

   ![The Create role panel, with Create new role highlighted](images/07-aws-create-role.png)

9. Scroll down. Keep the default policy, `AWSLambdaBasicExecutionRole`, and choose **No additional policy**. The server can then write its logs, and do nothing else in your AWS account.

   ![The role's policies, with No additional policy highlighted](images/07-aws-role-policies.png)

10. Click **Create role**, at the bottom of the panel.

**Give it a web address**

11. Switch on **Function URL**.
12. Choose **NONE** and **BUFFERED**, leave CORS off, and click **Save**.

    ![The three switches that are on, and the function URL panel with NONE, BUFFERED and Save highlighted](images/07-aws-function-url.png)

    > **NONE sounds alarming.** It means that AWS doesn't check who's calling, because our server does: every request to `/mcp` needs a bearer token.

**Create it**

13. Check that all three switches are on, as in the picture. (**ARM64 architecture** stays off if your image is `amd64`.)
14. Click **Create Event Function**.

### 6. Give it more memory and time

Lambda starts every function with very little memory and a 3-second limit. Our server loads an embedding model, so it needs more of both.

1. On the function's page, open **Configuration** > **General configuration** and click **Edit**.
2. **Memory:** `2048` MB
3. **Timeout:** `1` min `0` sec
4. Click **Save**. The page should now look like this:

   ![The Configuration tab, with General configuration, Edit, Memory 2048 MB and Timeout 1 min highlighted](images/07-aws-memory.png)

### 7. Make the tokens

Run this once for each client, so each one gets its own token:

```bash
uv run python -m insurance_mcp.auth
```

Save both in your password manager. The next step needs them on one line, separated by a comma with no spaces:

```text
claude:TOKEN_1,copilot:TOKEN_2
```

Use these names exactly. The database looks them up to decide [which customers each one sees](06-database-deep-dive.md#give-each-client-its-own-token).

### 8. Add the settings

Under **Configuration** > **Environment variables**, click **Edit** and add three.

> **Notice that we only store the `mcp_reader` connection.** We never store the PostgreSQL admin connection, `ADMIN_DATABASE_URL`, because the server doesn't need it. If someone broke into the server, they'd find only the login that can't read a table.

| Key | Value |
|---|---|
| `READER_DATABASE_URL` | The `mcp_reader` connection string: in `.env.cloud`, everything after `READER_DATABASE_URL=` |
| `MCP_TOKENS` | The line of tokens from step 7 |
| `ALLOWED_HOSTS` | The function URL, without `https://` and without the `/` at the end |

The function URL is on the function's main page. Click **Save**, and you should see all three:

![The Environment variables page, with the three settings and their secret parts covered](images/07-aws-environment-variables.png)

This page shows your passwords and tokens in full, so cover them in any screenshot or video.

Nothing needs `.env.cloud` now: store its passwords in your password manager, then delete it.

### 9. Wake it up

Open your function URL in a browser, with `health` at the end:

```text
https://URL_ID.lambda-url.REGION.on.aws/health
```

You should see `{"status":"ok"}`. The first request after each new image can take over 20 seconds. After that, starting up after a quiet spell takes about 5.

If you get an error instead, open **Monitor** > **View CloudWatch logs**. A wrong setting is named there, without showing its value.

## Connect Copilot and Claude Code

The address is your function URL with `/mcp` at the end. If your local server is still running, stop it first: with two similar servers, an assistant can answer from the wrong one.

**Claude Code:** in a terminal, in the project folder, with your `claude` token:

```bash
claude mcp add --transport http insurance-cloud https://URL_ID.lambda-url.REGION.on.aws/mcp --header "Authorization: Bearer TOKEN"
```

Start a new session and run `/mcp` to check that `insurance-cloud` is connected.

**Copilot:** in VS Code, run **MCP: Open User Configuration** and choose **Copilot Global**. Add this inside `mcpServers`, with your `copilot` token:

```json
"insurance-cloud": {
  "type": "http",
  "url": "https://URL_ID.lambda-url.REGION.on.aws/mcp",
  "headers": {
    "Authorization": "Bearer TOKEN"
  }
}
```

Run **MCP: List Servers** to check that it's running.

Then ask either one:

> Use the insurance-cloud MCP service to get Eleanor Rutherford's policies. Check if she is covered for hailstorm damage.

Eleanor Rutherford has two cars, and only one of them is covered: the Subaru is, and the F-150 isn't. The first search can be slow, because the server loads the embedding model.

**Check the audit log.** In Neon's **SQL Editor**, look at the latest calls:

```sql
select * from insurance.audit_log order by occurred_at desc limit 5;
```

The `caller` column says `claude` or `copilot`, depending on which assistant made the call. Each token names its client, so you can always tell who asked what.

## Check that it's locked down

Your server is now on the public internet, so try to get in without a token. Use your own address. On Windows, type `curl.exe` instead of `curl`.

**No token** gets `401`:

```bash
curl -i -X POST https://URL_ID.lambda-url.REGION.on.aws/mcp
```

**A wrong host name** gets `403`. AWS refuses this one before it reaches the server:

```bash
curl -i -X POST https://URL_ID.lambda-url.REGION.on.aws/mcp -H "Host: evil.example.com"
```

**Guessing tokens** gets `401` up to ten times, then `429 Too Many Requests` (macOS and Linux):

```bash
for i in $(seq 12); do curl -s -o /dev/null -w "%{http_code} " -X POST https://URL_ID.lambda-url.REGION.on.aws/mcp -H "Authorization: Bearer wrong-token"; done; echo
```

**Then look at the logs,** under **Monitor** > **View CloudWatch logs**. Each request that reached the server and was refused has a line, with the caller's address and never the token.

## Honest limits

This is a good setup for a demo with synthetic data. For real customer data, know what's missing:

- **A token is a shared password.** Anyone who has it can use it, and it names a client, not a person. Real sign-in, with OAuth, fixes that.
- **Anyone can try to connect to the database.** Neon's free plan has no firewall. What protects it is encryption, long random passwords, and a server login that can't read a table. In production, add a firewall: Neon's IP Allow on a paid plan, or a database inside your own private network.
- **Anyone can send requests to the server.** They get a `401`, but each one still runs the function and uses up a little of your free allowance.
- **Rate limits are approximate.** Lambda can run several copies of the server, and each one keeps its own count.
- **Secrets are in Lambda's environment variables.** AWS encrypts them, but anyone who can open the function's settings can read them. In production, use AWS Secrets Manager, which costs money.

## Updating the server

After a code change, repeat [step 4](#4-build-and-upload-the-image). Then, in Lambda, open the **Code** tab, click **Deploy new image**, choose the new one, and [wake it up](#9-wake-it-up) again.

Delete the old image in ECR. Only the first 500 MB of storage is free, which is room for two.

## Remove everything

When you've finished, delete:

1. **The Lambda function** `insurance-mcp`. This also removes its public address.
2. **The ECR repository** `insurance-mcp`, with the images in it.
3. **The role,** in **IAM** > **Roles**. Its name starts with `insurance-mcp-role`.
4. **The logs,** in **CloudWatch** > **Log groups**: `/aws/lambda/insurance-mcp`.
5. **The Neon project** `insurance-mcp`: open it, then **Settings** > **General** > **Delete project**, at the bottom of the page. Neon keeps it for 7 days in case you change your mind, then deletes it for good.
6. **The connections:** run `claude mcp remove insurance-cloud`, and delete `insurance-cloud` from Copilot's configuration.
7. **`.env.cloud`,** if you still have it, and the passwords and tokens in your password manager.

Your local setup isn't affected.
