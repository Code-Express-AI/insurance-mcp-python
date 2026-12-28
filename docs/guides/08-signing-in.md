# Guide 8: signing in with OAuth

## Document scope

This is the guide for [video 8 on YouTube](https://www.youtube.com/watch?v=qlsZqVhp_DI), where people sign in to the MCP server with their own username and password, instead of using a shared bearer token. The sign-in pages come from [Amazon Cognito](https://aws.amazon.com/cognito/), AWS's sign-in service.

You need [guide 7](07-deploying-to-the-cloud.md) done first: the database on Neon and the server on AWS Lambda.

We add two people: you, who can see every customer, and Paddy-Paws, a dog, who can see only the customers in Colorado. Use anyone you like for the second person, as long as they have an email address you can read.

## Why change from tokens?

A bearer token is a shared password. It names a client, such as `claude`, not a person, and anyone who has a copy can use it.

With sign-in:

- **The server knows who's asking.** Two people using the same assistant can get different answers, through [row-level security](06-database-deep-dive.md#row-level-security).
- **Nobody pastes a token into a settings file.** The assistant opens your browser, and you sign in.
- **The access token expires after an hour.** A stolen one stops working soon after.

## How it works

1. Your assistant calls the server without a token, and gets `401`.
2. It reads a small public page on the server, `/.well-known/oauth-protected-resource`, which says where to sign in.
3. It opens Cognito's sign-in page in your browser.
4. You sign in, and Cognito gives the assistant an access token.
5. The assistant sends that token with every request, and the server checks it each time.

The server never sees your password. Cognito checks it, and the server checks only the token.

### How Cognito knows the assistant

Normally, each AI client has to be registered with the sign-in service before it can be used, and you copy the ID it's given into the client's settings. **Client ID metadata documents (CIMD)** remove that step. The client's ID is a web address, and the page at that address describes the client:

- Claude Code: <https://claude.ai/oauth/claude-code-client-metadata>
- VS Code (Copilot): <https://vscode.dev/oauth/client-metadata.json>

Open one in your browser and you'll see a few lines of JSON. The important part is `redirect_uris`: the only places Cognito may send you back to after you sign in.[^return-url]

You give Cognito a list of the addresses you accept. A client that isn't on it is refused.[^address-not-program] A client that can't use CIMD can still be set up the old way (pre-registration).[^fallback]

## Set up Cognito

You'll create five things, all in the AWS console:

| What | Why |
|---|---|
| A **user pool** | The list of people who can sign in |
| An **app client** | The settings the assistants sign in with (Claude Code and VS Code share it) |
| A **resource server** | Stands for your MCP server, so each token says which server it's for |
| A **CIMD policy** | The list of assistants you accept: Claude Code and VS Code |
| **Users** | You, and another email address you have access to |

Use the same region as your Lambda function. Check it in the top right of the console.

### 1. Create the user pool

In the AWS console, type `cognito` in the search box and choose **Cognito**. On its first page, click **Get started for free in less than five minutes**, or **Create user pool** if you've used Cognito before.

Cognito sets up the user pool and its first app client together. It calls the app client an **application**.

1. **Application type:** **Single-page application (SPA)**.[^spa]
2. **Name your application:** `insurance-mcp`

   ![Application type, with Single-page application and the name insurance-mcp highlighted](images/08-cognito-app-type.png)

3. **Options for sign-in identifiers:** tick **Username** only. The username goes into each token, so the audit log can show who asked.
4. **Self-registration:** untick **Enable self-registration**. Otherwise anyone on the internet could sign up.
5. **Required attributes for sign-up:** choose **email**. Cognito needs an email address to send each person their first password.

   ![Configure options, with Username ticked, self-registration unticked and email chosen](images/08-cognito-options.png)

   > **The sign-in identifiers and the required attributes can't be changed later.** To change them, you'd have to delete the user pool and start again.
   >
   > **Self-registration can be changed.** If you left it on, open the user pool, click **Sign-up** in the menu, and find **Self-service sign-up** at the bottom of the page. Click **Edit**, switch self-registration off and save. **Self-registration** should then say **Disabled**.

6. **Add a return URL:** leave it empty. You'll set it in [step 4](#4-set-the-callback-url-and-the-scope).
7. Click **Create user directory**.

   ![The return URL left empty, and the Create user directory button highlighted](images/08-cognito-return-url.png)

Cognito then shows a quick setup guide with example code for React and other web frameworks. You don't need it: scroll up and click **Amazon Cognito** in the breadcrumbs at the top, then **User pools**.

### 2. Rename the user pool and note its ID

Cognito gives the pool a name like `User pool - abc123`. Click it, then **Rename**, and call it `insurance-mcp`.

![The user pool's overview, with Rename, the User pool ID and the App clients, Resource servers and MCP auth menu items highlighted](images/08-cognito-overview.png)

Make a note of the **User pool ID**, such as `eu-north-1_AbCdEfGhI`. You'll need it later, when you change the Lambda function's environment variables to use Cognito, in [Change the server](#change-the-server).

The menu on the left has the three pages you need next: **App clients**, **Resource servers** and **MCP auth**.

### 3. Create the resource server

A resource server is Cognito's name for an API that tokens are made for: here, your MCP server.

1. In the menu, click **Resource servers**, then **Create resource server**.

   ![The Resource servers page, with the menu item and Create resource server highlighted](images/08-cognito-resource-servers.png)

2. **Resource server name:** `insurance-mcp`
3. **Resource server identifier:** your function URL with `/mcp` at the end, and no `/` after it:

   ```text
   https://URL_ID.lambda-url.REGION.on.aws/mcp
   ```

   This is the address your assistants connect to. It goes into each token, and the server refuses a token made for any other address. Check it carefully: **it can't be changed later.**

4. Under **Custom scopes**, click **Add another**. **Scope name:** `mcp.read`, **Description:** `Read insurance data`. A scope is one thing a token allows. Ours has only one, because the server only reads.
5. Click **Create resource server**.

![Create resource server, with the name, the identifier, the scope mcp.read and the Create resource server button highlighted](images/08-cognito-create-resource-server.png)

In tokens, the scope appears as the identifier and the scope name together: `https://URL_ID.lambda-url.REGION.on.aws/mcp/mcp.read`.

### 4. Set the callback URL and the scope

The app client was made in step 1, before the `mcp.read` scope existed, so the app client can't ask for the `mcp.read` scope yet. In this step, you add the `mcp.read` scope to the app client, and replace the sample callback URL that Cognito puts in.

1. In the menu, click **App clients**, then `insurance-mcp`.
2. Open the **Login pages** tab and click **Edit**.

   ![The app client's Login pages tab, with the tab, the Edit button and the sample callback URL highlighted](images/08-cognito-login-pages.png)

3. **Allowed callback URLs:** Cognito puts in a sample address, ending in `cloudfront.net`. Replace it with:

   ```text
   http://localhost:8080/callback
   ```

   ![The callback URL field, with http://localhost:8080/callback](images/08-cognito-callback.png)

   Claude Code and VS Code never use this callback URL.[^callback-url] This callback URL is only for the fallback.[^fallback]

4. Scroll down to **OpenID Connect scopes.** Remove **Email** and **Phone**, and keep **OpenID**. Nothing here needs a person's email address or phone number.
5. **Custom scopes:** choose the one ending in `/mcp/mcp.read`. If it isn't in the list, click the refresh button next to it.
6. Click **Save changes**.

![The scopes, with OpenID, the mcp.read scope and the Save changes button highlighted, and the function URL covered](images/08-cognito-scopes.png)

### 5. Create the CIMD policy

1. In the menu, click **MCP auth**.
2. Leave **Dynamic client registration** as it is: **Disabled**.[^dcr]
3. Click **Create CIMD policy**.

   ![The MCP auth page, with Create CIMD policy and the Disabled dynamic client registration highlighted](images/08-cognito-mcp-auth.png)

4. **Policy name:** `insurance-mcp`
5. **URL patterns:** add the two addresses from [How Cognito knows the assistant](#how-cognito-knows-the-assistant), one in each box, in full:

   ```text
   https://claude.ai/oauth/claude-code-client-metadata
   https://vscode.dev/oauth/client-metadata.json
   ```

   Don't use a `*`, even though the page says you can. `https://claude.ai/*` would accept any page on that site, including ones that aren't Claude Code's.

6. **Cache duration:** `86400`. That's one day, the shortest Cognito allows. Cognito keeps a copy of each document for that long, so if Anthropic or Microsoft change theirs, Cognito sees it the next day.
7. **App client:** `insurance-mcp`. The assistants sign in with its settings.
8. Click **Create CIMD policy**.

![Create CIMD policy, with the name, the two URLs, the cache duration, the app client and the Create CIMD policy button highlighted](images/08-cognito-cimd-policy.png)

### 6. Add the users

1. In the menu, click **Users**, then **Create user**.
2. **Invitation message:** **Send an email invitation**.
3. **User name:** `liam`, or your own name. Lowercase is easiest: it's what you'll type to sign in, and what the audit log shows.
4. **Email address:** your own, and tick **Mark email address as verified**. Cognito won't email an address that isn't verified.
5. **Temporary password:** **Generate a password**.
6. Click **Create user**.

![Create user, with Send an email invitation, the user name, the email address, Generate a password and Create user highlighted, and the email address covered](images/08-cognito-create-user.png)

Do the same again for the second person: `paddy-paws`, with their email address.

Each person gets an email with their username and a temporary password:

![An email from no-reply@verificationemail.com: Your username is paddy-paws and temporary password is, with the password covered](images/08-cognito-invitation-email.png)

- **The email looks like spam.** The email comes from `no-reply@verificationemail.com` and is one line long. Check your junk folder if the email doesn't arrive. In production, you'd change the wording under **Messaging** > **Message templates**, and send from your own address with Amazon SES (a paid service).
- **The temporary password works once.** You choose a new password the first time you sign in, and the password you choose doesn't run out. The temporary password runs out after 7 days: after that, use **Reset password** in the user's **Actions** menu to send a new temporary password, which also lasts 7 days.

### 7. Choose which customers each person sees

In [guide 6](06-database-deep-dive.md#row-level-security), the database decided which customers each **token** sees, with row-level security. Now the database decides for each **person**, by the person's `sub`: the ID Cognito gave them, which never changes.[^sub]

1. In **Users**, click each person, and copy their **User ID (Sub)** with the copy button.

   ![The user's page, with the User ID (Sub) and its copy button highlighted, and the email address covered](images/08-cognito-user-sub.png)

2. In Neon's **SQL Editor**, with the `neondb` database, run this with your two subs in place of the examples. You get every state, and Paddy-Paws gets Colorado only:

   ```sql
   set role insurance_owner;

   insert into insurance.caller_states (caller_key, state) values
       -- liam: every state
       ('11111111-aaaa-bbbb-cccc-111111111111', 'TX'),
       ('11111111-aaaa-bbbb-cccc-111111111111', 'OK'),
       ('11111111-aaaa-bbbb-cccc-111111111111', 'CO'),
       ('11111111-aaaa-bbbb-cccc-111111111111', 'NM'),
       ('11111111-aaaa-bbbb-cccc-111111111111', 'AZ'),
       -- paddy-paws: Colorado only
       ('22222222-aaaa-bbbb-cccc-222222222222', 'CO');

   reset role;
   ```

   `set role insurance_owner` is needed because that role owns the table. A sub that isn't in the table sees no customers at all, so a new user sees nothing until you add them here.

Cognito is done.

## Change the server

The code is already in the repo: [`auth.py`](../../server/src/insurance_mcp/auth.py) checks each token, and the server publishes the page from step 2 of [How it works](#how-it-works). You switch it on with two settings.

In Lambda, open your function, then **Configuration** > **Environment variables** > **Edit**:

1. **Remove `MCP_TOKENS`.** The server won't start with both, so a token left over from guide 7 can't get in.
2. Add these two:

   | Key | Value |
   |---|---|
   | `COGNITO_USER_POOL_ID` | The User pool ID from [step 2](#2-rename-the-user-pool-and-note-its-id), such as `eu-north-1_AbCdEfGhI` |
   | `MCP_SERVER_URL` | The resource server identifier from [step 3](#3-create-the-resource-server), exactly: `https://URL_ID.lambda-url.REGION.on.aws/mcp` |

3. Leave `READER_DATABASE_URL` and `ALLOWED_HOSTS` as they are, and click **Save**.

[Wake it up](07-deploying-to-the-cloud.md#9-wake-it-up) as in guide 7: `/health` should say `{"status":"ok"}`. If you get an error instead, open **Monitor** > **View CloudWatch logs** in your Lambda function. A wrong setting is named there, without showing its value.

The image doesn't change: the same code runs with tokens or with Cognito, depending on its settings.

### What the server checks

Every request needs an access token, and the server checks six things in it:

| In the token | Must be | Why |
|---|---|---|
| Signature | Made by your user pool | Nobody else can make a token that passes |
| `iss` (issuer) | Your user pool | A token from another pool is refused |
| `aud` (audience) | `MCP_SERVER_URL` | A token made for another server is refused |
| `exp` (expiry) | Not in the past | A stolen token stops working within the hour |
| `token_use` | `access` | Cognito's other token, the ID token, only says who you are |
| `scope` | Includes `mcp.read` | The token must allow this server to be used |

The server fetches your pool's public keys to check signatures, and keeps them, so this doesn't slow down each request.

**Where does `aud` come from?** When the assistant asks Cognito for a token, it names the server it wants the token for: the address it connected to. Cognito accepts only addresses it knows as resource servers, and writes that one into `aud`. That's why the resource server identifier, `MCP_SERVER_URL` and the address in your assistant must all match exactly.

## Connect Claude Code and Copilot

Use the same address as before: your function URL with `/mcp` at the end. There's no token anywhere.

### Claude Code

In a terminal, in the project folder, remove the server from guide 7 and add it again without the token:

```bash
claude mcp remove insurance-cloud
claude mcp add --transport http insurance-cloud https://URL_ID.lambda-url.REGION.on.aws/mcp
```

Start Claude Code, run `/mcp`, choose `insurance-cloud`, and choose **Authenticate**. Your browser opens Cognito's sign-in page:

![Cognito's Sign in page, with the username liam](images/08-cognito-sign-in.png)

Sign in with your username and the temporary password. The first time, Cognito asks you to choose a new password:

![Cognito's Change password page](images/08-cognito-change-password.png)

Then you'll see this, and you can close the tab:

![Authentication successful. You can close this tab and return to Claude Code.](images/08-claude-success.png)

Back in Claude Code, `/mcp` shows `insurance-cloud` as connected.

### Copilot

In VS Code, run **MCP: Open User Configuration** and choose **Copilot Global**. In `insurance-cloud`, delete the `headers` part, so it looks like this:

```json
"insurance-cloud": {
  "type": "http",
  "url": "https://URL_ID.lambda-url.REGION.on.aws/mcp"
}
```

Above the server, VS Code shows **Authentication Required**. Click it, then **Open**, and sign in as the second person, `paddy-paws`. When you're done, your browser asks to go back to VS Code:

![Open Visual Studio Code? with the Open Visual Studio Code button](images/08-vscode-return.png)

Click **Open Visual Studio Code**. Run **MCP: List Servers** to check that `insurance-cloud` is running.

### Try it

Ask both assistants the same question:

> Use the insurance-cloud MCP service to find Maria Garcia.

You see her: she lives in San Antonio, Texas. Paddy-Paws sees only Colorado, so Copilot finds nobody. Same server, same question, different answers, because they're different people.

Then ask both about Eleanor Rutherford, who lives in Denver, Colorado. Both of you can see her.

**Check the audit log.** In Neon's **SQL Editor**:

```sql
select occurred_at, caller, caller_key, tool_name
from insurance.audit_log order by occurred_at desc limit 5;
```

`caller` shows the username, `liam` or `paddy-paws`, and `caller_key` shows their sub: the key the database used to choose which customers they see.

## Check that it's locked down

Use your own address. On Windows, type `curl.exe` instead of `curl`.

**No token** gets `401`:

```bash
curl -i -X POST https://URL_ID.lambda-url.REGION.on.aws/mcp
```

**An old bearer token from guide 7** also gets `401`. The server no longer has a list of tokens, so there's nothing for it to match:

```bash
curl -i -X POST https://URL_ID.lambda-url.REGION.on.aws/mcp -H "Authorization: Bearer YOUR_OLD_TOKEN"
```

**The sign-in page is public,** and has nothing secret in it. It names your user pool and the scope to ask for:

```bash
curl https://URL_ID.lambda-url.REGION.on.aws/.well-known/oauth-protected-resource/mcp
```

Cognito also refused each of these when we tried them with a test server:

- A client whose address isn't in the CIMD policy.
- Claude Code's address, but asking to send the sign-in back to a different website.
- A token for a server the user pool doesn't know.

The [tests](../../tests/server/test_cognito.py) check the server's side: a token that's expired, signed by someone else, made for another server, missing the scope, or an ID token instead of an access token is refused every time.

## Honest limits

This is a good setup for a demo. For real customer data, know what's still missing:

- **Anyone can try to sign in.** Cognito's managed pages slow down repeated wrong passwords, but there's no multi-factor authentication. Cognito can add it, with an authenticator app, in the user pool's sign-in settings.
- **A signed-in person can use any assistant on the list.** The CIMD policy limits where sign-ins are sent, not what software you use. That's fine: the person still needs a username and password, and sees only their own customers.
- **A token can't be taken back.** If you disable a user, their access token works until it runs out, for up to an hour. Cognito can't refuse it any sooner, because the server checks it without asking Cognito.
- **The database still trusts the server** to say who's calling, as in guide 6. Anyone with the `mcp_reader` password can set any sub they like.

## Remove everything

When you've finished:

1. **The user pool.** It's protected from deletion by default: open it, find **Deletion protection** in its settings, and switch it off. Then go to **Branding** > **Domain**, and delete the domain under **Actions**. Last, on the **Overview** page, click **Delete user pool**.
2. **The connections:** run `claude mcp remove insurance-cloud`, and delete `insurance-cloud` from Copilot's configuration. In VS Code, also sign out under the **Accounts** menu, in the bottom left.
3. **Everything from guide 7,** if you're done with that too: see its [Remove everything](07-deploying-to-the-cloud.md#remove-everything).

To go back to tokens instead, delete the two Cognito settings in Lambda and put `MCP_TOKENS` back.

[^return-url]: **The return URL**, also called the redirect URI or callback URL. When you've signed in, Cognito sends your browser back to this address, with a one-time code that the assistant swaps for a token. For Claude Code and VS Code, it's an address on your own computer, such as `http://localhost:33418/`, where the assistant is waiting. That's why the list in the metadata document matters: Cognito only sends codes there, so a website pretending to be Claude Code can't receive one. The code is also useless on its own: the assistant made a secret before the sign-in started (this is called PKCE), and Cognito only swaps the code for a token if it's sent with that secret.

[^address-not-program]: **The list names an address, not a program.** Anything can say its client ID is `https://claude.ai/oauth/claude-code-client-metadata`. What it can't do is change the return addresses in that document, which Anthropic controls. So the CIMD policy really says "send sign-ins only to the places Claude Code's document lists", and those are on the computer of the person signing in. It decides where the code goes, not who's asking.

[^callback-url]: **Why `http://localhost:8080/callback`?** Cognito won't save an app client without at least one callback URL, so the field can't be left empty. Claude Code and VS Code both use CIMD, and each assistant's metadata document lists that assistant's own return URLs. Cognito checks the return URL against the metadata document, so for Claude Code and VS Code the app client's **Allowed callback URLs** are never used. The list only matters for an assistant set up the old way (pre-registration), with the app client's ID. Claude Code can be set up that way with `--callback-port 8080`, and then waits for the sign-in code on your computer at `http://localhost:8080/callback`. Port 8080 is just a common choice: any free port works, as long as the port in `--callback-port` and the port in this URL match. The address is safe, because `localhost` is always the computer of the person signing in, so a sign-in code sent there can't reach anyone else.

[^fallback]: **Assistants that can't use CIMD.** These need the app client's ID, from **App clients** in Cognito, and a return URL that's in the app client's **Allowed callback URLs**. Claude Code can work this way too, with `claude mcp add ... --client-id APP_CLIENT_ID --callback-port 8080`, which uses the `http://localhost:8080/callback` address from step 4. A web-based assistant, such as ChatGPT, sends you back to a page on its own website, so that address would go in the list instead. We haven't tried it: ChatGPT's custom MCP connectors need a paid plan, and this course sticks to tools you can use for free.

[^spa]: **Why a single-page application?** The type decides whether the app client has a client secret: a password for the app itself, on top of the person's. A web server can keep a secret, but an assistant on your computer can't, because anyone with the program could find it. A single-page application runs in your browser, in the same position as an assistant, so Cognito makes it a **public** client with no secret, and the authorization code grant that the assistants use. That's what we need.

[^sub]: **Why the sub and not the username?** If you delete a user, someone else can be created later with the same username. They'd get a new sub, so they can't inherit the old person's states. The audit log keeps both: `caller` shows the username, so it's readable, and `caller_key` shows the sub, which is what decided the customers.

[^dcr]: **Dynamic client registration** lets any client register itself with Cognito, with no list to check against. It came first, and the MCP specification now prefers CIMD, so leave it off.
