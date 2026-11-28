"""Check that GEMINI_API_KEY works with the configured model(s). Run: make check-key"""

from __future__ import annotations

import sys

from pydantic import BaseModel

from cutback import gemini
from cutback.config import get_settings


class Pong(BaseModel):
    ok: bool


def main() -> int:
    s = get_settings()
    if not s.gemini_api_key:
        print("GEMINI_API_KEY is empty. Add it to .env.local")
        return 1
    status = 0
    for model in dict.fromkeys([s.gemini_model, s.planner_model]):
        try:
            r = gemini.generate_json(['Return {"ok": true}'], Pong, model=model, retries=0)
            print(f"OK    {model}  ->  {r}")
        except gemini.GeminiError as e:
            print(f"FAIL  {model}  ->  {e}")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
