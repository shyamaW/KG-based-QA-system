import re
from typing import Any, Optional


class CypherReturnRepairer:
    """
    Applies deterministic repairs only to the Cypher RETURN clause.

    Supported repair types:

        - return_variable
        - return_property_variable
        - return_property
        - return_function
        - return_expression
        - duplicate_return_item

    The repairer does not retrieve or rank candidates. It expects the
    highest-ranked candidate selected by ReturnCandidateRanker.
    """

    # ==========================================================
    # Constructor
    # ==========================================================

    def __init__(
        self,
        minimum_candidate_score: float = 0.0,
    ):
        """
        Initialize the RETURN-clause repairer.

        Args:
            minimum_candidate_score:
                A candidate scoring below this threshold will not
                be applied.
        """

        self.minimum_candidate_score = minimum_candidate_score

    # ==========================================================
    # Public method
    # ==========================================================

    def repair(
        self,
        cypher: str,
        repair_request: dict[str, Any],
        best_candidate: Optional[dict[str, Any]],
        parsed_query: Optional[Any] = None,
    ) -> dict[str, Any]:
        """
        Apply one deterministic repair to the RETURN clause.

        Args:
            cypher:
                Original Cypher query.

            repair_request:
                Repair request produced by ReturnErrorInterpreter.

            best_candidate:
                Highest-ranked candidate produced by
                ReturnCandidateRanker.

            parsed_query:
                Optional ParsedQuery. It is currently retained for
                architectural consistency and future extensions.

        Returns:
            Structured repair result containing:

                - success
                - applied
                - original_cypher
                - repaired_cypher
                - repair_type
                - original_return_clause
                - repaired_return_clause
                - original_return_item
                - repaired_return_item
                - candidate
                - message
        """

        validation_error = self._validate_repair_inputs(
            cypher=cypher,
            repair_request=repair_request,
            best_candidate=best_candidate,
        )

        if validation_error:
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message=validation_error,
            )

        return_clause = self._extract_return_clause(cypher)

        if return_clause is None:
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message="Cypher query does not contain a RETURN clause.",
            )

        return_items = self._split_return_items(
            return_clause["body"]
        )

        if not return_items:
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message="RETURN clause does not contain any return items.",
                original_return_clause=return_clause["full_clause"],
            )

        repair_type = repair_request.get("repair_type")

        if repair_type == "duplicate_return_item":
            return self._repair_duplicate_return_item(
                cypher=cypher,
                return_clause=return_clause,
                return_items=return_items,
                repair_request=repair_request,
                best_candidate=best_candidate,
            )

        return_item_index = self._resolve_return_item_index(
            repair_request=repair_request,
            return_items=return_items,
        )

        if return_item_index is None:
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message=(
                    "Unable to identify the affected RETURN item."
                ),
                original_return_clause=return_clause["full_clause"],
            )

        if not 0 <= return_item_index < len(return_items):
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message=(
                    f"RETURN item index {return_item_index} is "
                    "outside the available RETURN item range."
                ),
                original_return_clause=return_clause["full_clause"],
            )

        original_return_item = return_items[return_item_index]

        repaired_return_item = self._repair_return_item(
            repair_type=repair_type,
            return_item=original_return_item,
            repair_request=repair_request,
            best_candidate=best_candidate,
        )

        if repaired_return_item is None:
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message=(
                    f"Repair type '{repair_type}' could not be "
                    "applied to the selected RETURN item."
                ),
                original_return_clause=return_clause["full_clause"],
                original_return_item=original_return_item,
            )

        if repaired_return_item == original_return_item:
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message=(
                    "The selected candidate did not change the "
                    "RETURN item."
                ),
                original_return_clause=return_clause["full_clause"],
                original_return_item=original_return_item,
                repaired_return_item=repaired_return_item,
            )

        return_items[return_item_index] = repaired_return_item

        repaired_return_body = ", ".join(return_items)

        repaired_cypher = self._replace_return_clause_body(
            cypher=cypher,
            return_clause=return_clause,
            repaired_body=repaired_return_body,
        )

        repaired_return_clause = (
            return_clause["keyword"]
            + " "
            + repaired_return_body
        )

        return self._build_success_result(
            original_cypher=cypher,
            repaired_cypher=repaired_cypher,
            repair_request=repair_request,
            best_candidate=best_candidate,
            original_return_clause=return_clause["full_clause"],
            repaired_return_clause=repaired_return_clause,
            original_return_item=original_return_item,
            repaired_return_item=repaired_return_item,
            return_item_index=return_item_index,
        )

    # ==========================================================
    # Repair dispatch
    # ==========================================================

    def _repair_return_item(
        self,
        repair_type: Optional[str],
        return_item: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
    ) -> Optional[str]:
        """
        Dispatch the repair according to the RETURN repair type.
        """

        if repair_type == "return_variable":
            return self._repair_variable(
                return_item=return_item,
                repair_request=repair_request,
                best_candidate=best_candidate,
            )

        if repair_type == "return_property_variable":
            return self._repair_property_variable(
                return_item=return_item,
                repair_request=repair_request,
                best_candidate=best_candidate,
            )

        if repair_type == "return_property":
            return self._repair_property(
                return_item=return_item,
                repair_request=repair_request,
                best_candidate=best_candidate,
            )

        if repair_type == "return_function":
            return self._repair_function(
                return_item=return_item,
                repair_request=repair_request,
                best_candidate=best_candidate,
            )

        if repair_type == "return_expression":
            return self._repair_expression(
                return_item=return_item,
                repair_request=repair_request,
                best_candidate=best_candidate,
            )

        return None

    # ==========================================================
    # Variable repair
    # ==========================================================

    def _repair_variable(
        self,
        return_item: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
    ) -> Optional[str]:
        """
        Repair an undefined standalone RETURN variable.

        Example:

            RETURN x

        becomes:

            RETURN c
        """

        invalid_variable = self._to_text(
            repair_request.get("variable")
            or repair_request.get("invalid_value")
        )

        candidate_variable = self._to_text(
            best_candidate.get("candidate_variable")
            or best_candidate.get("candidate")
        )

        if not invalid_variable or not candidate_variable:
            return None

        expression, alias = self._split_alias(return_item)

        repaired_expression = self._replace_identifier(
            text=expression,
            old_identifier=invalid_variable,
            new_identifier=candidate_variable,
        )

        if repaired_expression == expression:
            if self._normalize_expression(expression) == invalid_variable:
                repaired_expression = candidate_variable
            else:
                return None

        return self._rebuild_alias(
            expression=repaired_expression,
            alias=alias,
        )

    # ==========================================================
    # Property-variable repair
    # ==========================================================

    def _repair_property_variable(
        self,
        return_item: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
    ) -> Optional[str]:
        """
        Repair the variable used in a property expression.

        Example:

            RETURN x.name

        becomes:

            RETURN c.name
        """

        invalid_variable = self._to_text(
            repair_request.get("variable")
            or repair_request.get("invalid_value")
        )

        candidate_variable = self._to_text(
            best_candidate.get("candidate_variable")
            or best_candidate.get("candidate")
        )

        if not invalid_variable or not candidate_variable:
            return None

        expression, alias = self._split_alias(return_item)

        property_pattern = re.compile(
            rf"\b{re.escape(invalid_variable)}\s*\.",
            flags=re.IGNORECASE,
        )

        repaired_expression, replacement_count = (
            property_pattern.subn(
                f"{candidate_variable}.",
                expression,
                count=1,
            )
        )

        if replacement_count == 0:
            repaired_expression = self._replace_identifier(
                text=expression,
                old_identifier=invalid_variable,
                new_identifier=candidate_variable,
            )

        if repaired_expression == expression:
            return None

        return self._rebuild_alias(
            expression=repaired_expression,
            alias=alias,
        )

    # ==========================================================
    # Property repair
    # ==========================================================

    def _repair_property(
        self,
        return_item: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
    ) -> Optional[str]:
        """
        Repair an unknown property in the RETURN clause.

        Example:

            RETURN c.name1

        becomes:

            RETURN c.name
        """

        invalid_property = self._to_text(
            repair_request.get("property")
            or repair_request.get("invalid_value")
        )

        candidate_property = self._to_text(
            best_candidate.get("candidate_property")
            or best_candidate.get("candidate")
        )

        variable = self._to_text(
            repair_request.get("variable")
            or best_candidate.get("candidate_variable")
        )

        if not invalid_property or not candidate_property:
            return None

        expression, alias = self._split_alias(return_item)

        repaired_expression = expression

        if variable:
            property_pattern = re.compile(
                rf"(\b{re.escape(variable)}\s*\.\s*)"
                rf"{re.escape(invalid_property)}\b",
                flags=re.IGNORECASE,
            )

            repaired_expression, replacement_count = (
                property_pattern.subn(
                    rf"\g<1>{candidate_property}",
                    expression,
                    count=1,
                )
            )

            if replacement_count == 0:
                repaired_expression = self._replace_property_name(
                    expression=expression,
                    invalid_property=invalid_property,
                    candidate_property=candidate_property,
                )

        else:
            repaired_expression = self._replace_property_name(
                expression=expression,
                invalid_property=invalid_property,
                candidate_property=candidate_property,
            )

        if repaired_expression == expression:
            return None

        return self._rebuild_alias(
            expression=repaired_expression,
            alias=alias,
        )

    # ==========================================================
    # Function repair
    # ==========================================================

    def _repair_function(
        self,
        return_item: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
    ) -> Optional[str]:
        """
        Repair an unknown RETURN function.

        Example:

            RETURN cout(c)

        becomes:

            RETURN count(c)
        """

        invalid_function = self._to_text(
            repair_request.get("function")
            or repair_request.get("invalid_value")
        )

        candidate_function = self._to_text(
            best_candidate.get("candidate_function")
            or best_candidate.get("candidate")
        )

        if not invalid_function or not candidate_function:
            return None

        expression, alias = self._split_alias(return_item)

        function_pattern = re.compile(
            rf"\b{re.escape(invalid_function)}\s*(?=\()",
            flags=re.IGNORECASE,
        )

        repaired_expression, replacement_count = (
            function_pattern.subn(
                candidate_function,
                expression,
                count=1,
            )
        )

        if replacement_count == 0:
            return None

        return self._rebuild_alias(
            expression=repaired_expression,
            alias=alias,
        )

    # ==========================================================
    # Expression repair
    # ==========================================================

    def _repair_expression(
        self,
        return_item: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
    ) -> Optional[str]:
        """
        Repair an invalid raw RETURN expression.

        The replacement is conservative: the invalid expression is
        replaced with the selected candidate expression while any
        existing alias is preserved.

        Example:

            RETURN crop AS result

        becomes:

            RETURN c AS result
        """

        invalid_expression = self._to_text(
            repair_request.get("expression")
            or repair_request.get("invalid_value")
        )

        candidate_expression = self._to_text(
            best_candidate.get("candidate_expression")
            or best_candidate.get("candidate_variable")
            or best_candidate.get("candidate")
        )

        if not candidate_expression:
            return None

        expression, alias = self._split_alias(return_item)

        if invalid_expression:
            normalized_current = self._normalize_expression(
                expression
            )

            normalized_invalid = self._normalize_expression(
                invalid_expression
            )

            if normalized_current == normalized_invalid:
                repaired_expression = candidate_expression
            else:
                repaired_expression = self._replace_exact_expression(
                    text=expression,
                    old_expression=invalid_expression,
                    new_expression=candidate_expression,
                )
        else:
            repaired_expression = candidate_expression

        if repaired_expression == expression:
            return None

        return self._rebuild_alias(
            expression=repaired_expression,
            alias=alias,
        )

    # ==========================================================
    # Duplicate RETURN item repair
    # ==========================================================

    def _repair_duplicate_return_item(
        self,
        cypher: str,
        return_clause: dict[str, Any],
        return_items: list[str],
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Remove one duplicate item from the RETURN clause.

        The interpreter or candidate should normally provide the
        duplicate item index. If unavailable, the method detects the
        second occurrence of a normalized duplicate.
        """

        duplicate_index = self._resolve_duplicate_index(
            repair_request=repair_request,
            best_candidate=best_candidate,
            return_items=return_items,
        )

        if duplicate_index is None:
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message="Unable to identify the duplicate RETURN item.",
                original_return_clause=return_clause["full_clause"],
            )

        if not 0 <= duplicate_index < len(return_items):
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message=(
                    f"Duplicate RETURN item index {duplicate_index} "
                    "is outside the available item range."
                ),
                original_return_clause=return_clause["full_clause"],
            )

        if len(return_items) == 1:
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message=(
                    "The only RETURN item cannot be removed as a "
                    "duplicate."
                ),
                original_return_clause=return_clause["full_clause"],
            )

        original_return_item = return_items[duplicate_index]

        repaired_items = [
            item
            for index, item in enumerate(return_items)
            if index != duplicate_index
        ]

        repaired_return_body = ", ".join(repaired_items)

        repaired_cypher = self._replace_return_clause_body(
            cypher=cypher,
            return_clause=return_clause,
            repaired_body=repaired_return_body,
        )

        repaired_return_clause = (
            return_clause["keyword"]
            + " "
            + repaired_return_body
        )

        return self._build_success_result(
            original_cypher=cypher,
            repaired_cypher=repaired_cypher,
            repair_request=repair_request,
            best_candidate=best_candidate,
            original_return_clause=return_clause["full_clause"],
            repaired_return_clause=repaired_return_clause,
            original_return_item=original_return_item,
            repaired_return_item=None,
            return_item_index=duplicate_index,
            action="remove_duplicate",
        )

    # ==========================================================
    # RETURN clause extraction
    # ==========================================================

    def _extract_return_clause(
        self,
        cypher: str,
    ) -> Optional[dict[str, Any]]:
        """
        Extract the final RETURN clause body.

        The RETURN body ends before clauses such as:

            ORDER BY
            SKIP
            LIMIT
            UNION
        """

        return_matches = list(
            re.finditer(
                r"\bRETURN\b",
                cypher,
                flags=re.IGNORECASE,
            )
        )

        if not return_matches:
            return None

        return_match = return_matches[-1]

        keyword_start = return_match.start()
        body_start = return_match.end()

        suffix_pattern = re.compile(
            r"\b(?:ORDER\s+BY|SKIP|LIMIT|UNION)\b",
            flags=re.IGNORECASE,
        )

        suffix_match = suffix_pattern.search(
            cypher,
            pos=body_start,
        )

        if suffix_match:
            body_end = suffix_match.start()
        else:
            body_end = len(cypher)

        keyword = cypher[
            return_match.start():
            return_match.end()
        ]

        body = cypher[body_start:body_end].strip()

        full_clause = cypher[
            keyword_start:
            body_end
        ].strip()

        return {
            "keyword": keyword,
            "keyword_start": keyword_start,
            "body_start": body_start,
            "body_end": body_end,
            "body": body,
            "full_clause": full_clause,
        }

    def _replace_return_clause_body(
        self,
        cypher: str,
        return_clause: dict[str, Any],
        repaired_body: str,
    ) -> str:
        """
        Replace only the RETURN clause body.
        """

        body_start = return_clause["body_start"]
        body_end = return_clause["body_end"]

        prefix = cypher[:body_start]
        suffix = cypher[body_end:]

        leading_space = (
            ""
            if prefix.endswith((" ", "\n", "\t"))
            else " "
        )

        trailing_space = ""

        if suffix and not suffix.startswith(
            (" ", "\n", "\t", ";")
        ):
            trailing_space = " "

        return (
            prefix
            + leading_space
            + repaired_body
            + trailing_space
            + suffix
        )

    # ==========================================================
    # RETURN item splitting
    # ==========================================================

    def _split_return_items(
        self,
        return_body: str,
    ) -> list[str]:
        """
        Split RETURN items using top-level commas.

        Commas inside function calls, lists, maps, or strings are
        ignored.

        Example:

            c, count(v), collect({name: c.name, id: c.id})

        becomes three items.
        """

        items: list[str] = []
        current: list[str] = []

        parenthesis_depth = 0
        bracket_depth = 0
        brace_depth = 0

        quote_character: Optional[str] = None
        escaped = False

        for character in return_body:

            if quote_character is not None:
                current.append(character)

                if escaped:
                    escaped = False
                    continue

                if character == "\\":
                    escaped = True
                    continue

                if character == quote_character:
                    quote_character = None

                continue

            if character in {"'", '"', "`"}:
                quote_character = character
                current.append(character)
                continue

            if character == "(":
                parenthesis_depth += 1
            elif character == ")":
                parenthesis_depth = max(
                    0,
                    parenthesis_depth - 1,
                )
            elif character == "[":
                bracket_depth += 1
            elif character == "]":
                bracket_depth = max(
                    0,
                    bracket_depth - 1,
                )
            elif character == "{":
                brace_depth += 1
            elif character == "}":
                brace_depth = max(
                    0,
                    brace_depth - 1,
                )

            if (
                character == ","
                and parenthesis_depth == 0
                and bracket_depth == 0
                and brace_depth == 0
            ):
                item = "".join(current).strip()

                if item:
                    items.append(item)

                current = []
                continue

            current.append(character)

        final_item = "".join(current).strip()

        if final_item:
            items.append(final_item)

        return items

    # ==========================================================
    # Alias handling
    # ==========================================================

    def _split_alias(
        self,
        return_item: str,
    ) -> tuple[str, Optional[str]]:
        """
        Split a RETURN item into expression and alias.

        Example:

            count(c) AS crop_count

        returns:

            ("count(c)", "crop_count")
        """

        alias_match = re.match(
            r"^(.*?)(?:\s+AS\s+)(`?[^`\s]+`?)\s*$",
            return_item,
            flags=re.IGNORECASE | re.DOTALL,
        )

        if not alias_match:
            return return_item.strip(), None

        expression = alias_match.group(1).strip()
        alias = alias_match.group(2).strip()

        return expression, alias

    def _rebuild_alias(
        self,
        expression: str,
        alias: Optional[str],
    ) -> str:
        """
        Rebuild the RETURN item while preserving its alias.
        """

        expression = expression.strip()

        if not alias:
            return expression

        return f"{expression} AS {alias}"

    # ==========================================================
    # Item index resolution
    # ==========================================================

    def _resolve_return_item_index(
        self,
        repair_request: dict[str, Any],
        return_items: list[str],
    ) -> Optional[int]:
        """
        Resolve the target RETURN item index.

        Priority:

            1. return_item_index from repair request
            2. exact return_item match
            3. invalid-value matching
        """

        index = repair_request.get("return_item_index")

        if isinstance(index, int):
            return index

        return_item = repair_request.get("return_item")

        if return_item:
            normalized_target = self._normalize_expression(
                return_item
            )

            for item_index, item in enumerate(return_items):
                if (
                    self._normalize_expression(item)
                    == normalized_target
                ):
                    return item_index

        invalid_value = self._to_text(
            repair_request.get("invalid_value")
        )

        if invalid_value:
            for item_index, item in enumerate(return_items):
                if self._contains_identifier_or_expression(
                    text=item,
                    value=invalid_value,
                ):
                    return item_index

        return None

    def _resolve_duplicate_index(
        self,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
        return_items: list[str],
    ) -> Optional[int]:
        """
        Resolve the duplicate RETURN item index.
        """

        candidate_index = best_candidate.get(
            "return_item_index"
        )

        if isinstance(candidate_index, int):
            return candidate_index

        request_index = repair_request.get(
            "return_item_index"
        )

        if isinstance(request_index, int):
            return request_index

        duplicate_item = (
            repair_request.get("return_item")
            or repair_request.get("invalid_value")
            or best_candidate.get("candidate")
        )

        if duplicate_item:
            normalized_duplicate = self._normalize_expression(
                duplicate_item
            )

            matching_indexes = [
                index
                for index, item in enumerate(return_items)
                if self._normalize_expression(item)
                == normalized_duplicate
            ]

            if len(matching_indexes) >= 2:
                return matching_indexes[1]

        seen_items: dict[str, int] = {}

        for index, item in enumerate(return_items):
            normalized_item = self._normalize_expression(
                item
            )

            if normalized_item in seen_items:
                return index

            seen_items[normalized_item] = index

        return None

    # ==========================================================
    # Replacement helpers
    # ==========================================================

    def _replace_identifier(
        self,
        text: str,
        old_identifier: str,
        new_identifier: str,
    ) -> str:
        """
        Replace one Cypher identifier occurrence.
        """

        pattern = re.compile(
            rf"(?<![A-Za-z0-9_`])"
            rf"`?{re.escape(old_identifier)}`?"
            rf"(?![A-Za-z0-9_`])",
            flags=re.IGNORECASE,
        )

        return pattern.sub(
            new_identifier,
            text,
            count=1,
        )

    def _replace_property_name(
        self,
        expression: str,
        invalid_property: str,
        candidate_property: str,
    ) -> str:
        """
        Replace a property occurring after a dot.
        """

        pattern = re.compile(
            rf"(\.\s*)`?{re.escape(invalid_property)}`?\b",
            flags=re.IGNORECASE,
        )

        return pattern.sub(
            rf"\g<1>{candidate_property}",
            expression,
            count=1,
        )

    def _replace_exact_expression(
        self,
        text: str,
        old_expression: str,
        new_expression: str,
    ) -> str:
        """
        Replace an exact expression occurrence.
        """

        pattern = re.compile(
            re.escape(old_expression),
            flags=re.IGNORECASE,
        )

        return pattern.sub(
            new_expression,
            text,
            count=1,
        )

    def _contains_identifier_or_expression(
        self,
        text: str,
        value: str,
    ) -> bool:
        """
        Check whether a RETURN item contains the invalid value.
        """

        if not value:
            return False

        if value.lower() in text.lower():
            return True

        normalized_text = self._normalize_expression(text)
        normalized_value = self._normalize_expression(value)

        return normalized_value in normalized_text

    # ==========================================================
    # Input validation
    # ==========================================================

    def _validate_repair_inputs(
        self,
        cypher: str,
        repair_request: dict[str, Any],
        best_candidate: Optional[dict[str, Any]],
    ) -> Optional[str]:
        """
        Validate repairer inputs.
        """

        if not isinstance(cypher, str):
            return "Cypher query must be a string."

        if not cypher.strip():
            return "Cypher query is empty."

        if not isinstance(repair_request, dict):
            return (
                "CypherReturnRepairer.repair() expects one "
                "repair-request dictionary."
            )

        if not isinstance(best_candidate, dict):
            return (
                "CypherReturnRepairer.repair() requires one "
                "best-candidate dictionary."
            )

        repair_stage = repair_request.get("repair_stage")

        if repair_stage and repair_stage != "return":
            return (
                "The supplied repair request does not belong to "
                "the RETURN repair stage."
            )

        repair_type = repair_request.get("repair_type")

        supported_types = {
            "return_variable",
            "return_property_variable",
            "return_property",
            "return_function",
            "return_expression",
            "duplicate_return_item",
        }

        if repair_type not in supported_types:
            return (
                f"Unsupported RETURN repair type: "
                f"'{repair_type}'."
            )

        candidate_score = best_candidate.get("score")

        if isinstance(candidate_score, (int, float)):
            if candidate_score < self.minimum_candidate_score:
                return (
                    f"Candidate score {candidate_score} is below "
                    f"the minimum required score "
                    f"{self.minimum_candidate_score}."
                )

        return None

    # ==========================================================
    # Normalization
    # ==========================================================

    def _normalize_expression(
        self,
        value: Any,
    ) -> str:
        """
        Normalize an expression for deterministic comparison.
        """

        text = self._to_text(value).strip().lower()

        return re.sub(
            r"\s+",
            "",
            text,
        )

    def _to_text(
        self,
        value: Any,
    ) -> str:
        """
        Safely convert a value into text.
        """

        if value is None:
            return ""

        return str(value)

    # ==========================================================
    # Result builders
    # ==========================================================

    def _build_success_result(
        self,
        original_cypher: str,
        repaired_cypher: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
        original_return_clause: str,
        repaired_return_clause: str,
        original_return_item: Optional[str],
        repaired_return_item: Optional[str],
        return_item_index: Optional[int],
        action: str = "replace",
    ) -> dict[str, Any]:
        """
        Build a successful repair result.
        """

        return {
            "success": True,
            "applied": True,
            "repair_stage": "return",
            "repair_type": repair_request.get("repair_type"),
            "action": action,
            "original_cypher": original_cypher,
            "repaired_cypher": repaired_cypher,
            "original_return_clause": original_return_clause,
            "repaired_return_clause": repaired_return_clause,
            "original_return_item": original_return_item,
            "repaired_return_item": repaired_return_item,
            "return_item_index": return_item_index,
            "candidate": best_candidate,
            "candidate_rank": best_candidate.get("rank"),
            "candidate_score": best_candidate.get("score"),
            "repair_request": repair_request,
            "message": "RETURN-clause repair applied successfully.",
        }

    def _build_failure_result(
        self,
        cypher: str,
        repair_request: Optional[dict[str, Any]],
        best_candidate: Optional[dict[str, Any]],
        message: str,
        original_return_clause: Optional[str] = None,
        original_return_item: Optional[str] = None,
        repaired_return_item: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Build an unsuccessful repair result.
        """

        repair_request = repair_request or {}
        best_candidate = best_candidate or {}

        return {
            "success": False,
            "applied": False,
            "repair_stage": "return",
            "repair_type": repair_request.get("repair_type"),
            "action": None,
            "original_cypher": cypher,
            "repaired_cypher": cypher,
            "original_return_clause": original_return_clause,
            "repaired_return_clause": original_return_clause,
            "original_return_item": original_return_item,
            "repaired_return_item": repaired_return_item,
            "return_item_index": repair_request.get(
                "return_item_index"
            ),
            "candidate": best_candidate or None,
            "candidate_rank": best_candidate.get("rank"),
            "candidate_score": best_candidate.get("score"),
            "repair_request": repair_request,
            "message": message,
        }