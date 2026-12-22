---
name: mermaid-diagram-safety
description: >-
  Avoid the handful of characters that silently break Mermaid's parser inside
  a fenced ```mermaid block. Use before writing any markdown block that
  contains a Mermaid diagram.
license: MIT
metadata:
  author: learn-code-build
  version: "1.0"
---

# Mermaid Diagram Safety

A ```mermaid fenced block renders as an actual diagram, not code. Use one
whenever a picture would carry more than another paragraph would — the shape
of a request/response flow, how a handful of modules or layers connect and
who calls whom, a state machine, a sequence of steps with branches. A flow
across three or more components is the clearest signal it's worth one. Keep
it small and labeled with the project's own real names (modules, routes,
tables), not a generic placeholder diagram — and don't force one where a
sentence already says it as clearly.

A handful of characters silently break the parser. Each failure below was
seen in practice, not a theoretical risk.

- **Never a literal `;` inside a node label, message, or note's text.**
  Mermaid's own grammar treats `;` as a statement separator even mid-text,
  not just at a line's end — one there silently breaks the parser and the
  whole diagram falls back to showing its raw source instead of rendering.
  Real failure: `Note over R: X-Request-ID in or minted;<br/>Pydantic
  validates the body`. Use a period, a dash, or a second `Note`/line
  instead.
  Do not escape it as an HTML entity (`&#59;`) either — that still contains
  a literal `;` character, which breaks the parser the same way. The only
  fix is removing it from the text.
- **Never a real line break inside a quoted `["..."]` label.** A quoted
  label's text must stay on the one line it started on. Write `<br/>` for a
  line break within a label instead. Real failure: `C["Client: POST
  /graphql\n{ query: ... }"]`, with an actual newline instead of `<br/>`.
- **Never write `\"` for a literal quote mark inside a label.** Mermaid's
  grammar does not support backslash-escaping there at all — it reads the
  `"` as closing the label early and whatever follows as stray text, the
  exact same failure as above. Write `#quot;` instead (Mermaid's own escape
  for this), e.g. `C["{ query: #quot;...#quot; }"]`.

If `validate_json_roadmap`/`validate_json_exercises` reports one of these,
fix the one character it names and keep the diagram. Deleting the diagram
also makes the warning go away, but that is not what "fix" means here — a
page that drops a diagram the learner would have benefited from because
fixing its syntax looked like more work is a worse outcome than one more
validator round-trip.
