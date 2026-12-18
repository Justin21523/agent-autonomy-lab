from __future__ import annotations
import json
from typing import Any

CONJUNCTIVE_FIELDS: tuple[str, ...] = (
    "semantic_alignment",
    "structural_integrity",
    "anatomy_or_symmetry",
    "pbr_texture_cleanliness",
    "scale_and_grounding_visual",
)
RETRY_ACTIONS: tuple[str, ...] = ("NONE", "REGENERATE_2D", "REGENERATE_3D", "REBAKE_OR_DELIGHT", "RERIG_ONLY")

# Cost of each fallback stage: the emitted retry_action is the cheapest stage that can
# still repair every failing criterion (max cost over the failing checks).
ACTION_COST: dict[str, int] = {
    "NONE": 0,
    "RERIG_ONLY": 1,
    "REBAKE_OR_DELIGHT": 2,
    "REGENERATE_2D": 3,
    "REGENERATE_3D": 4,
}
REQUIRED_ACTION: dict[str, str] = {
    "semantic_alignment": "REGENERATE_2D",
    "structural_integrity": "REGENERATE_3D",
    "anatomy_or_symmetry": "RERIG_ONLY",
    "pbr_texture_cleanliness": "REBAKE_OR_DELIGHT",
    "scale_and_grounding_visual": "REGENERATE_3D",
}
def extract_json_object(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    start = cleaned.find("{")
    while start >= 0:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(cleaned[start : i + 1])
                    except Exception:  # noqa: BLE001
                        break
        start = cleaned.find("{", start + 1)
    return None


def _as_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "yes", "pass", "1"):
            return True
        if low in ("false", "no", "fail", "0"):
            return False
    return None


def validate_verdict(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    verdict: dict[str, Any] = {}
    for field in CONJUNCTIVE_FIELDS:
        if field not in raw:
            errors.append(f"missing_field:{field}")
            continue
        b = _as_bool(raw[field])
        if b is None:
            errors.append(f"not_boolean:{field}")
            continue
        verdict[field] = b
    conf = raw.get("confidence")
    if conf is None:
        errors.append("missing_field:confidence")
    else:
        try:
            conf_f = float(conf)
        except (TypeError, ValueError):
            errors.append("not_number:confidence")
        else:
            if not (0.0 <= conf_f <= 1.0):
                errors.append("out_of_range:confidence")
            else:
                verdict["confidence"] = conf_f
    defects = raw.get("defects", [])
    if isinstance(defects, str):
        defects = [defects] if defects.strip() else []
    if not isinstance(defects, list):
        errors.append("not_list:defects")
        defects = []
    verdict["defects"] = [str(d) for d in defects]
    action = raw.get("retry_action")
    if action is None:
        verdict["retry_action_vlm"] = None
    elif str(action).strip().upper() in ACTION_COST:
        verdict["retry_action_vlm"] = str(action).strip().upper()
    else:
        errors.append(f"invalid_enum:retry_action={action}")
    verdict["prompt_patch"] = str(raw.get("prompt_patch", ""))
    verdict["overall_pass_vlm"] = _as_bool(raw.get("overall_pass"))
    return verdict, errors


def enforce_conjunction(
    verdict: dict[str, Any],
    tier1_passed: bool,
    min_confidence: float,
) -> dict[str, Any]:
    """The conjunctive rule: every criterion must be true, or the asset fails."""
    failing = [f for f in CONJUNCTIVE_FIELDS if not verdict.get(f, False)]
    confidence = float(verdict.get("confidence", 0.0))
    conjunctive_pass = len(failing) == 0
    low_confidence = confidence < min_confidence
    overall_pass = conjunctive_pass and not low_confidence and bool(tier1_passed)

    if overall_pass:
        action = "NONE"
        drivers: list[str] = []
    else:
        drivers = list(failing)
        if low_confidence and not drivers:
            drivers.append(f"confidence<{min_confidence}")
        if not tier1_passed and not drivers:
            drivers.append("tier1_gate_failed")
        cost = 0
        for d in drivers:
            cost = max(cost, ACTION_COST.get(REQUIRED_ACTION.get(d, "REGENERATE_3D"), 4))
        action = next(k for k, v in ACTION_COST.items() if v == cost)
    return {
        "overall_pass": overall_pass,
        "conjunctive_pass": conjunctive_pass,
        "failing_criteria": failing,
        "low_confidence": low_confidence,
        "min_confidence": min_confidence,
        "tier1_passed": bool(tier1_passed),
        "retry_action": action,
        "retry_drivers": drivers,
        "vlm_claimed_overall_pass": verdict.get("overall_pass_vlm"),
        "override_applied": verdict.get("overall_pass_vlm") is not None
        and bool(verdict.get("overall_pass_vlm")) != overall_pass,
    }


# --------------------------------------------------------------------------- #
# Bounded retry state + quarantine
