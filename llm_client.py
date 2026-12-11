"""Trip query parser client supporting offline mock mode and optional Gemini mode."""
import os

from dotenv import load_dotenv

from mock_llm import mock_parse_trip_request
from schemas import TripQuery

load_dotenv()


def extract_trip_query(text: str) -> TripQuery:
    """Parse natural-language trip search text into a validated TripQuery."""
    mode = (os.getenv("LLM_MODE", "mock") or "mock").strip().lower()

    if mode == "mock":
        raw = mock_parse_trip_request(text)
    elif mode == "gemini":
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not set")
        from google import genai  # type: ignore[import-not-found]
        from google.genai import types  # type: ignore[import-not-found]

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=text,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=TripQuery,
                system_instruction=(
                    "Extract origin, destination, max_fare_inr, and bus_type "
                    "(AC Sleeper, AC Seater, Non-AC Seater) from the bus trip request. "
                    "Use null for fields not mentioned."
                ),
            ),
        )
        raw = response.text or ""
    else:
        raise ValueError(f"Unsupported LLM_MODE: {mode}")

    if not raw or not raw.strip():
        raise ValueError("Model returned an empty reply")

    return TripQuery.model_validate_json(raw)
