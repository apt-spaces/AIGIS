"""JSON Schema sanitization helpers for LLM tool declarations."""

import copy


def sanitize_schema_for_gemini(schema: dict) -> dict:
    """Clean JSON Schema for Gemini functionDeclarations compatibility."""
    if not isinstance(schema, dict):
        return {}
    cleaned = _clean_node(copy.deepcopy(schema))
    if (
        isinstance(cleaned, dict)
        and cleaned.get("type") == "object"
        and not cleaned.get("properties")
    ):
        return {}
    return cleaned if isinstance(cleaned, dict) else {}


def _clean_node(node):
    if isinstance(node, list):
        return [_clean_node(item) for item in node]
    if not isinstance(node, dict):
        return node

    node.pop("additionalProperties", None)
    node.pop("$schema", None)

    if "properties" in node:
        props = node["properties"]
        if isinstance(props, dict) and len(props) == 0:
            node.pop("properties", None)
            node.pop("required", None)
        elif isinstance(props, dict):
            node["properties"] = {k: _clean_node(v) for k, v in props.items()}

    if "items" in node:
        node["items"] = _clean_node(node["items"])

    return node
