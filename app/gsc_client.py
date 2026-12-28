import base64
import hashlib
import hmac
import os
import secrets
import time
from datetime import date, timedelta
from pathlib import Path

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow, InstalledAppFlow
from googleapiclient.discovery import build

load_dotenv()

SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
CLIENT_FILE = os.getenv("GOOGLE_OAUTH_CLIENT_FILE", "credentials.json")
TOKEN_FILE = os.getenv("GSC_TOKEN_FILE", "token.json")
OAUTH_STATE_TTL_SECONDS = 900  # 15 minutes


def build_web_client_config(client_id: str, client_secret: str, redirect_uri: str) -> dict:
    """Build a Google OAuth 'web' client config dictionary from runtime settings."""
    return {
        "web": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [redirect_uri],
        }
    }


def make_oauth_state(client_secret: str) -> str:
    """Create a stateless HMAC-signed state token that survives Streamlit redirects."""
    payload = f"{int(time.time())}:{secrets.token_urlsafe(16)}"
    sig = hmac.new(
        client_secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    raw = f"{payload}:{sig}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def verify_oauth_state(state: str, client_secret: str, max_age: int = OAUTH_STATE_TTL_SECONDS) -> bool:
    """Verify HMAC signature and expiry of a stateless OAuth state token."""
    if not state or not client_secret:
        return False
    try:
        padded = state + "=" * (-len(state) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        ts_str, nonce, sig = decoded.split(":", 2)
        if not nonce:
            return False
        ts = int(ts_str)
    except (ValueError, UnicodeDecodeError):
        return False

    now = int(time.time())
    if ts > now + 60 or now - ts > max_age:
        return False

    payload = f"{ts_str}:{nonce}"
    expected = hmac.new(
        client_secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(sig, expected)


def _create_web_flow(client_id: str, client_secret: str, redirect_uri: str, state: str | None = None) -> Flow:
    """Create a confidential Web OAuth flow compatible with Streamlit page redirects."""
    config = build_web_client_config(client_id, client_secret, redirect_uri)
    # Confidential clients authenticate the token exchange with client_secret;
    # disabling PKCE avoids losing an ephemeral code_verifier across Streamlit reruns.
    return Flow.from_client_config(
        config,
        scopes=SCOPES,
        redirect_uri=redirect_uri,
        state=state,
        autogenerate_code_verifier=False,
    )


def create_auth_url(client_id: str, client_secret: str, redirect_uri: str) -> tuple[str, str]:
    """Generate a Google OAuth consent URL and signed CSRF state token."""
    state = make_oauth_state(client_secret)
    flow = _create_web_flow(client_id, client_secret, redirect_uri, state=state)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    return auth_url, state


def exchange_code_for_credentials(
    code: str,
    state: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
) -> Credentials:
    """Validate OAuth state and exchange the authorization code for per-session credentials."""
    if not verify_oauth_state(state, client_secret):
        raise ValueError("Invalid or expired sign-in state. Please try signing in again.")
    flow = _create_web_flow(client_id, client_secret, redirect_uri, state=state)
    flow.fetch_token(code=code)
    return flow.credentials


def refresh_credentials(creds: Credentials) -> Credentials:
    """Refresh expired OAuth credentials if a refresh token is available."""
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return creds


def get_service(creds: Credentials | None = None):
    """Build a read-only Search Console service.

    If `creds` is supplied (public Streamlit Web OAuth mode), credentials are kept
    in memory for that user only and never written to disk.
    Otherwise, falls back to local Desktop OAuth (`credentials.json` + `token.json`)
    for CLI tools such as `mcp_server.py`.
    """
    if creds is not None:
        creds = refresh_credentials(creds)
        if not creds or not creds.valid:
            raise ValueError("Your Google session has expired. Please sign in again.")
        return build("searchconsole", "v1", credentials=creds, cache_discovery=False)

    token_path = Path(TOKEN_FILE)
    local_creds = None

    if token_path.exists():
        local_creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if local_creds and local_creds.expired and local_creds.refresh_token:
        local_creds.refresh(Request())
        token_path.write_text(local_creds.to_json())

    if not local_creds or not local_creds.valid:
        if not Path(CLIENT_FILE).exists():
            raise FileNotFoundError(
                f"OAuth file not found: {CLIENT_FILE}. For public Streamlit deployment, "
                "configure [google_oauth] in Streamlit Secrets instead."
            )
        flow = InstalledAppFlow.from_client_secrets_file(CLIENT_FILE, SCOPES)
        local_creds = flow.run_local_server(port=0, open_browser=True)
        token_path.write_text(local_creds.to_json())

    return build("searchconsole", "v1", credentials=local_creds, cache_discovery=False)


def has_local_oauth_files() -> bool:
    """Return True if local Desktop OAuth credentials or a cached token exist."""
    return Path(CLIENT_FILE).exists() or Path(TOKEN_FILE).exists()


def list_sites(creds: Credentials | None = None):
    service = get_service(creds=creds)
    response = service.sites().list().execute()
    return response.get("siteEntry", [])


def query_search_analytics(
    site_url,
    start_date,
    end_date,
    dimensions=None,
    row_limit=1000,
    dimension_filter_groups=None,
    creds: Credentials | None = None,
):
    service = get_service(creds=creds)
    body = {
        "startDate": str(start_date),
        "endDate": str(end_date),
        "dimensions": dimensions or [],
        "rowLimit": min(int(row_limit), 25000),
        "dataState": "final",
    }
    if dimension_filter_groups:
        body["dimensionFilterGroups"] = dimension_filter_groups

    result = service.searchanalytics().query(
        siteUrl=site_url, body=body
    ).execute()
    return result.get("rows", [])


def default_dates(days=28):
    # GSC data is delayed; use dates ending three days ago to avoid partial days.
    end = date.today() - timedelta(days=3)
    start = end - timedelta(days=days - 1)
    return start, end
