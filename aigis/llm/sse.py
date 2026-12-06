"""Minimal Server-Sent Events (SSE) line-to-event parser."""

from typing import Iterator


def iter_sse_events(lines) -> Iterator[tuple[str, str]]:
    """Yield (event_name, data_str) tuples from an iterable of SSE lines."""
    event_name = ""
    data_lines: list[str] = []

    for raw in lines:
        if isinstance(raw, (bytes, bytearray)):
            line = raw.decode("utf-8", errors="replace")
        else:
            line = str(raw)
        line = line.rstrip("\r\n")

        if line == "":
            if data_lines:
                yield (event_name or "message", "\n".join(data_lines))
                event_name = ""
                data_lines.clear()
            else:
                event_name = ""
            continue

        if line.startswith(":"):
            continue

        if line.startswith("event:"):
            event_name = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip(" "))

    if data_lines:
        yield (event_name or "message", "\n".join(data_lines))
