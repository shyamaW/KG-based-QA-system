from typing import Any


class PropertyCandidateRetriever:
    """
    Retrieves valid property candidates for unknown-property errors.

    Input:
        Normalized repair requests produced by PropertyErrorInterpreter.

    Output:
        Valid properties defined for the associated schema label.

    This component does not rank candidates and does not modify Cypher.
    """

    def __init__(
        self,
        schema_graph: Any
    ):
        self.schema_graph = schema_graph


    def retrieve(
        self,
        repair_requests: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Retrieve property candidates for every property repair request.

        Parameters
        ----------
        repair_requests:
            Output from PropertyErrorInterpreter.interpret().

        Returns
        -------
        list[dict]:
            Candidate retrieval results.
        """

        if not repair_requests:
            return []

        retrieval_results = []

        for request in repair_requests:

            if not isinstance(request, dict):
                continue

            incorrect_property = request.get(
                "incorrect_property"
            )

            variable = request.get(
                "variable"
            )

            label = request.get(
                "label"
            )

            if not incorrect_property:
                retrieval_results.append({
                    "repair_request":
                        request,

                    "incorrect_property":
                        incorrect_property,

                    "variable":
                        variable,

                    "label":
                        label,

                    "candidate_count":
                        0,

                    "candidates":
                        [],

                    "retrieval_strategy":
                        None,

                    "status":
                        "INVALID_REPAIR_REQUEST",

                    "reason":
                        "Incorrect property is missing."
                })

                continue

            if not label:
                retrieval_results.append({
                    "repair_request":
                        request,

                    "incorrect_property":
                        incorrect_property,

                    "variable":
                        variable,

                    "label":
                        label,

                    "candidate_count":
                        0,

                    "candidates":
                        [],

                    "retrieval_strategy":
                        None,

                    "status":
                        "NO_LABEL_CONTEXT",

                    "reason":
                        (
                            "Property candidates cannot be restricted "
                            "because the associated node label is missing."
                        )
                })

                continue

            schema_properties = (
                self._get_properties_for_label(
                    label
                )
            )

            candidates = []

            for property_definition in schema_properties:

                property_name = (
                    property_definition.get(
                        "property"
                    )
                    or property_definition.get(
                        "name"
                    )
                    or property_definition.get(
                        "key"
                    )
                )

                if not property_name:
                    continue

                candidates.append({
                    "property":
                        str(property_name),

                    "label":
                        label,

                    "data_type":
                        (
                            property_definition.get(
                                "data_type"
                            )
                            or property_definition.get(
                                "type"
                            )
                            or property_definition.get(
                                "datatype"
                            )
                        ),

                    "required":
                        property_definition.get(
                            "required"
                        ),

                    "nullable":
                        property_definition.get(
                            "nullable"
                        ),

                    "source":
                        property_definition.get(
                            "source",
                            "SCHEMA"
                        ),

                    "compatibility_reasons": [
                        (
                            f"Property is defined for label "
                            f"'{label}'."
                        )
                    ],

                    "schema_definition":
                        property_definition
                })

            candidates = self._remove_duplicate_candidates(
                candidates
            )

            candidates.sort(
                key=lambda candidate: (
                    candidate.get(
                        "property",
                        ""
                    ).lower()
                )
            )

            retrieval_results.append({
                "repair_request":
                    request,

                "incorrect_property":
                    incorrect_property,

                "variable":
                    variable,

                "label":
                    label,

                "candidate_count":
                    len(candidates),

                "candidates":
                    candidates,

                "retrieval_strategy":
                    "LABEL_PROPERTIES",

                "status":
                    (
                        "CANDIDATES_RETRIEVED"
                        if candidates
                        else "NO_CANDIDATE"
                    )
            })

        return retrieval_results

    # ==========================================================
    # Schema property retrieval
    # ==========================================================

    def _get_properties_for_label(
        self,
        label: str
    ) -> list[dict[str, Any]]:
        """
        Retrieve all properties associated with a node label.
        """

        if not label:
            return []

        print(
            "Retrieving properties for label:",
            label
        )

        print(
            "SchemaGraph dictionary:",
            getattr(
                self.schema_graph,
                "__dict__",
                {}
            )
        )

        # ----------------------------------------------------------
        # 1. Try SchemaGraph methods that accept a label
        # ----------------------------------------------------------

        method_names = [
            "get_properties_for_label",
            "get_label_properties",
            "get_node_properties",
            "get_property_definitions",
            "get_properties"
        ]

        for method_name in method_names:

            method = getattr(
                self.schema_graph,
                method_name,
                None
            )

            if not callable(method):
                continue

            try:
                raw_properties = method(label)

            except TypeError:
                # Method has a different signature.
                continue

            except Exception:
                continue

            normalized = self._normalize_properties(
                raw_properties,
                label
            )

            if normalized:
                return normalized

        # ----------------------------------------------------------
        # 2. Try direct schema attributes
        # ----------------------------------------------------------

        attribute_names = [
            "properties",
            "_properties",
            "node_properties",
            "label_properties",
            "property_definitions",
            "schema_properties"
        ]

        for attribute_name in attribute_names:

            raw_data = getattr(
                self.schema_graph,
                attribute_name,
                None
            )

            normalized = self._extract_label_properties(
                raw_data=raw_data,
                label=label
            )

            if normalized:
                return normalized

        # ----------------------------------------------------------
        # 3. Try nested schema dictionary
        # ----------------------------------------------------------

        schema_data = getattr(
            self.schema_graph,
            "schema",
            None
        )

        normalized = self._extract_label_properties(
            raw_data=schema_data,
            label=label
        )

        if normalized:
            return normalized

        return []

    def _get_properties_from_attributes(
        self,
        label: str
    ) -> list[dict[str, Any]]:
        """
        Retrieve label properties from SchemaGraph attributes.

        Supported examples:

            {
                "Crop": ["name", "description"]
            }

            {
                "Crop": {
                    "name": "STRING",
                    "description": "STRING"
                }
            }

            {
                "Crop": [
                    {
                        "property": "name",
                        "data_type": "STRING"
                    }
                ]
            }
        """

        possible_attributes = [
            "properties",
            "_properties",
            "node_properties",
            "label_properties",
            "property_definitions",
            "schema_properties"
        ]

        for attribute_name in possible_attributes:

            raw_data = getattr(
                self.schema_graph,
                attribute_name,
                None
            )

            if raw_data is None:
                continue

            if isinstance(raw_data, dict):

                label_properties = (
                    raw_data.get(label)
                    or raw_data.get(
                        self._find_case_insensitive_key(
                            raw_data,
                            label
                        )
                    )
                )

                normalized = self._normalize_properties(
                    label_properties,
                    label
                )

                if normalized:
                    return normalized

                flat_properties = (
                    self._filter_flat_property_definitions(
                        raw_data,
                        label
                    )
                )

                if flat_properties:
                    return flat_properties

            elif isinstance(raw_data, list):

                normalized = (
                    self._filter_property_list_by_label(
                        raw_data,
                        label
                    )
                )

                if normalized:
                    return normalized

        return []

    # ==========================================================
    # Property normalization
    # ==========================================================

    def _normalize_properties(
        self,
        raw_properties: Any,
        label: str
    ) -> list[dict[str, Any]]:
        """
        Normalize property definitions into dictionaries.
        """

        if raw_properties is None:
            return []

        normalized = []

        if isinstance(raw_properties, str):

            return [{
                "property":
                    raw_properties,

                "label":
                    label,

                "source":
                    "SCHEMA"
            }]

        if isinstance(
            raw_properties,
            (set, tuple)
        ):
            raw_properties = list(
                raw_properties
            )

        if isinstance(raw_properties, list):

            for item in raw_properties:

                if isinstance(item, str):

                    normalized.append({
                        "property":
                            item,

                        "label":
                            label,

                        "source":
                            "SCHEMA"
                    })

                elif isinstance(item, dict):

                    item_label = (
                        item.get("label")
                        or item.get("node_label")
                        or label
                    )

                    if (
                        item_label
                        and not self._same_name(
                            item_label,
                            label
                        )
                    ):
                        continue

                    property_name = (
                        item.get("property")
                        or item.get("name")
                        or item.get("key")
                        or item.get("property_name")
                    )

                    if not property_name:
                        continue

                    definition = dict(item)

                    definition["property"] = (
                        property_name
                    )

                    definition.setdefault(
                        "label",
                        label
                    )

                    definition.setdefault(
                        "source",
                        "SCHEMA"
                    )

                    normalized.append(
                        definition
                    )

            return normalized

        if isinstance(raw_properties, dict):

            # One property definition.
            if any(
                key in raw_properties
                for key in [
                    "property",
                    "property_name",
                    "name",
                    "key"
                ]
            ):

                property_name = (
                    raw_properties.get(
                        "property"
                    )
                    or raw_properties.get(
                        "property_name"
                    )
                    or raw_properties.get(
                        "name"
                    )
                    or raw_properties.get(
                        "key"
                    )
                )

                definition = dict(
                    raw_properties
                )

                definition["property"] = (
                    property_name
                )

                definition.setdefault(
                    "label",
                    label
                )

                definition.setdefault(
                    "source",
                    "SCHEMA"
                )

                return [definition]

            # Property name -> datatype/metadata.
            for property_name, metadata in (
                raw_properties.items()
            ):

                if isinstance(metadata, dict):

                    definition = dict(
                        metadata
                    )

                    definition["property"] = (
                        definition.get(
                            "property"
                        )
                        or definition.get(
                            "name"
                        )
                        or property_name
                    )

                else:

                    definition = {
                        "property":
                            property_name,

                        "data_type":
                            metadata
                    }

                definition.setdefault(
                    "label",
                    label
                )

                definition.setdefault(
                    "source",
                    "SCHEMA"
                )

                normalized.append(
                    definition
                )

        return normalized

    def _filter_property_list_by_label(
        self,
        raw_properties: list[Any],
        label: str
    ) -> list[dict[str, Any]]:
        """
        Filter a flat list of property definitions by node label.
        """

        normalized = []

        for item in raw_properties:

            if not isinstance(item, dict):
                continue

            item_label = (
                item.get("label")
                or item.get("node_label")
                or item.get("entity_label")
            )

            if not item_label:
                continue

            if not self._same_name(
                item_label,
                label
            ):
                continue

            property_name = (
                item.get("property")
                or item.get("property_name")
                or item.get("name")
                or item.get("key")
            )

            if not property_name:
                continue

            definition = dict(item)

            definition["property"] = (
                property_name
            )

            definition.setdefault(
                "source",
                "SCHEMA"
            )

            normalized.append(
                definition
            )

        return normalized

    def _filter_flat_property_definitions(
        self,
        raw_data: dict[Any, Any],
        label: str
    ) -> list[dict[str, Any]]:
        """
        Handle dictionaries whose values are property definitions
        containing an explicit label.
        """

        normalized = []

        for key, value in raw_data.items():

            if not isinstance(value, dict):
                continue

            item_label = (
                value.get("label")
                or value.get("node_label")
            )

            if not item_label:
                continue

            if not self._same_name(
                item_label,
                label
            ):
                continue

            property_name = (
                value.get("property")
                or value.get("property_name")
                or value.get("name")
                or value.get("key")
                or key
            )

            definition = dict(value)

            definition["property"] = (
                property_name
            )

            definition.setdefault(
                "source",
                "SCHEMA"
            )

            normalized.append(
                definition
            )

        return normalized

    # ==========================================================
    # Duplicate handling
    # ==========================================================

    def _remove_duplicate_candidates(
        self,
        candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Remove duplicate candidates by normalized property name.
        """

        unique_candidates = []
        seen = set()

        for candidate in candidates:

            property_name = candidate.get(
                "property"
            )

            normalized_name = self._normalize_name(
                property_name
            )

            if not normalized_name:
                continue

            if normalized_name in seen:
                continue

            seen.add(
                normalized_name
            )

            unique_candidates.append(
                candidate
            )

        return unique_candidates

    # ==========================================================
    # Helpers
    # ==========================================================

    def _find_case_insensitive_key(
        self,
        data: dict[Any, Any],
        expected_key: str
    ) -> Any:
        """
        Find an equivalent dictionary key without case sensitivity.
        """

        expected_normalized = (
            self._normalize_name(
                expected_key
            )
        )

        for key in data.keys():

            if (
                self._normalize_name(key)
                == expected_normalized
            ):
                return key

        return None

    def _same_name(
        self,
        first: Any,
        second: Any
    ) -> bool:
        """
        Compare schema names deterministically.
        """

        return (
            self._normalize_name(first)
            == self._normalize_name(second)
        )

    def _normalize_name(
        self,
        value: Any
    ) -> str:
        """
        Normalize labels and property names for matching.
        """

        if value is None:
            return ""

        return (
            str(value)
            .strip()
            .lower()
            .replace("_", "")
            .replace("-", "")
            .replace(" ", "")
            .replace("`", "")
        )

    def _extract_label_properties(
        self,
        raw_data: Any,
        label: str
    ) -> list[dict[str, Any]]:
        """
        Extract label properties from common schema structures.
        """

        if raw_data is None:
            return []

        # Example:
        # {
        #     "Crop": ["name", "description"]
        # }
        if isinstance(raw_data, dict):

            matching_key = self._find_case_insensitive_key(
                raw_data,
                label
            )

            if matching_key is not None:

                label_data = raw_data.get(
                    matching_key
                )

                # Example:
                # {
                #     "Crop": {
                #         "properties": [...]
                #     }
                # }
                if isinstance(label_data, dict):

                    nested_properties = (
                        label_data.get("properties")
                        or label_data.get("property_keys")
                        or label_data.get("property_definitions")
                    )

                    if nested_properties is not None:

                        normalized = self._normalize_properties(
                            nested_properties,
                            label
                        )

                        if normalized:
                            return normalized

                normalized = self._normalize_properties(
                    label_data,
                    label
                )

                if normalized:
                    return normalized

            # Example:
            # {
            #     "nodes": {
            #         "Crop": {
            #             "properties": [...]
            #         }
            #     }
            # }
            nested_container_keys = [
                "nodes",
                "labels",
                "node_labels",
                "entities"
            ]

            for container_key in nested_container_keys:

                nested_data = raw_data.get(
                    container_key
                )

                if not isinstance(nested_data, dict):
                    continue

                matching_key = self._find_case_insensitive_key(
                    nested_data,
                    label
                )

                if matching_key is None:
                    continue

                label_data = nested_data.get(
                    matching_key
                )

                if isinstance(label_data, dict):

                    nested_properties = (
                        label_data.get("properties")
                        or label_data.get("property_keys")
                        or label_data.get("property_definitions")
                    )

                    normalized = self._normalize_properties(
                        nested_properties,
                        label
                    )

                    if normalized:
                        return normalized

            # Example:
            # {
            #     "properties": {
            #         "Crop": [...]
            #     }
            # }
            nested_property_containers = [
                "properties",
                "node_properties",
                "label_properties",
                "property_definitions"
            ]

            for container_key in nested_property_containers:

                property_container = raw_data.get(
                    container_key
                )

                if not isinstance(
                    property_container,
                    dict
                ):
                    continue

                matching_key = self._find_case_insensitive_key(
                    property_container,
                    label
                )

                if matching_key is None:
                    continue

                normalized = self._normalize_properties(
                    property_container.get(
                        matching_key
                    ),
                    label
                )

                if normalized:
                    return normalized

        # Example:
        # [
        #     {
        #         "label": "Crop",
        #         "property": "name"
        #     }
        # ]
        if isinstance(raw_data, list):

            return self._filter_property_list_by_label(
                raw_properties=raw_data,
                label=label
            )

        return []