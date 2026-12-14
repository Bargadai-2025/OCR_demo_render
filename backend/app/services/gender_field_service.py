"""Resolve gender from Male/Female checkbox fields without defaulting to Male."""

from __future__ import annotations

import logging
import re

from app.services.normalization_service import compact_label, stringify

logger = logging.getLogger(__name__)

_MALE_LABELS = frozenset({"male", "m"})
_FEMALE_LABELS = frozenset({"female", "f"})
_GENDER_LABELS = frozenset({"gender", "sex"})
_CHECKED = frozenset({"checked", "yes", "true", "selected", "tick", "ticked"})
_UNCHECKED = frozenset({"unchecked", "no", "false", "unselected", "unticked"})

_UNCHANGED = object()


def resolve_gender_from_fields(fields: dict | None) -> dict | None:
    """
    When Male/Female option fields are both present, derive one gender value from
    checkbox states only. Overrides a contradictory Gender text field when
    unambiguous. Preserves existing gender when checkbox evidence is inconclusive.
    """
    if not fields:
        return fields

    male_keys: list[str] = []
    female_keys: list[str] = []
    gender_keys: list[str] = []

    for key in fields:
        compact = compact_label(str(key))
        if compact in _MALE_LABELS:
            male_keys.append(key)
        elif compact in _FEMALE_LABELS:
            female_keys.append(key)
        elif compact in _GENDER_LABELS or _raw_semantic(fields[key]) == "gender":
            gender_keys.append(key)

    if not male_keys or not female_keys:
        return fields

    male_state = _combine_states(_state_for_key(fields, key) for key in male_keys)
    female_state = _combine_states(_state_for_key(fields, key) for key in female_keys)

    if male_state is None and female_state is None:
        return fields

    resolved = _resolve_from_states(male_state, female_state)
    if resolved is _UNCHANGED:
        return fields

    updated = dict(fields)
    target_key = gender_keys[0] if gender_keys else _pick_target_key(male_keys, female_keys)
    if resolved is None:
        preserved = _single_valid_gender(fields, gender_keys) if (
            male_state is False and female_state is False
        ) else None
        if preserved:
            for key in male_keys + female_keys:
                if key not in gender_keys:
                    updated[key] = _cleared_record(fields.get(key))
            logger.info(
                "gender resolve outcome=preserve reason=unchecked_pair_with_valid_value normalized=%s",
                preserved,
            )
            return updated
        updated[target_key] = _gender_record(None)
        for key in male_keys + female_keys:
            if key != target_key:
                updated[key] = _cleared_record(fields.get(key))
        logger.info(
            "gender resolve outcome=unknown male_state=%s female_state=%s",
            _state_label(male_state),
            _state_label(female_state),
        )
        return updated

    logger.info(
        "gender resolve outcome=%s male_state=%s female_state=%s",
        resolved.casefold(),
        _state_label(male_state),
        _state_label(female_state),
    )
    updated[target_key] = _gender_record(resolved)
    for key in male_keys + female_keys + gender_keys[1:]:
        if key != target_key:
            updated[key] = _cleared_record(fields.get(key))
    return updated


def _pick_target_key(male_keys: list[str], female_keys: list[str]) -> str:
    return male_keys[0] if male_keys else female_keys[0]


def _raw_semantic(raw) -> str | None:
    if not isinstance(raw, dict):
        return None
    semantic = raw.get("semantic_field")
    if semantic is None:
        return None
    compact = compact_label(str(semantic))
    return compact if compact in _GENDER_LABELS else None


def _field_value(raw):
    if isinstance(raw, dict):
        return raw.get("value")
    return raw


def _checkbox_state(value) -> bool | None:
    text = stringify(value)
    if text is None:
        return None
    compact = compact_label(text)
    if compact in _CHECKED:
        return True
    if compact in _UNCHECKED:
        return False
    return None


