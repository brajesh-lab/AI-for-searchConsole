import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

DEFAULT_MODEL = "gemini-3.8-flash"


def ask_gemini(question: str, context: str, api_key: str | None = None, model: str | None = None) -> str:
    resolved_key = (api_key or os.getenv("GEMINI_API_KEY") or "").strip()
    if not resolved_key:
        raise RuntimeError(
            "Enter your Gemini API key in the sidebar (or configure GEMINI_API_KEY in secrets/.env)."
        )
    resolved_model = (model or os.getenv("GEMINI_MODEL") or DEFAULT_MODEL).strip()
    client = genai.Client(api_key=resolved_key)

    prompt = f"""
You are an experienced technical SEO analyst. Analyse only the supplied
Google Search Console data. Do not invent metrics, rankings, causes, or URLs.
Clearly distinguish observations from hypotheses. Prioritise actions by
expected impact and effort. Mention data limitations where relevant.

USER QUESTION:
{question}

SEARCH CONSOLE DATA (JSON):
{context}

Return concise, actionable Markdown. When recommending a page change,
include the exact page URL if it exists in the data.
"""
    response = client.models.generate_content(model=resolved_model, contents=prompt)
    return response.text or "Gemini returned an empty response."
