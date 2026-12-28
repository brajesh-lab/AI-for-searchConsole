import html
import json
import os

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from ai import DEFAULT_MODEL, ask_gemini
from gsc_client import (
    create_auth_url,
    default_dates,
    exchange_code_for_credentials,
    has_local_oauth_files,
    list_sites,
    query_search_analytics,
)

load_dotenv()
st.set_page_config(
    page_title="GSC + Gemini SEO Assistant",
    page_icon="🔎",
    layout="wide",
)


def _get_secret_section(name: str) -> dict:
    try:
        section = st.secrets.get(name, {})
        return dict(section) if section else {}
    except Exception:
        return {}


def _get_secret_value(key: str, default: str = "") -> str:
    try:
        value = st.secrets.get(key)
        if value:
            return str(value).strip()
    except Exception:
        pass
    return (os.getenv(key) or default).strip()


def get_web_oauth_config() -> dict | None:
    """Load Web OAuth settings from Streamlit Secrets or environment variables."""
    section = _get_secret_section("google_oauth")
    client_id = str(
        section.get("client_id") or os.getenv("GOOGLE_OAUTH_CLIENT_ID") or ""
    ).strip()
    client_secret = str(
        section.get("client_secret") or os.getenv("GOOGLE_OAUTH_CLIENT_SECRET") or ""
    ).strip()
    redirect_uri = str(
        section.get("redirect_uri") or os.getenv("GOOGLE_OAUTH_REDIRECT_URI") or ""
    ).strip()

    if client_id and client_secret and redirect_uri:
        return {
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
        }
    return None


def render_google_signin_button(auth_url: str, label: str = "Sign in with Google") -> None:
    """Render a same-tab link styled as a primary button for clean OAuth redirects."""
    safe_url = html.escape(auth_url, quote=True)
    safe_label = html.escape(label)
    st.markdown(
        f"""
        <a href="{safe_url}" target="_self" style="
            display: inline-block;
            width: 100%;
            text-align: center;
            background-color: #ff4b4b;
            color: #ffffff;
            padding: 0.55rem 1rem;
            border-radius: 0.5rem;
            font-weight: 600;
            text-decoration: none;
            box-sizing: border-box;
        ">{safe_label}</a>
        """,
        unsafe_allow_html=True,
    )


