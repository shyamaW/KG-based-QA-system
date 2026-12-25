from difflib import SequenceMatcher
from typing import Any
import re

from sentence_transformers import SentenceTransformer
from sentence_transformers.util import cos_sim


class PropertyCandidateRanker:
    """
    Deterministically ranks property candidates returned by
    PropertyCandidateRetriever.

    Ranking strategy
    ----------------
    1. If only one structurally valid property candidate exists:
       - Select it directly.

    2. If multiple candidates exist:
       - Calculate lexical similarity for all candidates.
       - If the highest lexical similarity >= lexical_threshold:
           rank candidates using lexical similarity.
       - Otherwise:
           calculate semantic similarity and rank candidates
           using semantic similarity.

    The PropertyCandidateRetriever already restricts candidates
    to properties defined for the associated node label.
    Therefore structural compatibility is not scored again here.

    This component does not modify the Cypher query.
    """

    def __init__(
        self,
        lexical_threshold: float = 0.65,
        semantic_model_name: str = "all-MiniLM-L6-v2",
        minimum_score: float = 0.0
    ):
        """
        Parameters
        ----------
        lexical_threshold:
            Minimum lexical similarity required to use lexical
            ranking directly.

            Example:
                0.55 = 55%

        semantic_model_name:
            Sentence-transformer model used when lexical
            similarity is weak.

        minimum_score:
            Minimum selected ranking score.
            Default 0.0 keeps existing behaviour.
        """

        self.lexical_threshold = lexical_threshold
        self.semantic_model_name = semantic_model_name
        self.minimum_score = minimum_score

        # Load semantic model only when actually needed.
        self._semantic_model = None

    # ==========================================================
    # Main ranking
    # ==========================================================

    def rank(
        self,
        retrieval_results: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:

        if not retrieval_results:
            return []

        ranking_results = []

        for retrieval_result in retrieval_results:

            if not isinstance(retrieval_result, dict):
                continue

            incorrect_property = retrieval_result.get(
                "incorrect_property"
            )

            variable = retrieval_result.get(
                "variable"
            )

            label = retrieval_result.get(
                "label"
            )

            repair_request = retrieval_result.get(
                "repair_request"
            )

            candidates = retrieval_result.get(
                "candidates",
                []
            )

            # ==================================================
            # CASE 0: Invalid retrieval result
            # ==================================================

            if not incorrect_property:

                ranking_results.append({
                    "repair_request":
                        repair_request,

                    "retrieval_result":
                        retrieval_result,

                    "incorrect_property":
                        incorrect_property,

                    "variable":
                        variable,

                    "label":
                        label,

                    "ranked_candidates":
                        [],

                    "best_candidate":
                        None,

                    "best_candidate_definition":
                        None,

                    "best_score":
                        None,

                    "ranking_strategy":
                        None,

                    "status":
                        "INVALID_RETRIEVAL_RESULT",

                    "reason":
                        "Incorrect property is missing."
                })

                continue

            # ==================================================
            # CASE 1: No candidate
            # ==================================================

            if not candidates:

                ranking_results.append({
                    "repair_request":
                        repair_request,

                    "retrieval_result":
                        retrieval_result,

                    "incorrect_property":
                        incorrect_property,

                    "variable":
                        variable,

                    "label":
                        label,

                    "ranked_candidates":
                        [],

                    "best_candidate":
                        None,

                    "best_candidate_definition":
                        None,

                    "best_score":
                        None,

                    "ranking_strategy":
                        None,

                    "status":
                        "NO_CANDIDATE",

                    "reason":
                        (
                            "No property candidates were provided "
                            "by PropertyCandidateRetriever."
                        )
                })

                continue

            # ==================================================
            # STEP 1: Calculate lexical scores
            # ==================================================

            ranked_candidates = []

            for candidate in candidates:

                if not isinstance(candidate, dict):
                    continue

                property_name = candidate.get(
                    "property"
                )

                if not property_name:
                    continue

                lexical_similarity = (
                    self._lexical_similarity(
                        incorrect_property,
                        property_name
                    )
                )

                lexical_score = (
                    lexical_similarity * 100.0
                )

                ranked_candidate = dict(candidate)

                ranked_candidate.update({
                    "incorrect_property":
                        incorrect_property,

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

                    # Semantic score is initially not used.
                    "semantic_similarity":
                        0.0,

                    "semantic_score":
                        0.0,

                    # Keep total_score for compatibility
                    # with existing code / reports.
                    "total_score":
                        round(
                            lexical_score,
                            6
                        ),

                    "ranking_reasons": [
                        (
                            "Lexical similarity between "
                            f"'{incorrect_property}' and "
                            f"'{property_name}' is "
                            f"{lexical_score:.2f}%."
                        )
                    ]
                })

                ranked_candidates.append(
                    ranked_candidate
                )

            # ==================================================
            # Remove duplicate properties
            # ==================================================

            ranked_candidates = (
                self._remove_duplicate_candidates(
                    ranked_candidates
                )
            )

            if not ranked_candidates:

                ranking_results.append({
                    "repair_request":
                        repair_request,

                    "retrieval_result":
                        retrieval_result,

                    "incorrect_property":
                        incorrect_property,

                    "variable":
                        variable,

                    "label":
                        label,

                    "ranked_candidates":
                        [],

                    "best_candidate":
                        None,

                    "best_candidate_definition":
                        None,

                    "best_score":
                        None,

                    "ranking_strategy":
                        None,

                    "status":
                        "NO_CANDIDATE"
                })

                continue

            # ==================================================
            # CASE 2: Only one candidate
            # ==================================================

            if len(ranked_candidates) == 1:

                candidate = ranked_candidates[0]

                candidate["rank"] = 1

                candidate["ranking_method"] = (
                    "SINGLE_CANDIDATE"
                )

                candidate[
                    "ranking_reasons"
                ].append(
                    (
                        "Only one structurally valid property "
                        "candidate was returned for the associated "
                        f"label '{label}', so it was selected directly."
                    )
                )

                best_candidate_definition = (
                    candidate
                )

                best_candidate = (
                    candidate.get(
                        "property"
                    )
                )

                best_score = (
                    candidate.get(
                        "lexical_score",
                        0.0
                    )
                )

                ranking_results.append({
                    "repair_request":
                        repair_request,

                    "retrieval_result":
                        retrieval_result,

                    "incorrect_property":
                        incorrect_property,

                    "variable":
                        variable,

                    "label":
                        label,

                    "candidate_count":
                        1,

                    "ranked_candidates":
                        ranked_candidates,

                    "best_candidate":
                        best_candidate,

                    "best_candidate_definition":
                        best_candidate_definition,

                    "best_score":
                        best_score,

                    "ranking_strategy":
                        "SINGLE_CANDIDATE",

                    "lexical_threshold":
                        self.lexical_threshold,

                    "status":
                        "RANKED"
                })

                continue

            # ==================================================
            # STEP 2: Sort by lexical similarity
            # ==================================================

            lexical_ranked = sorted(
                ranked_candidates,
                key=self._lexical_ranking_key
            )

            best_lexical = lexical_ranked[0]

            best_lexical_similarity = (
                best_lexical.get(
                    "lexical_similarity",
                    0.0
                )
            )

            # ==================================================
            # CASE 3: Lexical score is strong enough
            # ==================================================

            if (
                best_lexical_similarity
                >= self.lexical_threshold
            ):

                ranked_candidates = (
                    lexical_ranked
                )

                ranking_strategy = (
                    "LEXICAL"
                )

                for candidate in ranked_candidates:

                    candidate["ranking_method"] = (
                        "LEXICAL"
                    )

                    candidate["total_score"] = (
                        candidate.get(
                            "lexical_score",
                            0.0
                        )
                    )

                    candidate[
                        "ranking_reasons"
                    ].append(
                        (
                            "Lexical ranking was used because "
                            "the highest lexical similarity "
                            f"({best_lexical_similarity * 100:.2f}%) "
                            "met or exceeded the lexical threshold "
                            f"of {self.lexical_threshold * 100:.2f}%."
                        )
                    )

            # ==================================================
            # CASE 4: Weak lexical score
            #         -> semantic fallback
            # ==================================================

            else:

                ranked_candidates = (
                    self._apply_semantic_ranking(
                        incorrect_property=
                            incorrect_property,

                        candidates=
                            lexical_ranked
                    )
                )

                ranking_strategy = (
                    "SEMANTIC"
                )

                for candidate in ranked_candidates:

                    candidate["ranking_method"] = (
                        "SEMANTIC"
                    )

                    candidate["total_score"] = (
                        candidate.get(
                            "semantic_score",
                            0.0
                        )
                    )

                    candidate[
                        "ranking_reasons"
                    ].append(
                        (
                            "Semantic ranking was used because "
                            "the highest lexical similarity "
                            f"({best_lexical_similarity * 100:.2f}%) "
                            "was below the lexical threshold "
                            f"of {self.lexical_threshold * 100:.2f}%."
                        )
                    )

            # ==================================================
            # Assign ranks
            # ==================================================

            for index, candidate in enumerate(
                ranked_candidates,
                start=1
            ):
                candidate["rank"] = index

            # ==================================================
            # Best candidate
            # ==================================================

            best_candidate_definition = (
                ranked_candidates[0]
                if ranked_candidates
                else None
            )

            best_score = (
                best_candidate_definition.get(
                    "total_score"
                )
                if best_candidate_definition
                else None
            )

            if (
                best_candidate_definition
                and best_score is not None
                and best_score >= self.minimum_score
            ):

                best_candidate = (
                    best_candidate_definition.get(
                        "property"
                    )
                )

                status = "RANKED"

            else:

                best_candidate = None
                best_candidate_definition = None
                status = "NO_SUITABLE_CANDIDATE"

            # ==================================================
            # Final result
            # ==================================================

            ranking_results.append({
                "repair_request":
                    repair_request,

                "retrieval_result":
                    retrieval_result,

                "incorrect_property":
                    incorrect_property,

                "variable":
                    variable,

                "label":
                    label,

                "candidate_count":
                    len(ranked_candidates),

                "ranked_candidates":
                    ranked_candidates,

                "best_candidate":
                    best_candidate,

                "best_candidate_definition":
                    best_candidate_definition,

                "best_score":
                    best_score,

                "ranking_strategy":
                    ranking_strategy,

                "lexical_threshold":
                    self.lexical_threshold,

                "status":
                    status
            })

        return ranking_results

    # ==========================================================
    # Lexical similarity
    # ==========================================================

    def _lexical_similarity(
        self,
        incorrect_property: str | None,
        candidate_property: str | None
    ) -> float:

        if (
            not incorrect_property
            or not candidate_property
        ):
            return 0.0

        incorrect_normalized = (
            self._normalize_name(
                incorrect_property
            )
        )

        candidate_normalized = (
            self._normalize_name(
                candidate_property
            )
        )

        if not incorrect_normalized:
            return 0.0

        if not candidate_normalized:
            return 0.0

        return SequenceMatcher(
            None,
            incorrect_normalized,
            candidate_normalized
        ).ratio()

    # ==========================================================
    # Semantic ranking
    # ==========================================================

    def _apply_semantic_ranking(
        self,
        incorrect_property: str,
        candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:

        model = self._get_semantic_model()

        # --------------------------------------------------
        # Convert ontology/property-style names into
        # more natural text.
        #
        # Examples:
        #   crop_name       -> "crop name"
        #   averageYield    -> "average yield"
        #   soil-condition  -> "soil condition"
        # --------------------------------------------------

        incorrect_text = (
            self._prepare_semantic_text(
                incorrect_property
            )
        )

        candidate_texts = [
            self._prepare_semantic_text(
                candidate.get(
                    "property",
                    ""
                )
            )
            for candidate in candidates
        ]

        # --------------------------------------------------
        # Encode incorrect property
        # --------------------------------------------------

        incorrect_embedding = (
            model.encode(
                incorrect_text,
                convert_to_tensor=True
            )
        )

        # --------------------------------------------------
        # Encode candidate properties
        # --------------------------------------------------

        candidate_embeddings = (
            model.encode(
                candidate_texts,
                convert_to_tensor=True
            )
        )

        # --------------------------------------------------
        # Cosine similarity
        # --------------------------------------------------

        similarities = cos_sim(
            incorrect_embedding,
            candidate_embeddings
        )[0]

        # --------------------------------------------------
        # Add semantic scores
        # --------------------------------------------------

        for candidate, similarity in zip(
            candidates,
            similarities
        ):

            semantic_similarity = float(
                similarity.item()
            )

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

            candidate[
                "ranking_reasons"
            ].append(
                (
                    "Semantic similarity between "
                    f"'{incorrect_property}' and "
                    f"'{candidate.get('property')}' "
                    f"is {semantic_score:.2f}%."
                )
            )

        candidates.sort(
            key=self._semantic_ranking_key
        )

        return candidates

    # ==========================================================
    # Lazy semantic model loading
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
    # Semantic preprocessing
    # ==========================================================

    def _prepare_semantic_text(
        self,
        property_name: str
    ) -> str:

        if not property_name:
            return ""

        text = str(
            property_name
        ).strip()

        # CamelCase:
        # averageYield -> average Yield
        text = re.sub(
            r"(?<=[a-z])(?=[A-Z])",
            " ",
            text
        )

        # snake_case
        text = text.replace(
            "_",
            " "
        )

        # hyphenated-name
        text = text.replace(
            "-",
            " "
        )

        # backticks
        text = text.replace(
            "`",
            ""
        )

        # multiple spaces
        text = re.sub(
            r"\s+",
            " ",
            text
        )

        return text.lower().strip()

    # ==========================================================
    # Lexical sorting
    # ==========================================================

    def _lexical_ranking_key(
        self,
        candidate: dict[str, Any]
    ) -> tuple:

        candidate_property = str(
            candidate.get(
                "property",
                ""
            )
        )

        incorrect_property = str(
            candidate.get(
                "incorrect_property",
                ""
            )
        )

        length_difference = abs(
            len(candidate_property)
            - len(incorrect_property)
        )

        return (
            # Highest lexical similarity first
            -candidate.get(
                "lexical_similarity",
                0.0
            ),

            # Prefer closest length on tie
            length_difference,

            # Deterministic final tie breaker
            candidate_property.lower()
        )

    # ==========================================================
    # Semantic sorting
    # ==========================================================

    def _semantic_ranking_key(
        self,
        candidate: dict[str, Any]
    ) -> tuple:

        candidate_property = str(
            candidate.get(
                "property",
                ""
            )
        )

        incorrect_property = str(
            candidate.get(
                "incorrect_property",
                ""
            )
        )

        length_difference = abs(
            len(candidate_property)
            - len(incorrect_property)
        )

        return (
            # Primary signal
            -candidate.get(
                "semantic_similarity",
                0.0
            ),

            # Lexical similarity as tie breaker
            -candidate.get(
                "lexical_similarity",
                0.0
            ),

            # Length difference
            length_difference,

            # Deterministic final tie breaker
            candidate_property.lower()
        )

    # ==========================================================
    # Duplicate handling
    # ==========================================================

    def _remove_duplicate_candidates(
        self,
        candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:

        unique_candidates = []
        seen = set()

        for candidate in candidates:

            property_name = candidate.get(
                "property"
            )

            normalized_name = (
                self._normalize_name(
                    property_name
                )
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

    def _normalize_name(
        self,
        value: Any
    ) -> str:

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