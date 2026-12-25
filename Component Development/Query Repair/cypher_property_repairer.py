import re
from typing import Any


class CypherPropertyRepairer:
    """
    Applies ranked property repairs to a Cypher query.

    Example:

        MATCH (c:Crop)
        WHERE c.name1 = 'mango'
        RETURN c

    becomes:

        MATCH (c:Crop)
        WHERE c.name = 'mango'
        RETURN c

    This component does not select a candidate. It only applies the
    best candidate selected by PropertyCandidateRanker.
    """

    def __init__(
        self,
        minimum_score: float = 0.0
    ):
        self.minimum_score = minimum_score

    def repair(
        self,
        original_cypher: str,
        ranking_results: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """
        Apply all valid ranked property repairs.

        Parameters
        ----------
        original_cypher:
            Original Cypher query.

        ranking_results:
            Output produced by PropertyCandidateRanker.rank().

        Returns
        -------
        dict:
            Repaired query and repair audit information.
        """

        if not isinstance(original_cypher, str):
            return {
                "original_cypher": original_cypher,
                "repaired_cypher": original_cypher,
                "repairs": [],
                "repair_count": 0,
                "status": "INVALID_CYPHER",
                "reason": "The original Cypher must be a string."
            }

        if not ranking_results:
            return {
                "original_cypher": original_cypher,
                "repaired_cypher": original_cypher,
                "repairs": [],
                "repair_count": 0,
                "status": "NO_REPAIR",
                "reason": "No property ranking results were provided."
            }

        repaired_cypher = original_cypher
        repair_audit = []

        for ranking_result in ranking_results:

            repair_result = self._apply_single_repair(
                cypher=repaired_cypher,
                ranking_result=ranking_result
            )

            repaired_cypher = repair_result[
                "repaired_cypher"
            ]

            repair_audit.append(
                repair_result["audit"]
            )

        applied_count = sum(
            1
            for repair in repair_audit
            if repair.get("applied")
        )

        if applied_count == 0:
            status = "NO_REPAIR_APPLIED"

        elif applied_count == len(repair_audit):
            status = "REPAIRED"

        else:
            status = "PARTIALLY_REPAIRED"

        return {
            "original_cypher": original_cypher,
            "repaired_cypher": repaired_cypher,
            "repairs": repair_audit,
            "repair_count": applied_count,
            "status": status
        }

    # ==========================================================
    # Single property repair
    # ==========================================================

    def _apply_single_repair(
        self,
        cypher: str,
        ranking_result: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Apply one ranked property repair.
        """

        incorrect_property = ranking_result.get(
            "incorrect_property"
        )

        correct_property = ranking_result.get(
            "best_candidate"
        )

        variable = ranking_result.get(
            "variable"
        )

        label = ranking_result.get(
            "label"
        )

        best_score = ranking_result.get(
            "best_score"
        )

        ranking_status = ranking_result.get(
            "status"
        )

        audit = {
            "repair_type": "PROPERTY_REPAIR",
            "variable": variable,
            "label": label,
            "incorrect_property": incorrect_property,
            "correct_property": correct_property,
            "best_score": best_score,
            "ranking_status": ranking_status,
            "replacement_strategy": None,
            "replacement_count": 0,
            "applied": False,
            "reason": None
        }

        if ranking_status != "RANKED":
            audit["reason"] = (
                "The property ranking result is not ranked."
            )

            return {
                "repaired_cypher": cypher,
                "audit": audit
            }

        if not incorrect_property:
            audit["reason"] = (
                "The incorrect property is missing."
            )

            return {
                "repaired_cypher": cypher,
                "audit": audit
            }

        if not correct_property:
            audit["reason"] = (
                "No best property candidate was selected."
            )

            return {
                "repaired_cypher": cypher,
                "audit": audit
            }

        if (
            best_score is not None
            and best_score < self.minimum_score
        ):
            audit["reason"] = (
                f"The best score {best_score} is below "
                f"the minimum score {self.minimum_score}."
            )

            return {
                "repaired_cypher": cypher,
                "audit": audit
            }

        if (
            self._normalize_property(incorrect_property)
            == self._normalize_property(correct_property)
        ):
            audit["reason"] = (
                "The incorrect and correct properties are identical "
                "after normalization."
            )

            return {
                "repaired_cypher": cypher,
                "audit": audit
            }

        # ------------------------------------------------------
        # 1. Repair variable.property expressions
        # ------------------------------------------------------

        if variable:

            repaired_query, replacement_count = (
                self._replace_variable_property(
                    cypher=cypher,
                    variable=variable,
                    incorrect_property=incorrect_property,
                    correct_property=correct_property
                )
            )

            if replacement_count > 0:

                audit.update({
                    "replacement_strategy":
                        "VARIABLE_PROPERTY",

                    "replacement_count":
                        replacement_count,

                    "applied":
                        True,

                    "reason":
                        (
                            f"Replaced '{variable}."
                            f"{incorrect_property}' with "
                            f"'{variable}.{correct_property}'."
                        )
                })

                return {
                    "repaired_cypher": repaired_query,
                    "audit": audit
                }

        # ------------------------------------------------------
        # 2. Repair property inside node map
        #
        # Example:
        # (c:Crop {name1: 'mango'})
        # ------------------------------------------------------

        if variable:

            repaired_query, replacement_count = (
                self._replace_node_map_property(
                    cypher=cypher,
                    variable=variable,
                    incorrect_property=incorrect_property,
                    correct_property=correct_property
                )
            )

            if replacement_count > 0:

                audit.update({
                    "replacement_strategy":
                        "NODE_MAP_PROPERTY",

                    "replacement_count":
                        replacement_count,

                    "applied":
                        True,

                    "reason":
                        (
                            f"Replaced property '{incorrect_property}' "
                            f"inside the node pattern for variable "
                            f"'{variable}'."
                        )
                })

                return {
                    "repaired_cypher": repaired_query,
                    "audit": audit
                }

        # ------------------------------------------------------
        # 3. Repair generic map property
        #
        # Example:
        # SET c += {name1: 'mango'}
        # ------------------------------------------------------

        repaired_query, replacement_count = (
            self._replace_generic_map_property(
                cypher=cypher,
                incorrect_property=incorrect_property,
                correct_property=correct_property
            )
        )

        if replacement_count > 0:

            audit.update({
                "replacement_strategy":
                    "GENERIC_MAP_PROPERTY",

                "replacement_count":
                    replacement_count,

                "applied":
                    True,

                "reason":
                    (
                        f"Replaced map property "
                        f"'{incorrect_property}' with "
                        f"'{correct_property}'."
                    )
            })

            return {
                "repaired_cypher": repaired_query,
                "audit": audit
            }

        audit["reason"] = (
            f"Property '{incorrect_property}' was not found "
            "in a supported Cypher property context."
        )

        return {
            "repaired_cypher": cypher,
            "audit": audit
        }

    # ==========================================================
    # Variable property repair
    # ==========================================================

    def _replace_variable_property(
        self,
        cypher: str,
        variable: str,
        incorrect_property: str,
        correct_property: str
    ) -> tuple[str, int]:
        """
        Replace:

            c.name1

        with:

            c.name

        Also supports backtick identifiers:

            c.`name1`
        """

        variable_pattern = self._identifier_pattern(
            variable
        )

        property_pattern = self._identifier_pattern(
            incorrect_property
        )

        pattern = re.compile(
            rf"""
            (?<![A-Za-z0-9_`])
            (?P<variable>{variable_pattern})
            \s*
            \.
            \s*
            (?P<property>{property_pattern})
            (?![A-Za-z0-9_`])
            """,
            re.IGNORECASE | re.VERBOSE
        )

        replacement_property = (
            self._format_replacement_identifier(
                correct_property
            )
        )

        def replacement(match: re.Match) -> str:

            matched_variable = match.group(
                "variable"
            )

            return (
                f"{matched_variable}."
                f"{replacement_property}"
            )

        return pattern.subn(
            replacement,
            cypher
        )

    # ==========================================================
    # Node map repair
    # ==========================================================

    def _replace_node_map_property(
        self,
        cypher: str,
        variable: str,
        incorrect_property: str,
        correct_property: str
    ) -> tuple[str, int]:
        """
        Replace a property inside the node pattern belonging to
        a particular variable.

        Example:

            (c:Crop {name1: 'mango'})

        becomes:

            (c:Crop {name: 'mango'})
        """

        variable_pattern = self._identifier_pattern(
            variable
        )

        node_pattern = re.compile(
            rf"""
            \(
            \s*
            {variable_pattern}
            (?P<node_content>
                [^)]*
            )
            \)
            """,
            re.IGNORECASE | re.VERBOSE
        )

        total_replacements = 0

        def repair_node(match: re.Match) -> str:

            nonlocal total_replacements

            complete_node = match.group(0)

            repaired_node, replacement_count = (
                self._replace_property_key_in_map(
                    text=complete_node,
                    incorrect_property=incorrect_property,
                    correct_property=correct_property
                )
            )

            total_replacements += replacement_count

            return repaired_node

        repaired_cypher = node_pattern.sub(
            repair_node,
            cypher
        )

        return (
            repaired_cypher,
            total_replacements
        )

    # ==========================================================
    # Generic map property repair
    # ==========================================================

    def _replace_generic_map_property(
        self,
        cypher: str,
        incorrect_property: str,
        correct_property: str
    ) -> tuple[str, int]:
        """
        Replace property keys followed by a colon.

        Examples:

            {name1: 'mango'}
            SET c += {name1: 'mango'}
        """

        return self._replace_property_key_in_map(
            text=cypher,
            incorrect_property=incorrect_property,
            correct_property=correct_property
        )

    def _replace_property_key_in_map(
        self,
        text: str,
        incorrect_property: str,
        correct_property: str
    ) -> tuple[str, int]:
        """
        Replace a property only when used as a map key.

        The colon is preserved.
        """

        property_pattern = self._identifier_pattern(
            incorrect_property
        )

        pattern = re.compile(
            rf"""
            (?<![A-Za-z0-9_`])
            (?P<property>{property_pattern})
            (?P<spacing>\s*)
            :
            """,
            re.IGNORECASE | re.VERBOSE
        )

        replacement_property = (
            self._format_replacement_identifier(
                correct_property
            )
        )

        def replacement(match: re.Match) -> str:

            spacing = match.group(
                "spacing"
            )

            return (
                f"{replacement_property}"
                f"{spacing}:"
            )

        return pattern.subn(
            replacement,
            text
        )

    # ==========================================================
    # Identifier helpers
    # ==========================================================

    def _identifier_pattern(
        self,
        identifier: str
    ) -> str:
        """
        Create a regex pattern that supports both plain and
        backtick-escaped Cypher identifiers.
        """

        identifier = str(
            identifier
        ).strip()

        identifier_without_backticks = (
            identifier.strip("`")
        )

        escaped_identifier = re.escape(
            identifier_without_backticks
        )

        return (
            rf"(?:`{escaped_identifier}`|"
            rf"{escaped_identifier})"
        )

    def _format_replacement_identifier(
        self,
        identifier: str
    ) -> str:
        """
        Return a valid Cypher property identifier.

        Simple identifiers remain unquoted. Other identifiers
        are wrapped in backticks.
        """

        identifier = str(
            identifier
        ).strip().strip("`")

        if re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_]*",
            identifier
        ):
            return identifier

        escaped_identifier = identifier.replace(
            "`",
            "``"
        )

        return f"`{escaped_identifier}`"

    def _normalize_property(
        self,
        property_name: Any
    ) -> str:
        """
        Normalize a property for equality checking.
        """

        if property_name is None:
            return ""

        return (
            str(property_name)
            .strip()
            .strip("`")
            .lower()
        )