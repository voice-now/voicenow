"""Load structured YAML knowledge + render sections to prompt text.

B2B-07: schema vertikal-netral — `identity / offerings / policies /faq`.
Satu offering wajib {id, name}; field opsional {pax, price, pool, desc}
disisipkan ke teks hanya bila ada, jadi villa, restoran, atau klinik
semuanya lewat schema yang sama tanpa key kamar-spesifik.

Split layout (``src/prompts/parts/knowledge/``), imported in this order:

  store      path resolution, draft scope, schema validation, ``load_yaml``
  sections   ``render_section`` and the offerings/policies/FAQ/legal/payment text
  info       the INFO INTI block for the S2S prompt
  selftest   the module selftest run by ``python -m src.prompts.knowledge``

Every name the parts define is re-exported here unchanged, so
``from src.prompts.knowledge import ...`` and ``dir()`` keep working. This
module is also a monkeypatch seam (tests swap ``DEFAULT_PATH`` and
``_EMPTY_KB_WARNED`` on this path), so the store resolves those two through
this module at call time instead of binding them at import time.
"""

from __future__ import annotations

# store
from src.prompts.parts.knowledge.store import (
    DEFAULT_PATH,
    LEGAL_SUBKEYS,
    PAYMENT_SUBKEYS,
    REQUIRED_FAQ_KEYS,
    REQUIRED_IDENTITY_KEYS,
    REQUIRED_OFFERING_KEYS,
    REQUIRED_POLICY_KEYS,
    REQUIRED_TOP_KEYS,
    VALID_LANGUAGES,
    VALID_VERBOSITIES,
    _EMPTY_KB_WARNED,
    _draft_data,
    _validate,
    default_path,
    draft_data,
    draft_scope,
    empty_kb,
    identity,
    load_yaml,
)

# sections
from src.prompts.parts.knowledge.sections import (
    _first_text,
    _render_faq,
    _render_legal,
    _render_offerings,
    _render_payment,
    _render_policies,
    _rupiah_short,
    render_section,
)

# info
from src.prompts.parts.knowledge.info import (
    _INFO_INTI_KONTAK_KEYS,
    _INFO_INTI_LABELS,
    _INFO_INTI_NAME_MAX,
    _INFO_INTI_OFFERING_MAX,
    _clip_words,
    render_info_inti,
)

__all__ = [
    "DEFAULT_PATH",
    "LEGAL_SUBKEYS",
    "PAYMENT_SUBKEYS",
    "REQUIRED_FAQ_KEYS",
    "REQUIRED_IDENTITY_KEYS",
    "REQUIRED_OFFERING_KEYS",
    "REQUIRED_POLICY_KEYS",
    "REQUIRED_TOP_KEYS",
    "VALID_LANGUAGES",
    "VALID_VERBOSITIES",
    "_EMPTY_KB_WARNED",
    "_INFO_INTI_KONTAK_KEYS",
    "_INFO_INTI_LABELS",
    "_INFO_INTI_NAME_MAX",
    "_INFO_INTI_OFFERING_MAX",
    "_clip_words",
    "_draft_data",
    "_first_text",
    "_render_faq",
    "_render_legal",
    "_render_offerings",
    "_render_payment",
    "_render_policies",
    "_rupiah_short",
    "_validate",
    "default_path",
    "draft_data",
    "draft_scope",
    "empty_kb",
    "identity",
    "load_yaml",
    "render_info_inti",
    "render_section",
]

if __name__ == "__main__":  # python -m src.prompts.knowledge
    from src.prompts.parts.knowledge.selftest import _selftest

    _selftest()
