import re
from typing import Any



class LabelErrorInterpreter:
    """
    Converts label-related validation errors into normalized
    label-repair requests.

    Input:
        ParsedQuery
        ValidationReport

    Output:
        A list of normalized label repair requests.

    Example output:

        {
            "variable": "c",
            "incorrect_label": "Cropp",
            "node_index": 0,
            "error_codes": ["UNKNOWN_LABEL"],
            "matched": True,
            "original_node": {
                "variable": "c",
                "label": "Cropp"
            },
            "original_errors": [...]
        }
    """

    LABEL_ERROR_CODES = {
        "UNKNOWN_LABEL",
        "INVALID_LABEL",
        "LABEL_NOT_FOUND",
        "INVALID_NODE_LABEL"
    }

    def interpret(
        self,
        query: Any,
        report: Any
    ) -> list[dict[str, Any]]:
        """
        Interpret label-related validation errors.

        Parameters
        ----------
        query:
            ParsedQuery returned by the parser/visitor.

        report:
            ValidationReport returned by ValidationManager.

        Returns
        -------
        list[dict]:
            Normalized label repair requests.
        """

        if query is None:
            return []

        errors = self._get_report_errors(report)

        if not errors:
            return []

        nodes = self._get_query_nodes(query)
        print("QUERY OBJECT TYPE:", type(query))

        print(
            "QUERY OBJECT ATTRIBUTES:",
            getattr(query, "__dict__", None)
        )

        print(
            "NORMALIZED NODES:",
            nodes
        )

        label_errors = []

        for error in errors:

            error_code = self._get_error_code(error)

            if error_code not in self.LABEL_ERROR_CODES:
                continue

            incorrect_label = (
                self._extract_incorrect_label(error)
            )

            variable = (
                self._extract_variable(error)
            )

            node_index, matched_node = (
                self._match_error_to_node(
                    nodes=nodes,
                    incorrect_label=incorrect_label,
                    variable=variable
                )
            )

            if matched_node is not None:

                if incorrect_label is None:
                    incorrect_label = (
                        self._get_node_label(
                            matched_node
                        )
                    )

                if variable is None:
                    variable = (
                        self._get_node_variable(
                            matched_node
                        )
                    )

            label_errors.append({
                "node_index":
                    node_index,

                "matched":
                    matched_node is not None,

                "variable":
                    variable,

                "incorrect_label":
                    incorrect_label,

                "error_codes":
                    [error_code],

                "original_node":
                    matched_node,

                "original_errors":
                    [error]
            })

        return self._merge_duplicate_requests(
            label_errors
        )

    # ==========================================================
    # Error extraction
    # ==========================================================

    def _get_report_errors(
        self,
        report: Any
    ) -> list:
        """
        Return errors from either a ValidationReport object
        or dictionary.
        """

        if report is None:
            return []

        if isinstance(report, dict):
            return report.get(
                "errors",
                []
            )

        return getattr(
            report,
            "errors",
            []
        )

    def _get_error_code(
        self,
        error: Any
    ) -> str | None:
        """
        Read the validator error identifier.

        Supports reports that store the identifier as:
            code
            type
            error_code
        """

        if not isinstance(error, dict):
            return None

        return (
            error.get("code")
            or error.get("type")
            or error.get("error_code")
        )

    def _extract_incorrect_label(
        self,
        error: dict[str, Any]
    ) -> str | None:
        """
        Extract the invalid label from the validation error.
        """

        if not isinstance(error, dict):
            return None

        # --------------------------------------------------
        # 1. Check structured details
        # --------------------------------------------------

        details = error.get("details", {})

        if isinstance(details, dict):

            for key in [
                "label",
                "invalid_label",
                "unknown_label",
                "incorrect_label",
                "node_label"
            ]:
                value = details.get(key)

                if value is not None:
                    return str(value)

        # --------------------------------------------------
        # 2. Check top-level fields
        # --------------------------------------------------

        for key in [
            "label",
            "invalid_label",
            "unknown_label",
            "incorrect_label",
            "node_label"
        ]:
            value = error.get(key)

            if value is not None:
                return str(value)

        # --------------------------------------------------
        # 3. Extract quoted text from error message
        # --------------------------------------------------

        message = error.get("message")

        if not isinstance(message, str):
            return None

        # Matches:
        # 'Cropp'
        # "Cropp"
        match = re.search(
            r"""['"]([^'"]+)['"]""",
            message
        )

        if match:
            return match.group(1).strip()

        return None

    def _extract_variable(
        self,
        error: dict[str, Any]
    ) -> str | None:
        """
        Extract the node variable associated with the label error.
        """

        if not isinstance(error, dict):
            return None

        details = error.get(
            "details",
            {}
        )

        if not isinstance(details, dict):
            details = {}

        possible_keys = [
            "variable",
            "node_variable",
            "alias"
        ]

        for key in possible_keys:

            value = details.get(key)

            if value:
                return str(value)

        for key in possible_keys:

            value = error.get(key)

            if value:
                return str(value)

        return None

    # ==========================================================
    # ParsedQuery extraction
    # ==========================================================

    def _get_query_nodes(
        self,
        query: Any
    ) -> list[dict[str, Any]]:
        """
        Extract node variables and labels from ParsedQuery.

        Normalized output:

            [
                {"variable": "v", "label": "Variety"},
                {"variable": "c", "label": "Cropp"}
            ]
        """

        if query is None:
            return []

        raw_nodes = None

        # --------------------------------------------------
        # ParsedQuery is a dictionary
        # --------------------------------------------------

        if isinstance(query, dict):

            if self._is_variable_label_mapping(query):
                raw_nodes = query

            else:
                raw_nodes = (
                    query.get("variables")
                    or query.get("node_variables")
                    or query.get("variable_labels")
                    or query.get("nodes")
                    or query.get("node_labels")
                )

        # --------------------------------------------------
        # ParsedQuery is an object
        # --------------------------------------------------

        else:

            # Your ParsedQuery stores the mapping here:
            raw_nodes = getattr(
                query,
                "variables",
                None
            )

            # Fallbacks for other possible ParsedQuery formats
            if raw_nodes is None:

                for attribute_name in [
                    "node_variables",
                    "variable_labels",
                    "node_map",
                    "nodes",
                    "node_labels"
                ]:

                    value = getattr(
                        query,
                        attribute_name,
                        None
                    )

                    if isinstance(
                        value,
                        (dict, list, tuple)
                    ):
                        raw_nodes = value
                        break

        if raw_nodes is None:
            return []

        normalized_nodes = []

        # --------------------------------------------------
        # Dictionary:
        # {"v": "Variety", "c": "Cropp"}
        # --------------------------------------------------

        if isinstance(raw_nodes, dict):

            for variable, label_data in raw_nodes.items():

                if isinstance(label_data, str):

                    normalized_nodes.append({
                        "variable": str(variable),
                        "label": label_data
                    })

                elif isinstance(label_data, dict):

                    normalized_nodes.append({
                        "variable": (
                            label_data.get("variable")
                            or str(variable)
                        ),
                        "label": (
                            label_data.get("label")
                            or label_data.get(
                                "node_label"
                            )
                        )
                    })

            return normalized_nodes

        # --------------------------------------------------
        # List or tuple
        # --------------------------------------------------

        if isinstance(raw_nodes, (list, tuple)):

            for node in raw_nodes:

                if isinstance(node, dict):

                    normalized_nodes.append({
                        "variable": (
                            node.get("variable")
                            or node.get("name")
                            or node.get("alias")
                        ),
                        "label": (
                            node.get("label")
                            or node.get("node_label")
                        )
                    })

                else:

                    normalized_nodes.append({
                        "variable":
                            self._get_node_variable(node),

                        "label":
                            self._get_node_label(node)
                    })

        return normalized_nodes

    def _get_node_label(
        self,
        node: Any
    ) -> str | None:
        """
        Read a node label from a node dictionary or object.
        """

        if isinstance(node, dict):
            return (
                node.get("label")
                or node.get("node_label")
            )

        return (
            getattr(node, "label", None)
            or getattr(node, "node_label", None)
        )

    def _get_node_variable(
        self,
        node: Any
    ) -> str | None:
        """
        Read a node variable from a node dictionary or object.
        """

        if isinstance(node, dict):
            return (
                node.get("variable")
                or node.get("name")
                or node.get("alias")
            )

        return (
            getattr(node, "variable", None)
            or getattr(node, "name", None)
            or getattr(node, "alias", None)
        )

    # ==========================================================
    # Error-to-node matching
    # ==========================================================

    def _match_error_to_node(
        self,
        nodes: list[dict[str, Any]],
        incorrect_label: str | None,
        variable: str | None
    ) -> tuple[int | None, dict[str, Any] | None]:
        """
        Match a label validation error to a parsed node.

        Matching priority:

            1. variable + label
            2. variable
            3. label
        """

        # ------------------------------------------------------
        # Match using both variable and label
        # ------------------------------------------------------

        if variable and incorrect_label:

            for index, node in enumerate(nodes):

                node_variable = (
                    self._get_node_variable(node)
                )

                node_label = (
                    self._get_node_label(node)
                )

                if (
                    node_variable == variable
                    and node_label == incorrect_label
                ):
                    return index, self._node_to_dict(
                        node
                    )

        # ------------------------------------------------------
        # Match using variable
        # ------------------------------------------------------

        if variable:

            for index, node in enumerate(nodes):

                node_variable = (
                    self._get_node_variable(node)
                )

                if node_variable == variable:
                    return index, self._node_to_dict(
                        node
                    )

        # ------------------------------------------------------
        # Match using label
        # ------------------------------------------------------

        if incorrect_label:

            for index, node in enumerate(nodes):

                node_label = (
                    self._get_node_label(node)
                )

                if node_label == incorrect_label:
                    return index, self._node_to_dict(
                        node
                    )

        return None, None

    def _node_to_dict(
        self,
        node: Any
    ) -> dict[str, Any]:
        """
        Convert a parsed node into a consistent dictionary.
        """

        if isinstance(node, dict):
            return dict(node)

        return {
            "variable":
                self._get_node_variable(node),

            "label":
                self._get_node_label(node)
        }

    # ==========================================================
    # Duplicate merging
    # ==========================================================

    def _merge_duplicate_requests(
        self,
        requests: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Merge duplicate validator errors referring to the same node.

        Multiple validators may report related errors for one
        invalid label. The repair process should create one repair
        request for that node.
        """

        merged = {}

        for request in requests:

            key = (
                request.get("node_index"),
                request.get("variable"),
                request.get("incorrect_label")
            )

            if key not in merged:
                merged[key] = request
                continue

            existing = merged[key]

            for error_code in request.get(
                "error_codes",
                []
            ):
                if error_code not in existing[
                    "error_codes"
                ]:
                    existing[
                        "error_codes"
                    ].append(
                        error_code
                    )

            for original_error in request.get(
                "original_errors",
                []
            ):
                if original_error not in existing[
                    "original_errors"
                ]:
                    existing[
                        "original_errors"
                    ].append(
                        original_error
                    )

            if (
                not existing.get("matched")
                and request.get("matched")
            ):
                existing["matched"] = True

                existing["node_index"] = (
                    request.get("node_index")
                )

                existing["original_node"] = (
                    request.get("original_node")
                )

        return list(
            merged.values()
        )
    
    def _is_variable_label_mapping(
        self,
        value: dict
    ) -> bool:
        """
        Check whether a dictionary has this format:

            {
                "v": "Variety",
                "c": "Cropp"
            }
        """

        if not value:
            return False

        return all(
            isinstance(variable, str)
            and isinstance(label, str)
            for variable, label in value.items()
        )