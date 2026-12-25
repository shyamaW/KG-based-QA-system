from difflib import SequenceMatcher
from typing import Any, Optional


class ReturnCandidateRanker:
    """
    Ranks deterministic repair candidates for RETURN-clause errors.

    The ranker supports all repair types produced by
    ReturnErrorInterpreter:

        - return_variable
        - return_property_variable
        - return_property
        - return_function
        - return_expression
        - duplicate_return_item

    This class does not retrieve candidates and does not modify
    the Cypher query.
    """

    # ==========================================================
    # Scoring constants
    # ==========================================================

    MAX_SIMILARITY_SCORE = 60.0

    NORMALIZED_EXACT_BONUS = 25.0
    PREFIX_MATCH_BONUS = 10.0
    CONTAINMENT_BONUS = 5.0

    PREVIOUS_MAPPING_BONUS = 40.0
    PROPERTY_SUPPORTED_BONUS = 30.0
    LABEL_CONTEXT_BONUS = 20.0
    ARGUMENT_COMPATIBILITY_BONUS = 25.0
    CURRENT_QUERY_VARIABLE_BONUS = 10.0

    INCOMPATIBLE_ARGUMENT_PENALTY = 40.0
    GENERATED_VARIABLE_PENALTY = 3.0

    DUPLICATE_REMOVAL_SCORE = 100.0

    # ==========================================================
    # Constructor
    # ==========================================================

    def __init__(
        self,
        minimum_score: float = 0.0,
    ):
        """
        Initialize the candidate ranker.

        Args:
            minimum_score:
                Candidates scoring below this value are removed
                from the ranked result.
        """

        self.minimum_score = minimum_score

    # ==========================================================
    # Public methods
    # ==========================================================

    def rank(
        self,
        repair_request: dict[str, Any],
        candidates: list[dict[str, Any]],
        parsed_query: Optional[Any] = None,
        repair_history: Optional[list[dict[str, Any]]] = None,
    ) -> list[dict[str, Any]]:
        """
        Rank candidates for one RETURN-clause repair request.

        Args:
            repair_request:
                Structured repair request produced by
                ReturnErrorInterpreter.

            candidates:
                Candidates produced by ReturnCandidateRetriever.

            parsed_query:
                Optional current ParsedQuery.

            repair_history:
                Optional previous repair records.

        Returns:
            Candidates ordered from highest to lowest score.

            Each returned candidate contains:

                - score
                - score_breakdown
                - rank
        """

        self._validate_inputs(
            repair_request=repair_request,
            candidates=candidates,
        )

        repair_type = repair_request.get("repair_type")

        ranked_candidates: list[dict[str, Any]] = []

        for candidate in candidates:

            if not isinstance(candidate, dict):
                continue

            scored_candidate = self._score_candidate(
                repair_type=repair_type,
                repair_request=repair_request,
                candidate=candidate,
                parsed_query=parsed_query,
                repair_history=repair_history,
            )

            if scored_candidate["score"] < self.minimum_score:
                continue

            ranked_candidates.append(scored_candidate)

        ranked_candidates.sort(
            key=self._candidate_sort_key
        )

        for index, candidate in enumerate(
            ranked_candidates,
            start=1,
        ):
            candidate["rank"] = index

        return ranked_candidates

    def rank_best(
        self,
        repair_request: dict[str, Any],
        candidates: list[dict[str, Any]],
        parsed_query: Optional[Any] = None,
        repair_history: Optional[list[dict[str, Any]]] = None,
    ) -> Optional[dict[str, Any]]:
        """
        Return only the highest-ranked candidate.

        Args:
            repair_request:
                Structured RETURN repair request.

            candidates:
                Candidate list from the retriever.

            parsed_query:
                Optional current ParsedQuery.

            repair_history:
                Optional previous repair records.

        Returns:
            Best candidate or None when no candidate is available.
        """

        ranked_candidates = self.rank(
            repair_request=repair_request,
            candidates=candidates,
            parsed_query=parsed_query,
            repair_history=repair_history,
        )

        if not ranked_candidates:
            return None

        return ranked_candidates[0]

    # ==========================================================
    # Candidate dispatch
    # ==========================================================

    def _score_candidate(
        self,
        repair_type: Optional[str],
        repair_request: dict[str, Any],
        candidate: dict[str, Any],
        parsed_query: Optional[Any],
        repair_history: Optional[list[dict[str, Any]]],
    ) -> dict[str, Any]:
        """
        Dispatch candidate scoring according to repair type.
        """

        if repair_type == "return_variable":
            return self._score_variable_candidate(
                repair_request=repair_request,
                candidate=candidate,
                parsed_query=parsed_query,
                repair_history=repair_history,
            )

        if repair_type == "return_property_variable":
            return self._score_property_variable_candidate(
                repair_request=repair_request,
                candidate=candidate,
                parsed_query=parsed_query,
                repair_history=repair_history,
            )

        if repair_type == "return_property":
            return self._score_property_candidate(
                repair_request=repair_request,
                candidate=candidate,
            )

        if repair_type == "return_function":
            return self._score_function_candidate(
                repair_request=repair_request,
                candidate=candidate,
            )

        if repair_type == "return_expression":
            return self._score_expression_candidate(
                repair_request=repair_request,
                candidate=candidate,
                parsed_query=parsed_query,
                repair_history=repair_history,
            )

        if repair_type == "duplicate_return_item":
            return self._score_duplicate_candidate(
                repair_request=repair_request,
                candidate=candidate,
            )

        return self._create_scored_candidate(
            candidate=candidate,
            score_breakdown={
                "unsupported_repair_type": 0.0,
            },
        )

    # ==========================================================
    # Variable candidate scoring
    # ==========================================================

    def _score_variable_candidate(
        self,
        repair_request: dict[str, Any],
        candidate: dict[str, Any],
        parsed_query: Optional[Any],
        repair_history: Optional[list[dict[str, Any]]],
    ) -> dict[str, Any]:
        """
        Score a replacement for an undefined RETURN variable.

        Ranking factors:
            - lexical similarity
            - normalized exact match
            - prefix match
            - containment match
            - previous repair mapping
            - presence in current ParsedQuery
            - generated repair-variable penalty
        """

        invalid_variable = self._to_text(
            repair_request.get("variable")
            or repair_request.get("invalid_value")
        )

        candidate_variable = self._to_text(
            candidate.get("candidate_variable")
            or candidate.get("candidate")
        )

        breakdown = self._score_lexical_match(
            invalid_value=invalid_variable,
            candidate_value=candidate_variable,
        )

        if self._is_previous_mapping_match(
            repair_request=repair_request,
            candidate=candidate,
            repair_history=repair_history,
        ):
            breakdown["previous_mapping_bonus"] = (
                self.PREVIOUS_MAPPING_BONUS
            )

        if self._is_current_query_variable(
            variable=candidate_variable,
            parsed_query=parsed_query,
        ):
            breakdown["current_query_variable_bonus"] = (
                self.CURRENT_QUERY_VARIABLE_BONUS
            )

        if self._is_generated_variable(candidate_variable):
            breakdown["generated_variable_penalty"] = (
                -self.GENERATED_VARIABLE_PENALTY
            )

        return self._create_scored_candidate(
            candidate=candidate,
            score_breakdown=breakdown,
        )

    # ==========================================================
    # Property-variable candidate scoring
    # ==========================================================

    def _score_property_variable_candidate(
        self,
        repair_request: dict[str, Any],
        candidate: dict[str, Any],
        parsed_query: Optional[Any],
        repair_history: Optional[list[dict[str, Any]]],
    ) -> dict[str, Any]:
        """
        Score a variable replacement inside a RETURN property.

        Example:
            RETURN x.name

        Candidate variables supporting property 'name' receive a
        strong compatibility bonus.
        """

        invalid_variable = self._to_text(
            repair_request.get("variable")
            or repair_request.get("invalid_value")
        )

        candidate_variable = self._to_text(
            candidate.get("candidate_variable")
            or candidate.get("candidate")
        )

        breakdown = self._score_lexical_match(
            invalid_value=invalid_variable,
            candidate_value=candidate_variable,
        )

        if candidate.get("property_supported") is True:
            breakdown["property_supported_bonus"] = (
                self.PROPERTY_SUPPORTED_BONUS
            )

        if self._is_previous_mapping_match(
            repair_request=repair_request,
            candidate=candidate,
            repair_history=repair_history,
        ):
            breakdown["previous_mapping_bonus"] = (
                self.PREVIOUS_MAPPING_BONUS
            )

        if self._is_current_query_variable(
            variable=candidate_variable,
            parsed_query=parsed_query,
        ):
            breakdown["current_query_variable_bonus"] = (
                self.CURRENT_QUERY_VARIABLE_BONUS
            )

        expected_label = repair_request.get("label")
        candidate_label = candidate.get("label")

        if (
            expected_label
            and candidate_label
            and self._normalize(expected_label)
            == self._normalize(candidate_label)
        ):
            breakdown["label_context_bonus"] = (
                self.LABEL_CONTEXT_BONUS
            )

        if self._is_generated_variable(candidate_variable):
            breakdown["generated_variable_penalty"] = (
                -self.GENERATED_VARIABLE_PENALTY
            )

        return self._create_scored_candidate(
            candidate=candidate,
            score_breakdown=breakdown,
        )

    # ==========================================================
    # Property candidate scoring
    # ==========================================================

    def _score_property_candidate(
        self,
        repair_request: dict[str, Any],
        candidate: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Score a replacement for an invalid RETURN property.

        Example:
            name1 -> name
        """

        invalid_property = self._to_text(
            repair_request.get("property")
            or repair_request.get("invalid_value")
        )

        candidate_property = self._to_text(
            candidate.get("candidate_property")
            or candidate.get("candidate")
        )

        breakdown = self._score_lexical_match(
            invalid_value=invalid_property,
            candidate_value=candidate_property,
        )

        request_label = repair_request.get("label")
        candidate_label = candidate.get("label")

        if (
            request_label
            and candidate_label
            and self._normalize(request_label)
            == self._normalize(candidate_label)
        ):
            breakdown["label_context_bonus"] = (
                self.LABEL_CONTEXT_BONUS
            )

        request_variable = repair_request.get("variable")
        candidate_variable = candidate.get("candidate_variable")

        if (
            request_variable
            and candidate_variable
            and request_variable == candidate_variable
        ):
            breakdown["variable_context_bonus"] = 10.0

        return self._create_scored_candidate(
            candidate=candidate,
            score_breakdown=breakdown,
        )

    # ==========================================================
    # Function candidate scoring
    # ==========================================================

    def _score_function_candidate(
        self,
        repair_request: dict[str, Any],
        candidate: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Score a replacement for an unsupported RETURN function.

        Example:
            cout(c) -> count(c)

        Ranking factors:
            - function-name similarity
            - normalized equality
            - prefix and containment
            - function argument compatibility
        """

        invalid_function = self._to_text(
            repair_request.get("function")
            or repair_request.get("invalid_value")
        )

        candidate_function = self._to_text(
            candidate.get("candidate_function")
            or candidate.get("candidate")
        )

        breakdown = self._score_lexical_match(
            invalid_value=invalid_function,
            candidate_value=candidate_function,
        )

        argument_type = self._to_text(
            candidate.get("argument_type")
        ).lower()

        if self._is_function_compatible(
            function_name=candidate_function,
            argument_type=argument_type,
        ):
            breakdown["argument_compatibility_bonus"] = (
                self.ARGUMENT_COMPATIBILITY_BONUS
            )
        else:
            breakdown["argument_incompatibility_penalty"] = (
                -self.INCOMPATIBLE_ARGUMENT_PENALTY
            )

        return self._create_scored_candidate(
            candidate=candidate,
            score_breakdown=breakdown,
        )

    # ==========================================================
    # Expression candidate scoring
    # ==========================================================

    def _score_expression_candidate(
        self,
        repair_request: dict[str, Any],
        candidate: dict[str, Any],
        parsed_query: Optional[Any],
        repair_history: Optional[list[dict[str, Any]]],
    ) -> dict[str, Any]:
        """
        Score conservative replacements for invalid RETURN expressions.

        Simple current-query variables are preferred over complex or
        generated expressions.
        """

        invalid_expression = self._to_text(
            repair_request.get("expression")
            or repair_request.get("invalid_value")
        )

        candidate_expression = self._to_text(
            candidate.get("candidate_expression")
            or candidate.get("candidate_variable")
            or candidate.get("candidate")
        )

        breakdown = self._score_lexical_match(
            invalid_value=invalid_expression,
            candidate_value=candidate_expression,
        )

        if self._is_previous_mapping_match(
            repair_request=repair_request,
            candidate=candidate,
            repair_history=repair_history,
        ):
            breakdown["previous_mapping_bonus"] = (
                self.PREVIOUS_MAPPING_BONUS
            )

        if self._is_current_query_variable(
            variable=candidate_expression,
            parsed_query=parsed_query,
        ):
            breakdown["current_query_variable_bonus"] = (
                self.CURRENT_QUERY_VARIABLE_BONUS
            )

        candidate_type = candidate.get("candidate_type")

        if candidate_type == "expression":
            breakdown["safe_expression_bonus"] = 10.0

        if self._is_generated_variable(candidate_expression):
            breakdown["generated_variable_penalty"] = (
                -self.GENERATED_VARIABLE_PENALTY
            )

        return self._create_scored_candidate(
            candidate=candidate,
            score_breakdown=breakdown,
        )

    # ==========================================================
    # Duplicate candidate scoring
    # ==========================================================

    def _score_duplicate_candidate(
        self,
        repair_request: dict[str, Any],
        candidate: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Score duplicate-removal candidates.

        Duplicate removal is deterministic and therefore receives
        a fixed maximum score.
        """

        candidate_type = candidate.get("candidate_type")

        if candidate_type != "remove_duplicate":
            score = 0.0
        else:
            score = self.DUPLICATE_REMOVAL_SCORE

        return self._create_scored_candidate(
            candidate=candidate,
            score_breakdown={
                "duplicate_removal_score": score,
            },
        )

    # ==========================================================
    # Lexical scoring
    # ==========================================================

    def _score_lexical_match(
        self,
        invalid_value: str,
        candidate_value: str,
    ) -> dict[str, float]:
        """
        Calculate deterministic lexical matching scores.

        Ranking factors:
            - SequenceMatcher similarity
            - normalized exact match
            - prefix match
            - containment match
        """

        normalized_invalid = self._normalize(invalid_value)
        normalized_candidate = self._normalize(candidate_value)

        similarity = self._calculate_similarity(
            normalized_invalid,
            normalized_candidate,
        )

        breakdown: dict[str, float] = {
            "similarity_score": (
                similarity * self.MAX_SIMILARITY_SCORE
            )
        }

        if (
            normalized_invalid
            and normalized_candidate
            and normalized_invalid == normalized_candidate
        ):
            breakdown["normalized_exact_bonus"] = (
                self.NORMALIZED_EXACT_BONUS
            )

        if self._has_prefix_match(
            normalized_invalid,
            normalized_candidate,
        ):
            breakdown["prefix_match_bonus"] = (
                self.PREFIX_MATCH_BONUS
            )

        if self._has_containment_match(
            normalized_invalid,
            normalized_candidate,
        ):
            breakdown["containment_bonus"] = (
                self.CONTAINMENT_BONUS
            )

        return breakdown

    def _calculate_similarity(
        self,
        first_value: str,
        second_value: str,
    ) -> float:
        """
        Calculate SequenceMatcher similarity.
        """

        if not first_value or not second_value:
            return 0.0

        return SequenceMatcher(
            None,
            first_value,
            second_value,
        ).ratio()

    def _has_prefix_match(
        self,
        first_value: str,
        second_value: str,
    ) -> bool:
        """
        Check whether one normalized value starts with the other.
        """

        if not first_value or not second_value:
            return False

        return (
            first_value.startswith(second_value)
            or second_value.startswith(first_value)
        )

    def _has_containment_match(
        self,
        first_value: str,
        second_value: str,
    ) -> bool:
        """
        Check whether one normalized value contains the other.
        """

        if not first_value or not second_value:
            return False

        if first_value == second_value:
            return False

        return (
            first_value in second_value
            or second_value in first_value
        )

    # ==========================================================
    # Previous repair mappings
    # ==========================================================

    def _is_previous_mapping_match(
        self,
        repair_request: dict[str, Any],
        candidate: dict[str, Any],
        repair_history: Optional[list[dict[str, Any]]],
    ) -> bool:
        """
        Determine whether a candidate matches a previous repair.

        The candidate retriever may already mark this using
        previous_mapping_match. If not, repair history is inspected.
        """

        if candidate.get("previous_mapping_match") is True:
            return True

        if not repair_history:
            return False

        invalid_value = self._to_text(
            repair_request.get("invalid_value")
            or repair_request.get("variable")
            or repair_request.get("expression")
        )

        candidate_value = self._to_text(
            candidate.get("candidate")
            or candidate.get("candidate_variable")
            or candidate.get("candidate_expression")
        )

        for repair in reversed(repair_history):

            if not isinstance(repair, dict):
                continue

            original_value = self._to_text(
                repair.get("original_value")
                or repair.get("original")
                or repair.get("invalid_value")
            )

            replacement_value = self._to_text(
                repair.get("replacement_value")
                or repair.get("replacement")
                or repair.get("repaired_value")
                or repair.get("candidate")
            )

            if (
                original_value == invalid_value
                and replacement_value == candidate_value
            ):
                return True

        return False

    # ==========================================================
    # Function compatibility
    # ==========================================================

    def _is_function_compatible(
        self,
        function_name: str,
        argument_type: str,
    ) -> bool:
        """
        Check whether a function is structurally compatible
        with its argument.

        Node-variable arguments:
            - count
            - collect

        Property arguments:
            - count
            - collect
            - sum
            - avg
            - min
            - max

        Unknown arguments:
            - count
            - collect
        """

        normalized_function = self._normalize(function_name)

        if argument_type == "property":
            return normalized_function in {
                "count",
                "collect",
                "sum",
                "avg",
                "min",
                "max",
            }

        if argument_type == "variable":
            return normalized_function in {
                "count",
                "collect",
            }

        return normalized_function in {
            "count",
            "collect",
        }

    # ==========================================================
    # Parsed-query access
    # ==========================================================

    def _is_current_query_variable(
        self,
        variable: str,
        parsed_query: Optional[Any],
    ) -> bool:
        """
        Check whether a variable exists in the current ParsedQuery.
        """

        variables = self._get_variables(parsed_query)
        return variable in variables

    def _get_variables(
        self,
        parsed_query: Optional[Any],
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

        return variables

    # ==========================================================
    # Candidate output
    # ==========================================================

    def _create_scored_candidate(
        self,
        candidate: dict[str, Any],
        score_breakdown: dict[str, float],
    ) -> dict[str, Any]:
        """
        Create a candidate containing total score and breakdown.
        """

        total_score = sum(score_breakdown.values())

        scored_candidate = candidate.copy()

        scored_candidate["score"] = round(
            total_score,
            4,
        )

        scored_candidate["score_breakdown"] = {
            key: round(value, 4)
            for key, value in score_breakdown.items()
        }

        return scored_candidate

    def _candidate_sort_key(
        self,
        candidate: dict[str, Any],
    ) -> tuple[Any, ...]:
        """
        Build a deterministic candidate sort key.

        Sorting order:
            1. Total score descending
            2. Previous mapping match first
            3. Similarity score descending
            4. Candidate text alphabetically
            5. Candidate type alphabetically
        """

        score = float(candidate.get("score", 0.0))

        previous_mapping_match = bool(
            candidate.get("previous_mapping_match", False)
        )

        score_breakdown = candidate.get(
            "score_breakdown",
            {},
        )

        similarity_score = float(
            score_breakdown.get("similarity_score", 0.0)
        )

        candidate_value = self._get_candidate_sort_value(
            candidate
        )

        candidate_type = self._to_text(
            candidate.get("candidate_type")
        )

        return (
            -score,
            -int(previous_mapping_match),
            -similarity_score,
            candidate_value,
            candidate_type,
        )

    def _get_candidate_sort_value(
        self,
        candidate: dict[str, Any],
    ) -> str:
        """
        Extract a stable candidate value for tie-breaking.
        """

        value = (
            candidate.get("candidate")
            or candidate.get("candidate_variable")
            or candidate.get("candidate_property")
            or candidate.get("candidate_function")
            or candidate.get("candidate_expression")
            or ""
        )

        return self._normalize(value)

    # ==========================================================
    # Normalization
    # ==========================================================

    def _normalize(
        self,
        value: Any,
    ) -> str:
        """
        Normalize a value for deterministic lexical comparison.

        Normalization:
            - convert to string
            - trim whitespace
            - lowercase
            - retain only alphanumeric characters
        """

        text = self._to_text(value).strip().lower()

        return "".join(
            character
            for character in text
            if character.isalnum()
        )

    def _to_text(
        self,
        value: Any,
    ) -> str:
        """
        Safely convert a value to text.
        """

        if value is None:
            return ""

        return str(value)

    def _is_generated_variable(
        self,
        variable: str,
    ) -> bool:
        """
        Check whether a variable was generated by a repair stage.
        """

        normalized_variable = variable.strip().lower()

        return normalized_variable.startswith(
            "repair_node_"
        )

    # ==========================================================
    # Input validation
    # ==========================================================

    def _validate_inputs(
        self,
        repair_request: dict[str, Any],
        candidates: list[dict[str, Any]],
    ) -> None:
        """
        Validate ranker input types.
        """

        if not isinstance(repair_request, dict):
            raise TypeError(
                "ReturnCandidateRanker.rank() expects one "
                "repair-request dictionary."
            )

        if not isinstance(candidates, list):
            raise TypeError(
                "ReturnCandidateRanker.rank() expects candidates "
                "to be a list."
            )