# GSC + Gemini SEO Assistant

An open-source Streamlit app for Google Search Console analytics + Gemini SEO chat:
- **Public-ready Web OAuth** via `st.secrets` (no `credentials.json` or `token.json` committed to Git).
- **Per-user isolated sessions:** OAuth tokens and optional Gemini API keys live only in `st.session_state`.
- **Dynamic property picker:** users sign in with Google and select any Search Console property they can access.
- **Bring Your Own Gemini API Key** in the sidebar (so hosts don't pay for everyone's API usage).
- **Local mode + MCP server:** still supports local Desktop OAuth (`credentials.json` + `token.json`) for `mcp_server.py` / Gemini CLI.

## 1. Requirements

- Python 3.10+
- A Google Cloud project with **Google Search Console API** enabled
- A Google account with read access to at least one Search Console property
- (Optional) A Google AI Studio API key for the **Ask Gemini** tab

## 2. Deploy publicly on Streamlit Community Cloud (Recommended)

Never commit `credentials.json`, `token.json`, `.env`, or `.streamlit/secrets.toml`.
The `.gitignore` already excludes all of them.

### Step A: Create a Web Application OAuth Client
1. Open https://console.cloud.google.com/
2. Create/select a Google Cloud project and enable **Google Search Console API**.
3. Configure the **OAuth consent screen** (External for public users) and add only the read-only scope:
   `https://www.googleapis.com/auth/webmasters.readonly`
4. Create **OAuth Client ID → Web application**.
5. Add **Authorized redirect URIs**:
   - Production: `https://YOUR-APP-NAME.streamlit.app/`
   - Local testing (optional): `http://localhost:8501/`
6. Copy the generated **Client ID** and **Client Secret**.

> **Important (Google OAuth Verification):** `webmasters.readonly` is a sensitive scope.
> While your OAuth consent screen is in **Testing** mode, only manually added test users (up to 100) can sign in.
> To let *anyone* on the internet sign in without a test-user restriction or unverified-app warning, publish the consent screen and submit it for Google OAuth verification (requires a privacy policy URL, verified domain, and short demo video).

### Step B: Push the repo and configure Streamlit Secrets
1. Push this repository to a public GitHub repo (verify `credentials.json`, `token.json`, and `.env` are NOT tracked).
2. Deploy on https://share.streamlit.io/ with main file path `app/main.py`.
3. In Streamlit Cloud → **App settings → Secrets**, paste the contents of [secrets.toml.example](secrets.toml.example) with your real values:

```toml
[google_oauth]
client_id = "YOUR_WEB_OAUTH_CLIENT_ID.apps.googleusercontent.com"
client_secret = "YOUR_WEB_OAUTH_CLIENT_SECRET"
redirect_uri = "https://YOUR-APP-NAME.streamlit.app/"

# Optional: leave GEMINI_API_KEY unset so each visitor enters their own key in the sidebar.
GEMINI_MODEL = "gemini-3.8-flash"
```

Visitors can now open your app URL, click **Sign in with Google**, choose their Search Console property, and optionally paste their own Gemini API key in the sidebar.

## 3. Run locally

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1

pip install -r requirements.txt
streamlit run app/main.py
```

You have two ways to authenticate locally:
- **Test public Web OAuth locally:** copy `secrets.toml.example` to `.streamlit/secrets.toml`, set `redirect_uri = "http://localhost:8501/"`, and add `http://localhost:8501/` to your Web OAuth client's redirect URIs.
- **Local Desktop OAuth mode (also needed for `mcp_server.py`):** create a **Desktop app** OAuth client in Google Cloud Console, save it as `credentials.json` in the project root, copy `.env.example` to `.env`, and run `streamlit run app/main.py` or `mcp_server.py`. On first run, a browser window opens for OAuth and creates `token.json`.

Use the exact property identifier if entering manually:
- Domain property: `sc-domain:example.com`
- URL-prefix property: `https://www.example.com/`

## 5. Use the same GSC tools from Gemini CLI

Install Gemini CLI using Google's current installation instructions:
https://github.com/google-gemini/gemini-cli

From this project directory, first authenticate GSC once by running the Streamlit app
and completing OAuth. Then add this to `~/.gemini/settings.json` (merge it with any
existing settings; do not overwrite other configuration):

```json
{
  "mcpServers": {
    "gsc-seo": {
      "command": "/ABSOLUTE/PATH/TO/PROJECT/.venv/bin/python",
      "args": ["/ABSOLUTE/PATH/TO/PROJECT/mcp_server.py"]
    }
  }
}
```

On Windows, use the absolute path to `.venv\\Scripts\\python.exe`.
The server reads `.env` and `token.json` from its working directory. If Gemini CLI
does not launch it from the project root, add `"cwd": "/ABSOLUTE/PATH/TO/PROJECT"`
to the server configuration if supported by your installed CLI version.

Restart Gemini CLI and ask:
- "Use gsc_summary for sc-domain:example.com and explain the last 28 days."
- "Use gsc_performance grouped by page for the last 28 days. Find low-CTR opportunities."

Gemini CLI supports MCP servers through its `mcpServers` settings. This is distinct
from adding a custom app to the Gemini consumer website.

## 6. Important limitations and safe use

- Search Console API results are not a complete export of every query. Google applies
  data availability and row limits; the API returns top rows for the requested grouping.
- Search Console data is delayed. This starter ends its default reporting window three
  days before today to reduce partial-day data.
- The app fetches data when you click the button. It does not yet save historical snapshots.
- Never commit `.env`, `credentials.json`, or `token.json`.
- Do not expose this local Streamlit app publicly without adding authentication,
  HTTPS, secure secret storage and per-user OAuth isolation.
- Gemini free-tier quotas and available models can change. Do not send sensitive data
  to an AI service unless you are comfortable with its data terms.

## 7. Troubleshooting

**Access denied / insufficient permissions:** confirm the signed-in Google account has
at least read access to the exact Search Console property.

**API not enabled:** enable Search Console API in the same Cloud project as the OAuth
client, then retry.

**Redirect or OAuth error:** use Desktop app credentials, not a Web application client.
If the consent screen is in Testing, add the Google account as a test user.

**Model not found / quota error:** choose a model listed in your AI Studio account and
check its current free-tier quota and billing status.