def init_session_state() -> None:
    defaults = {
        "gsc_creds": None,
        "gsc_sites": None,
        "gsc_data": None,
        "chat": [],
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def sign_out() -> None:
    st.session_state.gsc_creds = None
    st.session_state.gsc_sites = None
    st.session_state.gsc_data = None
    st.session_state.chat = []
    st.query_params.clear()
    st.rerun()


init_session_state()

web_oauth = get_web_oauth_config()
local_mode = (web_oauth is None) and has_local_oauth_files()
hosted_gemini_key = _get_secret_value("GEMINI_API_KEY")
default_gemini_model = _get_secret_value("GEMINI_MODEL", DEFAULT_MODEL)

# Handle Google OAuth callback when Web OAuth is configured.
oauth_error_message = None
if web_oauth:
    query_error = st.query_params.get("error")
    query_code = st.query_params.get("code")
    query_state = st.query_params.get("state")

    if query_error:
        st.query_params.clear()
        oauth_error_message = f"Google sign-in was cancelled or failed: {query_error}"
    elif query_code:
        if st.session_state.gsc_creds is None:
            try:
                creds = exchange_code_for_credentials(
                    code=str(query_code),
                    state=str(query_state or ""),
                    client_id=web_oauth["client_id"],
                    client_secret=web_oauth["client_secret"],
                    redirect_uri=web_oauth["redirect_uri"],
                )
                st.session_state.gsc_creds = creds
                st.session_state.gsc_sites = None
                st.session_state.gsc_data = None
                st.session_state.chat = []
                st.query_params.clear()
                st.rerun()
            except Exception as e:
                st.query_params.clear()
                oauth_error_message = f"Could not complete Google sign-in: {e}"
        else:
            st.query_params.clear()

st.title("🔎 Search Console + Gemini SEO Assistant")
st.caption("Read-only Google Search Console analytics with Gemini-powered SEO recommendations.")

if oauth_error_message:
    st.error(oauth_error_message)

is_authenticated = (web_oauth is not None and st.session_state.gsc_creds is not None) or local_mode
auth_url = None
if web_oauth and st.session_state.gsc_creds is None:
    auth_url, _ = create_auth_url(
        client_id=web_oauth["client_id"],
        client_secret=web_oauth["client_secret"],
        redirect_uri=web_oauth["redirect_uri"],
    )

site_url = ""
load_data = False
start_default, end_default = default_dates(28)

with st.sidebar:
    st.header("Search Console")

    if web_oauth:
        if st.session_state.gsc_creds is None:
            st.info("Sign in with Google to grant read-only access to your own Search Console properties.")
            if auth_url:
                render_google_signin_button(auth_url)
        else:
            st.success("Signed in with Google (session only).")
            if st.button("Sign out", use_container_width=True):
                sign_out()

            if st.session_state.gsc_sites is None:
                try:
                    with st.spinner("Loading your properties..."):
                        sites = list_sites(creds=st.session_state.gsc_creds)
                        st.session_state.gsc_sites = sorted(
                            entry["siteUrl"]
                            for entry in sites
                            if entry.get("siteUrl")
                        )
                except Exception as e:
                    st.error(f"Could not list properties: {e}")
                    st.session_state.gsc_sites = []

            available_sites = st.session_state.gsc_sites or []
            manual_option = "Enter property URL manually..."
            options = available_sites + [manual_option]
            selected = st.selectbox("Property", options, index=0)
            if selected == manual_option:
                site_url = st.text_input(
                    "Property URL",
                    value=_get_secret_value("GSC_SITE_URL", "https://www.example.com/"),
                ).strip()
            else:
                site_url = selected

            if st.button("Refresh property list", use_container_width=True):
                st.session_state.gsc_sites = None
                st.rerun()
    elif local_mode:
        st.caption("Running in local OAuth mode (`credentials.json` / `token.json`).")
        site_url = st.text_input(
            "Property URL",
            value=_get_secret_value("GSC_SITE_URL", "https://www.example.com/"),
        ).strip()
    else:
        st.warning("Google OAuth is not configured yet.")
        st.caption("Add `[google_oauth]` in Streamlit Secrets or run locally with `credentials.json`.")

    if is_authenticated:
        start_date = st.date_input("Start date", value=start_default)
        end_date = st.date_input("End date", value=end_default)
        row_limit = st.selectbox("Rows to fetch", [100, 250, 500, 1000], index=2)
        load_data = st.button("Load Search Console data", type="primary", use_container_width=True)
    else:
        start_date, end_date, row_limit = start_default, end_default, 500

    st.divider()
    st.header("Gemini AI (optional)")
    user_gemini_key = st.text_input(
        "Gemini API key",
        type="password",
        placeholder="AIza...",
        help="Bring your own free-tier key from Google AI Studio. Kept only in this browser session.",
    ).strip()
    gemini_model = st.text_input(
        "Gemini model",
        value=default_gemini_model,
    ).strip()
    active_gemini_key = user_gemini_key or hosted_gemini_key
    if user_gemini_key:
        st.caption("Using your session Gemini API key.")
    elif hosted_gemini_key:
        st.caption("Using the app host's default Gemini API key.")
    else:
        st.caption("Enter a key from Google AI Studio to enable the Ask Gemini tab.")

if not is_authenticated:
    if web_oauth and auth_url:
        st.markdown(
            """
            ### Connect your Google Search Console
            Sign in with Google to explore your clicks, impressions, CTR, and average position—and ask Gemini for actionable SEO ideas.

            - **Read-only access:** requests only `webmasters.readonly`.
            - **Private by session:** your OAuth token and optional Gemini API key live only in your Streamlit session and are never saved to disk.
            - **Multi-property:** pick any Search Console property your Google account can access after signing in.
            """
        )
        col_btn, _ = st.columns([1, 2])
        with col_btn:
            render_google_signin_button(auth_url, label="Sign in with Google")
    else:
        st.markdown(
            """
            ### Setup required
            This app is open source and ready for **Streamlit Community Cloud**—no `credentials.json` is committed to GitHub.

            **Option 1 — Public Streamlit Cloud deployment**
            1. Create an OAuth **Web application** client in Google Cloud Console with the **Google Search Console API** enabled.
            2. Add your app URL as an **Authorized redirect URI** (for example `https://your-app.streamlit.app/`).
            3. Add these values in **Streamlit Cloud → Settings → Secrets** (see `secrets.toml.example`):
               ```toml
               [google_oauth]
               client_id = "YOUR_CLIENT_ID.apps.googleusercontent.com"
               client_secret = "YOUR_CLIENT_SECRET"
               redirect_uri = "https://your-app.streamlit.app/"
               ```

            **Option 2 — Run locally**
            Place your Google OAuth Desktop `credentials.json` in the project root (or configure `.streamlit/secrets.toml`) and restart Streamlit.
            """
        )
    st.stop()

if load_data:
    if not site_url:
        st.error("Select or enter a Search Console property URL.")
        st.stop()
    if start_date > end_date:
        st.error("Start date must be before end date.")
        st.stop()
    active_creds = st.session_state.gsc_creds if web_oauth else None
    try:
        with st.spinner("Fetching Search Console data..."):
            totals = query_search_analytics(site_url, start_date, end_date, [], 1, creds=active_creds)
            pages = query_search_analytics(site_url, start_date, end_date, ["page"], row_limit, creds=active_creds)
            queries = query_search_analytics(site_url, start_date, end_date, ["query"], row_limit, creds=active_creds)
            dates = query_search_analytics(site_url, start_date, end_date, ["date"], 1000, creds=active_creds)
            devices = query_search_analytics(site_url, start_date, end_date, ["device"], 100, creds=active_creds)
            countries = query_search_analytics(site_url, start_date, end_date, ["country"], 100, creds=active_creds)
            st.session_state.gsc_data = {
                "site": site_url, "start": str(start_date), "end": str(end_date),
                "totals": totals, "pages": pages, "queries": queries,
                "dates": dates, "devices": devices, "countries": countries,
            }
        st.success("Search Console data loaded.")
    except Exception as e:
        st.error(f"Could not load Search Console data: {e}")
        st.stop()

data = st.session_state.gsc_data
if not data:
    st.markdown("""
    ### Get started
    1. Select your Search Console property in the sidebar.
    2. Choose a date range and click **Load Search Console data**.
    3. Explore the dashboard tabs, then add your Gemini API key (optional) to chat in **Ask Gemini**.

    **Property formats**
    - Domain property: `sc-domain:example.com`
    - URL-prefix property: `https://www.example.com/`
    """)
    st.stop()

total = data["totals"][0] if data["totals"] else {}
clicks = int(total.get("clicks", 0))
impressions = int(total.get("impressions", 0))
ctr = float(total.get("ctr", 0))
position = float(total.get("position", 0))

c1, c2, c3, c4 = st.columns(4)
c1.metric("Clicks", f"{clicks:,}")
c2.metric("Impressions", f"{impressions:,}")
c3.metric("Average CTR", f"{ctr:.2%}")
c4.metric("Average position", f"{position:.1f}")

st.caption(f"Property: {data['site']} · {data['start']} to {data['end']}")


def frame(rows, dimension):
    cols = [dimension, "clicks", "impressions", "ctr", "position"]
    if not rows:
        return pd.DataFrame(columns=cols)
    result = []
    for row in rows:
        keys = row.get("keys", [""])
        result.append({
            dimension: keys[0],
            "clicks": row.get("clicks", 0),
            "impressions": row.get("impressions", 0),
            "ctr": row.get("ctr", 0),
            "position": row.get("position", 0),
        })
    return pd.DataFrame(result, columns=cols)


pages_df = frame(data["pages"], "page")
queries_df = frame(data["queries"], "query")
dates_df = frame(data["dates"], "date")
devices_df = frame(data["devices"], "device")
countries_df = frame(data["countries"], "country")

tab_overview, tab_pages, tab_queries, tab_chat = st.tabs(
    ["Overview", "Pages", "Queries", "Ask Gemini"]
)

with tab_overview:
    left, right = st.columns(2)
    with left:
        st.subheader("Clicks over time")
        if not dates_df.empty:
            dates_df["date"] = pd.to_datetime(dates_df["date"])
            st.line_chart(dates_df.set_index("date")[["clicks"]])
        else:
            st.info("No date data returned.")
    with right:
        st.subheader("Device clicks")
        if not devices_df.empty:
            st.bar_chart(devices_df.set_index("device")[["clicks"]])
        else:
            st.info("No device data returned.")
    st.subheader("Country performance")
    st.dataframe(countries_df, use_container_width=True, hide_index=True)

with tab_pages:
    st.subheader("Top pages")
    if not pages_df.empty:
        st.dataframe(
            pages_df.sort_values("clicks", ascending=False),
            use_container_width=True,
            hide_index=True,
        )
        opportunities = pages_df[
            (pages_df["impressions"] >= 100) & (pages_df["ctr"] < 0.03)
        ].sort_values("impressions", ascending=False)
        st.subheader("Potential CTR opportunities")
        st.caption("Rule of thumb only: at least 100 impressions and CTR below 3%.")
        st.dataframe(opportunities, use_container_width=True, hide_index=True)
    else:
        st.info("No page rows returned.")

with tab_queries:
    st.subheader("Search queries")
    if not queries_df.empty:
        st.dataframe(
            queries_df.sort_values("impressions", ascending=False),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No query rows returned.")

with tab_chat:
    st.subheader("Ask Gemini about your Search Console data")
    st.caption("Gemini receives the selected date range and fetched GSC rows.")
    if not active_gemini_key:
        st.info("Enter your Gemini API key in the sidebar to ask questions about this data.")
    for item in st.session_state.chat:
        with st.chat_message(item["role"]):
            st.markdown(item["content"])

    question = st.chat_input(
        "Example: Which pages have high impressions but weak CTR?"
    )
    if question:
        st.session_state.chat.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
        # Keep the context bounded. GSC itself may return fewer rows than requested.
        context = json.dumps(data, ensure_ascii=False, default=str)
        with st.chat_message("assistant"):
            with st.spinner("Gemini is analysing your data..."):
                try:
                    answer = ask_gemini(
                        question,
                        context,
                        api_key=active_gemini_key,
                        model=gemini_model,
                    )
                    st.markdown(answer)
                    st.session_state.chat.append(
                        {"role": "assistant", "content": answer}
                    )
                except Exception as e:
                    st.error(f"Gemini request failed: {e}")

st.divider()
st.caption(
    "Data and credentials are held only in this Streamlit session (read-only Search Console scope). "
    "No database or server-side token file is used in public Web OAuth mode."
)
