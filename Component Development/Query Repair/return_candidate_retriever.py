from typing import Any, Optional


class ReturnCandidateRetriever:
    """
    Retrieves deterministic repair candidates for RETURN-clause errors.

    This class does not rank candidates and does not modify Cypher.

    Candidate sources:
        - Variables from ParsedQuery.variables
        - Properties from SchemaCache.properties
        - Supported Cypher aggregation functions
        - Previous repair mappings from repair history
    """

    # ==========================================================
    # Constants
    # ==========================================================

    SUPPORTED_FUNCTIONS = {
        "count",
        "collect",
        "sum",
        "avg",
        "min",
        "max",
    }

    NODE_COMPATIBLE_FUNCTIONS = {
        "count",
        "collect",
    }

    PROPERTY_COMPATIBLE_FUNCTIONS = {
        "count",
        "collect",
        "sum",
        "avg",
        "min",
        "max",
    }

    # ==========================================================
    # Constructor
    # ==========================================================

    def __init__(self, schema_graph: Any):
        """
        Initialize the candidate retriever.

        Args:
            schema_graph:
                SchemaCache object containing label-property mappings.
        """

        self.schema = schema_graph

    # ==========================================================
    # Public methods
    # ==========================================================

    def retrieve(
        self,
        repair_request: dict[str, Any],
        parsed_query: Any,
        repair_history: Optional[list[dict[str, Any]]] = None,
    ) -> list[dict[str, Any]]:
        """
        Retrieve candidates for one RETURN-clause repair request.

        Args:
            repair_request:
                Structured request produced by ReturnErrorInterpreter.

            parsed_query:
                Current ParsedQuery after previous repairs.

            repair_history:
                Optional list of previous repair records.

        Returns:
            List of candidate dictionaries.
        """

        if not repair_request:
            return []

        repair_type = repair_request.get("repair_type")

        if repair_type == "return_variable":
            candidates = self._retrieve_variable_candidates(
                repair_request=repair_request,
                parsed_query=parsed_query,
                repair_history=repair_history,
            )

        elif repair_type == "return_property_variable":
            candidates = self._retrieve_property_variable_candidates(
                repair_request=repair_request,
                parsed_query=parsed_query,
                repair_history=repair_history,
            )

        elif repair_type == "return_property":
            candidates = self._retrieve_property_candidates(
                repair_request=repair_request,
                parsed_query=parsed_query,
            )

        elif repair_type == "return_function":
            candidates = self._retrieve_function_candidates(
                repair_request=repair_request,
                parsed_query=parsed_query,
            )

        elif repair_type == "return_expression":
            candidates = self._retrieve_expression_candidates(
                repair_request=repair_request,
                parsed_query=parsed_query,
                repair_history=repair_history,
            )

        elif repair_type == "duplicate_return_item":
            candidates = self._retrieve_duplicate_candidates(
                repair_request=repair_request,
            )

        else:
            candidates = []

        return self._deduplicate_candidates(candidates)

    # ==========================================================
    # Variable candidates
    # ==========================================================

    def _retrieve_variable_candidates(
        self,
        repair_request: dict[str, Any],
        parsed_query: Any,
        repair_history: Optional[list[dict[str, Any]]],
    ) -> list[dict[str, Any]]:
        """
        Retrieve valid variables for an undefined RETURN variable.
        """

        invalid_variable = repair_request.get("variable")
        variables = self._get_variables(parsed_query)

        candidates: list[dict[str, Any]] = []

        previous_mapping = self._find_previous_variable_mapping(
            invalid_variable=invalid_variable,
            repair_history=repair_history,
        )

        for variable, label in variables.items():

            candidates.append(
                {
                    "candidate_type": "variable",
                    "invalid_value": invalid_variable,
                    "candidate": variable,
                    "candidate_variable": variable,
                    "label": label,
                    "source": self._resolve_candidate_source(
                        candidate=variable,
                        previous_mapping=previous_mapping,
                    ),
                    "previous_mapping_match": (
                        previous_mapping == variable
                    ),
                }
            )

        return candidates

    def _retrieve_property_variable_candidates(
        self,
        repair_request: dict[str, Any],
        parsed_query: Any,
        repair_history: Optional[list[dict[str, Any]]],
    ) -> list[dict[str, Any]]:
        """
        Retrieve variables whose labels support the requested property.

        Example:
            RETURN x.name

        If x is undefined, retrieve variables whose labels contain
        the property 'name'.
        """

        invalid_variable = repair_request.get("variable")
        property_name = repair_request.get("property")
        variables = self._get_variables(parsed_query)

        candidates: list[dict[str, Any]] = []

        previous_mapping = self._find_previous_variable_mapping(
            invalid_variable=invalid_variable,
            repair_history=repair_history,
        )

        for variable, label in variables.items():

            allowed_properties = self._get_properties_for_label(label)

            if property_name and property_name not in allowed_properties:
                continue

            candidates.append(
                {
                    "candidate_type": "property_variable",
                    "invalid_value": invalid_variable,
                    "candidate": variable,
                    "candidate_variable": variable,
                    "candidate_property": property_name,
                    "label": label,
                    "source": self._resolve_candidate_source(
                        candidate=variable,
                        previous_mapping=previous_mapping,
                    ),
                    "previous_mapping_match": (
                        previous_mapping == variable
                    ),
                    "property_supported": True,
                }
            )

        return candidates

    # ==========================================================
    # Property candidates
    # ==========================================================

    def _retrieve_property_candidates(
        self,
        repair_request: dict[str, Any],
        parsed_query: Any,
    ) -> list[dict[str, Any]]:
        """
        Retrieve valid properties for the variable's resolved label.
        """

        variable = repair_request.get("variable")
        invalid_property = repair_request.get("property")
        variables = self._get_variables(parsed_query)

        label = variables.get(variable)

        if not label:
            label = repair_request.get("label")

        if not label:
            return []

        allowed_properties = self._get_properties_for_label(label)

        candidates: list[dict[str, Any]] = []

        for property_name in sorted(allowed_properties):

            candidates.append(
                {
                    "candidate_type": "property",
                    "invalid_value": invalid_property,
                    "candidate": property_name,
                    "candidate_variable": variable,
                    "candidate_property": property_name,
                    "label": label,
                    "source": "schema",
                }
            )

        return candidates

    # ==========================================================
    # Function candidates
    # ==========================================================

    def _retrieve_function_candidates(
        self,
        repair_request: dict[str, Any],
        parsed_query: Any,
    ) -> list[dict[str, Any]]:
        """
        Retrieve supported functions compatible with the return item.
        """

        invalid_function = repair_request.get("function")
        return_item = self._get_target_return_item(
            repair_request=repair_request,
            parsed_query=parsed_query,
        )

        compatible_functions = self._get_compatible_functions(
            return_item=return_item,
        )

        candidates: list[dict[str, Any]] = []

        for function_name in sorted(compatible_functions):

            candidates.append(
                {
                    "candidate_type": "function",
                    "invalid_value": invalid_function,
                    "candidate": function_name,
                    "candidate_function": function_name,
                    "argument_type": self._get_function_argument_type(
                        return_item
                    ),
                    "source": "supported_functions",
                }
            )

        return candidates

    # ==========================================================
    # Expression candidates
    # ==========================================================

    def _retrieve_expression_candidates(
        self,
        repair_request: dict[str, Any],
        parsed_query: Any,
        repair_history: Optional[list[dict[str, Any]]],
    ) -> list[dict[str, Any]]:
        """
        Retrieve conservative replacements for an invalid expression.

        The initial implementation generates only valid variables
        from the current parsed query.
        """

        invalid_expression = repair_request.get("expression")

        if invalid_expression is None:
            invalid_expression = repair_request.get("invalid_value")

        variable_request = {
            **repair_request,
            "variable": invalid_expression,
        }

        candidates = self._retrieve_variable_candidates(
            repair_request=variable_request,
            parsed_query=parsed_query,
            repair_history=repair_history,
        )

        for candidate in candidates:
            candidate["candidate_type"] = "expression"
            candidate["candidate_expression"] = candidate.get(
                "candidate_variable"
            )

        return candidates

    # ==========================================================
    # Duplicate candidates
    # ==========================================================

    def _retrieve_duplicate_candidates(
        self,
        repair_request: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """
        Create a deterministic candidate that removes a duplicate
        RETURN item.
        """

        return_item_index = repair_request.get("return_item_index")

        if return_item_index is None:
            return []

        return [
            {
                "candidate_type": "remove_duplicate",
                "candidate": None,
                "return_item_index": return_item_index,
                "source": "duplicate_detection",
            }
        ]

    # ==========================================================
    # Function compatibility
    # ==========================================================

    def _get_compatible_functions(
        self,
        return_item: Optional[dict[str, Any]],
    ) -> set[str]:
        """
        Select supported functions based on argument structure.
        """

        argument_type = self._get_function_argument_type(return_item)

        if argument_type == "property":
            return set(self.PROPERTY_COMPATIBLE_FUNCTIONS)

        if argument_type == "variable":
            return set(self.NODE_COMPATIBLE_FUNCTIONS)

        return set(self.NODE_COMPATIBLE_FUNCTIONS)

    def _get_function_argument_type(
        self,
        return_item: Optional[dict[str, Any]],
    ) -> str:
        """
        Determine whether a function argument is a variable,
        property, or unknown expression.
        """

        if not return_item:
            return "unknown"

        argument_type = return_item.get("argument_type")

        if argument_type:
            return str(argument_type).strip().lower()

        if return_item.get("property"):
            return "property"

        if return_item.get("variable"):
            return "variable"

        argument = return_item.get("argument")

        if isinstance(argument, dict):
            if argument.get("property"):
                return "property"

            if argument.get("variable"):
                return "variable"

        if isinstance(argument, str):
            if "." in argument:
                return "property"

            return "variable"

        return "unknown"

    # ==========================================================
    # Repair-history access
    # ==========================================================

    def _find_previous_variable_mapping(
        self,
        invalid_variable: Optional[str],
        repair_history: Optional[list[dict[str, Any]]],
    ) -> Optional[str]:
        """
        Find a previous repair mapping for an invalid variable.
        """

        if not invalid_variable or not repair_history:
            return None

        for repair in reversed(repair_history):

            if not isinstance(repair, dict):
                continue

            original_value = (
                repair.get("original_value")
                or repair.get("original")
                or repair.get("invalid_value")
            )

            replacement_value = (
                repair.get("replacement_value")
                or repair.get("replacement")
                or repair.get("repaired_value")
                or repair.get("candidate")
            )

            repair_type = (
                repair.get("repair_type")
                or repair.get("stage")
                or repair.get("repair_stage")
            )

            if original_value != invalid_variable:
                continue

            if repair_type and "variable" not in str(repair_type).lower():
                continue

            if replacement_value:
                return str(replacement_value)

        return None

    def _resolve_candidate_source(
        self,
        candidate: str,
        previous_mapping: Optional[str],
    ) -> str:
        """
        Identify whether a candidate came from previous repair history.
        """

        if previous_mapping == candidate:
            return "repair_history"

        return "parsed_query"

    # ==========================================================
    # Parsed-query access
    # ==========================================================

    def _get_variables(
        self,
        parsed_query: Any,
    ) -> dict[str, Any]:
        """
        Extract variable-label mappings from ParsedQuery.
        """

        if parsed_query is None:
            return {}

        if isinstance(parsed_query, dict):
            variables = parsed_query.get("variables", {})
        else:
            variables = getattr(parsed_query, "variables", {})

        if not isinstance(variables, dict):
            return {}

        return variables.copy()

    def _get_return_items(
        self,
        parsed_query: Any,
    ) -> list[dict[str, Any]]:
        """
        Extract structured RETURN items from ParsedQuery.
        """

        if parsed_query is None:
            return []

        if isinstance(parsed_query, dict):
            return_items = parsed_query.get("return_items", [])
        else:
            return_items = getattr(
                parsed_query,
                "return_items",
                [],
            )

        if not isinstance(return_items, list):
            return []

        return [
            item
            for item in return_items
            if isinstance(item, dict)
        ]

    def _get_target_return_item(
        self,
        repair_request: dict[str, Any],
        parsed_query: Any,
    ) -> Optional[dict[str, Any]]:
        """
        Find the RETURN item targeted by the repair request.
        """

        return_items = self._get_return_items(parsed_query)
        return_item_index = repair_request.get("return_item_index")

        if (
            isinstance(return_item_index, int)
            and 0 <= return_item_index < len(return_items)
        ):
            return return_items[return_item_index]

        return None

    # ==========================================================
    # Schema access
    # ==========================================================

    def _get_properties_for_label(
        self,
        label: Optional[str],
    ) -> set[str]:
        """
        Retrieve allowed properties for a label.
        """

        if not label:
            return set()

        properties_mapping = getattr(
            self.schema,
            "properties",
            {},
        )

        if not isinstance(properties_mapping, dict):
            return set()

        properties = properties_mapping.get(label, set())

        if isinstance(properties, set):
            return properties.copy()

        if isinstance(properties, list):
            return set(properties)

        if isinstance(properties, tuple):
            return set(properties)

        return set()

    # ==========================================================
    # Candidate cleanup
    # ==========================================================

    def _deduplicate_candidates(
        self,
        candidates: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """
        Remove duplicate candidates while preserving deterministic order.
        """

        unique_candidates: list[dict[str, Any]] = []
        seen: set[tuple[Any, ...]] = set()

        for candidate in candidates:

            identity = (
                candidate.get("candidate_type"),
                candidate.get("candidate"),
                candidate.get("candidate_variable"),
                candidate.get("candidate_property"),
                candidate.get("candidate_function"),
                candidate.get("return_item_index"),
            )

            if identity in seen:
                continue

            seen.add(identity)
            unique_candidates.append(candidate)

        return unique_candidates