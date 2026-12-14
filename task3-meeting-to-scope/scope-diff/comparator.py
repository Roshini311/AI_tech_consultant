"""Follow-up meeting comparison against approved baseline scope."""

import re
from typing import Any
from app.schemas import ExtractedRequirement, ScopeChangeReport


TOKEN_RE = re.compile(r"[a-z0-9]+")
STOP = {
    "the", "and", "for", "with", "from", "that", "this", "are", "into", "we", "our",
    "requirement", "requirements", "need", "want", "must", "first", "second", "third",
    "modify", "removing", "remove", "drop", "instead", "only", "support", "across",
    "using", "completely", "phase", "project", "scope", "yes", "definitely",
}


def _tokens(text: str) -> set[str]:
    return {t for t in TOKEN_RE.findall((text or "").lower()) if t not in STOP and len(t) > 2}


def _best_baseline_match(
    followup_req: ExtractedRequirement,
    baseline_reqs: list[ExtractedRequirement],
) -> tuple[ExtractedRequirement | None, float]:
    target_txt = f"{followup_req.target_reference} {followup_req.title} {followup_req.description}"
    f_toks = _tokens(target_txt)
    if not f_toks:
        return None, 0.0

    best_req = None
    best_sim = 0.0
    best_inter = 0
    for b in baseline_reqs:
        b_toks = _tokens(f"{b.title} {b.description}")
        if not b_toks:
            continue
        inter = len(f_toks & b_toks)
        union = len(f_toks | b_toks)
        overlap_coeff = inter / max(min(len(f_toks), len(b_toks)), 1)
        jaccard = inter / max(union, 1)
        score = 0.65 * overlap_coeff + 0.35 * jaccard
        if score > best_sim:
            best_sim = score
            best_req = b
            best_inter = inter
    return (best_req, best_sim) if (best_sim >= 0.25 or best_inter >= 3) else (None, best_sim)


def compare_followup_against_baseline(
    *,
    baseline_version: int,
    revised_version: int,
    baseline_reqs: list[ExtractedRequirement],
    followup_reqs: list[ExtractedRequirement],
    baseline_timeline: str = "",
    followup_timeline: str = "",
) -> tuple[list[ExtractedRequirement], ScopeChangeReport]:
    """
    Compare follow-up meeting requirements against the approved baseline.
    Preserves stable baseline REQ IDs and outputs merged requirements + change report.
    """
    merged_by_id: dict[str, ExtractedRequirement] = {
        r.id: r.model_copy() for r in baseline_reqs if r.status != "removed"
    }

    added: list[dict[str, Any]] = []
    modified: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    out_of_scope: list[dict[str, Any]] = []
    conflicts: list[str] = []

    # Determine next REQ number after existing baseline IDs
    max_num = 0
    for r in baseline_reqs:
        m = re.search(r"(\d+)$", r.id)
        if m:
            max_num = max(max_num, int(m.group(1)))

    for freq in followup_reqs:
        if freq.change_intent == "out_of_scope":
            max_num += 1
            oos_req = freq.model_copy()
            oos_req.id = f"REQ-{max_num:03d}"
            oos_req.status = "out_of_scope"
            out_of_scope.append({
                "id": oos_req.id,
                "title": oos_req.title,
                "source_passage": oos_req.source_passage,
                "reason": "Flagged out of approved web project scope.",
            })
            merged_by_id[oos_req.id] = oos_req
            continue

        matched_base, sim = _best_baseline_match(freq, list(merged_by_id.values()))

        if freq.change_intent == "remove":
            if matched_base:
                rem = merged_by_id[matched_base.id]
                rem.status = "removed"
                rem.change_intent = "remove"
                rem.version += 1
                rem.source_meeting = freq.source_meeting
                rem.source_passage = freq.source_passage
                removed.append({
                    "id": rem.id,
                    "title": rem.title,
                    "match_confidence": round(sim, 2),
                    "source_passage": freq.source_passage,
                })
            else:
                conflicts.append(
                    f"Removal requested ('{freq.title}') could not be matched cleanly to a baseline requirement."
                )
        elif freq.change_intent == "modify":
            if matched_base:
                mod = merged_by_id[matched_base.id]
                old_desc = mod.description
                mod.description = f"{old_desc} [Updated in {freq.source_meeting}: {freq.description}]"
                mod.title = freq.title
                mod.status = "modified"
                mod.change_intent = "modify"
                mod.estimate_status = "needs_re_estimate"
                mod.version += 1
                mod.source_meeting = freq.source_meeting
                mod.source_passage = freq.source_passage
                mod.feasibility_classification = freq.feasibility_classification
                mod.existing_product_solution = freq.existing_product_solution
                mod.kb_citations = freq.kb_citations
                modified.append({
                    "id": mod.id,
                    "title": mod.title,
                    "previous_description": old_desc,
                    "new_description": mod.description,
                    "match_confidence": round(sim, 2),
                })
            else:
                conflicts.append(
                    f"Modification requested ('{freq.title}') had no clear baseline match; added as new item for review."
                )
                max_num += 1
                new_r = freq.model_copy()
                new_r.id = f"REQ-{max_num:03d}"
                merged_by_id[new_r.id] = new_r
                added.append({"id": new_r.id, "title": new_r.title, "description": new_r.description})
        else:
            # New addition (skip if virtually identical to an unchanged baseline requirement)
            if matched_base and sim >= 0.72:
                continue
            max_num += 1
            new_r = freq.model_copy()
            new_r.id = f"REQ-{max_num:03d}"
            new_r.status = "proposed"
            merged_by_id[new_r.id] = new_r
            added.append({
                "id": new_r.id,
                "title": new_r.title,
                "description": new_r.description,
                "source_passage": new_r.source_passage,
            })

    timeline_change = ""
    if followup_timeline and followup_timeline != baseline_timeline:
        timeline_change = f"Baseline: '{baseline_timeline or '6 weeks'}' -> Follow-up: '{followup_timeline}'"
        conflicts.append(f"Schedule acceleration risk: {timeline_change}")

    report = ScopeChangeReport(
        baseline_version=baseline_version,
        revised_version=revised_version,
        added_requirements=added,
        modified_requirements=modified,
        removed_requirements=removed,
        out_of_scope_requests=out_of_scope,
        unresolved_conflicts=conflicts,
        timeline_change=timeline_change,
        hours_delta_likely=0.0,
        summary=(
            f"Compared against approved baseline v{baseline_version}: "
            f"+{len(added)} added, ~{len(modified)} modified, -{len(removed)} removed, "
            f"{len(out_of_scope)} out-of-scope."
        ),
    )
    return list(merged_by_id.values()), report
