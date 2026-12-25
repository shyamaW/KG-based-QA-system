from typing import Any


class LabelCandidateRetriever:
    """
    Retrieves schema-valid label candidates for an invalid label.

    This class does not rank or select candidates. Its responsibility
    is only to retrieve possible labels from SchemaGraph and attach
    useful structural context.

    Input example:

        {
            "variable": "c",
            "incorrect_label": "Cropp",
            "node_index": 1,
            "matched": True,
            "original_node": {
                "variable": "c",
                "label": "Cropp"
            }
        }

    Output example:

        {
            "repair_request": {...},
            "candidates": [
                {
                    "label": "Crop",
                    "relationship_compatible": True,
                    "property_compatible": False,
                    "compatibility_reasons": [...]
                },
                ...
            ]
        }
    """

    def __init__(self, schema_graph: Any):
        """
        Parameters
        ----------
        schema_graph:
            Existing SchemaGraph instance used by the repair framework.
        """

        if schema_graph is None:
            raise ValueError(
                "schema_graph cannot be None."
            )

        self.schema_graph = schema_graph

    def retrieve(
        self,
        repair_requests: list[dict[str, Any]],
        parsed_query: Any = None
    ) -> list[dict[str, Any]]:
        """
        Retrieve label candidates for every label repair request.

        Parameters
        ----------
        repair_requests:
            Output from LabelErrorInterpreter.interpret().

        parsed_query:
            Current ParsedQuery. It is used to identify relationship
            and property context for the invalid node variable.

        Returns
        -------
        list[dict]:
            One retrieval result for each repair request.
        """

        if not repair_requests:
            return []

        invalid_variables = {
            request.get("variable")
            for request in repair_requests
            if request.get("variable")
        }

        invalid_labels = {
            request.get("incorrect_label")
            for request in repair_requests
            if request.get("incorrect_label")
        }

        schema_labels = self._get_schema_labels()

        results = []

        for request in repair_requests:

            incorrect_label = request.get(
                "incorrect_label"
            )

            variable = request.get(
                "variable"
            )

            contextual_labels = (
                self._get_contextual_label_candidates(
                    variable=variable,
                    parsed_query=parsed_query
                )
            )

            if contextual_labels:
                candidate_labels = sorted(
                    contextual_labels
                )
            else:
                candidate_labels = schema_labels



            if not incorrect_label:
                results.append({
                    "repair_request": request,
                    "incorrect_label": incorrect_label,
                    "variable": variable,
                    "candidates": [],
                    "status": "NO_INVALID_LABEL"
                })
                continue

            candidates = []

            for candidate_label in candidate_labels:

                if candidate_label == incorrect_label:
                    continue

                relationship_context = (
                    self._check_relationship_context(
                        variable=variable,
                        candidate_label=candidate_label,
                        parsed_query=parsed_query,
                        invalid_variables=invalid_variables
                    )
                )

                property_context = (
                    self._check_property_context(
                        variable=variable,
                        candidate_label=candidate_label,
                        parsed_query=parsed_query
                    )
                )

                has_relationship_context = (
                    relationship_context.get(
                        "has_relationship_context",
                        False
                    )
                )

                has_deferred_relationships = (
                    relationship_context.get(
                        "has_deferred_relationships",
                        False
                    )
                )

                has_property_context = (
                    property_context.get(
                        "has_property_context",
                        False
                    )
                )

                relationship_compatible = (
                    relationship_context.get(
                        "all_relationships_compatible",
                        relationship_context.get(
                            "relationship_compatible",
                            False
                        )
                    )
                )

                property_compatible = (
                    property_context.get(
                        "all_properties_compatible",
                        property_context.get(
                            "property_compatible",
                            False
                        )
                    )
                )

                # Reject structurally incompatible labels.
                if (
                    has_relationship_context
                    and not has_deferred_relationships
                    and not relationship_compatible
                ):
                    continue

                # Reject property-incompatible labels only when
                # property context exists.
                if (
                    has_property_context
                    and not property_compatible
                ):
                    continue

                compatibility_reasons = []

                if relationship_compatible:
                    compatibility_reasons.append(
                        "Candidate satisfies all relationships "
                        "connected to the variable."
                    )

                if has_deferred_relationships:
                    compatibility_reasons.append(
                        "Relationship compatibility was deferred because "
                        "the opposite endpoint also contains an invalid label."
                    )

                if property_compatible:
                    compatibility_reasons.append(
                        "Candidate supports all properties used "
                        "by the variable."
                    )

                # A standalone node may have neither relationship nor
                # property context. Keep all labels for lexical ranking.
                if (
                    not has_relationship_context
                    and not has_property_context
                ):
                    compatibility_reasons.append(
                        "No structural context was available; "
                        "candidate retained for lexical ranking."
                    )

                candidates.append({
                    "label":
                        candidate_label,

                    "relationship_compatible":
                        relationship_compatible,

                    "relationship_checks":
                        relationship_context.get(
                            "relationship_checks",
                            []
                        ),

                    "property_compatible":
                        property_compatible,

                    "property_checks":
                        property_context.get(
                            "property_checks",
                            []
                        ),

                    "compatibility_reasons":
                        compatibility_reasons
                })

            results.append({
                "repair_request":
                    request,

                "incorrect_label":
                    incorrect_label,

                "variable":
                    variable,

                "candidate_count":
                    len(candidates),

                "candidates":
                    candidates,

                "retrieval_strategy":
                    (
                        "RELATIONSHIP_ENDPOINT"
                        if contextual_labels
                        else "ALL_SCHEMA_LABELS"
                    ),

                "status":
                    (
                        "CANDIDATES_RETRIEVED"
                        if candidates
                        else "NO_CANDIDATE"
                    )
            })

        return results

    # ==========================================================
    # Schema labels
    # ==========================================================

    def _get_schema_labels(self) -> list[str]:
        """
        Retrieve all node labels from SchemaGraph.

        This method supports several possible SchemaGraph
        implementations.
        """

        possible_methods = [
            "get_labels",
            "get_all_labels",
            "get_node_labels",
            "labels"
        ]

        for method_name in possible_methods:

            member = getattr(
                self.schema_graph,
                method_name,
                None
            )

            if callable(member):
                labels = member()

                normalized = self._normalize_labels(
                    labels
                )

                if normalized:
                    return normalized

            elif member is not None:
                normalized = self._normalize_labels(
                    member
                )

                if normalized:
                    return normalized

        # Fallback: inspect common internal attributes.
        possible_attributes = [
            "nodes",
            "node_labels",
            "schema_labels",
            "_nodes",
            "_labels"
        ]

        for attribute_name in possible_attributes:

            value = getattr(
                self.schema_graph,
                attribute_name,
                None
            )

            normalized = self._normalize_labels(
                value
            )

            if normalized:
                return normalized

        raise AttributeError(
            "Could not retrieve labels from SchemaGraph. "
            "Add a get_all_labels() method to SchemaGraph or "
            "update LabelCandidateRetriever._get_schema_labels()."
        )

    def _normalize_labels(
        self,
        labels: Any
    ) -> list[str]:
        """
        Normalize schema labels into a sorted unique list.
        """

        if labels is None:
            return []

        normalized = []

        # Example:
        # {"Crop", "Disease", "Pest"}
        if isinstance(
            labels,
            (set, list, tuple)
        ):

            for item in labels:

                if isinstance(item, str):
                    normalized.append(item)

                elif isinstance(item, dict):
                    label = (
                        item.get("label")
                        or item.get("name")
                    )

                    if label:
                        normalized.append(
                            str(label)
                        )

        # Example:
        # {
        #     "Crop": {...},
        #     "Disease": {...}
        # }
        elif isinstance(labels, dict):

            for key, value in labels.items():

                if isinstance(key, str):
                    normalized.append(key)

                elif isinstance(value, str):
                    normalized.append(value)

                elif isinstance(value, dict):
                    label = (
                        value.get("label")
                        or value.get("name")
                    )

                    if label:
                        normalized.append(
                            str(label)
                        )

        return sorted(
            set(normalized)
        )

    # ==========================================================
    # Relationship context
    # ==========================================================

    
    def _check_relationship_context(
        self,
        variable: str | None,
        candidate_label: str,
        parsed_query: Any,
        invalid_variables: set[str] | None = None
    ) -> dict[str, Any]:
        """
        Check whether a candidate label is compatible with the
        relationships connected to the invalid variable.

        If the opposite endpoint is also invalid, the relationship
        cannot yet be checked exactly. In that case, the check is
        marked as deferred rather than incompatible.
        """

        invalid_variables = invalid_variables or set()

        relationships = self._get_relationships(
            parsed_query
        )

        relevant_relationships = []

        for relationship in relationships:

            if (
                relationship.get("start") == variable
                or relationship.get("end") == variable
            ):
                relevant_relationships.append(
                    relationship
                )

        if not relevant_relationships:
            return {
                "relationship_compatible": False,
                "all_relationships_compatible": False,
                "relationship_checks": [],
                "has_relationship_context": False,
                "has_deferred_relationships": False
            }

        checks = []

        for relationship in relevant_relationships:

            relationship_type = relationship.get(
                "type"
            )

            direction = relationship.get(
                "direction",
                "OUTGOING"
            )

            start_variable = relationship.get(
                "start"
            )

            end_variable = relationship.get(
                "end"
            )

            start_label = relationship.get(
                "start_label"
            )

            end_label = relationship.get(
                "end_label"
            )

            # Replace the current invalid variable with the
            # candidate being evaluated.
            if start_variable == variable:
                start_label = candidate_label

            if end_variable == variable:
                end_label = candidate_label

            # Determine the opposite endpoint.
            if start_variable == variable:
                opposite_variable = end_variable
            else:
                opposite_variable = start_variable

            # If the opposite endpoint is also invalid, an exact
            # schema relationship cannot yet be tested.
            if opposite_variable in invalid_variables:

                checks.append({
                    "start_label":
                        start_label,

                    "relationship":
                        relationship_type,

                    "end_label":
                        end_label,

                    "direction":
                        direction,

                    "compatible":
                        None,

                    "deferred":
                        True,

                    "reason":
                        (
                            "The opposite relationship endpoint "
                            "also contains an invalid label."
                        )
                })

                continue

            compatible = self._relationship_exists(
                start_label=start_label,
                relationship_type=relationship_type,
                end_label=end_label,
                direction=direction
            )

            checks.append({
                "start_label":
                    start_label,

                "relationship":
                    relationship_type,

                "end_label":
                    end_label,

                "direction":
                    direction,

                "compatible":
                    compatible,

                "deferred":
                    False
            })

        completed_checks = [
            check
            for check in checks
            if not check.get("deferred", False)
        ]

        deferred_checks = [
            check
            for check in checks
            if check.get("deferred", False)
        ]

        # There is relationship context, but every relationship
        # depends on another invalid endpoint.
        if not completed_checks and deferred_checks:

            return {
                "relationship_compatible":
                    False,

                "all_relationships_compatible":
                    False,

                "relationship_checks":
                    checks,

                "has_relationship_context":
                    True,

                "has_deferred_relationships":
                    True
            }

        return {
            "relationship_compatible":
                any(
                    check["compatible"]
                    for check in completed_checks
                ),

            "all_relationships_compatible":
                all(
                    check["compatible"]
                    for check in completed_checks
                ),

            "relationship_checks":
                checks,

            "has_relationship_context":
                True,

            "has_deferred_relationships":
                bool(deferred_checks)
        }

    def _relationship_exists(
        self,
        start_label: str | None,
        relationship_type: str | None,
        end_label: str | None,
        direction: str
    ) -> bool:
        """
        Check a relationship against SchemaGraph.

        The current path-repair implementation already uses
        has_exact_relationship(), so that method is preferred.
        """

        if not all([
            start_label,
            relationship_type,
            end_label
        ]):
            return False

        if direction == "INCOMING":
            effective_start = end_label
            effective_end = start_label
        else:
            effective_start = start_label
            effective_end = end_label

        method = getattr(
            self.schema_graph,
            "has_exact_relationship",
            None
        )

        if callable(method):

            try:
                return bool(
                    method(
                        effective_start,
                        relationship_type,
                        effective_end
                    )
                )

            except TypeError:
                return bool(
                    method(
                        start_label=effective_start,
                        relationship_type=relationship_type,
                        end_label=effective_end
                    )
                )

        method = getattr(
            self.schema_graph,
            "relationship_exists",
            None
        )

        if callable(method):

            try:
                return bool(
                    method(
                        effective_start,
                        relationship_type,
                        effective_end
                    )
                )

            except TypeError:
                return bool(
                    method(
                        start_label=effective_start,
                        relationship_type=relationship_type,
                        end_label=effective_end
                    )
                )

        return False

    # ==========================================================
    # Property context
    # ==========================================================

    def _check_property_context(
        self,
        variable: str | None,
        candidate_label: str,
        parsed_query: Any
    ) -> dict[str, Any]:
        """
        Check whether properties referenced through the invalid
        variable belong to the candidate label.
        """

        properties = self._get_properties(
            parsed_query
        )

        variable_properties = []

        for property_item in properties:

            if property_item.get(
                "variable"
            ) == variable:

                property_name = (
                    property_item.get("property")
                    or property_item.get("name")
                    or property_item.get(
                        "property_name"
                    )
                )

                if property_name:
                    variable_properties.append(
                        property_name
                    )

        if not variable_properties:
            return {
                "property_compatible": False,
                "property_checks": [],
                "has_property_context": False
            }

        checks = []

        for property_name in variable_properties:

            compatible = self._label_has_property(
                candidate_label,
                property_name
            )

            checks.append({
                "label":
                    candidate_label,

                "property":
                    property_name,

                "compatible":
                    compatible
            })

        return {
            "property_compatible":
                any(
                    check["compatible"]
                    for check in checks
                ),

            "all_properties_compatible":
                all(
                    check["compatible"]
                    for check in checks
                ),

            "property_checks":
                checks,

            "has_property_context":
                True
        }

    def _label_has_property(
        self,
        label: str,
        property_name: str
    ) -> bool:
        """
        Check whether a property belongs to a schema label.
        """

        possible_methods = [
            "has_property",
            "label_has_property",
            "property_exists"
        ]

        for method_name in possible_methods:

            method = getattr(
                self.schema_graph,
                method_name,
                None
            )

            if not callable(method):
                continue

            try:
                return bool(
                    method(
                        label,
                        property_name
                    )
                )

            except TypeError:

                try:
                    return bool(
                        method(
                            label=label,
                            property_name=property_name
                        )
                    )

                except TypeError:
                    continue

        # Property compatibility is optional at this stage.
        # If SchemaGraph does not expose properties, return False
        # instead of failing retrieval.
        return False

    # ==========================================================
    # ParsedQuery helpers
    # ==========================================================

    def _get_relationships(
        self,
        parsed_query: Any
    ) -> list[dict[str, Any]]:
        """
        Extract relationships from ParsedQuery.
        """

        if parsed_query is None:
            return []

        if isinstance(parsed_query, dict):
            relationships = parsed_query.get(
                "relationships",
                []
            )

        else:
            relationships = getattr(
                parsed_query,
                "relationships",
                []
            )

        if relationships is None:
            return []

        return [
            dict(relationship)
            for relationship in relationships
            if isinstance(relationship, dict)
        ]

    def _get_properties(
        self,
        parsed_query: Any
    ) -> list[dict[str, Any]]:
        """
        Extract property references from ParsedQuery.
        """

        if parsed_query is None:
            return []

        if isinstance(parsed_query, dict):
            properties = parsed_query.get(
                "properties",
                []
            )

        else:
            properties = getattr(
                parsed_query,
                "properties",
                []
            )

        if properties is None:
            return []

        return [
            dict(property_item)
            for property_item in properties
            if isinstance(property_item, dict)
        ]

    def _get_relationship_endpoint_candidates(
        self,
        relationship_type: str,
        variable_position: str,
        direction: str = "OUTGOING"
    ) -> set[str]:
        """
        Retrieve schema labels valid at the requested endpoint
        of a relationship type.
        """

        endpoint_candidates = set()

        method = getattr(
            self.schema_graph,
            "get_relationship_definitions",
            None
        )

        if callable(method):
            relationships = method(
                relationship_type
            )
        else:
            relationships = self._get_schema_relationships()

        if relationships is None:
            return endpoint_candidates

        for relationship in relationships:

            if not isinstance(relationship, dict):
                continue

            schema_type = (
                relationship.get("type")
                or relationship.get("relationship")
                or relationship.get("rel")
            )

            # This is needed only when all relationships were retrieved.
            if (
                schema_type is not None
                and schema_type != relationship_type
            ):
                continue

            schema_start = (
                relationship.get("start")
                or relationship.get("start_label")
                or relationship.get("source")
            )

            schema_end = (
                relationship.get("end")
                or relationship.get("end_label")
                or relationship.get("target")
            )

            if not schema_start or not schema_end:
                continue

            if direction == "OUTGOING":

                if variable_position == "start":
                    endpoint_candidates.add(
                        schema_start
                    )

                elif variable_position == "end":
                    endpoint_candidates.add(
                        schema_end
                    )

            elif direction == "INCOMING":

                if variable_position == "start":
                    endpoint_candidates.add(
                        schema_end
                    )

                elif variable_position == "end":
                    endpoint_candidates.add(
                        schema_start
                    )

        return endpoint_candidates

    def _get_schema_relationships(
        self
    ) -> list[dict[str, Any]]:
        """
        Retrieve all schema relationship definitions only from
        methods that require no parameters.
        """

        possible_methods = [
            "get_relationships",
            "get_all_relationships"
        ]

        for method_name in possible_methods:

            member = getattr(
                self.schema_graph,
                method_name,
                None
            )

            if not callable(member):
                continue

            try:
                relationships = member()
            except TypeError:
                continue

            if isinstance(relationships, list):
                return [
                    relationship
                    for relationship in relationships
                    if isinstance(relationship, dict)
                ]

        possible_attributes = [
            "relationships",
            "_relationships",
            "relationship_definitions",
            "schema_relationships"
        ]

        for attribute_name in possible_attributes:

            relationships = getattr(
                self.schema_graph,
                attribute_name,
                None
            )

            if isinstance(relationships, list):
                return [
                    relationship
                    for relationship in relationships
                    if isinstance(relationship, dict)
                ]

            if isinstance(relationships, dict):

                normalized = []

                for relationship_type, definitions in relationships.items():

                    if not isinstance(
                        definitions,
                        (list, tuple, set)
                    ):
                        continue

                    for definition in definitions:

                        if not isinstance(definition, dict):
                            continue

                        item = dict(definition)

                        item.setdefault(
                            "type",
                            relationship_type
                        )

                        normalized.append(item)

                if normalized:
                    return normalized

        return []

    def _get_contextual_label_candidates(
        self,
        variable: str | None,
        parsed_query: Any
    ) -> set[str]:
        """
        Retrieve labels that can occupy the same relationship endpoint
        as the invalid variable.

        This works even when the label at the opposite endpoint is also
        invalid.
        """

        if not variable:
            return set()

        relationships = self._get_relationships(
            parsed_query
        )

        contextual_candidates = set()

        for relationship in relationships:

            start_variable = relationship.get("start")
            end_variable = relationship.get("end")

            if variable not in {
                start_variable,
                end_variable
            }:
                continue

            relationship_type = relationship.get("type")

            direction = relationship.get(
                "direction",
                "OUTGOING"
            )

            if start_variable == variable:
                variable_position = "start"
            else:
                variable_position = "end"

            endpoint_candidates = (
                self._get_relationship_endpoint_candidates(
                    relationship_type=relationship_type,
                    variable_position=variable_position,
                    direction=direction
                )
            )

            contextual_candidates.update(
                endpoint_candidates
            )

        return contextual_candidates