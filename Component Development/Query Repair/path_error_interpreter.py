from collections import defaultdict
from typing import Any, Optional


class PathErrorInterpreter:
    """
    Converts path-related validation errors into normalized,
    grouped repair requests.

    This class does not:

    - detect new errors;
    - search the schema;
    - select a repair;
    - modify the Cypher query.

    It only combines:

        ValidationReport.errors
        ParsedQuery.relationships

    into structured path-repair requests.
    """

    PATH_ERROR_CODES = {
        "INVALID_SCHEMA_PATH",
        "INVALID_RELATIONSHIP",
        "INVALID_DIRECTION",
        "INVALID_SCHEMA_CONNECTION",
        "UNKNOWN_RELATIONSHIP"
    }

    def interpret(
        self,
        query: Any,
        report: Any
    ) -> list[dict[str, Any]]:
        """
        Create grouped path-repair requests.

        Parameters
        ----------
        query:
            ParsedQuery object containing query.relationships.

        report:
            ValidationReport object containing report.errors.

        Returns
        -------
        list[dict]:
            One normalized repair request for each affected
            parsed relationship.
        """

        relationships = getattr(
            query,
            "relationships",
            []
        )

        errors = getattr(
            report,
            "errors",
            []
        )

        if not isinstance(relationships, list):
            raise ValueError(
                "query.relationships must be a list."
            )

        if not isinstance(errors, list):
            raise ValueError(
                "report.errors must be a list."
            )

        path_errors = self._filter_path_errors(
            errors
        )

        matched_errors = []

        for error in path_errors:
            normalized_error = (
                self._normalize_error(error)
            )

            relationship_index = (
                self._find_relationship_index(
                    relationships=relationships,
                    normalized_error=normalized_error
                )
            )

            matched_errors.append({
                "relationship_index":
                    relationship_index,

                "normalized_error":
                    normalized_error,

                "original_error":
                    error
            })

        return self._group_errors(
            relationships=relationships,
            matched_errors=matched_errors
        )

    # ==========================================================
    # Error filtering
    # ==========================================================

    def _filter_path_errors(
        self,
        errors: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Keep only errors relevant to path repair.
        """

        path_errors = []

        for error in errors:

            if not isinstance(error, dict):
                continue

            code = error.get("code")

            if code in self.PATH_ERROR_CODES:
                path_errors.append(error)

        return path_errors

    # ==========================================================
    # Error normalization
    # ==========================================================

    def _normalize_error(
        self,
        error: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Convert different validator error structures into a
        single common structure.

        Normalized result:

        {
            "code": "...",
            "start_label": "...",
            "end_label": "...",
            "relationship": "...",
            "direction": "...",
            "expected_start": "...",
            "expected_end": "...",
            "actual_start": "...",
            "actual_end": "...",
            "message": "..."
        }
        """

        code = error.get("code")
        message = error.get("message")
        details = error.get("details") or {}

        if not isinstance(details, dict):
            details = {}

        start_label = None
        end_label = None

        expected_start = None
        expected_end = None

        actual_start = None
        actual_end = None

        relationship = details.get(
            "relationship"
        )

        direction = details.get(
            "direction"
        )

        # ------------------------------------------------------
        # INVALID_DIRECTION
        #
        # {
        #     "expected_start": "...",
        #     "expected_end": "...",
        #     "actual_start": "...",
        #     "actual_end": "..."
        # }
        # ------------------------------------------------------
        if code == "INVALID_DIRECTION":

            expected_start = details.get(
                "expected_start"
            )

            expected_end = details.get(
                "expected_end"
            )

            actual_start = details.get(
                "actual_start"
            )

            actual_end = details.get(
                "actual_end"
            )

            start_label = actual_start
            end_label = actual_end

        # ------------------------------------------------------
        # Other path-related errors
        #
        # {
        #     "start": "...",
        #     "relationship": "...",
        #     "end": "..."
        # }
        # ------------------------------------------------------
        else:

            start_label = details.get("start")
            end_label = details.get("end")

        return {
            "code": code,
            "message": message,

            "start_label": start_label,
            "end_label": end_label,

            "relationship": relationship,
            "direction": direction,

            "expected_start": expected_start,
            "expected_end": expected_end,

            "actual_start": actual_start,
            "actual_end": actual_end
        }

    # ==========================================================
    # Match an error to a parsed relationship
    # ==========================================================

    def _find_relationship_index(
        self,
        relationships: list[dict[str, Any]],
        normalized_error: dict[str, Any]
    ) -> Optional[int]:
        """
        Locate the parsed relationship that produced an error.

        Matching priority:

        1. Exact labels + relationship type.
        2. Actual labels + relationship type.
        3. Exact labels only.
        4. Relationship type only.

        Returns None if no relationship can be matched.
        """

        error_start = normalized_error.get(
            "start_label"
        )

        error_end = normalized_error.get(
            "end_label"
        )

        error_type = normalized_error.get(
            "relationship"
        )

        # ------------------------------------------------------
        # Priority 1:
        # Exact start + end + relationship
        # ------------------------------------------------------
        for index, relationship in enumerate(
            relationships
        ):

            if self._matches_exactly(
                relationship=relationship,
                start_label=error_start,
                end_label=error_end,
                relationship_type=error_type
            ):
                return index

        # ------------------------------------------------------
        # Priority 2:
        # Start + end labels
        # ------------------------------------------------------
        for index, relationship in enumerate(
            relationships
        ):

            if self._matches_labels(
                relationship=relationship,
                start_label=error_start,
                end_label=error_end
            ):
                return index

        # ------------------------------------------------------
        # Priority 3:
        # Relationship type only
        # ------------------------------------------------------
        if error_type:

            matching_indexes = []

            for index, relationship in enumerate(
                relationships
            ):

                if (
                    relationship.get("type")
                    == error_type
                ):
                    matching_indexes.append(index)

            # Only use relationship-only matching when it is
            # unambiguous.
            if len(matching_indexes) == 1:
                return matching_indexes[0]

        return None

    def _matches_exactly(
        self,
        relationship: dict[str, Any],
        start_label: Optional[str],
        end_label: Optional[str],
        relationship_type: Optional[str]
    ) -> bool:
        """
        Check exact label and relationship matching.
        """

        if (
            start_label is None
            or end_label is None
            or relationship_type is None
        ):
            return False

        return (
            relationship.get("start_label")
            == start_label
            and
            relationship.get("end_label")
            == end_label
            and
            relationship.get("type")
            == relationship_type
        )

    def _matches_labels(
        self,
        relationship: dict[str, Any],
        start_label: Optional[str],
        end_label: Optional[str]
    ) -> bool:
        """
        Match using only start and end labels.
        """

        if (
            start_label is None
            or end_label is None
        ):
            return False

        return (
            relationship.get("start_label")
            == start_label
            and
            relationship.get("end_label")
            == end_label
        )

    # ==========================================================
    # Group duplicate errors
    # ==========================================================

    def _group_errors(
        self,
        relationships: list[dict[str, Any]],
        matched_errors: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Group multiple validation errors that refer to the same
        parsed relationship.

        Example:

            INVALID_SCHEMA_PATH
            INVALID_RELATIONSHIP
            INVALID_SCHEMA_CONNECTION

        may all describe the same relationship.

        One grouped repair request is returned for that
        relationship.
        """

        grouped = defaultdict(list)
        unmatched = []

        for item in matched_errors:

            relationship_index = item.get(
                "relationship_index"
            )

            if relationship_index is None:
                unmatched.append(item)
                continue

            grouped[
                relationship_index
            ].append(item)

        repair_requests = []

        for relationship_index in sorted(
            grouped.keys()
        ):

            relationship = relationships[
                relationship_index
            ]

            error_items = grouped[
                relationship_index
            ]

            repair_request = (
                self._create_repair_request(
                    relationship_index=
                        relationship_index,

                    relationship=relationship,

                    error_items=error_items
                )
            )

            repair_requests.append(
                repair_request
            )

        # Preserve unmatched errors so that they are not silently
        # lost. They can be inspected or handled by another repair
        # component later.
        for item in unmatched:

            normalized_error = item[
                "normalized_error"
            ]

            repair_requests.append({
                "relationship_index": None,

                "matched": False,

                "start_variable": None,
                "start_label":
                    normalized_error.get(
                        "start_label"
                    ),

                "incorrect_relationship":
                    normalized_error.get(
                        "relationship"
                    ),

                "end_variable": None,
                "end_label":
                    normalized_error.get(
                        "end_label"
                    ),

                "direction":
                    normalized_error.get(
                        "direction"
                    ),

                "error_codes": [
                    normalized_error.get("code")
                ],

                "expected_start":
                    normalized_error.get(
                        "expected_start"
                    ),

                "expected_end":
                    normalized_error.get(
                        "expected_end"
                    ),

                "messages": [
                    normalized_error.get(
                        "message"
                    )
                ],

                "original_errors": [
                    item["original_error"]
                ]
            })

        return repair_requests

    def _create_repair_request(
        self,
        relationship_index: int,
        relationship: dict[str, Any],
        error_items: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """
        Build one normalized repair request.
        """

        error_codes = []
        messages = []
        original_errors = []

        expected_start = None
        expected_end = None

        for item in error_items:

            normalized_error = item[
                "normalized_error"
            ]

            code = normalized_error.get("code")

            if (
                code
                and code not in error_codes
            ):
                error_codes.append(code)

            message = normalized_error.get(
                "message"
            )

            if (
                message
                and message not in messages
            ):
                messages.append(message)

            if (
                expected_start is None
                and normalized_error.get(
                    "expected_start"
                )
            ):
                expected_start = (
                    normalized_error[
                        "expected_start"
                    ]
                )

            if (
                expected_end is None
                and normalized_error.get(
                    "expected_end"
                )
            ):
                expected_end = (
                    normalized_error[
                        "expected_end"
                    ]
                )

            original_errors.append(
                item["original_error"]
            )

        return {
            "relationship_index":
                relationship_index,

            "matched": True,

            "start_variable":
                relationship.get("start"),

            "start_label":
                relationship.get(
                    "start_label"
                ),

            "incorrect_relationship":
                relationship.get("type"),

            "end_variable":
                relationship.get("end"),

            "end_label":
                relationship.get(
                    "end_label"
                ),

            "direction":
                relationship.get(
                    "direction",
                    "OUTGOING"
                ),

            "error_codes":
                error_codes,

            "expected_start":
                expected_start,

            "expected_end":
                expected_end,

            "messages":
                messages,

            "original_relationship":
                dict(relationship),

            "original_errors":
                original_errors
        }