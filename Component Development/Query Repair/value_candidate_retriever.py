from typing import Any


class ValueCandidateRetriever:
    """
    Retrieves property-value repair candidates from validator suggestions.

    Preferred input:
        ranked_suggestions
            - contains lexical_score
            - semantic_score
            - hybrid_score
            - sequence_score
            - token_score
            - substring_score
            - prefix_score
            - matched_by

    Backward-compatible fallback:
        suggestions
            - plain list of candidate values

    The retriever does NOT recalculate similarity.
    It only preserves validator evidence for the ranker.
    """

    def retrieve(
        self,
        repair_request: dict[str, Any],
        parsed_query: Any = None,
        repair_history: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:

        self._validate_inputs(repair_request)

        # ======================================================
        # 1. Get detailed ranked suggestions
        # ======================================================

        ranked_suggestions = repair_request.get(
            "ranked_suggestions",
            []
        )

        # ------------------------------------------------------
        # Robust fallback:
        # sometimes ranked_suggestions may still be inside details
        # ------------------------------------------------------

        if not ranked_suggestions:

            details = repair_request.get(
                "details",
                {}
            )

            if isinstance(details, dict):

                ranked_suggestions = details.get(
                    "ranked_suggestions",
                    []
                )

        # ======================================================
        # 2. Get simple suggestions
        # ======================================================

        suggestions = repair_request.get(
            "suggestions",
            []
        )

        if not suggestions:

            details = repair_request.get(
                "details",
                {}
            )

            if isinstance(details, dict):

                suggestions = details.get(
                    "suggestions",
                    []
                )

        # ======================================================
        # 3. Prepare candidates
        # ======================================================

        candidates = []
        seen_values = set()

        # ======================================================
        # CASE A:
        # Detailed validator suggestions are available
        # ======================================================

        if (
            isinstance(ranked_suggestions, list)
            and ranked_suggestions
        ):

            for suggestion_index, suggestion in enumerate(
                ranked_suggestions
            ):

                if not isinstance(
                    suggestion,
                    dict
                ):
                    continue

                candidate_value = suggestion.get(
                    "value"
                )

                normalized_candidate = self._normalize(
                    candidate_value
                )

                if not normalized_candidate:
                    continue

                if normalized_candidate in seen_values:
                    continue

                seen_values.add(
                    normalized_candidate
                )

                previous_mapping_match = (
                    self._find_previous_mapping(
                        invalid_value=repair_request.get(
                            "invalid_value"
                        ),
                        candidate_value=candidate_value,
                        label=repair_request.get(
                            "label"
                        ),
                        property_name=repair_request.get(
                            "property"
                        ),
                        repair_history=repair_history or [],
                    )
                )

                candidates.append(
                    {
                        # --------------------------------------
                        # Candidate identity
                        # --------------------------------------

                        "candidate":
                            candidate_value,

                        "candidate_value":
                            candidate_value,

                        "candidate_type":
                            "property_value",

                        # --------------------------------------
                        # Repair context
                        # --------------------------------------

                        "invalid_value":
                            repair_request.get(
                                "invalid_value"
                            ),

                        "variable":
                            repair_request.get(
                                "variable"
                            ),

                        "label":
                            repair_request.get(
                                "label"
                            ),

                        "property":
                            repair_request.get(
                                "property"
                            ),

                        "location":
                            repair_request.get(
                                "location"
                            ),

                        # --------------------------------------
                        # Original validator order
                        # --------------------------------------

                        "suggestion_index":
                            suggestion_index,

                        "suggestion_rank":
                            suggestion_index + 1,

                        # --------------------------------------
                        # MAIN SCORES FOR RANKER
                        # --------------------------------------

                        "lexical_score":
                            self._to_float(
                                suggestion.get(
                                    "lexical_score"
                                )
                            ),

                        "semantic_score":
                            self._to_float(
                                suggestion.get(
                                    "semantic_score"
                                )
                            ),

                        # --------------------------------------
                        # Detailed lexical evidence
                        # --------------------------------------

                        "hybrid_score":
                            self._to_float(
                                suggestion.get(
                                    "hybrid_score"
                                )
                            ),

                        "sequence_score":
                            self._to_float(
                                suggestion.get(
                                    "sequence_score"
                                )
                            ),

                        "token_score":
                            self._to_float(
                                suggestion.get(
                                    "token_score"
                                )
                            ),

                        "substring_score":
                            self._to_float(
                                suggestion.get(
                                    "substring_score"
                                )
                            ),

                        "prefix_score":
                            self._to_float(
                                suggestion.get(
                                    "prefix_score"
                                )
                            ),

                        # --------------------------------------
                        # Why candidate was retrieved
                        # --------------------------------------

                        "matched_by":
                            suggestion.get(
                                "matched_by",
                                []
                            ),

                        # --------------------------------------
                        # Repair history evidence
                        # --------------------------------------

                        "previous_mapping_match":
                            previous_mapping_match,

                        # --------------------------------------
                        # Provenance
                        # --------------------------------------

                        "source":
                            "validator_ranked_suggestion",
                    }
                )

            return candidates

        # ======================================================
        # CASE B:
        # Fallback to old simple suggestion list
        # ======================================================

        if not isinstance(
            suggestions,
            list
        ):
            suggestions = []

        for suggestion_index, suggestion in enumerate(
            suggestions
        ):

            normalized_suggestion = self._normalize(
                suggestion
            )

            if not normalized_suggestion:
                continue

            if normalized_suggestion in seen_values:
                continue

            seen_values.add(
                normalized_suggestion
            )

            previous_mapping_match = (
                self._find_previous_mapping(
                    invalid_value=repair_request.get(
                        "invalid_value"
                    ),
                    candidate_value=suggestion,
                    label=repair_request.get(
                        "label"
                    ),
                    property_name=repair_request.get(
                        "property"
                    ),
                    repair_history=repair_history or [],
                )
            )

            candidates.append(
                {
                    "candidate":
                        suggestion,

                    "candidate_value":
                        suggestion,

                    "candidate_type":
                        "property_value",

                    "invalid_value":
                        repair_request.get(
                            "invalid_value"
                        ),

                    "variable":
                        repair_request.get(
                            "variable"
                        ),

                    "label":
                        repair_request.get(
                            "label"
                        ),

                    "property":
                        repair_request.get(
                            "property"
                        ),

                    "location":
                        repair_request.get(
                            "location"
                        ),

                    "suggestion_index":
                        suggestion_index,

                    "suggestion_rank":
                        suggestion_index + 1,

                    # --------------------------------------
                    # No detailed validator evidence exists
                    # --------------------------------------

                    "lexical_score":
                        0.0,

                    "semantic_score":
                        0.0,

                    "hybrid_score":
                        0.0,

                    "sequence_score":
                        0.0,

                    "token_score":
                        0.0,

                    "substring_score":
                        0.0,

                    "prefix_score":
                        0.0,

                    "matched_by":
                        [],

                    "previous_mapping_match":
                        previous_mapping_match,

                    "source":
                        "validator_suggestion_fallback",
                }
            )

        return candidates


    # ==========================================================
    # PREVIOUS MAPPING
    # ==========================================================

    def _find_previous_mapping(
        self,
        invalid_value: Any,
        candidate_value: Any,
        label: Any,
        property_name: Any,
        repair_history: list[dict[str, Any]],
    ) -> bool:

        normalized_invalid = self._normalize(
            invalid_value
        )

        normalized_candidate = self._normalize(
            candidate_value
        )

        normalized_label = self._normalize(
            label
        )

        normalized_property = self._normalize(
            property_name
        )

        for repair in repair_history:

            if (
                repair.get("repair_stage")
                != "property_value"
            ):
                continue

            history_invalid = self._normalize(
                repair.get(
                    "invalid_value"
                )
                or repair.get(
                    "original_value"
                )
            )

            history_candidate = self._normalize(
                repair.get(
                    "candidate_value"
                )
                or repair.get(
                    "repaired_value"
                )
            )

            history_label = self._normalize(
                repair.get(
                    "label"
                )
            )

            history_property = self._normalize(
                repair.get(
                    "property"
                )
            )

            if (
                history_invalid
                == normalized_invalid
                and
                history_candidate
                == normalized_candidate
                and
                history_label
                == normalized_label
                and
                history_property
                == normalized_property
            ):
                return True

        return False


    # ==========================================================
    # VALIDATION
    # ==========================================================

    def _validate_inputs(
        self,
        repair_request: dict[str, Any],
    ) -> None:

        if not isinstance(
            repair_request,
            dict
        ):

            raise TypeError(
                "repair_request must be a dictionary."
            )

        if (
            repair_request.get(
                "repair_stage"
            )
            != "property_value"
        ):

            raise ValueError(
                "The repair request does not belong to the "
                "property-value repair stage."
            )


    # ==========================================================
    # NORMALIZATION
    # ==========================================================

    def _normalize(
        self,
        value: Any
    ) -> str:

        if value is None:
            return ""

        return str(
            value
        ).strip().lower()


    # ==========================================================
    # SAFE FLOAT
    # ==========================================================

    def _to_float(
        self,
        value: Any
    ) -> float:

        try:
            return float(value)

        except (
            TypeError,
            ValueError
        ):
            return 0.0