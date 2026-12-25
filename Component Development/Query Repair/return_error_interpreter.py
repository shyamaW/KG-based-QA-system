from typing import Any, Optional


class ReturnErrorInterpreter:
    """
    Interprets RETURN-clause validation errors and converts them
    into structured repair requests.

    This class does not retrieve candidates, rank candidates,
    or modify the Cypher query.

    Supported validation errors:
        - UNDEFINED_RETURN_VARIABLE
        - UNDEFINED_VARIABLE
        - UNKNOWN_PROPERTY
        - UNKNOWN_FUNCTION
        - INVALID_RETURN_EXPRESSION
        - DUPLICATE_RETURN_ITEM
    """

    # ==========================================================
    # Constants
    # ==========================================================

    SUPPORTED_ERROR_TYPES = {
        "UNDEFINED_RETURN_VARIABLE",
        "UNDEFINED_VARIABLE",
        "UNKNOWN_PROPERTY",
        "UNKNOWN_FUNCTION",
        "INVALID_RETURN_EXPRESSION",
        "DUPLICATE_RETURN_ITEM",
    }

    ERROR_TYPE_TO_REPAIR_TYPE = {
        "UNDEFINED_RETURN_VARIABLE": "return_variable",
        "UNDEFINED_VARIABLE": "return_property_variable",
        "UNKNOWN_PROPERTY": "return_property",
        "UNKNOWN_FUNCTION": "return_function",
        "INVALID_RETURN_EXPRESSION": "return_expression",
        "DUPLICATE_RETURN_ITEM": "duplicate_return_item",
    }

    # ==========================================================
    # Public methods
    # ==========================================================

    def interpret(
        self,
        validation_report: Any,
        parsed_query: Optional[Any] = None,
    ) -> list[dict[str, Any]]:
        """
        Interpret RETURN-related errors from a validation report.

        Args:
            validation_report:
                ValidationReport object or dictionary containing
                validation errors.

            parsed_query:
                Optional ParsedQuery object. It can be used to enrich
                repair requests with RETURN-item information.

        Returns:
            A list of structured repair requests.

        Example:
            [
                {
                    "repair_stage": "return",
                    "repair_type": "return_variable",
                    "error_type": "UNDEFINED_RETURN_VARIABLE",
                    "invalid_value": "x",
                    "variable": "x",
                    "property": None,
                    "label": None,
                    "function": None,
                    "expression": None,
                    "return_item_index": 0,
                    "error": {...}
                }
            ]
        """

        repair_requests: list[dict[str, Any]] = []

        for error in self._get_errors(validation_report):

            error_type = self._get_error_type(error)

            if not self._is_supported_error(error_type):
                continue

            if not self._is_return_error(error):
                continue

            repair_request = self._build_repair_request(
                error=error,
                error_type=error_type,
                parsed_query=parsed_query,
            )

            if repair_request is not None:
                repair_requests.append(repair_request)

        return repair_requests

    def interpret_error(
        self,
        error: Any,
        parsed_query: Optional[Any] = None,
    ) -> Optional[dict[str, Any]]:
        """
        Interpret one RETURN-clause validation error.
        """

        error_type = self._get_error_type(error)

        if not self._is_supported_error(error_type):
            return None

        if not self._is_return_error(error):
            return None

        return self._build_repair_request(
            error=error,
            error_type=error_type,
            parsed_query=parsed_query,
        )
    
    def supports(self, error: Any) -> bool:
        """
        Check whether this interpreter supports the supplied
        RETURN-clause validation error.
        """

        error_type = self._get_error_type(error)

        return (
            self._is_supported_error(error_type)
            and self._is_return_error(error)
        )
        # ==========================================================
    # Repair-request construction
    # ==========================================================

    def _build_repair_request(
        self,
        error: Any,
        error_type: str,
        parsed_query: Optional[Any],
    ) -> Optional[dict[str, Any]]:
        """
        Build a structured repair request for one validation error.

        Args:
            error:
                Original validation error.

            error_type:
                Normalized validation error type.

            parsed_query:
                Optional ParsedQuery object.

        Returns:
            Structured repair request.
        """

        details = self._get_error_details(error)

        repair_request = {
            "repair_stage": "return",
            "repair_type": self.ERROR_TYPE_TO_REPAIR_TYPE.get(error_type),
            "error_type": error_type,
            "invalid_value": self._get_invalid_value(
                error_type=error_type,
                details=details,
            ),
            "variable": details.get("variable"),
            "property": details.get("property"),
            "label": details.get("label"),
            "function": details.get("function"),
            "expression": details.get("expression"),
            "return_item": details.get("return_item"),
            "return_item_index": self._resolve_return_item_index(
                error_type=error_type,
                details=details,
                parsed_query=parsed_query,
            ),
            "details": details,
            "error": error,
        }

        return repair_request

    def _get_invalid_value(
        self,
        error_type: str,
        details: dict[str, Any],
    ) -> Optional[Any]:
        """
        Extract the invalid value based on the validation error type.

        Args:
            error_type:
                Validation error type.

            details:
                Error metadata.

        Returns:
            Invalid variable, property, function, expression,
            or duplicate item.
        """

        if error_type in {
            "UNDEFINED_RETURN_VARIABLE",
            "UNDEFINED_VARIABLE",
        }:
            return details.get("variable")

        if error_type == "UNKNOWN_PROPERTY":
            return details.get("property")

        if error_type == "UNKNOWN_FUNCTION":
            return details.get("function")

        if error_type == "INVALID_RETURN_EXPRESSION":
            return (
                details.get("expression")
                or details.get("variable")
            )

        if error_type == "DUPLICATE_RETURN_ITEM":
            return (
                details.get("return_item")
                or details.get("item")
                or details.get("expression")
            )

        return None

    # ==========================================================
    # RETURN-item resolution
    # ==========================================================

    def _resolve_return_item_index(
        self,
        error_type: str,
        details: dict[str, Any],
        parsed_query: Optional[Any],
    ) -> Optional[int]:
        """
        Resolve the index of the RETURN item related to an error.

        The method first uses an index supplied by the validator.
        If no index is available, it attempts to find the matching
        item in ParsedQuery.return_items.

        Args:
            error_type:
                Validation error type.

            details:
                Error metadata.

            parsed_query:
                Optional ParsedQuery object.

        Returns:
            Matching RETURN-item index or None.
        """

        supplied_index = details.get("return_item_index")

        if isinstance(supplied_index, int):
            return supplied_index

        return_items = self._get_return_items(parsed_query)

        for index, return_item in enumerate(return_items):

            if self._matches_return_item(
                error_type=error_type,
                details=details,
                return_item=return_item,
            ):
                return index

        return None

    def _matches_return_item(
        self,
        error_type: str,
        details: dict[str, Any],
        return_item: dict[str, Any],
    ) -> bool:
        """
        Check whether a parsed RETURN item matches an error.

        Args:
            error_type:
                Validation error type.

            details:
                Error metadata.

            return_item:
                One item from ParsedQuery.return_items.

        Returns:
            True when the RETURN item corresponds to the error.
        """

        if error_type in {
            "UNDEFINED_RETURN_VARIABLE",
            "UNDEFINED_VARIABLE",
        }:
            return (
                return_item.get("variable")
                == details.get("variable")
            )

        if error_type == "UNKNOWN_PROPERTY":
            return (
                return_item.get("variable")
                == details.get("variable")
                and return_item.get("property")
                == details.get("property")
            )

        if error_type == "UNKNOWN_FUNCTION":
            return (
                return_item.get("function")
                == details.get("function")
            )

        if error_type == "INVALID_RETURN_EXPRESSION":
            return self._matches_invalid_expression(
                details=details,
                return_item=return_item,
            )

        if error_type == "DUPLICATE_RETURN_ITEM":
            return self._matches_duplicate_item(
                details=details,
                return_item=return_item,
            )

        return False

    def _matches_invalid_expression(
        self,
        details: dict[str, Any],
        return_item: dict[str, Any],
    ) -> bool:
        """
        Match an invalid RETURN expression against a parsed item.

        Args:
            details:
                Error metadata.

            return_item:
                Parsed RETURN item.

        Returns:
            True if the expression or fallback variable matches.
        """

        invalid_expression = (
            details.get("expression")
            or details.get("variable")
        )

        if invalid_expression is None:
            return False

        item_expression = (
            return_item.get("expression")
            or return_item.get("text")
            or return_item.get("raw")
            or return_item.get("variable")
        )

        return item_expression == invalid_expression

    def _matches_duplicate_item(
        self,
        details: dict[str, Any],
        return_item: dict[str, Any],
    ) -> bool:
        """
        Match a duplicated RETURN item against a parsed item.

        Args:
            details:
                Error metadata.

            return_item:
                Parsed RETURN item.

        Returns:
            True if the parsed item matches the duplicated item.
        """

        duplicate_value = (
            details.get("return_item")
            or details.get("item")
            or details.get("expression")
        )

        if duplicate_value is None:
            return False

        item_value = (
            return_item.get("text")
            or return_item.get("expression")
            or return_item.get("raw")
            or return_item.get("variable")
        )

        return item_value == duplicate_value

    # ==========================================================
    # Validation-report access
    # ==========================================================

    def _get_errors(self, validation_report: Any) -> list[Any]:
        """
        Extract errors from a ValidationReport object or dictionary.

        Args:
            validation_report:
                Validation report object or dictionary.

        Returns:
            List of validation errors.
        """

        if validation_report is None:
            return []

        if isinstance(validation_report, dict):
            errors = validation_report.get("errors", [])
            return errors if isinstance(errors, list) else []

        errors = getattr(validation_report, "errors", [])
        return errors if isinstance(errors, list) else []

    def _get_error_type(self, error: Any) -> str:
        """
        Extract and normalize the error type.

        Supports dictionary errors and error objects.

        Args:
            error:
                Validation error.

        Returns:
            Uppercase error-type string.
        """

        if isinstance(error, dict):
            value = (
                error.get("error_type")
                or error.get("type")
                or error.get("code")
            )
        else:
            value = (
                getattr(error, "error_type", None)
                or getattr(error, "type", None)
                or getattr(error, "code", None)
            )

        if value is None:
            return ""

        return str(value).strip().upper()

    def _get_error_details(
        self,
        error: Any,
    ) -> dict[str, Any]:
        """
        Extract error metadata.

        Supports errors where metadata is stored under either
        'details', 'metadata', or 'context'.

        Args:
            error:
                Validation error.

        Returns:
            Error metadata dictionary.
        """

        if isinstance(error, dict):
            details = (
                error.get("details")
                or error.get("metadata")
                or error.get("context")
                or {}
            )
        else:
            details = (
                getattr(error, "details", None)
                or getattr(error, "metadata", None)
                or getattr(error, "context", None)
                or {}
            )

        if not isinstance(details, dict):
            return {}

        return details.copy()

    # ==========================================================
    # Parsed-query access
    # ==========================================================

    def _get_return_items(
        self,
        parsed_query: Optional[Any],
    ) -> list[dict[str, Any]]:
        """
        Extract RETURN items from a ParsedQuery object or dictionary.

        Args:
            parsed_query:
                ParsedQuery object or dictionary.

        Returns:
            List of RETURN-item dictionaries.
        """

        if parsed_query is None:
            return []

        if isinstance(parsed_query, dict):
            return_items = parsed_query.get("return_items", [])
        else:
            return_items = getattr(
                parsed_query,
                "return_items",
                [],
            )

        if not isinstance(return_items, list):
            return []

        return [
            item
            for item in return_items
            if isinstance(item, dict)
        ]

    # ==========================================================
    # Support checks
    # ==========================================================

    def _is_supported_error(self, error_type: str) -> bool:
        """
        Determine whether an error type belongs to this repair stage.

        Args:
            error_type:
                Normalized validation error type.

        Returns:
            True if supported; otherwise, False.
        """

        return error_type in self.SUPPORTED_ERROR_TYPES

    def _is_return_error(
        self,
        error: Any,
    ) -> bool:
        """
        Check whether a validation error originated from the
        RETURN clause.

        Args:
            error:
                Validation error object or dictionary.

        Returns:
            True when the error location is RETURN.
        """

        details = self._get_error_details(error)

        location = details.get("location")

        if location is None:
            return False

        return str(location).strip().upper() == "RETURN"