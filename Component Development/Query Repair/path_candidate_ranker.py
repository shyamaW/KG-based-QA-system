from difflib import SequenceMatcher
from typing import Any, Optional
import re

from sentence_transformers import SentenceTransformer
from sentence_transformers.util import cos_sim


class PathCandidateRanker:
    """
    Ranks schema-valid relationship, direction, and path repair candidates.

    Design
    ------
    Structural validity is enforced by PathCandidateRetriever.

    Therefore, this ranker primarily determines which structurally valid
    candidate is most relevant to the erroneous relationship/path.

    Ranking strategy
    ----------------
    1. No candidate:
       - return without selection.

    2. One candidate:
       - select it directly.

    3. Pure direction-only repair:
       - use the structurally valid direction correction.
       - no semantic ranking is required.

    4. Multiple relationship/path candidates:
       - calculate lexical relationship similarity first.

    5. If the maximum lexical similarity >= lexical_threshold:
       - rank using lexical similarity.

    6. If the maximum lexical similarity < lexical_threshold:
       - use semantic similarity as fallback.
       - semantic similarity compares the erroneous relationship context
         with the COMPLETE candidate path representation.

    Important
    ---------
    Path length is NEVER used to rank candidates.

    Direct relationships are NOT automatically preferred over multi-hop
    paths.

    A longer path may therefore rank first when it better represents
    the intended relationship/context.
    """

    def __init__(
        self,
        lexical_threshold: float = 0.65,
        semantic_model_name: str = "all-MiniLM-L6-v2"
    ):

        self.lexical_threshold = lexical_threshold
        self.semantic_model_name = semantic_model_name

        # Lazy loading:
        # semantic model is loaded only if lexical evidence is weak.
        self._semantic_model = None

    # ==========================================================
    # Public methods
    # ==========================================================

    def rank(
        self,
        candidate_results: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:

        if not isinstance(candidate_results, list):
            raise ValueError(
                "candidate_results must be a list."
            )

        ranked_results = []

        for result in candidate_results:

            if not isinstance(result, dict):
                continue

            ranked_results.append(
                self.rank_result(result)
            )

        return ranked_results

    # ==========================================================
    # Rank one repair result
    # ==========================================================

    def rank_result(
        self,
        candidate_result: dict[str, Any]
    ) -> dict[str, Any]:

        if not isinstance(candidate_result, dict):
            raise ValueError(
                "candidate_result must be a dictionary."
            )

        candidates = candidate_result.get(
            "candidates",
            []
        )

        if not isinstance(candidates, list):
            raise ValueError(
                "candidate_result['candidates'] must be a list."
            )

        incorrect_relationship = candidate_result.get(
            "incorrect_relationship"
        )

        query_direction = candidate_result.get(
            "query_direction",
            "OUTGOING"
        )

        expected_start = candidate_result.get(
            "start_label"
        )

        expected_end = candidate_result.get(
            "end_label"
        )

        error_codes = candidate_result.get(
            "error_codes",
            []
        )

        if not isinstance(error_codes, list):
            error_codes = []

        # ------------------------------------------------------
        # Remove invalid candidate objects
        # ------------------------------------------------------

        valid_candidates = [
            candidate
            for candidate in candidates
            if isinstance(candidate, dict)
        ]

        # ======================================================
        # CASE 0: No candidate
        # ======================================================

        if not valid_candidates:

            ranked_result = dict(candidate_result)

            ranked_result["candidates"] = []
            ranked_result["candidate_count"] = 0
            ranked_result["best_candidate"] = None
            ranked_result["best_candidate_found"] = False
            ranked_result["ranking_strategy"] = None
            ranked_result["lexical_threshold"] = (
                self.lexical_threshold
            )

            ranked_result["selection_reason"] = (
                "No candidate was available for ranking."
            )

            return ranked_result

        # ======================================================
        # Calculate common candidate information
        #
        # We calculate lexical information for every candidate
        # even if there is only one candidate because it is
        # useful for experimental logging.
        # ======================================================

        ranked_candidates = []

        for candidate in valid_candidates:

            prepared_candidate = (
                self._prepare_candidate(
                    candidate=candidate,
                    incorrect_relationship=
                        incorrect_relationship,
                    query_direction=
                        query_direction,
                    expected_start=
                        expected_start,
                    expected_end=
                        expected_end,
                    error_codes=
                        error_codes
                )
            )

            ranked_candidates.append(
                prepared_candidate
            )

        # ======================================================
        # CASE 1: One structurally valid candidate
        # ======================================================

        if len(ranked_candidates) == 1:

            candidate = ranked_candidates[0]

            candidate["rank"] = 1
            candidate["ranking_method"] = (
                "SINGLE_CANDIDATE"
            )

            # For compatibility:
            # score records the active selection score.
            candidate["score"] = (
                candidate.get(
                    "lexical_score",
                    0.0
                )
            )

            candidate["scoring"][
                "ranking_method"
            ] = "SINGLE_CANDIDATE"

            candidate["scoring"][
                "final_score"
            ] = candidate["score"]

            best_candidate = candidate

            ranked_result = dict(candidate_result)

            ranked_result["candidates"] = (
                ranked_candidates
            )

            ranked_result["candidate_count"] = 1

            ranked_result["best_candidate"] = (
                best_candidate
            )

            ranked_result["best_candidate_found"] = True

            ranked_result["ranking_strategy"] = (
                "SINGLE_CANDIDATE"
            )

            ranked_result["lexical_threshold"] = (
                self.lexical_threshold
            )

            ranked_result["selection_reason"] = (
                "Only one structurally valid candidate was "
                "returned by PathCandidateRetriever, so it was "
                "selected directly. Path length and directness "
                "were not considered."
            )

            return ranked_result

        # ======================================================
        # CASE 2: Pure direction-only repair
        # ======================================================

        if self._is_direction_only_error(
            error_codes
        ):

            direction_candidates = [
                candidate
                for candidate in ranked_candidates
                if candidate.get(
                    "candidate_type"
                ) == "DIRECTION_ONLY"
            ]

            if direction_candidates:

                # Structural direction evidence is the primary
                # requirement here.
                #
                # Do NOT consider length/directness.
                direction_candidates.sort(
                    key=self._direction_sort_key
                )

                for index, candidate in enumerate(
                    direction_candidates,
                    start=1
                ):

                    candidate["rank"] = index
                    candidate["ranking_method"] = (
                        "DIRECTION_ONLY"
                    )

                    candidate["score"] = (
                        candidate.get(
                            "direction_evidence",
                            0.0
                        )
                        * 100.0
                    )

                    candidate["scoring"][
                        "ranking_method"
                    ] = "DIRECTION_ONLY"

                    candidate["scoring"][
                        "final_score"
                    ] = candidate["score"]

                best_candidate = (
                    direction_candidates[0]
                )

                ranked_result = dict(
                    candidate_result
                )

                ranked_result["candidates"] = (
                    direction_candidates
                )

                ranked_result["candidate_count"] = (
                    len(direction_candidates)
                )

                ranked_result["best_candidate"] = (
                    best_candidate
                )

                ranked_result[
                    "best_candidate_found"
                ] = True

                ranked_result[
                    "ranking_strategy"
                ] = "DIRECTION_ONLY"

                ranked_result[
                    "lexical_threshold"
                ] = self.lexical_threshold

                ranked_result[
                    "selection_reason"
                ] = (
                    "The validation error identified only an "
                    "invalid relationship direction. The "
                    "schema-valid direction correction was "
                    "therefore selected without changing the "
                    "relationship or preferring a shorter path."
                )

                return ranked_result

        # ======================================================
        # CASE 3:
        # Multiple relationship/path candidates
        #
        # Find highest lexical similarity.
        # ======================================================

        max_lexical_similarity = max(
            candidate.get(
                "lexical_similarity",
                0.0
            )
            for candidate in ranked_candidates
        )

        # ======================================================
        # CASE 3A:
        # Lexical evidence is sufficiently strong
        # ======================================================

        if (
            max_lexical_similarity
            >= self.lexical_threshold
        ):

            ranked_candidates.sort(
                key=self._lexical_sort_key
            )

            for index, candidate in enumerate(
                ranked_candidates,
                start=1
            ):

                candidate["rank"] = index
                candidate["ranking_method"] = (
                    "LEXICAL"
                )

                candidate["score"] = (
                    candidate.get(
                        "lexical_score",
                        0.0
                    )
                )

                candidate["scoring"][
                    "ranking_method"
                ] = "LEXICAL"

                candidate["scoring"][
                    "final_score"
                ] = candidate["score"]

            ranking_strategy = "LEXICAL"

            selection_reason = (
                "Lexical ranking was used because the "
                "highest relationship lexical similarity "
                f"({max_lexical_similarity * 100:.2f}%) "
                "met or exceeded the threshold of "
                f"{self.lexical_threshold * 100:.2f}%. "
                "Path length and directness were not used "
                "during candidate selection."
            )

        # ======================================================
        # CASE 3B:
        # Lexical evidence is weak -> semantic fallback
        # ======================================================

        else:

            ranked_candidates = (
                self._apply_semantic_similarity(
                    incorrect_relationship=
                        incorrect_relationship,

                    start_label=
                        expected_start,

                    end_label=
                        expected_end,

                    candidates=
                        ranked_candidates
                )
            )

            ranked_candidates.sort(
                key=self._semantic_sort_key
            )

            for index, candidate in enumerate(
                ranked_candidates,
                start=1
            ):

                candidate["rank"] = index
                candidate["ranking_method"] = (
                    "SEMANTIC"
                )

                candidate["score"] = (
                    candidate.get(
                        "semantic_score",
                        0.0
                    )
                )

                candidate["scoring"][
                    "ranking_method"
                ] = "SEMANTIC"

                candidate["scoring"][
                    "final_score"
                ] = candidate["score"]

            ranking_strategy = "SEMANTIC"

            selection_reason = (
                "Semantic ranking was used because the "
                "highest relationship lexical similarity "
                f"({max_lexical_similarity * 100:.2f}%) "
                "was below the lexical threshold of "
                f"{self.lexical_threshold * 100:.2f}%. "
                "Semantic similarity was calculated using "
                "the complete candidate path representation. "
                "Path length and directness were not used "
                "during candidate selection."
            )

        # ======================================================
        # Final best candidate
        # ======================================================

        best_candidate = (
            ranked_candidates[0]
            if ranked_candidates
            else None
        )

        ranked_result = dict(candidate_result)

        ranked_result["candidates"] = (
            ranked_candidates
        )

        ranked_result["candidate_count"] = (
            len(ranked_candidates)
        )

        ranked_result["best_candidate"] = (
            best_candidate
        )

        ranked_result["best_candidate_found"] = (
            best_candidate is not None
        )

        ranked_result["ranking_strategy"] = (
            ranking_strategy
        )

        ranked_result["lexical_threshold"] = (
            self.lexical_threshold
        )

        if best_candidate:

            ranked_result["selection_reason"] = (
                selection_reason
                + " "
                + self._build_selection_reason(
                    best_candidate
                )
            )

        else:

            ranked_result["selection_reason"] = (
                "No suitable candidate was available."
            )

        return ranked_result

    # ==========================================================
    # Prepare candidate
    # ==========================================================

    def _prepare_candidate(
        self,
        candidate: dict[str, Any],
        incorrect_relationship: Optional[str],
        query_direction: Optional[str],
        expected_start: Optional[str],
        expected_end: Optional[str],
        error_codes: list[str]
    ) -> dict[str, Any]:

        prepared = dict(candidate)

        candidate_type = candidate.get(
            "candidate_type"
        )

        candidate_length = candidate.get(
            "length",
            1
        )

        try:
            candidate_length = int(
                candidate_length
            )

        except (TypeError, ValueError):
            candidate_length = 1

        if candidate_length < 1:
            candidate_length = 1

        # ======================================================
        # 1. Lexical relationship similarity
        # ======================================================

        lexical_similarity = (
            self._calculate_relationship_similarity(
                incorrect_relationship,
                candidate
            )
        )

        lexical_score = (
            lexical_similarity
            * 100.0
        )

        # ======================================================
        # 2. Direction evidence
        #
        # This is kept as contextual information / tie-breaker.
        # It is NOT added to lexical or semantic score.
        # ======================================================

        direction_evidence = (
            self._calculate_direction_evidence(
                candidate=candidate,
                query_direction=query_direction,
                error_codes=error_codes
            )
        )

        # ======================================================
        # 3. Endpoint evidence
        #
        # Retriever already performs structural filtering.
        # Therefore this is recorded but NOT scored.
        # ======================================================

        endpoint_preserved = (
            candidate.get("start_label")
            == expected_start
            and
            candidate.get("end_label")
            == expected_end
        )

        # ======================================================
        # 4. Original relationship preservation
        #
        # Retained only as a secondary tie-breaker.
        # It is NOT part of the main score.
        # ======================================================

        original_relationship_preserved = (
            self._preserves_original_relationship(
                incorrect_relationship,
                candidate
            )
        )

        # ======================================================
        # Descriptive metadata only
        #
        # IMPORTANT:
        # direct_path and path_length are NOT used for ranking.
        # ======================================================

        is_direct = (
            candidate_type in {
                "DIRECT",
                "DIRECTION_ONLY"
            }
            or candidate_length == 1
        )

        prepared[
            "lexical_similarity"
        ] = round(
            lexical_similarity,
            6
        )

        prepared[
            "lexical_score"
        ] = round(
            lexical_score,
            6
        )

        # Semantic is initially unused.
        prepared[
            "semantic_similarity"
        ] = 0.0

        prepared[
            "semantic_score"
        ] = 0.0

        prepared[
            "direction_evidence"
        ] = round(
            direction_evidence,
            6
        )

        prepared["scoring"] = {

            "lexical_similarity":
                round(
                    lexical_similarity,
                    6
                ),

            "lexical_score":
                round(
                    lexical_score,
                    6
                ),

            "semantic_similarity":
                0.0,

            "semantic_score":
                0.0,

            "direction_evidence":
                round(
                    direction_evidence,
                    6
                ),

            "endpoints_preserved":
                endpoint_preserved,

            "original_relationship_preserved":
                original_relationship_preserved,

            # Metadata only
            "candidate_type":
                candidate_type,

            # Metadata only
            "direct_path":
                is_direct,

            # Metadata only
            "path_length":
                candidate_length,

            "ranking_method":
                None,

            "final_score":
                0.0
        }

        return prepared

    # ==========================================================
    # Relationship lexical similarity
    # ==========================================================

    def _calculate_relationship_similarity(
        self,
        incorrect_relationship: Optional[str],
        candidate: dict[str, Any]
    ) -> float:
        """
        Calculate lexical similarity using SequenceMatcher.

        For a multi-hop path, every relationship in the path is
        compared with the erroneous relationship.

        The strongest lexical correspondence is retained.

        Example:
            incorrect relationship:
                HASGROWINGPROBLEM

            candidate path:
                HASGROWINGPROBLEMEVENT
                HASGROWINGPROBLEM
                HASCONTROLMETHOD

            highest lexical similarity is produced by
            HASGROWINGPROBLEM.
        """

        if not incorrect_relationship:
            return 0.0

        incorrect_normalized = (
            self._normalize_relationship_name(
                incorrect_relationship
            )
        )

        candidate_relationships = (
            self._extract_candidate_relationships(
                candidate
            )
        )

        if not candidate_relationships:
            return 0.0

        similarities = []

        for relationship in candidate_relationships:

            candidate_normalized = (
                self._normalize_relationship_name(
                    relationship
                )
            )

            if not candidate_normalized:
                continue

            similarity = SequenceMatcher(
                None,
                incorrect_normalized,
                candidate_normalized
            ).ratio()

            similarities.append(
                similarity
            )

        if not similarities:
            return 0.0

        return max(similarities)

    # ==========================================================
    # Semantic fallback
    # ==========================================================

    def _apply_semantic_similarity(
        self,
        incorrect_relationship: Optional[str],
        start_label: Optional[str],
        end_label: Optional[str],
        candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Calculate semantic similarity between the erroneous
        relationship context and each COMPLETE candidate path.

        This is important for multi-hop repair because candidate
        meaning may be represented collectively by several nodes
        and relationships.

        No path-length preference is used.
        """

        model = self._get_semantic_model()

        # ------------------------------------------------------
        # Build semantic representation of original relation
        #
        # Example:
        # Crop HASCONTROLMETHOD Controlmethod
        # ------------------------------------------------------

        query_text = (
            self._build_query_semantic_text(
                start_label=start_label,
                incorrect_relationship=
                    incorrect_relationship,
                end_label=end_label
            )
        )

        candidate_texts = [
            self._build_candidate_semantic_text(
                candidate
            )
            for candidate in candidates
        ]

        # ------------------------------------------------------
        # Encode
        # ------------------------------------------------------

        query_embedding = model.encode(
            query_text,
            convert_to_tensor=True
        )

        candidate_embeddings = model.encode(
            candidate_texts,
            convert_to_tensor=True
        )

        similarities = cos_sim(
            query_embedding,
            candidate_embeddings
        )[0]

        # ------------------------------------------------------
        # Store semantic scores separately
        # ------------------------------------------------------

        for candidate, similarity in zip(
            candidates,
            similarities
        ):

            semantic_similarity = float(
                similarity.item()
            )

            # Keep final percentage score non-negative.
            semantic_score = (
                max(
                    0.0,
                    semantic_similarity
                )
                * 100.0
            )

            candidate[
                "semantic_similarity"
            ] = round(
                semantic_similarity,
                6
            )

            candidate[
                "semantic_score"
            ] = round(
                semantic_score,
                6
            )

            candidate["scoring"][
                "semantic_similarity"
            ] = round(
                semantic_similarity,
                6
            )

            candidate["scoring"][
                "semantic_score"
            ] = round(
                semantic_score,
                6
            )

            candidate[
                "semantic_text"
            ] = (
                self._build_candidate_semantic_text(
                    candidate
                )
            )

        return candidates

    # ==========================================================
    # Semantic text for original relationship
    # ==========================================================

    def _build_query_semantic_text(
        self,
        start_label: Optional[str],
        incorrect_relationship: Optional[str],
        end_label: Optional[str]
    ) -> str:

        parts = []

        if start_label:
            parts.append(
                self._prepare_semantic_identifier(
                    start_label
                )
            )

        if incorrect_relationship:
            parts.append(
                self._prepare_semantic_identifier(
                    incorrect_relationship
                )
            )

        if end_label:
            parts.append(
                self._prepare_semantic_identifier(
                    end_label
                )
            )

        return " ".join(
            part
            for part in parts
            if part
        )

    # ==========================================================
    # Semantic text for complete candidate path
    # ==========================================================

    def _build_candidate_semantic_text(
        self,
        candidate: dict[str, Any]
    ) -> str:
        """
        Convert the complete candidate path to semantic text.

        DIRECT example:
            Crop HASVARIETY Variety

        MULTI_HOP example:
            Crop
            HASGROWINGPROBLEMEVENT
            Growingproblemevent
            HASGROWINGPROBLEM
            Growingproblem
            HASCONTROLMETHOD
            Controlmethod

        No path-length score is generated from this representation.
        """

        candidate_type = candidate.get(
            "candidate_type"
        )

        # ======================================================
        # Direct / direction-only candidate
        # ======================================================

        if candidate_type in {
            "DIRECT",
            "DIRECTION_ONLY"
        }:

            start_label = candidate.get(
                "start_label"
            )

            relationship = candidate.get(
                "relationship"
            )

            end_label = candidate.get(
                "end_label"
            )

            parts = [
                self._prepare_semantic_identifier(
                    start_label
                ),
                self._prepare_semantic_identifier(
                    relationship
                ),
                self._prepare_semantic_identifier(
                    end_label
                )
            ]

            return " ".join(
                part
                for part in parts
                if part
            )

        # ======================================================
        # Multi-hop candidate
        # ======================================================

        labels = candidate.get(
            "labels",
            []
        )

        steps = candidate.get(
            "steps",
            []
        )

        if (
            isinstance(labels, list)
            and isinstance(steps, list)
            and labels
            and steps
        ):

            parts = []

            # Starting label
            parts.append(
                self._prepare_semantic_identifier(
                    labels[0]
                )
            )

            for index, step in enumerate(
                steps
            ):

                relationship = step.get(
                    "relationship"
                )

                parts.append(
                    self._prepare_semantic_identifier(
                        relationship
                    )
                )

                if index + 1 < len(labels):

                    parts.append(
                        self._prepare_semantic_identifier(
                            labels[index + 1]
                        )
                    )

                else:

                    parts.append(
                        self._prepare_semantic_identifier(
                            step.get(
                                "traversal_end"
                            )
                        )
                    )

            return " ".join(
                part
                for part in parts
                if part
            )

        # ======================================================
        # Fallback to candidate text
        # ======================================================

        candidate_text = candidate.get(
            "text",
            ""
        )

        return self._prepare_semantic_identifier(
            candidate_text
        )

    # ==========================================================
    # Semantic identifier preprocessing
    # ==========================================================

    def _prepare_semantic_identifier(
        self,
        value: Optional[str]
    ) -> str:

        if not value:
            return ""

        text = str(value).strip()

        # Remove Cypher punctuation useful only structurally.
        text = text.replace("`", " ")

        text = text.replace("_", " ")
        text = text.replace("-", " ")

        # camelCase / PascalCase
        text = re.sub(
            r"(?<=[a-z0-9])(?=[A-Z])",
            " ",
            text
        )

        # Remove common Cypher delimiters while preserving words.
        text = re.sub(
            r"[\(\)\[\]\:\>\<]",
            " ",
            text
        )

        text = re.sub(
            r"\s+",
            " ",
            text
        )

        return text.lower().strip()

    # ==========================================================
    # Extract candidate relationships
    # ==========================================================

    def _extract_candidate_relationships(
        self,
        candidate: dict[str, Any]
    ) -> list[str]:

        relationships = []

        direct_relationship = candidate.get(
            "relationship"
        )

        if direct_relationship:

            relationships.append(
                direct_relationship
            )

        path_relationships = candidate.get(
            "relationships",
            []
        )

        if isinstance(
            path_relationships,
            list
        ):

            for relationship in path_relationships:

                if (
                    relationship
                    and relationship
                    not in relationships
                ):

                    relationships.append(
                        relationship
                    )

        return relationships

    # ==========================================================
    # Normalize relationship name for lexical comparison
    # ==========================================================

    def _normalize_relationship_name(
        self,
        relationship_name: str
    ) -> str:

        if relationship_name is None:
            return ""

        return "".join(
            character.upper()
            for character in str(
                relationship_name
            )
            if character.isalnum()
        )

    # ==========================================================
    # Direction evidence
    # ==========================================================

    def _calculate_direction_evidence(
        self,
        candidate: dict[str, Any],
        query_direction: Optional[str],
        error_codes: list[str]
    ) -> float:
        """
        Direction evidence is used only as contextual / tie-breaking
        information.

        Structural direction validity itself is already established
        by PathCandidateRetriever.

        Multi-hop candidate directions come directly from SchemaGraph.
        """

        candidate_type = candidate.get(
            "candidate_type"
        )

        # ------------------------------------------------------
        # Multi-hop path directions are already schema-valid.
        # ------------------------------------------------------

        if candidate_type == "MULTI_HOP":
            return 1.0

        candidate_direction = candidate.get(
            "cypher_direction"
        )

        query_direction_normalized = (
            query_direction
            or "OUTGOING"
        ).upper()

        candidate_direction_normalized = (
            candidate_direction
            or "OUTGOING"
        ).upper()

        # ------------------------------------------------------
        # Explicit direction error:
        # changed direction is appropriate.
        # ------------------------------------------------------

        if "INVALID_DIRECTION" in error_codes:

            if (
                query_direction_normalized
                == "UNDIRECTED"
            ):
                return 1.0

            return (
                1.0
                if (
                    candidate_direction_normalized
                    != query_direction_normalized
                )
                else 0.0
            )

        # ------------------------------------------------------
        # Other relationship/path errors:
        # preserving query direction is a minimal-change signal.
        # ------------------------------------------------------

        if (
            query_direction_normalized
            == "UNDIRECTED"
        ):
            return 1.0

        return (
            1.0
            if (
                candidate_direction_normalized
                == query_direction_normalized
            )
            else 0.0
        )

    # ==========================================================
    # Direction-only test
    # ==========================================================

    def _is_direction_only_error(
        self,
        error_codes: list[str]
    ) -> bool:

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
    # Preserve original relationship
    # ==========================================================

    def _preserves_original_relationship(
        self,
        incorrect_relationship: Optional[str],
        candidate: dict[str, Any]
    ) -> bool:

        if not incorrect_relationship:
            return False

        incorrect_normalized = (
            self._normalize_relationship_name(
                incorrect_relationship
            )
        )

        candidate_relationships = (
            self._extract_candidate_relationships(
                candidate
            )
        )

        for relationship in candidate_relationships:

            if (
                self._normalize_relationship_name(
                    relationship
                )
                == incorrect_normalized
            ):
                return True

        return bool(
            candidate.get(
                "contains_original_relationship",
                False
            )
        )

    # ==========================================================
    # Lexical sorting
    # ==========================================================

    def _lexical_sort_key(
        self,
        candidate: dict[str, Any]
    ) -> tuple:
        """
        Lexical ranking.

        IMPORTANT:
        Neither path length nor directness appears in this key.
        """

        lexical_similarity = (
            candidate.get(
                "lexical_similarity",
                0.0
            )
        )

        direction_evidence = (
            candidate.get(
                "direction_evidence",
                0.0
            )
        )

        original_preserved = (
            candidate.get(
                "scoring",
                {}
            ).get(
                "original_relationship_preserved",
                False
            )
        )

        text = candidate.get(
            "text",
            ""
        )

        return (
            # Primary decision
            -lexical_similarity,

            # Contextual tie-breaker
            -direction_evidence,

            # Minimal-change tie-breaker
            -int(original_preserved),

            # Deterministic final ordering only
            str(text).lower()
        )

    # ==========================================================
    # Semantic sorting
    # ==========================================================

    def _semantic_sort_key(
        self,
        candidate: dict[str, Any]
    ) -> tuple:
        """
        Semantic ranking.

        IMPORTANT:
        No path length.
        No direct path preference.
        """

        semantic_similarity = (
            candidate.get(
                "semantic_similarity",
                0.0
            )
        )

        lexical_similarity = (
            candidate.get(
                "lexical_similarity",
                0.0
            )
        )

        direction_evidence = (
            candidate.get(
                "direction_evidence",
                0.0
            )
        )

        original_preserved = (
            candidate.get(
                "scoring",
                {}
            ).get(
                "original_relationship_preserved",
                False
            )
        )

        text = candidate.get(
            "text",
            ""
        )

        return (
            # Primary semantic evidence
            -semantic_similarity,

            # Lexical tie-breaker
            -lexical_similarity,

            # Direction/context tie-breaker
            -direction_evidence,

            # Minimal-change tie-breaker
            -int(original_preserved),

            # Deterministic final ordering only
            str(text).lower()
        )

    # ==========================================================
    # Direction-only sorting
    # ==========================================================

    def _direction_sort_key(
        self,
        candidate: dict[str, Any]
    ) -> tuple:

        direction_evidence = (
            candidate.get(
                "direction_evidence",
                0.0
            )
        )

        text = candidate.get(
            "text",
            ""
        )

        return (
            -direction_evidence,
            str(text).lower()
        )

    # ==========================================================
    # Semantic model
    # ==========================================================

    def _get_semantic_model(
        self
    ):

        if self._semantic_model is None:

            self._semantic_model = (
                SentenceTransformer(
                    self.semantic_model_name
                )
            )

        return self._semantic_model

    # ==========================================================
    # Selection explanation
    # ==========================================================

    def _build_selection_reason(
        self,
        candidate: dict[str, Any]
    ) -> str:

        ranking_method = candidate.get(
            "ranking_method"
        )

        lexical_score = candidate.get(
            "lexical_score",
            0.0
        )

        semantic_score = candidate.get(
            "semantic_score",
            0.0
        )

        candidate_type = candidate.get(
            "candidate_type",
            ""
        )

        scoring = candidate.get(
            "scoring",
            {}
        )

        reasons = []

        # ------------------------------------------------------
        # Main ranking evidence
        # ------------------------------------------------------

        if ranking_method == "LEXICAL":

            reasons.append(
                (
                    "the candidate obtained the highest "
                    "applicable lexical relationship similarity "
                    f"({lexical_score:.2f}%)"
                )
            )

        elif ranking_method == "SEMANTIC":

            reasons.append(
                (
                    "the candidate obtained the highest "
                    "semantic similarity for the complete path "
                    f"representation ({semantic_score:.2f}%)"
                )
            )

        elif ranking_method == "DIRECTION_ONLY":

            reasons.append(
                "it provides the schema-valid direction correction"
            )

        elif ranking_method == "SINGLE_CANDIDATE":

            reasons.append(
                "it was the only structurally valid candidate"
            )

        # ------------------------------------------------------
        # Additional explanation only
        # ------------------------------------------------------

        if scoring.get(
            "endpoints_preserved"
        ):

            reasons.append(
                "the required start and end labels are preserved"
            )

        if scoring.get(
            "original_relationship_preserved"
        ):

            reasons.append(
                "the original relationship is preserved within "
                "the candidate"
            )

        if candidate.get(
            "direction_evidence",
            0.0
        ) > 0:

            reasons.append(
                "its traversal direction is compatible with "
                "the repair context"
            )

        if candidate_type == "MULTI_HOP":

            reasons.append(
                "the candidate is a schema-valid multi-hop path; "
                "its additional path length did not reduce its rank"
            )

        if not reasons:

            reasons.append(
                "it was the highest-ranked schema-valid candidate"
            )

        return (
            "Selected because "
            + ", ".join(reasons)
            + "."
        )