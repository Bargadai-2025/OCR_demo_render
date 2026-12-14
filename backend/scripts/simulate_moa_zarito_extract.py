"""Simulate zarito MOA classify split (19-20 Attachment + 21-22 MOA) and extract absorb."""

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.moa_extraction_service import absorb_unknown_neighbors_for_moa

# Typical vision split reported for zarito MOA block
classify_segments = [
    {"rule_key": "coi", "page_numbers": [18]},
    {"rule_key": "unknown", "page_numbers": [19, 20]},
    {"rule_key": "moa", "page_numbers": [21, 22]},
]

extract_segments = absorb_unknown_neighbors_for_moa(classify_segments)
print("=== Classify (unchanged in scanner) ===")
for s in classify_segments:
    if any(p in s["page_numbers"] for p in range(19, 23)):
        print(s)

print("=== Extract (MOA OCR pages) ===")
for s in extract_segments:
    if s.get("rule_key") == "moa":
        print(s)