def _state_for_key(fields: dict, key: str) -> bool | None:
    return _checkbox_state(_field_value(fields[key]))


def _combine_states(states) -> bool | None:
    selected: bool | None = None
    for state in states:
        if state is None:
            continue
        if selected is None:
            selected = state
        elif selected != state:
            return None
    return selected


def _resolve_from_states(male_state: bool | None, female_state: bool | None):
    if male_state is True and female_state is False:
        return "Male"
    if female_state is True and male_state is False:
        return "Female"
    if male_state is True and female_state is None:
        return "Male"
    if female_state is True and male_state is None:
        return "Female"
    if male_state is False and female_state is False:
        return None
    if male_state is True and female_state is True:
        return None
    if male_state is False and female_state is None:
        return _UNCHANGED
    if male_state is None and female_state is False:
        return _UNCHANGED
    return _UNCHANGED


def _state_label(state: bool | None) -> str:
    if state is True:
        return "checked"
    if state is False:
        return "unchecked"
    return "unknown"


def _single_valid_gender(fields: dict, gender_keys: list[str]) -> str | None:
    """One clear male/female value on a gender field. Ignores checkbox option rows."""
    from app.services.normalization_service import normalize_gender

    found: list[str] = []
    for key in gender_keys:
        text = stringify(_field_value(fields[key]))
        if not text:
            continue
        norm = normalize_gender(text)
        if norm in {"male", "female"}:
            found.append(norm)
    unique = set(found)
    if len(unique) == 1:
        return found[0]
    return None


def _gender_record(value: str | None) -> dict:
    return {"value": value, "semantic_field": "gender"}


def _cleared_record(raw) -> dict:
    if isinstance(raw, dict):
        merged = dict(raw)
        merged["value"] = None
        merged["semantic_field"] = "unknown"
        return merged
    return {"value": None, "semantic_field": "unknown"}


def has_resolved_gender(fields: dict | None, document_type: str | None = None) -> bool:
    from app.services.field_mapping_service import map_extracted_fields
    from app.services.normalization_service import normalize_gender

    for item in map_extracted_fields(fields, document_type=document_type):
        if item["canonical"] != "gender":
            continue
        if normalize_gender(stringify(item["original_value"]) or "") in {"male", "female"}:
            return True
    return False


def apply_gender_fallback(fields: dict | None, fallback_fields: dict | None) -> dict:
    """Accept one explicit Female or Male value. Does not replace a resolved gender."""
    merged = dict(fields or {})
    if has_resolved_gender(merged):
        logger.info("gender recovery skipped reason=already_resolved")
        return merged
    if not isinstance(fallback_fields, dict):
        logger.info("gender recovery missed fallback_valid=false")
        return merged

    from app.services.normalization_service import normalize_gender

    for key, raw in fallback_fields.items():
        value = _field_value(raw)
        norm = normalize_gender(stringify(value) or "")
        if norm not in {"male", "female"}:
            continue
        compact = compact_label(str(key))
        if compact in _MALE_LABELS and norm != "male":
            continue
        if compact in _FEMALE_LABELS and norm != "female":
            continue
        merged["gender"] = _gender_record("Female" if norm == "female" else "Male")
        logger.info("gender recovery applied normalized=%s", norm)
        return merged

    logger.info("gender recovery missed fallback_valid=false")
    return merged


def gender_value_is_ambiguous(value: str) -> bool:
    """True when a single string mentions both male and female options."""
    text = (value or "").strip()
    if not text:
        return False
    compact_script = re.sub(r"\s+", "", text.casefold())
    if compact_script in {"checked", "unchecked", "unknown"}:
        return True
    tokens = re.findall(r"[a-z]+", text.casefold())
    token_set = set(tokens)
    has_male = "male" in token_set
    has_female = "female" in token_set
    if has_male and has_female:
        return True
    compact = re.sub(r"[^a-z]", "", compact_script)
    return "male" in compact and "female" in compact and compact not in {"male", "female"}
