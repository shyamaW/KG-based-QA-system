from typing import Any


class ValueErrorInterpreter:
    """
    Converts UNKNOWN_PROPERTY_VALUE validation warnings into
    deterministic property-value repair requests.

    Currently active:
        - NODE_PATTERN
        - INLINE_NODE_PROPERTY

    Reserved for later:
        - WHERE
    """

    SUPPORTED_ERROR_TYPES = {
        "UNKNOWN_PROPERTY_VALUE",
    }

    INLINE_LOCATIONS = {
        "NODE_PATTERN",
        "INLINE_NODE_PROPERTY",
        "PROPERTY_MAP",
    }

    RESERVED_LOCATIONS = {
        "WHERE",
    }

    def interpret(
        self,
        validation_report: Any,
        parsed_query: Any = None,
    ) -> list[dict[str, Any]]:
        """
        Convert the validation report into property-value repair
        requests.
        """

        repair_requests = []

        errors = self._get_report_errors(validation_report)
        warnings = self._get_report_warnings(validation_report)

        for error in errors + warnings:

            error_type = (
                error.get("code")
                or error.get("error_type")
            )

            if error_type not in self.SUPPORTED_ERROR_TYPES:
                continue

            details = error.get("details", {})

            location = details.get(
                "location",
                "NODE_PATTERN",
            )

            repair_request = {
                "repair_stage": "property_value",
                "repair_type": "property_value",
                "error_type": error_type,
                "invalid_value": details.get("query_value"),
                "query_value": details.get("query_value"),
                "variable": details.get("variable"),
                "label": details.get("label"),
                "property": details.get("property"),
                "location": location,
                "suggestions": details.get("suggestions", []),
                "ranked_suggestions": details.get("ranked_suggestions", []),
                "error": error,
                "details": details,
                "where_support_status": (
                    "reserved"
                    if location in self.RESERVED_LOCATIONS
                    else "not_required"
                ),
            }

            repair_requests.append(repair_request)

        return repair_requests

    def _get_report_errors(
        self,
        validation_report: Any,
    ) -> list[dict[str, Any]]:

        if isinstance(validation_report, dict):
            return validation_report.get("errors", [])

        return getattr(validation_report, "errors", [])

    def _get_report_warnings(
        self,
        validation_report: Any,
    ) -> list[dict[str, Any]]:

        if isinstance(validation_report, dict):
            return validation_report.get("warnings", [])

        return getattr(validation_report, "warnings", [])