from difflib import SequenceMatcher
from typing import Any
import re

from sentence_transformers import SentenceTransformer
from sentence_transformers.util import cos_sim


class LabelCandidateRanker:
    """
    Rank structurally valid label candidates returned by
    LabelCandidateRetriever.

    Ranking strategy
    ----------------
    1. If only one candidate exists:
       - Select it directly.

    2. If multiple candidates exist:
       - Calculate lexical similarity for all candidates.
       - If the highest lexical similarity >= lexical_threshold:
           rank candidates using lexical similarity.
       - Otherwise:
           calculate semantic similarity and rank candidates
           using semantic similarity.

    The Candidate Retriever is responsible for structural
    compatibility checking. Therefore relationship, endpoint,
    and property compatibility are not scored again here.
    """

    def __init__(
        self,
        lexical_threshold: float = 0.65,
        semantic_model_name: str = "all-MiniLM-L6-v2"
    ):
        """
        Parameters
        ----------
        lexical_threshold:
            Minimum lexical similarity required to trust lexical
            ranking directly.

            Example:
                0.55 = 55%

        semantic_model_name:
            Sentence-transformer model used only when lexical
            similarity is below the threshold.
        """

        self.lexical_threshold = lexical_threshold
        self.semantic_model_name = semantic_model_name

        # --------------------------------------------------
        # Semantic model is loaded lazily.
        #
        # This means:
        #   Cropp -> Crop
        #
        # may never require loading the semantic model because
        # lexical similarity is already high.
        # --------------------------------------------------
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

        ranked_results = []

        for retrieval_result in retrieval_results:

            incorrect_label = retrieval_result.get(
                "incorrect_label"
            )

            variable = retrieval_result.get(
                "variable"
            )

            candidates = retrieval_result.get(
                "candidates",
                []
            )

            retrieval_strategy = retrieval_result.get(
                "retrieval_strategy",
                "ALL_SCHEMA_LABELS"
            )

            # ==================================================
            # CASE 0: No candidate
            # ==================================================

            if not candidates:

                ranked_results.append({
                    **retrieval_result,

                    "ranked_candidates": [],

                    "best_candidate": None,

                    "ranking_method":
                        "NO_CANDIDATE",

                    "ranking_status":
                        "NO_CANDIDATE"
                })

                continue

            # ==================================================
            # STEP 1: Calculate lexical scores for all candidates
            # ==================================================

            scored_candidates = []

            for candidate in candidates:

                scored_candidate = (
                    self._score_lexical_candidate(
                        incorrect_label=incorrect_label,
                        candidate=candidate
                    )
                )

                scored_candidates.append(
                    scored_candidate
                )

            # ==================================================
            # CASE 1: Only one structurally valid candidate
            # ==================================================

            if len(scored_candidates) == 1:

                candidate = scored_candidates[0]

                candidate["rank"] = 1

                candidate["ranking_method"] = (
                    "SINGLE_CANDIDATE"
                )

                candidate["total_score"] = (
                    candidate["lexical_score"]
                )

                candidate["ranking_reasons"].append(
                    "Only one structurally valid candidate "
                    "was returned by the Candidate Retriever; "
                    "therefore it was selected directly."
                )

                ranked_results.append({

                    "repair_request":
                        retrieval_result.get(
                            "repair_request"
                        ),

                    "incorrect_label":
                        incorrect_label,

                    "variable":
                        variable,

                    "retrieval_strategy":
                        retrieval_strategy,

                    "candidate_count":
                        1,

                    "ranked_candidates":
                        scored_candidates,

                    "best_candidate":
                        candidate,

                    "ranking_method":
                        "SINGLE_CANDIDATE",

                    "ranking_status":
                        "RANKED"
                })

                continue

            # ==================================================
            # STEP 2: Find highest lexical candidate
            # ==================================================

            lexical_sorted = sorted(
                scored_candidates,
                key=self._lexical_ranking_key
            )

            best_lexical = lexical_sorted[0]

            best_lexical_similarity = (
                best_lexical.get(
                    "lexical_similarity",
                    0.0
                )
            )

            # ==================================================
            # CASE 2: Strong lexical evidence
            # ==================================================

            if (
                best_lexical_similarity
                >= self.lexical_threshold
            ):

                ranked_candidates = lexical_sorted

                for rank_position, candidate in enumerate(
                    ranked_candidates,
                    start=1
                ):

                    candidate["rank"] = rank_position

                    candidate["ranking_method"] = (
                        "LEXICAL"
                    )

                    candidate["total_score"] = (
                        candidate["lexical_score"]
                    )

                    candidate["ranking_reasons"].append(
                        (
                            "Lexical ranking used because the "
                            "highest lexical similarity "
                            f"({best_lexical_similarity * 100:.2f}%) "
                            "met the threshold of "
                            f"{self.lexical_threshold * 100:.2f}%."
                        )
                    )

                ranking_method = "LEXICAL"

            # ==================================================
            # CASE 3: Weak lexical evidence
            #         -> semantic fallback
            # ==================================================

            else:

                ranked_candidates = (
                    self._apply_semantic_ranking(
                        incorrect_label=
                            incorrect_label,

                        candidates=
                            scored_candidates
                    )
                )

                for rank_position, candidate in enumerate(
                    ranked_candidates,
                    start=1
                ):

                    candidate["rank"] = rank_position

                    candidate["ranking_method"] = (
                        "SEMANTIC"
                    )

                    candidate["total_score"] = (
                        candidate["semantic_score"]
                    )

                    candidate["ranking_reasons"].append(
                        (
                            "Semantic ranking used because the "
                            "highest lexical similarity "
                            f"({best_lexical_similarity * 100:.2f}%) "
                            "was below the lexical threshold of "
                            f"{self.lexical_threshold * 100:.2f}%."
                        )
                    )

                ranking_method = "SEMANTIC"

            # ==================================================
            # Best candidate
            # ==================================================

            best_candidate = (
                ranked_candidates[0]
                if ranked_candidates
                else None
            )

            ranked_results.append({

                "repair_request":
                    retrieval_result.get(
                        "repair_request"
                    ),

                "incorrect_label":
                    incorrect_label,

                "variable":
                    variable,

                "retrieval_strategy":
                    retrieval_strategy,

                "candidate_count":
                    len(ranked_candidates),

                "ranked_candidates":
                    ranked_candidates,

                "best_candidate":
                    best_candidate,

                "ranking_method":
                    ranking_method,

                "lexical_threshold":
                    self.lexical_threshold,

                "ranking_status":
                    (
                        "RANKED"
                        if best_candidate
                        else "NO_CANDIDATE"
                    )
            })

        return ranked_results

    # ==========================================================
    # Lexical scoring
    # ==========================================================

    def _score_lexical_candidate(
        self,
        incorrect_label: str | None,
        candidate: dict[str, Any]
    ) -> dict[str, Any]:

        candidate_label = candidate.get(
            "label"
        )

        lexical_similarity = (
            self._lexical_similarity(
                incorrect_label,
                candidate_label
            )
        )

        # Convert 0-1 similarity into 0-100
        lexical_score = (
            lexical_similarity * 100.0
        )

        result = dict(candidate)

        result.update({

            "incorrect_label":
                incorrect_label,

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

            # Semantic score is initially zero.
            # It will only be calculated when lexical
            # evidence is weak.
            "semantic_similarity":
                0.0,

            "semantic_score":
                0.0,

            # Keep these fields so your existing reporting
            # code does not break.
            "relationship_score":
                0.0,

            "property_score":
                0.0,

            "endpoint_score":
                0.0,

            "total_score":
                round(
                    lexical_score,
                    6
                ),

            "ranking_reasons": [
                (
                    "Lexical similarity between "
                    f"'{incorrect_label}' and "
                    f"'{candidate_label}' is "
                    f"{lexical_similarity * 100:.2f}%."
                )
            ]
        })

        return result

    # ==========================================================
    # Semantic fallback
    # ==========================================================

    def _apply_semantic_ranking(
        self,
        incorrect_label: str | None,
        candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:

        if not incorrect_label:
            return candidates

        model = self._get_semantic_model()

        # --------------------------------------------------
        # Prepare incorrect label for semantic comparison.
        #
        # Example:
        # GrowingProblemEvent
        # ->
        # "growing problem event"
        # --------------------------------------------------

        query_text = (
            self._prepare_semantic_text(
                incorrect_label
            )
        )

        candidate_texts = [
            self._prepare_semantic_text(
                candidate.get(
                    "label",
                    ""
                )
            )
            for candidate in candidates
        ]

        # --------------------------------------------------
        # Encode incorrect label
        # --------------------------------------------------

        query_embedding = model.encode(
            query_text,
            convert_to_tensor=True
        )

        # --------------------------------------------------
        # Encode all candidate labels together
        # --------------------------------------------------

        candidate_embeddings = model.encode(
            candidate_texts,
            convert_to_tensor=True
        )

        # --------------------------------------------------
        # Calculate cosine similarity
        # --------------------------------------------------

        similarities = cos_sim(
            query_embedding,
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

            # Cosine similarity can theoretically be negative.
            # For ranking/reporting, keep score in range 0-100.
            semantic_score = max(
                0.0,
                semantic_similarity
            ) * 100.0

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
                    f"'{incorrect_label}' and "
                    f"'{candidate.get('label')}' "
                    f"is {semantic_score:.2f}%."
                )
            )

        # --------------------------------------------------
        # Rank primarily by semantic similarity.
        #
        # Lexical similarity is used as deterministic
        # secondary tie-breaker.
        # --------------------------------------------------

        candidates.sort(
            key=self._semantic_ranking_key
        )

        return candidates

    # ==========================================================
    # Semantic model
    # ==========================================================

    def _get_semantic_model(self):
        """
        Load the semantic model only when it is actually needed.
        """

        if self._semantic_model is None:

            self._semantic_model = (
                SentenceTransformer(
                    self.semantic_model_name
                )
            )

        return self._semantic_model

    # ==========================================================
    # Semantic label preprocessing
    # ==========================================================

    def _prepare_semantic_text(
        self,
        label: str
    ) -> str:
        """
        Convert ontology-style labels into natural text.

        Examples
        --------
        GrowingProblemEvent
            -> growing problem event

        Control_method
            -> control method

        Pest-Control-Method
            -> pest control method
        """

        if not label:
            return ""

        text = str(label).strip()

        # Insert space before capital letters
        text = re.sub(
            r"(?<=[a-z])(?=[A-Z])",
            " ",
            text
        )

        text = text.replace(
            "_",
            " "
        )

        text = text.replace(
            "-",
            " "
        )

        text = re.sub(
            r"\s+",
            " ",
            text
        )

        return text.lower().strip()

    # ==========================================================
    # Lexical similarity
    # ==========================================================

    def _lexical_similarity(
        self,
        incorrect_label: str | None,
        candidate_label: str | None
    ) -> float:

        if (
            not incorrect_label
            or not candidate_label
        ):
            return 0.0

        incorrect_normalized = (
            self._normalize_label(
                incorrect_label
            )
        )

        candidate_normalized = (
            self._normalize_label(
                candidate_label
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
    # Lexical normalization
    # ==========================================================

    def _normalize_label(
        self,
        label: str
    ) -> str:

        return (
            str(label)
            .strip()
            .lower()
            .replace("_", "")
            .replace("-", "")
            .replace(" ", "")
        )

    # ==========================================================
    # Lexical sorting
    # ==========================================================

    def _lexical_ranking_key(
        self,
        candidate: dict[str, Any]
    ) -> tuple:

        candidate_label = str(
            candidate.get(
                "label",
                ""
            )
        )

        incorrect_label = str(
            candidate.get(
                "incorrect_label",
                ""
            )
        )

        length_difference = abs(
            len(candidate_label)
            - len(incorrect_label)
        )

        return (
            -candidate.get(
                "lexical_similarity",
                0.0
            ),

            length_difference,

            candidate_label.lower()
        )

    # ==========================================================
    # Semantic sorting
    # ==========================================================

    def _semantic_ranking_key(
        self,
        candidate: dict[str, Any]
    ) -> tuple:

        candidate_label = str(
            candidate.get(
                "label",
                ""
            )
        )

        incorrect_label = str(
            candidate.get(
                "incorrect_label",
                ""
            )
        )

        length_difference = abs(
            len(candidate_label)
            - len(incorrect_label)
        )

        return (
            # Main ranking signal
            -candidate.get(
                "semantic_similarity",
                0.0
            ),

            # Secondary tie breaker
            -candidate.get(
                "lexical_similarity",
                0.0
            ),

            # Third tie breaker
            length_difference,

            # Deterministic final ordering
            candidate_label.lower()
        )