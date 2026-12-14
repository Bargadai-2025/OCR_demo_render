"""Lightweight vision prompt: identify document type from one page image."""

PAGE_CLASSIFIER_PROMPT = """You classify ONE page from a bank customer onboarding PDF packet.

Read the page (title, header, logo, layout). Do NOT extract all fields.

Choose document_type from this list only:
onboarding_form, gst, coi, moa, aoa, ubo_ca, br, debit_card_application, cib,
aadhaar, pan, passport, driving_licence, continuation, other

Rules:
- onboarding_form: Utkarsh/bank account opening form (entity, branch, signatories).
- gst: GST registration certificate / Form GST REG-06 / GSTIN (Goods and Services Tax).
- coi: Certificate of Incorporation / MCA.
- moa: Memorandum of Association — titles like e-MOA, e-MOA (e-Memorandum of Association), Memorandum of Association.
- aoa: Articles of Association — titles like e-AOA, e-AOA (e-Articles of Association), Articles of Association, eAOA.
- If the top header says e-AOA or e-Articles of Association, document_type MUST be aoa (not moa, not other).
- MOA vs AOA: Memorandum → moa; Articles → aoa.
- ubo_ca: UBO disclosure / CA certificate / beneficial owner.
- br: Board resolution (paragraph "Resolved that...").
- continuation: mid-page of the SAME document as the previous page (no new title). GST certificate page 2/3 without a new header → continuation or gst, not other.
- other: unclear.

is_new_document_start: true if this page STARTS a new document (cover, certificate, first page of MOA).
false if it clearly continues the previous document (page 2+ of same MOA/AOA/GST).

Return ONLY JSON:
{
  "document_type": "...",
  "is_new_document_start": true,
  "title_on_page": "short visible title or null"
}
"""
