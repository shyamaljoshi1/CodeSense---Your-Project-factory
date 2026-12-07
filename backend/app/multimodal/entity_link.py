"""Phase 2: link diagram components / UI labels / ERD tables to code (docs/PHASE_2 §2.2).

link(db, repo_id, component_name, component_type) -> list[{"chunk_id", "path", "symbol", "score", "method"}]
  score = 0.5 * rapidfuzz token_set_ratio/100 + 0.5 * semantic similarity; keep score >= 0.6
  persist CodeEdge(src="diag:<image_ref>#<component>", dst="sym:<path>::<symbol>" | "file:<path>", kind="depicts")
"""

LINK_THRESHOLD = 0.6


def link(db, repo_id: str, name: str, kind: str | None = None) -> list[dict]:
    raise NotImplementedError("Phase 2: entity linking")
