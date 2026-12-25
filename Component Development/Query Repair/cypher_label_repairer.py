import re
from typing import Any


class CypherLabelRepairer:
    """
    Applies minimal node-label repairs to a Cypher query.

    Input:
        Original Cypher query
        Ranked results from LabelCandidateRanker

    Output:
        Repaired Cypher query
        Applied repair details

    This class only repairs node labels. It does not repair
    variables, properties, relationships, directions, or values.
    """

    def repair(
        self,
        cypher: str,
        ranked_results: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """
        Apply the best ranked label candidate for each repair request.

        Parameters
        ----------
        cypher:
            Original Cypher query.

        ranked_results:
            Output returned by LabelCandidateRanker.rank().

        Returns
        -------
        dict:
            Repair result containing the original query,
            repaired query, applied repairs, skipped repairs,
            and repair status.
        """

        if not isinstance(cypher, str) or not cypher.strip():
            return {
                "original_cypher": cypher,
                "repaired_cypher": cypher,
                "applied_repairs": [],
                "skipped_repairs": [],
                "repair_count": 0,
                "status": "INVALID_CYPHER"
            }

        if not ranked_results:
            return {
                "original_cypher": cypher,
                "repaired_cypher": cypher,
                "applied_repairs": [],
                "skipped_repairs": [],
                "repair_count": 0,
                "status": "NO_REPAIR_RESULTS"
            }

        repaired_cypher = cypher

        applied_repairs = []
        skipped_repairs = []

        repair_operations = (
            self._build_repair_operations(
                ranked_results
            )
        )

        for operation in repair_operations:

            variable = operation.get("variable")
            incorrect_label = operation.get(
                "incorrect_label"
            )
            replacement_label = operation.get(
                "replacement_label"
            )

            if not incorrect_label:
                skipped_repairs.append({
                    **operation,
                    "reason": "Incorrect label is missing."
                })
                continue

            if not replacement_label:
                skipped_repairs.append({
                    **operation,
                    "reason": "Replacement label is missing."
                })
                continue

            if incorrect_label == replacement_label:
                skipped_repairs.append({
                    **operation,
                    "reason": (
                        "Incorrect and replacement labels "
                        "are identical."
                    )
                })
                continue

            updated_cypher, replacement_count = (
                self._replace_label(
                    cypher=repaired_cypher,
                    variable=variable,
                    incorrect_label=incorrect_label,
                    replacement_label=replacement_label
                )
            )

            if replacement_count == 0:
                skipped_repairs.append({
                    **operation,
                    "reason": (
                        "The matching node label was not found "
                        "in the Cypher query."
                    )
                })
                continue

            repaired_cypher = updated_cypher

            applied_repairs.append({
                **operation,
                "replacement_count":
                    replacement_count,

                "status":
                    "APPLIED"
            })

        if applied_repairs:
            status = "REPAIRED"
        elif skipped_repairs:
            status = "NO_REPAIR_APPLIED"
        else:
            status = "NO_REPAIR_NEEDED"

        return {
            "original_cypher":
                cypher,

            "repaired_cypher":
                repaired_cypher,

            "applied_repairs":
                applied_repairs,

            "skipped_repairs":
                skipped_repairs,

            "repair_count":
                len(applied_repairs),

            "status":
                status
        }

    # ==========================================================
    # Repair-operation construction
    # ==========================================================

    def _build_repair_operations(
        self,
        ranked_results: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Convert ranked results into minimal repair operations.
        """

        operations = []

        for result in ranked_results:

            if not isinstance(result, dict):
                continue

            ranking_status = result.get(
                "ranking_status"
            )

            if ranking_status != "RANKED":
                continue

            best_candidate = result.get(
                "best_candidate"
            )

            if not isinstance(best_candidate, dict):
                continue

            replacement_label = best_candidate.get(
                "label"
            )

            incorrect_label = result.get(
                "incorrect_label"
            )

            variable = result.get(
                "variable"
            )

            if not incorrect_label:
                repair_request = result.get(
                    "repair_request",
                    {}
                )

                if isinstance(repair_request, dict):
                    incorrect_label = repair_request.get(
                        "incorrect_label"
                    )

            if not variable:
                repair_request = result.get(
                    "repair_request",
                    {}
                )

                if isinstance(repair_request, dict):
                    variable = repair_request.get(
                        "variable"
                    )

            operations.append({
                "variable":
                    variable,

                "incorrect_label":
                    incorrect_label,

                "replacement_label":
                    replacement_label,

                "candidate_rank":
                    best_candidate.get(
                        "rank"
                    ),

                "total_score":
                    best_candidate.get(
                        "total_score"
                    ),

                "lexical_similarity":
                    best_candidate.get(
                        "lexical_similarity"
                    ),

                "retrieval_strategy":
                    result.get(
                        "retrieval_strategy"
                    )
            })

        return self._remove_duplicate_operations(
            operations
        )

    def _remove_duplicate_operations(
        self,
        operations: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Remove duplicate repair operations.

        A repair is considered duplicate when variable,
        incorrect label, and replacement label are the same.
        """

        unique_operations = []
        seen = set()

        for operation in operations:

            key = (
                operation.get("variable"),
                operation.get("incorrect_label"),
                operation.get("replacement_label")
            )

            if key in seen:
                continue

            seen.add(key)
            unique_operations.append(
                operation
            )

        return unique_operations

    # ==========================================================
    # Label replacement
    # ==========================================================

    def _replace_label(
        self,
        cypher: str,
        variable: str | None,
        incorrect_label: str,
        replacement_label: str
    ) -> tuple[str, int]:
        """
        Replace a node label using the variable and incorrect label.

        Preferred replacement:

            (c:Cropp) -> (c:Crop)

        If the variable is unavailable, a safe label-only replacement
        is attempted inside node patterns.
        """

        if variable:
            updated_cypher, count = (
                self._replace_variable_label(
                    cypher=cypher,
                    variable=variable,
                    incorrect_label=incorrect_label,
                    replacement_label=replacement_label
                )
            )

            if count > 0:
                return updated_cypher, count

        return self._replace_label_without_variable(
            cypher=cypher,
            incorrect_label=incorrect_label,
            replacement_label=replacement_label
        )

    def _replace_variable_label(
        self,
        cypher: str,
        variable: str,
        incorrect_label: str,
        replacement_label: str
    ) -> tuple[str, int]:
        """
        Replace a label attached to a specific node variable.

        Supports patterns such as:

            (c:Cropp)
            (c : Cropp)
            (c:Cropp {name: 'mango'})
            (c:Cropp:AnotherLabel)
        """

        escaped_variable = re.escape(variable)
        escaped_label = re.escape(
            incorrect_label
        )

        pattern = re.compile(
            rf"""
            (
                \(
                \s*
                `{escaped_variable}` |
                \(
                \s*
                {escaped_variable}
            )
            (
                (?:
                    [^()'"] |
                    '(?:\\.|[^'\\])*' |
                    "(?:\\.|[^"\\])*"
                )*?
            )
            :
            \s*
            `?
            {escaped_label}
            `?
            (?=
                \s*
                (?:
                    :
                    |
                    \{{
                    |
                    \)
                )
            )
            """,
            re.VERBOSE
        )

        def replacement(
            match: re.Match
        ) -> str:

            return (
                match.group(1)
                + match.group(2)
                + ":"
                + replacement_label
            )

        return pattern.subn(
            replacement,
            cypher
        )

    def _replace_label_without_variable(
        self,
        cypher: str,
        incorrect_label: str,
        replacement_label: str
    ) -> tuple[str, int]:
        """
        Replace an incorrect label only inside node patterns.

        This fallback avoids replacing text in relationship types,
        string values, comments, or return aliases where possible.
        """

        node_pattern = re.compile(
            r"""
            \(
            (?P<content>
                (?:
                    [^()'"] |
                    '(?:\\.|[^'\\])*' |
                    "(?:\\.|[^"\\])*"
                )*
            )
            \)
            """,
            re.VERBOSE
        )

        label_pattern = re.compile(
            rf"""
            :
            \s*
            `?
            {re.escape(incorrect_label)}
            `?
            (?=
                \s*
                (?:
                    :
                    |
                    \{{
                    |
                    $
                )
            )
            """,
            re.VERBOSE
        )

        replacement_count = 0

        def replace_node(
            match: re.Match
        ) -> str:

            nonlocal replacement_count

            content = match.group("content")

            updated_content, count = (
                label_pattern.subn(
                    f":{replacement_label}",
                    content
                )
            )

            replacement_count += count

            return f"({updated_content})"

        updated_cypher = node_pattern.sub(
            replace_node,
            cypher
        )

        return (
            updated_cypher,
            replacement_count
        )