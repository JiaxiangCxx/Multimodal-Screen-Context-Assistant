"""
ScreenSense Batch 9
Rule-based causal evidence classification.
"""

import re

from dataclasses import dataclass


@dataclass(frozen=True)
class CausalAssessment:

    role: str
    score: int
    reason: str


def extract_missing_resources(diagnostic):

    patterns = [
        r"No such file or directory\s*:?\s*['\"]([^'\"]+)['\"]",
        r"No module named\s*['\"]([^'\"]+)['\"]",
        r"Cannot find module\s*['\"]([^'\"]+)['\"]",
        r"File not found\s*:?\s*['\"]([^'\"]+)['\"]",
    ]

    resources = set()

    for pattern in patterns:

        for match in re.findall(
            pattern,
            diagnostic,
            re.IGNORECASE,
        ):

            resources.add(match.strip().lower())

    return resources


def contains_literal(line, literal):

    return bool(
        re.search(
            r"(?<![\w.])"
            + re.escape(literal)
            + r"(?![\w.])",
            line,
            re.IGNORECASE,
        )
    )


def classify_evidence(line, diagnostic):

    line = line.strip()

    if not line:

        return CausalAssessment(
            "unrelated", 0, "Empty OCR line."
        )

    error_pattern = (
        r"traceback|"
        r"\b\w*(?:Error|Exception)\s*:|"
        r'^\s*File\s+["\']|'
        r"No such file or directory|"
        r"No module named"
    )

    if re.search(
        error_pattern,
        line,
        re.IGNORECASE,
    ):

        return CausalAssessment(
            "error",
            0,
            "Observed error or traceback, "
            "not direct evidence of its introduction.",
        )

    resources = extract_missing_resources(
        diagnostic
    )

    assignment = bool(
        re.search(
            r"\b[A-Za-z_]\w*\s*=(?!=)",
            line,
        )
    )

    resource_operation = bool(
        re.search(
            r"\b(?:open|read_csv|load|"
            r"import|from|require)\b",
            line,
            re.IGNORECASE,
        )
    )

    for resource in resources:

        if not contains_literal(
            line,
            resource,
        ):
            continue

        if assignment:

            return CausalAssessment(
                "possible_cause",
                100,
                "Assignment contains the resource "
                "reported missing in the current error.",
            )

        if resource_operation:

            return CausalAssessment(
                "possible_cause",
                85,
                "Operation references the resource "
                "reported missing.",
            )

    command_pattern = (
        r"^(?:PS\s+[^>]*>\s*)?"
        r"(?:python|python3|py|node|"
        r"npm|pip|java|dotnet|"
        r"docker|git)\s+"
    )

    if re.search(
        command_pattern,
        line,
        re.IGNORECASE,
    ):

        return CausalAssessment(
            "possible_trigger",
            0,
            "Execution command; causal connection "
            "has not been established.",
        )

    if assignment:

        literals = re.findall(
            r"['\"]([^'\"]{3,})['\"]",
            line,
        )

        for literal in literals:

            if contains_literal(
                diagnostic,
                literal,
            ):

                return CausalAssessment(
                    "possible_cause",
                    50,
                    "Assignment contains a value "
                    "referenced by the diagnostic.",
                )

    return CausalAssessment(
        "unrelated",
        0,
        "Insufficient causal evidence.",
    )


def build_temporal_summary(candidates):

    if not candidates:

        return {
            "status": "insufficient_evidence",
            "earliest_observed_at": None,
            "highest_ranked_at": None,
            "candidate_count": 0,
            "explanation": (
                "No sufficiently relevant causal "
                "evidence was retrieved."
            ),
        }

    earliest = min(
        candidates,
        key=lambda item: item[1],
    )

    highest_ranked = max(
        candidates,
        key=lambda item: item[0],
    )

    return {
        "status": "possible_cause_identified",

        "earliest_observed_at": (
            earliest[1].isoformat()
        ),

        "highest_ranked_at": (
            highest_ranked[1].isoformat()
        ),

        "candidate_count": len(candidates),

        "explanation": (
            "Relevant evidence was observed before "
            "the current error. The earliest retrieved "
            "matching screenshot does not necessarily "
            "establish when the mistake was introduced."
        ),
    }