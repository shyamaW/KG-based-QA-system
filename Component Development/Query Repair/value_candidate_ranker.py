from typing import Any


class ValueCandidateRanker:
    """
    Ranks schema-valid property-value candidates using a
    lexical-first, semantic-fallback strategy.

    Strategy
    --------
    1. If only one candidate exists -> select directly.
    2. If multiple candidates exist -> inspect lexical scores.
    3. If the strongest lexical score >= threshold:
           rank using lexical similarity.
    4. Otherwise:
           rank using semantic similarity.
    5. The inactive score is used only as a tie-breaker.
    """

    def __init__(
        self,
        lexical_threshold: float = 0.65,
    ):
        self.lexical_threshold = (
            lexical_threshold
        )


    # ==========================================================
    # RANK
    # ==========================================================

    def rank(
        self,
        repair_request: dict[str, Any],
        candidates: list[dict[str, Any]],
        parsed_query: Any = None,
        repair_history: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:

        self._validate_inputs(
            repair_request,
            candidates
        )

        if not candidates:
            return []

        prepared_candidates = []

        # ======================================================
        # 1. Prepare scores
        # ======================================================

        for candidate in candidates:

            item = dict(candidate)

            lexical_score = self._to_float(
                candidate.get(
                    "lexical_score"
                )
            )

            semantic_score = self._to_float(
                candidate.get(
                    "semantic_score"
                )
            )

            item["lexical_similarity"] = (
                lexical_score
            )

            item["semantic_similarity"] = (
                semantic_score
            )

            prepared_candidates.append(
                item
            )

        # ======================================================
        # 2. SINGLE CANDIDATE
        # ======================================================

        if len(prepared_candidates) == 1:

            candidate = (
                prepared_candidates[0]
            )

            candidate[
                "ranking_method"
            ] = "SINGLE_CANDIDATE"

            # Score only for reporting.
            candidate["score"] = round(
                max(
                    candidate[
                        "lexical_similarity"
                    ],
                    candidate[
                        "semantic_similarity"
                    ]
                ) * 100,
                6
            )

            candidate["rank"] = 1

            candidate["selected"] = True

            candidate[
                "selection_reason"
            ] = (
                "Only one candidate was returned by "
                "ValueCandidateRetriever, so it was "
                "selected directly."
            )

            return [
                candidate
            ]

        # ======================================================
        # 3. Find strongest lexical evidence
        # ======================================================

        max_lexical = max(
            candidate[
                "lexical_similarity"
            ]
            for candidate
            in prepared_candidates
        )

        # ======================================================
        # 4. Determine ranking method
        # ======================================================

        if (
            max_lexical
            >= self.lexical_threshold
        ):

            ranking_method = "LEXICAL"

            prepared_candidates.sort(
                key=self._lexical_sort_key
            )

        else:

            ranking_method = "SEMANTIC"

            prepared_candidates.sort(
                key=self._semantic_sort_key
            )

        # ======================================================
        # 5. Add final rank
        # ======================================================

        for index, candidate in enumerate(
            prepared_candidates,
            start=1
        ):

            candidate[
                "ranking_method"
            ] = ranking_method

            if ranking_method == "LEXICAL":

                active_similarity = (
                    candidate[
                        "lexical_similarity"
                    ]
                )

            else:

                active_similarity = (
                    candidate[
                        "semantic_similarity"
                    ]
                )

            candidate["score"] = round(
                active_similarity * 100,
                6
            )

            candidate["rank"] = index

            candidate[
                "selected"
            ] = (
                index == 1
            )

            if ranking_method == "LEXICAL":

                candidate[
                    "selection_reason"
                ] = (
                    "Lexical ranking was used because "
                    f"the maximum lexical similarity "
                    f"({max_lexical:.4f}) met the "
                    f"threshold "
                    f"({self.lexical_threshold:.4f})."
                )

            else:

                candidate[
                    "selection_reason"
                ] = (
                    "Semantic ranking was used because "
                    f"the maximum lexical similarity "
                    f"({max_lexical:.4f}) was below "
                    f"the threshold "
                    f"({self.lexical_threshold:.4f})."
                )

        return prepared_candidates


    # ==========================================================
    # BEST
    # ==========================================================

    def rank_best(
        self,
        repair_request: dict[str, Any],
        candidates: list[dict[str, Any]],
        parsed_query: Any = None,
        repair_history: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:

        ranked = self.rank(
            repair_request=repair_request,
            candidates=candidates,
            parsed_query=parsed_query,
            repair_history=repair_history,
        )

        if not ranked:
            return None

        return ranked[0]


    # ==========================================================
    # LEXICAL SORT
    # ==========================================================

    def _lexical_sort_key(
        self,
        candidate: dict[str, Any]
    ) -> tuple:

        return (
            -candidate.get(
                "lexical_similarity",
                0.0
            ),

            # Semantic only breaks lexical ties
            -candidate.get(
                "semantic_similarity",
                0.0
            ),

            self._normalize(
                candidate.get(
                    "candidate_value"
                )
                or candidate.get(
                    "candidate"
                )
            )
        )


    # ==========================================================
    # SEMANTIC SORT
    # ==========================================================

    def _semantic_sort_key(
        self,
        candidate: dict[str, Any]
    ) -> tuple:

        return (
            -candidate.get(
                "semantic_similarity",
                0.0
            ),

            # Lexical only breaks semantic ties
            -candidate.get(
                "lexical_similarity",
                0.0
            ),

            self._normalize(
                candidate.get(
                    "candidate_value"
                )
                or candidate.get(
                    "candidate"
                )
            )
        )


    # ==========================================================
    # VALIDATION
    # ==========================================================

    def _validate_inputs(
        self,
        repair_request,
        candidates
    ):

        if not isinstance(
            repair_request,
            dict
        ):
            raise TypeError(
                "repair_request must be a dictionary."
            )

        if not isinstance(
            candidates,
            list
        ):
            raise TypeError(
                "candidates must be a list."
            )


    # ==========================================================
    # HELPERS
    # ==========================================================

    def _normalize(
        self,
        value
    ):

        if value is None:
            return ""

        return str(
            value
        ).strip().lower()


    def _to_float(
        self,
        value
    ):

        try:
            return float(value)

        except (
            TypeError,
            ValueError
        ):
            return 0.0