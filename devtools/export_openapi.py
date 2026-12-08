"""Export FastAPI OpenAPI schema to Markdown (docs/API.md)."""

from __future__ import annotations

from app.main import app


def render_api_markdown() -> str:
    schema = app.openapi()
    version = schema.get("info", {}).get("version", "0.1.0")
    lines = [
        "# NetraGraph API Reference",
        "",
        f"Generated from FastAPI OpenAPI schema (version `{version}`).",
        "",
    ]
    paths = schema.get("paths", {})
    lines.append(f"Total endpoints: **{sum(len(m) for m in paths.values())}**")
    lines.append("")
    for path in sorted(paths):
        methods = paths[path]
        for method, op in sorted(methods.items()):
            summary = op.get("summary", "")
            tags = ", ".join(op.get("tags", []))
            lines.append(f"### `{method.upper()} {path}`")
            if tags:
                lines.append(f"- **Tags**: {tags}")
            if summary:
                lines.append(f"- **Summary**: {summary}")
            lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    print(render_api_markdown())
