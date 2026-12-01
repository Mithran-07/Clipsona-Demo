"""Export the closed analysis bundle contract and its TypeScript wire types."""

import json
from pathlib import Path

from cutback.v2.analysis.contracts import AnalysisBundle

ROOT = Path(__file__).resolve().parents[1]


def ts(s, *, optional=()):
    if "$ref" in s:
        return s["$ref"].split("/")[-1]
    if "const" in s:
        return json.dumps(s["const"])
    if "enum" in s:
        return " | ".join(map(json.dumps, s["enum"]))
    if "anyOf" in s:
        return " | ".join(ts(v) for v in s["anyOf"])
    kind = s["type"]
    if kind == "array":
        return "Array<" + ts(s["items"]) + ">"
    if kind == "object":
        if "properties" not in s:
            return "Record<string, " + ts(s["additionalProperties"]) + ">"
        return (
            "{\n"
            + "".join(
                f"  {name}{'?' if name in optional else ''}: {ts(field)};\n" for name, field in s["properties"].items()
            )
            + "}"
        )
    return {"integer": "number", "number": "number", "string": "string", "null": "null", "boolean": "boolean"}[kind]


def export():
    schema = AnalysisBundle.model_json_schema(mode="serialization")
    schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", **schema}
    types = "// Generated from the serialized Pydantic contract by scripts/analysis_schema.py.\n"
    for name, shape in [*schema["$defs"].items(), ("AnalysisBundle", schema)]:
        types += f"export type {name} = {ts(shape)};\n"
    return {
        ROOT / "contracts/analysis-v1/schema.json": json.dumps(schema, indent=2) + "\n",
        ROOT / "frontend/src/analysisV1.ts": types,
    }


if __name__ == "__main__":
    for path, data in export().items():
        path.write_text(data)
