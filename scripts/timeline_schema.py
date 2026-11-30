"""From the checkout: PYTHONPATH=backend .venv/bin/python scripts/timeline_schema.py"""

import json
from pathlib import Path

from cutback.v2.timeline import TimelineV1

if __name__ == "__main__":
    schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", **TimelineV1.model_json_schema()}
    path = Path(__file__).resolve().parents[1] / "contracts/timeline-v1/schema.json"
    path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n")
