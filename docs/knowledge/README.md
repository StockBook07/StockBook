# Knowledge records (structured, exportable)

`kb.jsonl`: one JSON object per line, the machine-readable copy of verified entries for the future Help Centre and
AI assistant (Prompts 6, 12, 13). `../KNOWLEDGE_BASE.md` is the readable view. Provider-independent: plain JSON, no
AI vendor format.

Fields: `id`, `category` (feature | message | troubleshooting | compatibility | limitation), `question`, `answer`
(verified only), `applies_to` (version or PR), `language` (en; Hindi, Hinglish and Punjabi copies later),
`verification` (how it was checked: owner phone test, live server check, automatic test, simulated), `last_review`
(date), `approval` (draft | approved by owner), `audience` (public | internal).

Rules: verified facts only; no passwords, keys, recovery codes, customer or pharmacy records; security weaknesses and
server details are `internal` and never published; entries learnt from support are added only after review.
