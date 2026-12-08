import os

from dotenv import load_dotenv

from algo import cosine_similarity  # noqa: F401
from mock_llm import mock_parse_trip_request
from schemas import TripQuery

load_dotenv()


def extract_trip_query(text: str) -> TripQuery:
    """Parse a free-text trip request into a validated TripQuery."""
    mode = os.getenv("LLM_MODE", "mock").strip().lower() or "mock"
    if mode == "mock":
        raw = mock_parse_trip_request(text)
        if not raw or not raw.strip():
            raise ValueError("Empty reply from mock LLM")
        return TripQuery.model_validate_json(raw)

    if mode == "gemini":
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not set")
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=text,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=TripQuery,
                system_instruction=(
                    "Extract origin, destination, max_fare_inr, and bus_type "
                    "(AC Sleeper, AC Seater, or Non-AC Seater) as JSON."
                ),
            ),
        )
        raw = response.text or ""
        if not raw.strip():
            raise ValueError("Empty reply from Gemini")
        return TripQuery.model_validate_json(raw)

    raise ValueError(f"Unsupported LLM_MODE: {mode}")
