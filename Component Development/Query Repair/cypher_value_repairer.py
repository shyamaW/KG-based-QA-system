import re
from typing import Any, Optional


class CypherValueRepairer:
    """
    Repairs invalid property values in Cypher queries.

    Currently implemented:
        - Inline node property maps

          MATCH (c:Crop {name: 'Mangoo'})
          RETURN c

    Reserved for later:
        - WHERE expressions

          WHERE c.name = 'Mangoo'
    """

    INLINE_LOCATIONS = {
        "NODE_PATTERN",
        "INLINE_NODE_PROPERTY",
        "PROPERTY_MAP",
    }

    WHERE_LOCATIONS = {
        "WHERE",
    }

    def __init__(
        self,
        minimum_candidate_score: float = 0.0,
    ):
        self.minimum_candidate_score = (
            minimum_candidate_score
        )

    def repair(
        self,
        cypher: str,
        repair_request: dict[str, Any],
        best_candidate: Optional[dict[str, Any]],
        parsed_query: Any = None,
    ) -> dict[str, Any]:
        """
        Apply one property-value repair.
        """

        validation_error = self._validate_inputs(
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

        location = repair_request.get(
            "location",
            "NODE_PATTERN",
        )

        if location in self.INLINE_LOCATIONS:
            return self._repair_inline_node_property(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
            )

        if location in self.WHERE_LOCATIONS:
            return self._repair_where_property_value(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
            )

        return self._build_failure_result(
            cypher=cypher,
            repair_request=repair_request,
            best_candidate=best_candidate,
            message=(
                f"Unsupported property-value location: "
                f"'{location}'."
            ),
        )

    # ==========================================================
    # Inline node property repair
    # ==========================================================

    def _repair_inline_node_property(
        self,
        cypher: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
    ) -> dict[str, Any]:

        variable = self._to_text(
            repair_request.get("variable")
        )

        label = self._to_text(
            repair_request.get("label")
        )

        property_name = self._to_text(
            repair_request.get("property")
        )

        invalid_value = repair_request.get(
            "invalid_value"
        )

        candidate_value = (
            best_candidate.get("candidate_value")
            or best_candidate.get("candidate")
        )

        if not property_name:
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message=(
                    "Property name is missing from the repair "
                    "request."
                ),
            )

        node_patterns = self._extract_node_patterns(
            cypher
        )

        matching_nodes = []

        for node_pattern in node_patterns:

            if (
                variable
                and node_pattern["variable"]
                and self._normalize(
                    node_pattern["variable"]
                ) != self._normalize(variable)
            ):
                continue

            if (
                label
                and node_pattern["labels"]
                and self._normalize(label)
                not in {
                    self._normalize(node_label)
                    for node_label
                    in node_pattern["labels"]
                }
            ):
                continue

            if not node_pattern["property_map"]:
                continue

            matching_nodes.append(node_pattern)

        if not matching_nodes:
            return self._build_failure_result(
                cypher=cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                message=(
                    "Unable to locate a matching inline node "
                    "property map."
                ),
            )

        for node_pattern in matching_nodes:

            replacement = (
                self._replace_value_in_property_map(
                    property_map=node_pattern[
                        "property_map"
                    ],
                    property_name=property_name,
                    invalid_value=invalid_value,
                    candidate_value=candidate_value,
                )
            )

            if replacement is None:
                continue

            original_property_map = node_pattern[
                "property_map"
            ]

            repaired_property_map = replacement[
                "repaired_property_map"
            ]

            repaired_node_pattern = (
                node_pattern["text"].replace(
                    original_property_map,
                    repaired_property_map,
                    1,
                )
            )

            repaired_cypher = (
                cypher[:node_pattern["start"]]
                + repaired_node_pattern
                + cypher[node_pattern["end"]:]
            )

            return self._build_success_result(
                original_cypher=cypher,
                repaired_cypher=repaired_cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                original_value=invalid_value,
                repaired_value=candidate_value,
                original_fragment=(
                    replacement["original_fragment"]
                ),
                repaired_fragment=(
                    replacement["repaired_fragment"]
                ),
                action="replace_inline_property_value",
            )

        return self._build_failure_result(
            cypher=cypher,
            repair_request=repair_request,
            best_candidate=best_candidate,
            message=(
                "The target property and value could not be found "
                "inside the matching node property map."
            ),
        )

    # ==========================================================
    # Reserved WHERE repair
    # ==========================================================

    def _repair_where_property_value(
        self,
        cypher: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Reserved extension point for future WHERE support.

        Later, this method can support:

            WHERE c.name = 'Mangoo'
            WHERE 'Mangoo' = c.name
            WHERE c.name IN ['Mangoo', 'rice']
        """

        return self._build_failure_result(
            cypher=cypher,
            repair_request=repair_request,
            best_candidate=best_candidate,
            message=(
                "WHERE property-value repair is reserved but has "
                "not yet been implemented."
            ),
        )

    # ==========================================================
    # Node-pattern extraction
    # ==========================================================

    def _extract_node_patterns(
        self,
        cypher: str,
    ) -> list[dict[str, Any]]:
        """
        Extract node patterns while respecting nested braces,
        quotes, and parentheses.
        """

        node_patterns = []

        index = 0

        while index < len(cypher):

            if cypher[index] != "(":
                index += 1
                continue

            node_end = self._find_matching_character(
                text=cypher,
                start_index=index,
                opening_character="(",
                closing_character=")",
            )

            if node_end is None:
                index += 1
                continue

            node_text = cypher[index:node_end + 1]

            parsed_node = self._parse_node_pattern(
                node_text=node_text,
                start=index,
                end=node_end + 1,
            )

            if parsed_node:
                node_patterns.append(parsed_node)

            index = node_end + 1

        return node_patterns

    def _parse_node_pattern(
        self,
        node_text: str,
        start: int,
        end: int,
    ) -> Optional[dict[str, Any]]:

        inner = node_text[1:-1].strip()

        property_start = self._find_top_level_character(
            inner,
            "{",
        )

        property_map = None
        prefix = inner

        if property_start is not None:

            property_end = self._find_matching_character(
                text=inner,
                start_index=property_start,
                opening_character="{",
                closing_character="}",
            )

            if property_end is not None:
                property_map = inner[
                    property_start:
                    property_end + 1
                ]

                prefix = inner[:property_start].strip()

        variable = None
        labels = []

        prefix_match = re.match(
            r"^\s*(`?[A-Za-z_][A-Za-z0-9_]*`?)?"
            r"\s*((?::\s*`?[A-Za-z_][A-Za-z0-9_]*`?\s*)*)",
            prefix,
        )

        if prefix_match:

            variable_text = prefix_match.group(1)

            if variable_text:
                variable = variable_text.strip("`")

            labels_text = prefix_match.group(2) or ""

            labels = [
                label.strip("`")
                for label in re.findall(
                    r":\s*(`?[A-Za-z_][A-Za-z0-9_]*`?)",
                    labels_text,
                )
            ]

        return {
            "text": node_text,
            "start": start,
            "end": end,
            "variable": variable,
            "labels": labels,
            "property_map": property_map,
        }

    # ==========================================================
    # Property-map repair
    # ==========================================================

    def _replace_value_in_property_map(
        self,
        property_map: str,
        property_name: str,
        invalid_value: Any,
        candidate_value: Any,
    ) -> Optional[dict[str, str]]:
        """
        Replace one matching property value inside an inline map.

        Supports quoted string values such as:

            {name: 'Mangoo'}
            {name: "Mangoo"}
        """

        map_body = property_map[1:-1]

        entries = self._split_top_level(
            text=map_body,
            separator=",",
        )

        repaired_entries = []
        changed = False

        original_fragment = None
        repaired_fragment = None

        for entry in entries:

            key_value = self._split_key_value(entry)

            if key_value is None:
                repaired_entries.append(entry.strip())
                continue

            key, raw_value = key_value

            normalized_key = self._normalize_identifier(
                key
            )

            if (
                normalized_key
                != self._normalize_identifier(property_name)
            ):
                repaired_entries.append(entry.strip())
                continue

            parsed_value = self._parse_literal(
                raw_value
            )

            if not self._values_match(
                parsed_value["value"],
                invalid_value,
            ):
                repaired_entries.append(entry.strip())
                continue

            formatted_candidate = self._format_literal(
                candidate_value,
                preferred_quote=parsed_value["quote"],
            )

            repaired_entry = (
                f"{key.strip()}: {formatted_candidate}"
            )

            repaired_entries.append(repaired_entry)

            changed = True
            original_fragment = entry.strip()
            repaired_fragment = repaired_entry

        if not changed:
            return None

        repaired_property_map = (
            "{"
            + ", ".join(repaired_entries)
            + "}"
        )

        return {
            "repaired_property_map": repaired_property_map,
            "original_fragment": original_fragment,
            "repaired_fragment": repaired_fragment,
        }

    # ==========================================================
    # Parsing utilities
    # ==========================================================

    def _split_top_level(
        self,
        text: str,
        separator: str,
    ) -> list[str]:

        parts = []
        current = []

        parenthesis_depth = 0
        bracket_depth = 0
        brace_depth = 0

        quote_character = None
        escaped = False

        for character in text:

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
                parenthesis_depth -= 1
            elif character == "[":
                bracket_depth += 1
            elif character == "]":
                bracket_depth -= 1
            elif character == "{":
                brace_depth += 1
            elif character == "}":
                brace_depth -= 1

            if (
                character == separator
                and parenthesis_depth == 0
                and bracket_depth == 0
                and brace_depth == 0
            ):
                parts.append(
                    "".join(current).strip()
                )

                current = []
                continue

            current.append(character)

        final_part = "".join(current).strip()

        if final_part:
            parts.append(final_part)

        return parts

    def _split_key_value(
        self,
        entry: str,
    ) -> Optional[tuple[str, str]]:

        quote_character = None
        escaped = False

        for index, character in enumerate(entry):

            if quote_character is not None:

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
                continue

            if character == ":":
                return (
                    entry[:index].strip(),
                    entry[index + 1:].strip(),
                )

        return None

    def _parse_literal(
        self,
        raw_value: str,
    ) -> dict[str, Any]:

        raw_value = raw_value.strip()

        if (
            len(raw_value) >= 2
            and raw_value[0] in {"'", '"'}
            and raw_value[-1] == raw_value[0]
        ):
            return {
                "value": raw_value[1:-1],
                "quote": raw_value[0],
            }

        return {
            "value": raw_value,
            "quote": None,
        }

    def _format_literal(
        self,
        value: Any,
        preferred_quote: Optional[str] = None,
    ) -> str:

        if isinstance(value, bool):
            return "true" if value else "false"

        if isinstance(value, (int, float)):
            return str(value)

        if value is None:
            return "null"

        quote = preferred_quote or "'"

        text = str(value)

        escaped_text = text.replace(
            "\\",
            "\\\\",
        ).replace(
            quote,
            "\\" + quote,
        )

        return (
            quote
            + escaped_text
            + quote
        )

    def _find_matching_character(
        self,
        text: str,
        start_index: int,
        opening_character: str,
        closing_character: str,
    ) -> Optional[int]:

        depth = 0
        quote_character = None
        escaped = False

        for index in range(
            start_index,
            len(text),
        ):

            character = text[index]

            if quote_character is not None:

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
                continue

            if character == opening_character:
                depth += 1
            elif character == closing_character:
                depth -= 1

                if depth == 0:
                    return index

        return None

    def _find_top_level_character(
        self,
        text: str,
        target: str,
    ) -> Optional[int]:

        quote_character = None
        escaped = False

        for index, character in enumerate(text):

            if quote_character is not None:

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
                continue

            if character == target:
                return index

        return None

    # ==========================================================
    # Validation
    # ==========================================================

    def _validate_inputs(
        self,
        cypher: str,
        repair_request: dict[str, Any],
        best_candidate: Optional[dict[str, Any]],
    ) -> Optional[str]:

        if not isinstance(cypher, str):
            return "Cypher query must be a string."

        if not cypher.strip():
            return "Cypher query is empty."

        if not isinstance(repair_request, dict):
            return (
                "repair_request must be a dictionary."
            )

        if not isinstance(best_candidate, dict):
            return (
                "best_candidate must be a dictionary."
            )

        if (
            repair_request.get("repair_stage")
            != "property_value"
        ):
            return (
                "The repair request does not belong to the "
                "property-value repair stage."
            )

        candidate_score = best_candidate.get("score")

        if isinstance(candidate_score, (int, float)):
            if (
                candidate_score
                < self.minimum_candidate_score
            ):
                return (
                    f"Candidate score {candidate_score} is below "
                    f"the required minimum score "
                    f"{self.minimum_candidate_score}."
                )

        return None

    # ==========================================================
    # Comparison and normalization
    # ==========================================================

    def _values_match(
        self,
        first_value: Any,
        second_value: Any,
    ) -> bool:

        return (
            self._normalize(first_value)
            == self._normalize(second_value)
        )

    def _normalize(
        self,
        value: Any,
    ) -> str:

        if value is None:
            return ""

        return str(value).strip().lower()

    def _normalize_identifier(
        self,
        value: Any,
    ) -> str:

        return (
            self._normalize(value)
            .strip("`")
        )

    def _to_text(
        self,
        value: Any,
    ) -> str:

        if value is None:
            return ""

        return str(value)

    # ==========================================================
    # Results
    # ==========================================================

    def _build_success_result(
        self,
        original_cypher: str,
        repaired_cypher: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
        original_value: Any,
        repaired_value: Any,
        original_fragment: str,
        repaired_fragment: str,
        action: str,
    ) -> dict[str, Any]:

        return {
            "success": True,
            "applied": True,
            "repair_stage": "property_value",
            "repair_type": "property_value",
            "action": action,
            "location": repair_request.get("location"),
            "variable": repair_request.get("variable"),
            "label": repair_request.get("label"),
            "property": repair_request.get("property"),
            "original_value": original_value,
            "repaired_value": repaired_value,
            "original_fragment": original_fragment,
            "repaired_fragment": repaired_fragment,
            "candidate": best_candidate,
            "candidate_rank": best_candidate.get("rank"),
            "candidate_score": best_candidate.get("score"),
            "original_cypher": original_cypher,
            "repaired_cypher": repaired_cypher,
            "repair_request": repair_request,
            "message": (
                "Property-value repair applied successfully."
            ),
        }

    def _build_failure_result(
        self,
        cypher: str,
        repair_request: dict[str, Any],
        best_candidate: Optional[dict[str, Any]],
        message: str,
    ) -> dict[str, Any]:

        best_candidate = best_candidate or {}

        return {
            "success": False,
            "applied": False,
            "repair_stage": "property_value",
            "repair_type": "property_value",
            "action": None,
            "location": repair_request.get("location"),
            "variable": repair_request.get("variable"),
            "label": repair_request.get("label"),
            "property": repair_request.get("property"),
            "original_value": repair_request.get(
                "invalid_value"
            ),
            "repaired_value": None,
            "candidate": best_candidate or None,
            "candidate_rank": best_candidate.get("rank"),
            "candidate_score": best_candidate.get("score"),
            "original_cypher": cypher,
            "repaired_cypher": [],
            "repair_request": repair_request,
            "message": message,
        }