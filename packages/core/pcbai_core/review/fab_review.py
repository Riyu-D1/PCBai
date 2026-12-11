"""Deterministic parsing of fabrication review messages and draft replies."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TypedDict

from pcbai_core.models import Evidence, FabReviewFinding, Severity


class _MatchGroup(TypedDict):
    start: int
    end: int
    matches: list[tuple[int, int, int, Severity, str, str]]


_REF_BODY = r"(?:TP|[RUCLDJQTPF])\d+[A-Z]?"
_REF_LIST = rf"{_REF_BODY}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+){_REF_BODY})*"
_CONTRASTIVE_CONNECTORS = {"while", "but", "whereas"}
_FEATURE_CLAUSE_START = re.compile(
    rf"^(?:(?:at|on|near)\s+{_REF_BODY}(?:\s+pad\s+\d+)?\s+)?"
    r"(?:the\s+|a\s+|an\s+)?"
    r"(?:min(?:imum)?\s+)?"
    r"(?:annular\s+ring|trace|track|spacing|clearance|drill|hole|exposed\s+copper|"
    r"solder\s*mask|silk\s*screen|legend|castellated)\b",
    re.I,
)


def _starts_new_fabrication_issue(sentence: str, start: int) -> bool:
    return bool(_FEATURE_CLAUSE_START.match(sentence[start:].lstrip()))

_PATTERNS: list[tuple[re.Pattern[str], Severity, str, str]] = [
    (
        re.compile(r"\bannular ring\b", re.I),
        Severity.error,
        "annular-ring",
        "Check drill-to-copper annular ring against the quoted process.",
    ),
    (
        re.compile(
            r"\bmin(?:imum)?\s+(?:trace|track)(?:\s+width)?\b"
            r"|\b(?:trace|track)\s+width\s+and\s+(?:trace|track)\s+clearance\b"
            r"|\b(?:trace|track)\s+width\b",
            re.I,
        ),
        Severity.error,
        "minimum-trace",
        "Measure narrow copper features and compare with the quoted process.",
    ),
    (
        re.compile(r"\bspacing\b|\bclearance\b", re.I),
        Severity.error,
        "spacing-clearance",
        "Measure copper spacing and compare with the quoted process.",
    ),
    (
        re.compile(r"\bdrill\b|\bhole\b", re.I),
        Severity.warning,
        "drill-hole",
        "Check drill sizes, plating, and hole-to-copper clearance.",
    ),
    (
        re.compile(r"\bexposed copper\b|\bsolder bridging\b|\bHASL\b|\bENIG\b", re.I),
        Severity.warning,
        "surface-finish-bridging",
        "Review fine-pitch exposed copper, surface finish, and solder-bridging risk before accepting any finish change or surcharge.",
    ),
    (
        re.compile(r"\bsolder ?mask\b", re.I),
        Severity.warning,
        "soldermask",
        "Inspect soldermask openings, dams, and expansion.",
    ),
    (
        re.compile(r"\bsilk ?screen\b|\blegend\b", re.I),
        Severity.info,
        "silkscreen",
        "Confirm legend clipping, size, and polarity marks.",
    ),
    (
        re.compile(r"\bcastellated\b", re.I),
        Severity.warning,
        "castellated-edge",
        "Confirm castellated hole placement and edge geometry.",
    ),
]


def _clause_after_match(sentence: str, end: int) -> str:
    tail = sentence[end:]
    clause_end = len(tail)
    for separator in re.finditer(r"[.!?;](?=\s|$)", tail, re.I):
        clause_end = min(clause_end, separator.start())
        break
    clause = tail[:clause_end]
    for feature in re.finditer(
        r"\b(?:solder ?mask|silk ?screen|legend|annular ring|drill|hole|clearance|spacing|castellated)\b",
        clause,
        re.I,
    ):
        clause = clause[: feature.start()]
        break
    return clause.lower()


def _is_trace_width_concern(sentence: str, start: int, end: int) -> bool:
    matched = sentence[start:end].lower()
    matched_minimum = bool(re.match(r"min(?:imum)?\s+", matched))
    prefix = sentence[max(0, start - 12) : start].lower()
    prefixed_minimum = bool(re.search(r"\bmin(?:imum)?\s+$", prefix))
    local_context = _issue_segment(sentence, start, end)
    compliance = re.compile(
        r"\b(?:meets|complies\s+with|satisfies|passes)\s+"
        r"(?:this\s+|that\s+|the\s+)?(?:requirement|minimum|rule)\b",
        re.I,
    )
    for match in compliance.finditer(local_context):
        prefix = local_context[max(0, match.start() - 18) : match.start()]
        if not re.search(r"\b(?:not|no|never|doesn't|does\s+not|didn't|did\s+not)\W*$", prefix):
            return False
    prefix_before_match = sentence[:start]
    if re.match(rf"^\s*{_REF_BODY}\s*:\s*$", prefix_before_match, re.I):
        local_context = f"{prefix_before_match.strip()} {local_context}"
    if (matched_minimum or prefixed_minimum) and (
        _extract_refs(local_context)
        or re.search(r"\b(?:found|measured|actual|detected)\b", local_context, re.I)
    ):
        return True
    if re.match(r"(?:trace|track)\s+width\s+and\s+(?:trace|track)\s+clearance\b", sentence[start:], re.I):
        return True
    imperative = re.match(
        r"^\s*(?:please\s+)?(?:ensure|keep|maintain|use|increase|adjust|modify|change|correct|fix)\b",
        sentence,
        re.I,
    )
    clause_boundary = re.search(r"[:,;]", sentence)
    if imperative and (not clause_boundary or start < clause_boundary.start()):
        return False

    clause = _clause_after_match(sentence, end)
    violation = re.compile(
        r"\btoo\s+small\b"
        r"|\bbelow\b(?=\s+(?:the\b|our\b|their\b|a\b|an\b|process\b|minimum\b|\d))"
        r"|\bless\s+than\b"
        r"|\bsmaller\s+than\b"
        r"|\bunder\b(?=\s+(?:the\b|our\b|their\b|a\b|an\b|process\b|minimum\b|\d))"
        r"|\bonly\b(?=\s+(?:about\s+|approximately\s+)?\d)",
        re.I,
    )
    if re.match(
        r"^\s*(?:(?:at|on|near)\s+\w+(?:\s+pad\s+\d+)?\s+)*(?:(?:is|has)\s+)?(?:a\s+)?violation\b",
        clause,
        re.I,
    ):
        return True
    if re.match(
        r"^\s*(?:(?:at|on|near)\s+\w+(?:\s+pad\s+\d+)?\s+)*"
        r"(?:(?:of|measuring|measured\s+at)\s+(?:only\s+)?\d+(?:\.\d+)?\s*mm\s+)?"
        r"(?:is|are|was|were)\s+not\s+(?:acceptable|accepted)\b",
        clause,
        re.I,
    ):
        return True

    for match in violation.finditer(clause):
        prefix = clause[max(0, match.start() - 32) : match.start()]
        if re.search(r"\bnot\s+(?:much|far|significantly)\W*$", prefix):
            return True
        if re.search(r"\b(?:not|no)\b[\s\"'“”‘’]*(?:\w+[\s\"'“”‘’]*){0,2}$", prefix):
            continue
        return True
    return False


def _is_non_minimum_width_requirement(sentence: str, start: int, end: int) -> bool:
    prefix = sentence[max(0, start - 40) : start].lower()
    clause = _clause_after_match(sentence, end)
    for feature in re.finditer(
        r"\b(?:solder ?mask|silk ?screen|legend|annular ring|drill|hole|clearance|spacing|castellated)\b",
        clause,
        re.I,
    ):
        clause = clause[: feature.start()]
        break
    context = f"{prefix} {clause}"
    return bool(
        re.search(
            r"\b(?:exceeds?|above|over)\s+(?:the\s+)?maximum\b|\btoo\s+wide\b|\bimpedance\b",
            context,
            re.I,
        )
    )


def _issue_segment(sentence: str, start: int, end: int) -> str:
    left = 0
    right = len(sentence)
    for separator in re.finditer(r"\.(?=\s|$)|[!?;:]|(?<!\d),(?!\d)|\s+(?:and|or|while|but|whereas)\s+", sentence, re.I):
        connector = separator.group().strip().lower()
        if connector in _CONTRASTIVE_CONNECTORS and not _starts_new_fabrication_issue(sentence, separator.end()):
            continue
        if separator.end() <= start:
            left = separator.end()
        elif separator.start() >= end:
            right = separator.start()
            break
    return re.sub(r"\s+", " ", sentence[left:right].strip().lower())


def parse_fab_review(text: str, pcb_path: str | Path | None = None) -> list[FabReviewFinding]:
    """Extract deterministic findings; never infer dimensions not present in text.

    When ``pcb_path`` is supplied, relevant deterministic board DFM observations are
    attached as evidence. Those observations are measurements/heuristics against
    public rules, not proof that the fab message is correct.
    """
    findings: list[FabReviewFinding] = []
    emitted: set[tuple[str, tuple[str, ...], str, str]] = set()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    for sentence in sentences:
        matches: list[tuple[int, int, int, Severity, str, str]] = []
        for pattern_index, (pattern, severity, rule, action) in enumerate(_PATTERNS):
            for match in pattern.finditer(sentence):
                match_rule = rule
                match_action = action
                if rule == "minimum-trace":
                    if not _is_trace_width_concern(sentence, match.start(), match.end()):
                        continue
                    if _is_non_minimum_width_requirement(sentence, match.start(), match.end()):
                        match_rule = "trace-width-requirement"
                        match_action = "Check the quoted trace-width requirement against the design intent and fabrication notes."
                matches.append((match.start(), match.end(), pattern_index, severity, match_rule, match_action))
        if not matches:
            if re.search(r"\bR\d+\b|\bC\d+\b|\bU\d+\b", sentence):
                refs = _extract_refs(sentence)
                findings.append(
                    FabReviewFinding(
                        ref=refs[0] if refs else None,
                        refs=refs,
                        severity=Severity.info,
                        message=sentence,
                        proposed_action="Inspect the cited reference in the PCB and fabrication files.",
                    )
                )
            continue

        matches.sort(key=lambda item: (item[0], item[2], -(item[1] - item[0])))
        groups: list[_MatchGroup] = []
        for match_item in matches:
            start, end, _pattern_index, _severity, _rule, _action = match_item
            if groups and start <= groups[-1]["end"] + 2:
                groups[-1]["end"] = max(groups[-1]["end"], end)
                groups[-1]["matches"].append(match_item)
            else:
                groups.append({"start": start, "end": end, "matches": [match_item]})

        for group in groups:
            group_start = group["start"]
            group_end = group["end"]
            refs = _refs_in_group_clause(sentence, group_start, group_end)

            group_rules: set[str] = set()
            for _start, _end, _pattern_index, severity, rule, action in group["matches"]:
                if rule in group_rules:
                    continue
                group_rules.add(rule)
                key = (rule, tuple(refs), sentence, _issue_segment(sentence, group_start, group_end))
                if key in emitted:
                    continue
                emitted.add(key)
                findings.append(
                    FabReviewFinding(
                        ref=refs[0] if refs else None,
                        refs=refs,
                        severity=severity,
                        rule=rule,
                        message=sentence,
                        evidence=[Evidence(kind="fab-review-rule", uri_or_text=rule)],
                        proposed_action=action,
                    )
                )
    if pcb_path is not None:
        _attach_board_dfm_evidence(findings, Path(pcb_path))
    return findings


def _attach_board_dfm_evidence(findings: list[FabReviewFinding], pcb_path: Path) -> None:
    if not findings or not pcb_path.exists():
        return
    from pcbai_core.validators.dfm import check_dfm

    dfm_findings = check_dfm(pcb_path)
    if not dfm_findings:
        return
    relevant = {
        "annular-ring": {"dfm_small_annular_ring"},
        "minimum-trace": {"dfm_min_track_width"},
        "spacing-clearance": {"dfm_min_clearance"},
        "drill-hole": {"dfm_small_drill"},
    }
    for finding in findings:
        wanted = relevant.get(finding.rule or "")
        if not wanted:
            continue
        for dfm in dfm_findings:
            if dfm.rule not in wanted:
                continue
            measured_ref = dfm.location.ref if dfm.location else None
            if finding.refs and measured_ref not in finding.refs:
                continue
            finding.evidence.append(
                Evidence(kind="board-dfm", uri_or_text=f"{dfm.rule}: {dfm.message}")
            )


def parse_fab_review_file(path: str | Path, pcb_path: str | Path | None = None) -> list[FabReviewFinding]:
    return parse_fab_review(Path(path).read_text(encoding="utf-8"), pcb_path=pcb_path)


def generate_draft_reply(findings: list[FabReviewFinding]) -> str:
    if not findings:
        return (
            "Thank you for the review. I could not identify a specific fabrication concern from the message. "
            "Please point us to the exact file, layer, feature, or reference designator so we can check it."
        )
    lines = [
        "Thank you for the fabrication review. We are checking the following points against the PCB files:",
        "",
    ]
    for idx, finding in enumerate(findings, 1):
        target = f" for {finding.ref}" if finding.ref else ""
        action = f" {finding.proposed_action}" if finding.proposed_action else ""
        lines.append(f"{idx}. {finding.message}{target}.{action}")
    lines.extend(
        [
            "",
            "We will reply with either corrected files or measurements and a decision. This draft must be reviewed by a human before sending.",
        ]
    )
    return "\n".join(lines)


def write_draft_reply(findings: list[FabReviewFinding], output: str | Path) -> Path:
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(generate_draft_reply(findings), encoding="utf-8")
    return out


def _extract_ref_spans(sentence: str) -> list[tuple[int, int, str]]:
    return [
        (match.start(), match.end(), match.group(1).upper())
        for match in re.finditer(rf"\b({_REF_BODY})\b", sentence, re.I)
    ]


def _extract_refs(sentence: str) -> list[str]:
    refs: list[str] = []
    for _start, _end, ref in _extract_ref_spans(sentence):
        if ref not in refs:
            refs.append(ref)
    return refs


def _affected_by_refs(sentence: str, group_start: int) -> list[str]:
    prefix = sentence[:group_start]
    match = re.search(
        rf"\b({_REF_LIST})\s+"
        r"(?:is|are|was|were)\s+affected\s+by\s+(?:[a-z-]+\s+){0,3}$",
        prefix,
        re.I,
    )
    if not match:
        match = re.search(
            rf"\b({_REF_LIST})\s+"
            r"(?:is|are|was|were)\s+affected\s+by\s+(?:this|that|the)\s+(?:issue|defect|problem)\s*:\s*$",
            prefix,
            re.I,
        )
    if not match:
        return []
    return _extract_refs(match.group(1))


def _refs_in_group_clause(sentence: str, group_start: int, group_end: int) -> list[str]:
    clause_left = 0
    clause_right = len(sentence)
    for separator in re.finditer(r"[:,;]|\s+(?:and|or|while|but|whereas)\s+", sentence):
        connector = separator.group().strip().lower()
        if connector in {"and", "or"}:
            prefix = sentence[: separator.start()].rstrip()
            suffix = sentence[separator.end() :].lstrip()
            connects_refs = re.search(rf"{_REF_BODY}(?:\s+pad\s+\d+)?$", prefix, re.I) and re.match(
                rf"{_REF_BODY}(?:\s+pad\s+\d+)?\b", suffix, re.I
            )
            if connects_refs:
                continue
        if connector in _CONTRASTIVE_CONNECTORS and not _starts_new_fabrication_issue(sentence, separator.end()):
            continue
        if (
            separator.group() == ","
            and separator.start() > 0
            and separator.end() < len(sentence)
            and sentence[separator.start() - 1].isdigit()
            and sentence[separator.end()].isdigit()
        ):
            continue
        if separator.group() == ":" and re.search(rf"\b{_REF_BODY}\s*$", sentence[: separator.start()], re.I):
            continue
        after_separator = sentence[separator.end() :]
        affected_list = re.match(
            rf"\s*{_REF_LIST}"
            r"\s+(?:is|are|was|were)\s+(?:the\s+)?(?:parts?\s+)?affected\b(?!\s+by\b)",
            after_separator,
            re.I,
        )
        backward_reference = re.match(
            rf"\s*{_REF_LIST}"
            r"\s+(?:is|are|was|were)\s+(?:the\s+)?(?:parts?\s+)?affected\s+by\s+(?:this|that|the)\s+(?:issue|defect|problem)\b(?=\s*(?:[.!?;,]|$))",
            after_separator,
            re.I,
        )
        if separator.group() == "," and (affected_list or backward_reference):
            continue
        if (
            separator.group() == ","
            and re.search(rf"\b{_REF_BODY}\s*$", sentence[: separator.start()], re.I)
            and re.match(rf"\s*(?:and\s+)?{_REF_BODY}\b", sentence[separator.end() :], re.I)
        ):
            continue
        if separator.end() <= group_start:
            clause_left = separator.end()
        elif separator.start() >= group_end:
            clause_right = separator.start()
            break
    refs = _refs_in_range(sentence, clause_left, clause_right)
    for ref in _affected_by_refs(sentence, group_start):
        if ref not in refs:
            refs.append(ref)
    if not refs:
        prefix = sentence[:group_start]
        connector = re.search(r"\b(?:but|while|whereas)\s+$", prefix, re.I)
        if connector:
            prior_text = prefix[: connector.start()]
            prior_left = 0
            for boundary in re.finditer(r"[:,;]|\s+(?:and|or|while|but|whereas)\s+", prior_text):
                prior_left = boundary.end()
            prior_refs = _extract_refs(prior_text[prior_left:])
            if len(prior_refs) == 1:
                refs = prior_refs
    return refs


def _refs_in_range(sentence: str, left: int, right: int) -> list[str]:
    refs: list[str] = []
    for start, end, ref in _extract_ref_spans(sentence):
        center = (start + end) / 2
        if left <= center < right and ref not in refs:
            refs.append(ref)
    return refs

