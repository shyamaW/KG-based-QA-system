from difflib import SequenceMatcher

from sentence_transformers import SentenceTransformer
from sentence_transformers.util import cos_sim


class ValueValidator:

    def __init__(self, schema_cache):
        self.schema = schema_cache

        self.suggestion_threshold = 0.60
        self.max_suggestions = 20

        # Semantic settings
        self.semantic_threshold = 0.40
        self.semantic_model_name = "all-MiniLM-L6-v2"

        # Lazy loading
        self._semantic_model = None

    # ============================================================
    # NORMALIZATION
    # ============================================================
    def normalize(self, value):
        """
        Normalize values before comparison.
        """
        return str(value).strip().lower()


    # ============================================================
    # TOKENIZATION
    # ============================================================
    def tokenize(self, value):
        """
        Convert text into tokens.

        Example:
        'shoot and fruit borer'
        ->
        {'shoot', 'and', 'fruit', 'borer'}
        """
        normalized = self.normalize(value)

        return set(
            token
            for token in normalized.split()
            if token
        )


    # ============================================================
    # TOKEN OVERLAP
    # ============================================================
    def token_overlap_score(self, query_value, candidate_value):
        """
        Measures how much of the user/query value occurs
        inside the candidate.

        Example:

        query:
            fruit borer

        candidate:
            shoot and fruit borer

        query tokens:
            fruit, borer

        both are present in candidate.

        score = 1.0
        """

        query_tokens = self.tokenize(query_value)
        candidate_tokens = self.tokenize(candidate_value)

        if not query_tokens:
            return 0.0

        common_tokens = query_tokens.intersection(candidate_tokens)

        return len(common_tokens) / len(query_tokens)


    # ============================================================
    # SEQUENCE SIMILARITY
    # ============================================================
    def sequence_similarity(self, query_value, candidate_value):
        """
        Character-level similarity.

        Useful for spelling mistakes such as:

        mangoo -> mango
        potatto -> potato
        """

        query_value = self.normalize(query_value)
        candidate_value = self.normalize(candidate_value)

        return SequenceMatcher(
            None,
            query_value,
            candidate_value
        ).ratio()


    # ============================================================
    # SUBSTRING MATCH
    # ============================================================
    def substring_score(self, query_value, candidate_value):
        """
        Gives full score when one phrase occurs inside the other.

        Example:

        fruit borer
        shoot and fruit borer

        => 1.0
        """

        query_value = self.normalize(query_value)
        candidate_value = self.normalize(candidate_value)

        if query_value in candidate_value:
            return 1.0

        if candidate_value in query_value:
            return 1.0

        return 0.0


    # ============================================================
    # PREFIX MATCH
    # ============================================================
    def prefix_score(self, query_value, candidate_value):
        """
        Small additional signal for values beginning similarly.
        """

        query_value = self.normalize(query_value)
        candidate_value = self.normalize(candidate_value)

        if candidate_value.startswith(query_value):
            return 1.0

        if query_value.startswith(candidate_value):
            return 1.0

        return 0.0


    # ============================================================
    # FINAL CANDIDATE SCORE
    # ============================================================
    def calculate_similarity_score(
        self,
        query_value,
        candidate_value
    ):
        """
        Weighted hybrid similarity.

        Components:

        40% token overlap
        30% substring matching
        20% sequence similarity
        10% prefix similarity

        Returns a value between 0 and 1.
        """

        token_score = self.token_overlap_score(
            query_value,
            candidate_value
        )

        substring_score = self.substring_score(
            query_value,
            candidate_value
        )

        sequence_score = self.sequence_similarity(
            query_value,
            candidate_value
        )

        prefix_score = self.prefix_score(
            query_value,
            candidate_value
        )

        final_score = (
            (0.40 * token_score)
            + (0.30 * substring_score)
            + (0.20 * sequence_score)
            + (0.10 * prefix_score)
        )

        return final_score


    # ============================================================
    # FIND BEST SUGGESTIONS
    # ============================================================
    def find_suggestions(
        self,
        query_value,
        allowed_values
    ):
        """
        Retrieve plausible property-value candidates.

        Candidate retrieval uses both:
            1. lexical evidence
            2. semantic evidence

        Final candidate selection is NOT performed here.
        """

        if not allowed_values:
            return []

        # ==========================================================
        # 1. Normalize values
        # ==========================================================

        query_text = self.normalize(
            query_value
        )

        candidate_texts = [
            self.normalize(value)
            for value in allowed_values
        ]

        # ==========================================================
        # 2. Semantic embeddings
        #
        # Encode once as a batch.
        # ==========================================================

        model = self._get_semantic_model()

        query_embedding = model.encode(
            query_text,
            convert_to_tensor=True
        )

        candidate_embeddings = model.encode(
            candidate_texts,
            convert_to_tensor=True
        )

        semantic_scores = cos_sim(
            query_embedding,
            candidate_embeddings
        )[0]

        # ==========================================================
        # 3. Candidate retrieval
        # ==========================================================

        candidates = []

        for index, candidate in enumerate(
            allowed_values
        ):

            # ------------------------------------------------------
            # Existing lexical signals
            # ------------------------------------------------------

            token_score = self.token_overlap_score(
                query_value,
                candidate
            )

            substring_score = self.substring_score(
                query_value,
                candidate
            )

            sequence_score = self.sequence_similarity(
                query_value,
                candidate
            )

            prefix_score = self.prefix_score(
                query_value,
                candidate
            )

            # ------------------------------------------------------
            # Existing hybrid lexical score
            # ------------------------------------------------------

            hybrid_score = (
                (0.40 * token_score)
                + (0.30 * substring_score)
                + (0.20 * sequence_score)
                + (0.10 * prefix_score)
            )

            # ------------------------------------------------------
            # Final lexical evidence
            #
            # Sequence remains independently useful for typos.
            # ------------------------------------------------------

            lexical_score = max(
                hybrid_score,
                sequence_score
            )

            # ------------------------------------------------------
            # Semantic similarity
            # ------------------------------------------------------

            semantic_score = float(
                semantic_scores[index]
            )

            # ------------------------------------------------------
            # Retrieval thresholds
            #
            # These should be reasonably permissive.
            # ------------------------------------------------------

            lexical_pass = (
                lexical_score >= 0.35
            )

            semantic_pass = (
                semantic_score >= 0.35
            )

            # ------------------------------------------------------
            # Keep candidate if either lexical OR semantic
            # evidence is plausible.
            # ------------------------------------------------------

            if not (
                lexical_pass
                or semantic_pass
            ):
                continue

            matched_by = []

            if lexical_pass:
                matched_by.append(
                    "LEXICAL"
                )

            if semantic_pass:
                matched_by.append(
                    "SEMANTIC"
                )

            candidates.append(
                {
                    "value": candidate,

                    # Main values needed by Ranker
                    "lexical_score": round(
                        lexical_score,
                        6
                    ),

                    "semantic_score": round(
                        semantic_score,
                        6
                    ),

                    # Keep detailed scores
                    # for evaluation/debugging
                    "hybrid_score": round(
                        hybrid_score,
                        6
                    ),

                    "sequence_score": round(
                        sequence_score,
                        6
                    ),

                    "token_score": round(
                        token_score,
                        6
                    ),

                    "substring_score": round(
                        substring_score,
                        6
                    ),

                    "prefix_score": round(
                        prefix_score,
                        6
                    ),

                    "matched_by": matched_by
                }
            )

        # ==========================================================
        # 4. IMPORTANT
        #
        # Do NOT make the final ranking decision here.
        #
        # We only provide a stable deterministic ordering
        # for transport/output.
        # ==========================================================

        candidates.sort(
            key=lambda item: (
                -max(
                    item["lexical_score"],
                    item["semantic_score"]
                ),
                str(
                    item["value"]
                ).lower()
            )
        )

        return candidates[
            :self.max_suggestions
        ]

    def _get_semantic_model(self):
        """
        Lazy-load the SentenceTransformer model.

        The model is loaded only the first time semantic similarity
        is required and then reused for later validations.
        """

        if self._semantic_model is None:
            self._semantic_model = SentenceTransformer(
                self.semantic_model_name
            )

        return self._semantic_model
    # ============================================================
    # VALIDATION
    # ============================================================
    def validate(self, query, report):

        for node in query.properties:

            label = node["label"]

            variable = node.get("variable")

            # Currently supports inline node properties
            location = node.get(
                "location",
                "NODE_PATTERN"
            )

            for prop, value in node["properties"].items():

                # ------------------------------------------------
                # Get allowed values from schema cache
                # ------------------------------------------------
                allowed_values = (
                    self.schema.values
                    .get(label, {})
                    .get(prop, [])
                )

                print(
                    "[VALUE VALIDATOR]",
                    "label =", label,
                    "property =", prop,
                    "query value =", value,
                    "allowed values =", allowed_values
                )


                # No values stored for this property
                if not allowed_values:
                    report.add_warning(
                        "PROPERTY_VALUE_NOT_VALIDATED",
                        (
                            f"No cached values are available for "
                            f"'{label}.{prop}', so value '{value}' "
                            f"could not be validated."
                        ),
                        {
                            "location": location,
                            "variable": variable,
                            "label": label,
                            "property": prop,
                            "query_value": value,
                        }
                    )

                    continue


                # ------------------------------------------------
                # Normalize query value
                # ------------------------------------------------
                normalized_value = self.normalize(value)


                # ------------------------------------------------
                # Normalize stored values
                # ------------------------------------------------
                normalized_allowed = [
                    self.normalize(v)
                    for v in allowed_values
                ]


                # ------------------------------------------------
                # Exact match
                # ------------------------------------------------
                if normalized_value in normalized_allowed:
                    continue


                # ------------------------------------------------
                # Advanced candidate retrieval
                # ------------------------------------------------
                ranked_suggestions = self.find_suggestions(
                    value,
                    allowed_values
                )


                # ------------------------------------------------
                # Keep your existing suggestions structure
                #
                # This means your existing repair pipeline
                # does NOT need to change.
                # ------------------------------------------------
                suggestions = [
                    item["value"]
                    for item in ranked_suggestions
                ]


                # ------------------------------------------------
                # Add validation error
                # ------------------------------------------------
                report.add_error(
                    "UNKNOWN_PROPERTY_VALUE",
                    (
                        f"Value '{value}' does not exist "
                        f"for '{label}.{prop}'."
                    ),
                    {
                        "location": location,
                        "variable": variable,
                        "label": label,
                        "property": prop,
                        "query_value": value,

                        # Existing field
                        "suggestions": suggestions,

                        # New optional field
                        # Useful for debugging/research evaluation
                        "ranked_suggestions": ranked_suggestions
                    }
                )