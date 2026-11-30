"""Compare two local synthetic designs while retaining candidate names only in memory."""

from fractions import Fraction

from . import __version__
from .canonical import canonical_json
from .fixture import bundle
from .rehearsal import review
from .report import ensure_text_values_absent


def _snapshot(recipe):
    report = review(recipe)
    candidates = {}
    for ordinal, (arm, row) in enumerate(zip(recipe["candidates"], report["candidates"], strict=True), 1):
        candidates[arm["name"]] = {
            "ordinal": ordinal,
            "expected": row["expected"],
            "observed": row["observed"],
            "coverage": {f["scope"]: {"present": f["present"], "entities": f["entities"]} for f in row["fields"]},
        }
    return {
        "population": recipe["population"],
        "minimum_ratio": report["minimum_ratio"],
        "minimum_passing": report["minimum_passing"],
        "passing": report["passing_candidates"],
        "expectations_matched": report["matched_expectations"],
        "candidate_count": len(candidates),
        "study_status": report["status"],
    }, candidates


def compare(before_recipe: dict, after_recipe: dict) -> dict:
    before, old = _snapshot(before_recipe)
    after, new = _snapshot(after_recipe)
    matched = []
    lost_fields = 0
    for name, left in old.items():
        if name not in new:
            continue
        right = new[name]
        deltas = {}
        for scope, first in left["coverage"].items():
            second = right["coverage"][scope]
            # Valid recipes have positive populations at each supported scope.
            delta = Fraction(second["present"], second["entities"]) - Fraction(first["present"], first["entities"])
            deltas[scope] = str(delta)
            lost_fields += int(delta < 0)
        matched.append({"before": left, "after": right, "rate_deltas": deltas})

    removed = [arm for name, arm in old.items() if name not in new]
    added = [arm for name, arm in new.items() if name not in old]
    gate = "regression" if lost_fields or removed else "pass"
    reason = None
    if not matched:
        gate, reason = "unresolved", "no_shared_candidates"
    elif "unresolved" in (before["study_status"], after["study_status"]):
        gate, reason = "unresolved", "unresolved_replay"
    return {
        "version": "tracecanary.rehearsal-comparison/v1", "package_version": __version__,
        "before": before, "after": after,
        "same_ratio_threshold": Fraction(before["minimum_ratio"]) == Fraction(after["minimum_ratio"]),
        "same_passing_floor": before["minimum_passing"] == after["minimum_passing"],
        "matched": matched, "added": added, "removed": removed,
        "decreased_field_rates": lost_fields, "retention_gate": gate, "unresolved_reason": reason,
    }


def _arm_text(side):
    return f"{side['ordinal']} ({side['expected']} / {side['observed']})"


def _format_counts(counts):
    return f"{counts['present']}/{counts['entities']}"


def _markdown(packet):
    lines = [
        "# Synthetic retention comparison", "",
        f"Coverage preservation gate **{packet['retention_gate'].upper()}**. "
        f"{packet['decreased_field_rates']} matched field rates decreased. "
        f"{len(packet['removed'])} candidates removed and {len(packet['added'])} added.",
    ]
    if packet["unresolved_reason"]:
        lines.append(f"Unresolved reason: {packet['unresolved_reason']}.")
    lines.extend(["", "| Design | Population | Minimum ratio | Passing / floor | Expectations matched | Study result |",
                  "|---|---:|---:|---:|---:|---|"])
    for label in ("before", "after"):
        side = packet[label]
        lines.append(f"| {label} | {side['population']} | {side['minimum_ratio']} | "
                     f"{side['passing']} / {side['minimum_passing']} | "
                     f"{side['expectations_matched']}/{side['candidate_count']} | {side['study_status']} |")
    if not packet["same_ratio_threshold"]:
        lines.extend(["", "The two designs use different candidate verdict thresholds."])
    lines.extend(["", "| Before (expected / observed) | After (expected / observed) | Scope | Before retained | "
                  "After retained | Rate change |", "|---|---|---|---:|---:|---:|"])
    for pair in packet["matched"]:
        left, right = pair["before"], pair["after"]
        for scope, change in pair["rate_deltas"].items():
            lines.append(f"| {_arm_text(left)} | {_arm_text(right)} | {scope} | "
                         f"{_format_counts(left['coverage'][scope])} | {_format_counts(right['coverage'][scope])} | {change} |")
    for group in ("removed", "added"):
        for arm in packet[group]:
            for scope, counts in arm["coverage"].items():
                cells = [_arm_text(arm), "—", scope, _format_counts(counts), "—"] if group == "removed" else [
                    "—", _arm_text(arm), scope, "—", _format_counts(counts)]
                lines.append("| " + " | ".join(cells + [group]) + " |")
    return "\n".join(lines) + "\n"


def render(packet: dict, output_format: str) -> str:
    text = canonical_json(packet) if output_format == "json" else _markdown(packet)
    ensure_text_values_absent(text, tuple(c["value"] for c in bundle()["contract.json"]["canaries"]))
    return text
