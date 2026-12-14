import json
import re


class ExtractionParseError(ValueError):
    def __init__(self, message: str, excerpt: str = ""):
        super().__init__(message)
        self.excerpt = excerpt


_TRUNCATED_REPAIR_KEY = "_truncated_repair"


def parse_extraction_json(text: str) -> dict:
    if not text or not text.strip():
        raise ExtractionParseError("The model returned an empty response.")

    obj, truncated_repair = _select_object(text)
    if obj is None:
        raise ExtractionParseError(
            "The model did not return valid JSON.",
            excerpt=_excerpt(text),
        )

    fields = obj.get("fields")
    if not isinstance(fields, dict):
        raise ExtractionParseError(
            "The model JSON is missing a fields object.",
            excerpt=_excerpt(text),
        )

    document_type = obj.get("document_type")
    if document_type is not None and not isinstance(document_type, str):
        document_type = str(document_type)

    result = {
        "document_type": document_type,
        "fields": {str(key): value for key, value in fields.items()},
    }
    if truncated_repair:
        result[_TRUNCATED_REPAIR_KEY] = True
    return result


def pop_truncated_repair_flag(parsed: dict) -> bool:
    return bool(parsed.pop(_TRUNCATED_REPAIR_KEY, False))


def _select_object(text: str) -> tuple[dict | None, bool]:
    cleaned = _prepare_cleaned_json(text)
    complete = _parse_complete_root_object(cleaned)
    if complete is not None and isinstance(complete.get("fields"), dict):
        return complete, False

    found = list(_iter_json_objects(text))
    with_fields = [obj for obj in found if isinstance(obj.get("fields"), dict)]
    if with_fields:
        return max(with_fields, key=lambda obj: len(obj["fields"])), False

    repaired = _repair_truncated_json(text)
    if repaired is not None and isinstance(repaired.get("fields"), dict):
        return repaired, True
    return None, False


def _parse_complete_root_object(cleaned: str) -> dict | None:
    start = cleaned.find("{")
    if start < 0:
        return None
    decoder = json.JSONDecoder()
    try:
        obj, end = decoder.raw_decode(cleaned, start)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    tail = cleaned[end:].strip()
    if tail and not tail.startswith("}"):
        # Trailing non-whitespace after the root object means the payload was not complete.
        if tail.startswith(","):
            return None
    return obj


def _iter_json_objects(text: str):
    cleaned = _prepare_cleaned_json(text)
    decoder = json.JSONDecoder()
    index = 0
    while index < len(cleaned):
        start = cleaned.find("{", index)
        if start < 0:
            break
        try:
            obj, end = decoder.raw_decode(cleaned, start)
        except json.JSONDecodeError:
            index = start + 1
            continue
        if isinstance(obj, dict):
            yield obj
        index = max(end, start + 1)


def _prepare_cleaned_json(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```\s*$", "", cleaned)
    cleaned = _strip_json_comments(cleaned)
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
    cleaned = _repair_unquoted_json_literals(cleaned)
    return cleaned


_JSON_KEYWORDS = frozenset({"null", "true", "false"})


def _repair_unquoted_json_literals(text: str) -> str:
    """Quote bare words after value/semantic_field (unknown, checked, etc.)."""
    for key in ("semantic_field", "value"):
        pattern = rf'("{key}"\s*:\s*)([A-Za-z_][A-Za-z0-9_]*)(\s*[,}}\]])'

        def _quote(match: re.Match, *, _key=key) -> str:
            word = match.group(2)
            if word.lower() in _JSON_KEYWORDS:
                return match.group(0)
            return f'{match.group(1)}"{word}"{match.group(3)}'

        text = re.sub(pattern, _quote, text)
    return text


def _repair_truncated_json(text: str) -> dict | None:
    cleaned = _prepare_cleaned_json(text)
    start = cleaned.find("{")
    if start < 0:
        return None
    snippet = cleaned[start:]
    for candidate in _repair_candidates(snippet):
        try:
            obj = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("fields"), dict):
            return obj
    return None


def _repair_candidates(snippet: str):
    seen = set()
    current = snippet.rstrip()
    for _ in range(8):
        closed = _close_open_structures(current)
        if closed not in seen:
            seen.add(closed)
            yield closed
        trimmed = _drop_incomplete_tail(current)
        if trimmed == current:
            break
        current = trimmed


def _close_open_structures(text: str) -> str:
    in_string, escape, stack = _scan_json(text)
    result = text
    if in_string:
        result += '"'
        in_string, escape, stack = _scan_json(result)
    result = re.sub(r",\s*$", "", result)
    if re.search(r":\s*$", result):
        result += "null"
        in_string, escape, stack = _scan_json(result)
    return result + "".join(reversed(stack))


def _drop_incomplete_tail(text: str) -> str:
    in_string, _escape, _stack = _scan_json(text)
    if in_string:
        last_quote = text.rfind('"')
        if last_quote > 0:
            return text[:last_quote].rstrip()
    cut = max(text.rfind(","), text.rfind("{"), text.rfind("["))
    if cut <= 0:
        return text
    return text[:cut].rstrip().rstrip(",")


def _scan_json(text: str) -> tuple[bool, bool, list[str]]:
    in_string = False
    escape = False
    stack: list[str] = []
    for char in text:
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            continue
        if char == "{":
            stack.append("}")
        elif char == "[":
            stack.append("]")
        elif char in "}]" and stack and stack[-1] == char:
            stack.pop()
    return in_string, escape, stack


def _strip_json_comments(text: str) -> str:
    """Remove # and // line comments that models often insert outside strings."""
    out: list[str] = []
    index = 0
    length = len(text)
    in_string = False
    escape = False
    quote = ""

    while index < length:
        char = text[index]
        if in_string:
            out.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == quote:
                in_string = False
            index += 1
            continue

        if char in ('"', "'"):
            in_string = True
            quote = char
            out.append(char)
            index += 1
            continue

        if char == "#":
            while index < length and text[index] not in "\n\r":
                index += 1
            continue

        if char == "/" and index + 1 < length and text[index + 1] == "/":
            while index < length and text[index] not in "\n\r":
                index += 1
            continue

        out.append(char)
        index += 1

    return "".join(out)


def _excerpt(text: str, limit: int = 500) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[:limit] + "..."
