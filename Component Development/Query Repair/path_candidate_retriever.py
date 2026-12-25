from typing import Any, Optional


class PathCandidateRetriever:
    """
    Retrieves schema-valid candidates for relationship,
    direction, and path repair.

    Important design principle
    --------------------------
    The retriever does NOT assume that a direct relationship is
    always better than a multi-hop path.

    Except for a pure direction-only error, all applicable
    direct and multi-hop candidates are returned to the
    Candidate Ranker, which decides the preferred correction.
    """

    DIRECT_REPLACEMENT = "DIRECT_RELATIONSHIP_REPLACEMENT"
    DIRECTION_REPAIR = "DIRECTION_REPAIR"
    MULTI_HOP_REPLACEMENT = "MULTI_HOP_PATH_REPLACEMENT"
    COMBINED_REPLACEMENT = "COMBINED_PATH_CANDIDATES"
    NO_CANDIDATE = "NO_PATH_CANDIDATE"
    UNMATCHED_ERROR = "UNMATCHED_ERROR"

    def __init__(
        self,
        schema_graph: Any,
        max_path_length: int = 7,
        max_candidates: int = 10
    ):

        if schema_graph is None:
            raise ValueError(
                "schema_graph cannot be None."
            )

        if max_path_length < 1:
            raise ValueError(
                "max_path_length must be at least 1."
            )

        if max_candidates < 1:
            raise ValueError(
                "max_candidates must be at least 1."
            )

        self.graph = schema_graph
        self.max_path_length = max_path_length
        self.max_candidates = max_candidates

    # ==========================================================
    # Public methods
    # ==========================================================

    def retrieve(
        self,
        repair_requests: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:

        if not isinstance(repair_requests, list):
            raise ValueError(
                "repair_requests must be a list."
            )

        results = []

        for request in repair_requests:

            if not isinstance(request, dict):
                continue

            results.append(
                self.retrieve_for_request(
                    request
                )
            )

        return results

    def retrieve_for_request(
        self,
        repair_request: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Retrieval strategy

        1. If INVALID_DIRECTION is the only relevant error:
           retrieve a direction-only correction.

        2. Otherwise:
           retrieve all applicable direct relationship candidates.

        3. Also retrieve bounded multi-hop schema paths.

        4. Pass all schema-valid candidates to the ranker.

        Therefore, finding a direct connection does NOT stop
        multi-hop candidate retrieval.
        """

        if not isinstance(repair_request, dict):
            raise ValueError(
                "repair_request must be a dictionary."
            )

        relationship_index = repair_request.get(
            "relationship_index"
        )

        matched = repair_request.get(
            "matched",
            relationship_index is not None
        )

        start_label = repair_request.get(
            "start_label"
        )

        end_label = repair_request.get(
            "end_label"
        )

        incorrect_relationship = repair_request.get(
            "incorrect_relationship"
        )

        direction = repair_request.get(
            "direction",
            "OUTGOING"
        )

        error_codes = list(
            repair_request.get(
                "error_codes",
                []
            )
        )

        # ------------------------------------------------------
        # Invalid / unmatched request
        # ------------------------------------------------------

        if not matched:

            return self._build_result(
                repair_request=repair_request,
                repair_type=self.UNMATCHED_ERROR,
                candidates=[],
                reason=(
                    "The validation error could not be matched "
                    "to a parsed relationship."
                )
            )

        if not start_label or not end_label:

            return self._build_result(
                repair_request=repair_request,
                repair_type=self.NO_CANDIDATE,
                candidates=[],
                reason=(
                    "The repair request does not contain both "
                    "start and end labels."
                )
            )

        # ======================================================
        # 1. Direction-only candidate
        # ======================================================

        direction_candidates = []

        if "INVALID_DIRECTION" in error_codes:

            direction_candidates = (
                self._retrieve_direction_candidates(
                    repair_request
                )
            )

            # --------------------------------------------------
            # If direction is the only problem, avoid unnecessary
            # structural changes.
            # --------------------------------------------------

            if (
                self._is_direction_only_error(
                    error_codes
                )
                and direction_candidates
            ):

                return self._build_result(
                    repair_request=repair_request,
                    repair_type=self.DIRECTION_REPAIR,
                    candidates=direction_candidates,
                    reason=(
                        "The relationship is schema-valid and "
                        "only its direction requires correction."
                    )
                )

        # ======================================================
        # 2. Direct relationship candidates
        # ======================================================

        direct_candidates = (
            self._retrieve_direct_candidates(
                start_label=start_label,
                end_label=end_label,
                incorrect_relationship=
                    incorrect_relationship,
                query_direction=direction
            )
        )

        # ======================================================
        # 3. Multi-hop candidates
        #
        # IMPORTANT:
        # Search even when direct candidates exist.
        # ======================================================

        multi_hop_candidates = (
            self._retrieve_multi_hop_candidates(
                start_label=start_label,
                end_label=end_label,
                incorrect_relationship=
                    incorrect_relationship
            )
        )

        # ======================================================
        # 4. Combine candidates
        # ======================================================

        candidates = (
            direction_candidates
            + direct_candidates
            + multi_hop_candidates
        )

        candidates = (
            self._remove_duplicate_candidates(
                candidates
            )
        )

        if not candidates:

            return self._build_result(
                repair_request=repair_request,
                repair_type=self.NO_CANDIDATE,
                candidates=[],
                reason=(
                    f"No schema-valid direct or multi-hop "
                    f"candidate was found between "
                    f"'{start_label}' and '{end_label}'."
                )
            )

        candidate_types = {
            candidate.get(
                "candidate_type"
            )
            for candidate in candidates
        }

        if candidate_types == {"DIRECT"}:

            repair_type = (
                self.DIRECT_REPLACEMENT
            )

        elif candidate_types == {"MULTI_HOP"}:

            repair_type = (
                self.MULTI_HOP_REPLACEMENT
            )

        elif candidate_types == {
            "DIRECTION_ONLY"
        }:

            repair_type = (
                self.DIRECTION_REPAIR
            )

        else:

            repair_type = (
                self.COMBINED_REPLACEMENT
            )

        return self._build_result(
            repair_request=repair_request,
            repair_type=repair_type,
            candidates=candidates,
            reason=(
                "All applicable schema-valid direct and "
                "multi-hop candidates were retained for "
                "semantic and structural ranking."
            )
        )

    # ==========================================================
    # Direction-only test
    # ==========================================================

    def _is_direction_only_error(
        self,
        error_codes: list[str]
    ) -> bool:
        """
        Return True when INVALID_DIRECTION is the only
        path-related error reported for this relationship.
        """

        path_related_errors = {
            "INVALID_DIRECTION",
            "INVALID_RELATIONSHIP",
            "INVALID_SCHEMA_PATH",
            "INVALID_SCHEMA_CONNECTION"
        }

        relevant_errors = (
            set(error_codes)
            & path_related_errors
        )

        return (
            relevant_errors
            == {"INVALID_DIRECTION"}
        )

    # ==========================================================
    # Direct relationship candidates
    # ==========================================================

    def _retrieve_direct_candidates(
        self,
        start_label: str,
        end_label: str,
        incorrect_relationship: Optional[str],
        query_direction: str
    ) -> list[dict[str, Any]]:

        connections = (
            self.graph.find_direct_connections(
                start_label,
                end_label
            )
        )

        if not connections:
            return []

        candidates = []

        for connection in connections:

            relationship_type = (
                connection.get(
                    "relationship"
                )
            )

            traversal_direction = (
                connection.get(
                    "traversal_direction"
                )
            )

            candidate_direction = (
                self._convert_traversal_direction(
                    traversal_direction
                )
            )

            candidates.append({
                "candidate_type":
                    "DIRECT",

                "relationship":
                    relationship_type,

                "start_label":
                    start_label,

                "end_label":
                    end_label,

                "stored_start":
                    connection.get(
                        "stored_start"
                    ),

                "stored_end":
                    connection.get(
                        "stored_end"
                    ),

                "traversal_start":
                    connection.get(
                        "traversal_start",
                        start_label
                    ),

                "traversal_end":
                    connection.get(
                        "traversal_end",
                        end_label
                    ),

                "traversal_direction":
                    traversal_direction,

                "cypher_direction":
                    candidate_direction,

                "query_direction":
                    query_direction,

                "relationship_changed":
                    (
                        relationship_type
                        != incorrect_relationship
                    ),

                "direction_changed":
                    self._direction_changed(
                        query_direction,
                        candidate_direction
                    ),

                "length":
                    1,

                "text":
                    self._direct_candidate_to_text(
                        start_label=start_label,
                        relationship_type=
                            relationship_type,
                        end_label=end_label,
                        traversal_direction=
                            traversal_direction
                    )
            })

        return self._remove_duplicate_candidates(
            candidates
        )

    # ==========================================================
    # Direction candidates
    # ==========================================================

    def _retrieve_direction_candidates(
        self,
        repair_request: dict[str, Any]
    ) -> list[dict[str, Any]]:

        start_label = repair_request.get(
            "start_label"
        )

        end_label = repair_request.get(
            "end_label"
        )

        relationship_type = repair_request.get(
            "incorrect_relationship"
        )

        query_direction = repair_request.get(
            "direction",
            "OUTGOING"
        )

        expected_start = repair_request.get(
            "expected_start"
        )

        expected_end = repair_request.get(
            "expected_end"
        )

        candidates = []

        # ------------------------------------------------------
        # Prefer validation evidence.
        # ------------------------------------------------------

        if (
            expected_start
            and expected_end
            and relationship_type
        ):

            if self.graph.has_exact_relationship(
                expected_start,
                relationship_type,
                expected_end
            ):

                traversal_direction = (
                    self._determine_traversal_direction(
                        start_label=start_label,
                        end_label=end_label,
                        stored_start=expected_start,
                        stored_end=expected_end
                    )
                )

                if traversal_direction:

                    cypher_direction = (
                        self._convert_traversal_direction(
                            traversal_direction
                        )
                    )

                    candidates.append({
                        "candidate_type":
                            "DIRECTION_ONLY",

                        "relationship":
                            relationship_type,

                        "start_label":
                            start_label,

                        "end_label":
                            end_label,

                        "stored_start":
                            expected_start,

                        "stored_end":
                            expected_end,

                        "traversal_start":
                            start_label,

                        "traversal_end":
                            end_label,

                        "traversal_direction":
                            traversal_direction,

                        "cypher_direction":
                            cypher_direction,

                        "query_direction":
                            query_direction,

                        "relationship_changed":
                            False,

                        "direction_changed":
                            self._direction_changed(
                                query_direction,
                                cypher_direction
                            ),

                        "length":
                            1,

                        "text":
                            self._direct_candidate_to_text(
                                start_label=start_label,
                                relationship_type=
                                    relationship_type,
                                end_label=end_label,
                                traversal_direction=
                                    traversal_direction
                            )
                    })

        # ------------------------------------------------------
        # Fallback to SchemaGraph.
        # ------------------------------------------------------

        if not candidates:

            direct_connections = (
                self.graph.find_direct_connections(
                    start_label,
                    end_label
                )
            )

            for connection in direct_connections:

                if (
                    connection.get(
                        "relationship"
                    )
                    != relationship_type
                ):
                    continue

                traversal_direction = (
                    connection.get(
                        "traversal_direction"
                    )
                )

                cypher_direction = (
                    self._convert_traversal_direction(
                        traversal_direction
                    )
                )

                candidates.append({
                    "candidate_type":
                        "DIRECTION_ONLY",

                    "relationship":
                        relationship_type,

                    "start_label":
                        start_label,

                    "end_label":
                        end_label,

                    "stored_start":
                        connection.get(
                            "stored_start"
                        ),

                    "stored_end":
                        connection.get(
                            "stored_end"
                        ),

                    "traversal_start":
                        connection.get(
                            "traversal_start",
                            start_label
                        ),

                    "traversal_end":
                        connection.get(
                            "traversal_end",
                            end_label
                        ),

                    "traversal_direction":
                        traversal_direction,

                    "cypher_direction":
                        cypher_direction,

                    "query_direction":
                        query_direction,

                    "relationship_changed":
                        False,

                    "direction_changed":
                        self._direction_changed(
                            query_direction,
                            cypher_direction
                        ),

                    "length":
                        1,

                    "text":
                        self._direct_candidate_to_text(
                            start_label=start_label,
                            relationship_type=
                                relationship_type,
                            end_label=end_label,
                            traversal_direction=
                                traversal_direction
                        )
                })

        return self._remove_duplicate_candidates(
            candidates
        )

    # ==========================================================
    # Multi-hop path candidates
    # ==========================================================

    def _retrieve_multi_hop_candidates(
        self,
        start_label: str,
        end_label: str,
        incorrect_relationship: Optional[str]
    ) -> list[dict[str, Any]]:
        """
        Retrieve bounded schema-valid multi-hop candidates.

        Unlike the previous implementation, path length is NOT
        used here to decide which candidate is semantically best.
        """

        paths = self._find_schema_paths(
            start_label,
            end_label
        )

        if not paths:
            return []

        candidates = []

        for path in paths:

            if isinstance(path, list):

                raw_steps = path
                path_text = None
                provided_labels = None
                provided_relationships = None

            elif isinstance(path, dict):

                raw_steps = path.get(
                    "steps",
                    []
                )

                path_text = path.get(
                    "text"
                )

                provided_labels = path.get(
                    "labels"
                )

                provided_relationships = (
                    path.get(
                        "relationships"
                    )
                )

            else:
                continue

            if not raw_steps:
                continue

            length = len(raw_steps)

            # Direct candidates are represented separately.
            if length <= 1:
                continue

            # Respect configured upper bound.
            if length > self.max_path_length:
                continue

            normalized_steps = []
            valid_path = True

            for step_index, step in enumerate(
                raw_steps
            ):

                if not isinstance(step, dict):
                    valid_path = False
                    break

                relationship_type = (
                    step.get(
                        "relationship"
                    )
                )

                traversal_start = (
                    step.get(
                        "traversal_start"
                    )
                )

                traversal_end = (
                    step.get(
                        "traversal_end"
                    )
                )

                traversal_direction = (
                    step.get(
                        "traversal_direction",
                        "FORWARD"
                    )
                )

                if (
                    not relationship_type
                    or not traversal_start
                    or not traversal_end
                ):
                    valid_path = False
                    break

                normalized_steps.append({
                    "step_index":
                        step_index,

                    "relationship":
                        relationship_type,

                    "stored_start":
                        step.get(
                            "stored_start"
                        ),

                    "stored_end":
                        step.get(
                            "stored_end"
                        ),

                    "traversal_start":
                        traversal_start,

                    "traversal_end":
                        traversal_end,

                    "traversal_direction":
                        traversal_direction,

                    "cypher_direction":
                        self._convert_traversal_direction(
                            traversal_direction
                        )
                })

            if not valid_path:
                continue

            relationships = (
                provided_relationships
                if provided_relationships
                is not None
                else [
                    step["relationship"]
                    for step in normalized_steps
                ]
            )

            labels = (
                provided_labels
                if provided_labels
                is not None
                else self._labels_from_steps(
                    start_label,
                    normalized_steps
                )
            )

            # --------------------------------------------------
            # Candidate must preserve required endpoints.
            # --------------------------------------------------

            if (
                not labels
                or labels[0] != start_label
                or labels[-1] != end_label
            ):
                continue

            candidates.append({
                "candidate_type":
                    "MULTI_HOP",

                "start_label":
                    start_label,

                "end_label":
                    end_label,

                "incorrect_relationship":
                    incorrect_relationship,

                "length":
                    length,

                "labels":
                    labels,

                "relationships":
                    relationships,

                "steps":
                    normalized_steps,

                "intermediate_labels":
                    (
                        labels[1:-1]
                        if len(labels) > 2
                        else []
                    ),

                "contains_original_relationship":
                    (
                        incorrect_relationship
                        in relationships
                    )
                    if incorrect_relationship
                    else False,

                "text":
                    (
                        path_text
                        or self._path_candidate_to_text(
                            labels=labels,
                            steps=normalized_steps
                        )
                    )
            })

        candidates = (
            self._remove_duplicate_candidates(
                candidates
            )
        )

        # ------------------------------------------------------
        # Do NOT rank by path length here.
        # Ranking belongs to PathCandidateRanker.
        #
        # Only deterministic ordering is applied.
        # ------------------------------------------------------

        candidates.sort(
            key=lambda candidate:
                candidate.get(
                    "text",
                    ""
                )
        )

        return candidates

    # ==========================================================
    # Schema path search
    # ==========================================================

    def _find_schema_paths(
        self,
        start_label: str,
        end_label: str
    ) -> list[Any]:
        """
        Attempt to retrieve bounded schema paths.

        Preferred SchemaGraph API:
            find_paths(...)
            find_all_paths(...)
            find_schema_paths(...)

        These methods should return paths up to max_path_length,
        rather than shortest paths only.

        find_shortest_paths() is retained as a backward-compatible
        fallback.
        """

        path_methods = [
            "find_paths",
            "find_all_paths",
            "find_schema_paths"
        ]

        # Retrieve a slightly larger pool so the Ranker, rather
        # than the Retriever, performs candidate selection.
        search_pool_size = (
            max(
                self.max_candidates * 3,
                self.max_candidates
            )
        )

        for method_name in path_methods:

            method = getattr(
                self.graph,
                method_name,
                None
            )

            if not callable(method):
                continue

            paths = self._call_path_method(
                method=method,
                start_label=start_label,
                end_label=end_label,
                max_paths=search_pool_size
            )

            if paths is not None:
                return paths

        # ------------------------------------------------------
        # Backward-compatible fallback.
        #
        # NOTE:
        # This may return only shortest paths. If SchemaGraph
        # exposes only this method, longer alternatives may still
        # not be available to the Ranker.
        # ------------------------------------------------------

        shortest_method = getattr(
            self.graph,
            "find_shortest_paths",
            None
        )

        if callable(shortest_method):

            paths = self._call_path_method(
                method=shortest_method,
                start_label=start_label,
                end_label=end_label,
                max_paths=search_pool_size
            )

            if paths is not None:
                return paths

        return []

    def _call_path_method(
        self,
        method: Any,
        start_label: str,
        end_label: str,
        max_paths: int
    ) -> Optional[list[Any]]:
        """
        Support common SchemaGraph path-search signatures.
        """

        call_variants = [

            lambda: method(
                start_label,
                end_label,
                max_depth=self.max_path_length,
                max_paths=max_paths
            ),

            lambda: method(
                start_label,
                end_label,
                max_path_length=self.max_path_length,
                max_candidates=max_paths
            ),

            lambda: method(
                start_label,
                end_label,
                self.max_path_length,
                max_paths
            ),

            lambda: method(
                start_label,
                end_label,
                max_depth=self.max_path_length
            )
        ]

        for call in call_variants:

            try:
                result = call()

                if result is None:
                    continue

                if isinstance(result, list):
                    return result

            except TypeError:
                continue

        return None

    # ==========================================================
    # Result construction
    # ==========================================================

    def _build_result(
        self,
        repair_request: dict[str, Any],
        repair_type: str,
        candidates: list[dict[str, Any]],
        reason: str
    ) -> dict[str, Any]:

        return {
            "relationship_index":
                repair_request.get(
                    "relationship_index"
                ),

            "matched":
                repair_request.get(
                    "matched",
                    False
                ),

            "start_variable":
                repair_request.get(
                    "start_variable"
                ),

            "start_label":
                repair_request.get(
                    "start_label"
                ),

            "incorrect_relationship":
                repair_request.get(
                    "incorrect_relationship"
                ),

            "end_variable":
                repair_request.get(
                    "end_variable"
                ),

            "end_label":
                repair_request.get(
                    "end_label"
                ),

            "query_direction":
                repair_request.get(
                    "direction",
                    "OUTGOING"
                ),

            "error_codes":
                list(
                    repair_request.get(
                        "error_codes",
                        []
                    )
                ),

            "repair_type":
                repair_type,

            "candidate_count":
                len(candidates),

            "candidates":
                candidates,

            "reason":
                reason,

            "original_relationship":
                repair_request.get(
                    "original_relationship"
                ),

            "original_errors":
                repair_request.get(
                    "original_errors",
                    []
                )
        }

    # ==========================================================
    # Helper methods
    # ==========================================================

    def _convert_traversal_direction(
        self,
        traversal_direction: Optional[str]
    ) -> str:

        if traversal_direction == "REVERSE":
            return "INCOMING"

        if traversal_direction == "UNDIRECTED":
            return "UNDIRECTED"

        return "OUTGOING"

    def _direction_changed(
        self,
        query_direction: Optional[str],
        candidate_direction: Optional[str]
    ) -> bool:

        normalized_query = (
            query_direction
            or "OUTGOING"
        )

        normalized_candidate = (
            candidate_direction
            or "OUTGOING"
        )

        if normalized_query == "UNDIRECTED":
            return False

        return (
            normalized_query
            != normalized_candidate
        )

    def _determine_traversal_direction(
        self,
        start_label: str,
        end_label: str,
        stored_start: str,
        stored_end: str
    ) -> Optional[str]:

        if (
            start_label == stored_start
            and end_label == stored_end
        ):
            return "FORWARD"

        if (
            start_label == stored_end
            and end_label == stored_start
        ):
            return "REVERSE"

        return None

    def _direct_candidate_to_text(
        self,
        start_label: str,
        relationship_type: str,
        end_label: str,
        traversal_direction: str
    ) -> str:

        if traversal_direction == "REVERSE":

            return (
                f"({start_label})"
                f"<-[:{relationship_type}]-"
                f"({end_label})"
            )

        if traversal_direction == "UNDIRECTED":

            return (
                f"({start_label})"
                f"-[:{relationship_type}]-"
                f"({end_label})"
            )

        return (
            f"({start_label})"
            f"-[:{relationship_type}]->"
            f"({end_label})"
        )

    def _path_candidate_to_text(
        self,
        labels: list[str],
        steps: list[dict[str, Any]]
    ) -> str:

        if not labels:
            return ""

        text = f"({labels[0]})"

        for index, step in enumerate(steps):

            relationship_type = (
                step.get(
                    "relationship",
                    ""
                )
            )

            traversal_direction = (
                step.get(
                    "traversal_direction",
                    "FORWARD"
                )
            )

            next_label = (
                labels[index + 1]
                if index + 1 < len(labels)
                else step.get(
                    "traversal_end",
                    ""
                )
            )

            if traversal_direction == "REVERSE":

                text += (
                    f"<-[:{relationship_type}]-"
                    f"({next_label})"
                )

            elif traversal_direction == "UNDIRECTED":

                text += (
                    f"-[:{relationship_type}]-"
                    f"({next_label})"
                )

            else:

                text += (
                    f"-[:{relationship_type}]->"
                    f"({next_label})"
                )

        return text

    def _labels_from_steps(
        self,
        start_label: str,
        steps: list[dict[str, Any]]
    ) -> list[str]:

        labels = [start_label]

        for step in steps:

            next_label = step.get(
                "traversal_end"
            )

            if next_label:
                labels.append(
                    next_label
                )

        return labels

    def _remove_duplicate_candidates(
        self,
        candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:

        unique_candidates = []
        seen = set()

        for candidate in candidates:

            candidate_type = (
                candidate.get(
                    "candidate_type"
                )
            )

            if candidate_type in {
                "DIRECT",
                "DIRECTION_ONLY"
            }:

                key = (
                    candidate_type,
                    candidate.get(
                        "relationship"
                    ),
                    candidate.get(
                        "stored_start"
                    ),
                    candidate.get(
                        "stored_end"
                    ),
                    candidate.get(
                        "traversal_direction"
                    )
                )

            else:

                key = (
                    candidate_type,

                    tuple(
                        candidate.get(
                            "labels",
                            []
                        )
                    ),

                    tuple(
                        candidate.get(
                            "relationships",
                            []
                        )
                    ),

                    tuple(
                        step.get(
                            "traversal_direction"
                        )
                        for step in candidate.get(
                            "steps",
                            []
                        )
                    )
                )

            if key in seen:
                continue

            seen.add(key)

            unique_candidates.append(
                candidate
            )

        return unique_candidates