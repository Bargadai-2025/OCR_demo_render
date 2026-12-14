from rapidfuzz import fuzz

from app.services.normalization_service import (
    aadhaar_is_masked,
    normalize_for_compare,
    strategy_for,
)

_TOKEN_PAIR_FLOOR = 70
_CONTAINMENT_MIN = 4
_PREFIX_MIN = 5


def score_values(field: str, left, right) -> tuple[int, bool]:
    """Return a 0-100 match score and whether an Aadhaar value was masked."""
    left_norm = normalize_for_compare(field, left)
    right_norm = normalize_for_compare(field, right)
    if left_norm is None or right_norm is None:
        return 0, False

    strategy = strategy_for(field)
    if strategy == "date":
        return (100 if left_norm == right_norm else 0), False
    if strategy == "identifier" or strategy == "email":
        return (100 if left_norm == right_norm else 0), False
    if strategy == "phone":
        return _phone_score(left_norm, right_norm), False
    if strategy == "aadhaar":
        return _aadhaar_score(left_norm, right_norm)
    if strategy == "name":
        return _name_score(left_norm, right_norm), False
    if strategy == "address":
        return _address_score(left_norm, right_norm), False
    return _generic_score(left_norm, right_norm), False


def _name_score(left: str, right: str) -> int:
    if left == right:
        return 100

    left_tokens = _expand_tokens(_tokens(left), _tokens(right))
    right_tokens = _expand_tokens(_tokens(right), _tokens(left))
    if not left_tokens or not right_tokens:
        return 0

    pairs, unmatched_left, unmatched_right = _pair_tokens(left_tokens, right_tokens)
    if not pairs:
        return _clamp(round(0.5 * fuzz.token_set_ratio(left, right)))

    pair_scores = [score for _, _, score in pairs]
    shorter = left_tokens if len(left_tokens) <= len(right_tokens) else right_tokens
    unmatched_short = unmatched_left if len(left_tokens) <= len(right_tokens) else unmatched_right
    extra_long = unmatched_right if len(left_tokens) <= len(right_tokens) else unmatched_left

    strong = [score for score in pair_scores if score >= 80]
    coverage = (len(strong) / len(shorter)) * 100
    quality = sum(pair_scores) / len(pair_scores)
    set_ratio = fuzz.token_set_ratio(" ".join(left_tokens), " ".join(right_tokens))
    compact_ratio = fuzz.ratio("".join(left_tokens), "".join(right_tokens))

    extra_penalty = min(10, len(extra_long) * 3)
    conflict_penalty = sum(12 for token in unmatched_short if len(token) >= 4)

    score = 0.50 * coverage + 0.30 * quality + 0.15 * set_ratio + 0.05 * compact_ratio
    score -= extra_penalty + conflict_penalty

    if len(strong) >= 2 and coverage >= 85 and quality >= 84 and not unmatched_short:
        score = max(score, 90)
    if len(strong) >= 2 and coverage >= 99 and quality >= 88 and not unmatched_short:
        score = max(score, 94)

    # One shared token is not enough when either name has other substantive tokens.
    if len(strong) <= 1 and max(len(left_tokens), len(right_tokens)) >= 2:
        score = min(score, 79)

    return _clamp(round(score))


def _tokens(text: str) -> list[str]:
    return [part for part in text.split() if part]


def _expand_tokens(tokens: list[str], hints: list[str]) -> list[str]:
    usable = sorted({hint for hint in hints if len(hint) >= 3}, key=len, reverse=True)
    expanded: list[str] = []
    for token in tokens:
        parts = _segment_compound(token, usable)
        expanded.extend(parts)
    return expanded


def _segment_compound(token: str, hints: list[str]) -> list[str]:
    if len(token) < 8 or not hints:
        return [token]
    parts: list[str] = []
    index = 0
    while index < len(token):
        found = None
        for hint in hints:
            if token.startswith(hint, index) and len(hint) >= 3:
                found = hint
                break
            width = len(hint)
            if width >= 4 and index + width <= len(token):
                window = token[index : index + width]
                if fuzz.ratio(window, hint) >= 86:
                    found = window
                    break
        if not found:
            return [token]
        parts.append(found)
        index += len(found)
    return parts if len(parts) >= 2 else [token]


def _pair_tokens(left: list[str], right: list[str]) -> tuple[list[tuple[str, str, int]], list[str], list[str]]:
    candidates = []
    for left_index, left_token in enumerate(left):
        for right_index, right_token in enumerate(right):
            score = _token_similarity(left_token, right_token)
            if score >= _TOKEN_PAIR_FLOOR:
                candidates.append((score, left_index, right_index))
    candidates.sort(reverse=True)

    used_left: set[int] = set()
    used_right: set[int] = set()
    pairs: list[tuple[str, str, int]] = []
    for score, left_index, right_index in candidates:
        if left_index in used_left or right_index in used_right:
            continue
        used_left.add(left_index)
        used_right.add(right_index)
        pairs.append((left[left_index], right[right_index], score))

    unmatched_left = [token for index, token in enumerate(left) if index not in used_left]
    unmatched_right = [token for index, token in enumerate(right) if index not in used_right]
    return pairs, unmatched_left, unmatched_right


def _token_similarity(left: str, right: str) -> int:
    if left == right:
        return 100
    ratio = fuzz.ratio(left, right)
    partial = fuzz.partial_ratio(left, right) if min(len(left), len(right)) >= 4 else 0
    score = max(ratio, partial)

    shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
    if len(shorter) >= _CONTAINMENT_MIN and shorter in longer:
        score = max(score, 90)
    if len(shorter) == 1 and longer.startswith(shorter):
        score = max(score, 80)

    prefix = _shared_prefix(left, right)
    if prefix >= _PREFIX_MIN:
        score = max(score, min(94, 74 + prefix * 3))
    return _clamp(score)


def _shared_prefix(left: str, right: str) -> int:
    count = 0
    for char_a, char_b in zip(left, right):
        if char_a != char_b:
            break
        count += 1
    return count


def _address_score(left: str, right: str) -> int:
    if left == right:
        return 100
    return _clamp(round(fuzz.token_sort_ratio(left, right)))


def _generic_score(left: str, right: str) -> int:
    if left == right:
        return 100
    return _clamp(round(fuzz.ratio(left, right)))


def _phone_score(left: str, right: str) -> int:
    if left == right:
        return 100
    if len(left) != len(right) or not left:
        return 0
    same = sum(char_a == char_b for char_a, char_b in zip(left, right))
    return round(100 * same / len(left))


def _aadhaar_score(left: str, right: str) -> tuple[int, bool]:
    masked = aadhaar_is_masked(left) or aadhaar_is_masked(right)
    if len(left) != len(right):
        return 0, masked
    compared = 0
    for char_a, char_b in zip(left, right):
        if char_a in "X*" or char_b in "X*":
            continue
        compared += 1
        if char_a != char_b:
            return 0, masked
    if compared == 0:
        return 0, masked
    return 100, masked


def _clamp(score: int | float) -> int:
    return max(0, min(100, int(score)))
