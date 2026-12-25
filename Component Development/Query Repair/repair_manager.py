from typing import Any, Callable, Optional

from query_repairs.path_error_interpreter import PathErrorInterpreter
from query_repairs.path_candidate_retriever import PathCandidateRetriever
from query_repairs.path_candidate_ranker import PathCandidateRanker
from query_repairs.cypher_path_repairer import CypherPathRepairer

class RepairManager:
    """
    Coordinates the complete Cypher path-repair process.

    Flow:

        Original Cypher
              ↓
        Original ParsedQuery
              ↓
        Original ValidationReport
              ↓
        PathErrorInterpreter
              ↓
        PathCandidateRetriever
              ↓
        PathCandidateRanker
              ↓
        CypherPathRepairer
              ↓
        ValidationManager.validate(repaired Cypher, schema)
              ↓
        New ValidationReport + New ParsedQuery

    The ValidationManager is responsible for parsing and validating
    the repaired Cypher query.
    """

    def __init__(
        self,
        schema_graph: Any,
        max_path_length: int = 7,
        max_candidates: int = 14,
        maximum_repair_attempts: int = 2
    ):
        """
        Parameters
        ----------
        schema_graph:
            Loaded SchemaGraph object.

        max_path_length:
            Maximum schema path length considered by the candidate
            retriever.

        max_candidates:
            Maximum number of candidates retrieved for each invalid
            relationship.

        maximum_repair_attempts:
            Maximum number of repair and revalidation cycles.
        """

        if schema_graph is None:
            raise ValueError(
                "schema_graph cannot be None."
            )

        if maximum_repair_attempts < 1:
            raise ValueError(
                "maximum_repair_attempts must be at least 1."
            )

        self.schema_graph = schema_graph

        self.maximum_repair_attempts = (
            maximum_repair_attempts
        )

        self.error_interpreter = (
            PathErrorInterpreter()
        )

        self.candidate_retriever = (
            PathCandidateRetriever(
                schema_graph=schema_graph,
                max_path_length=max_path_length,
                max_candidates=max_candidates
            )
        )

        self.candidate_ranker = (
            PathCandidateRanker()
        )

        self.path_repairer = (
            CypherPathRepairer()
        )

    # ==========================================================
    # Public method
    # ==========================================================

    def repair_and_revalidate(
        self,
        cypher: str,
        parsed_query: Any,
        validation_report: Any,
        validation_function: Callable[[str], tuple]
    ) -> dict[str, Any]:
        """
        Repair an invalid Cypher query and validate it again.

        Parameters
        ----------
        cypher:
            Original Cypher query.

        parsed_query:
            ParsedQuery returned by ValidationManager.validate()
            for the original query.

        validation_report:
            ValidationReport returned by ValidationManager.validate()
            for the original query.

        validation_function:
            Function that accepts a Cypher string and returns:

                validation_report, parsed_query

            Example wrapper:

                def validate_cypher(query):
                    return validation_manager.validate(
                        query,
                        schema
                    )

        Returns
        -------
        dict:
            Complete repair and revalidation result.
        """

        if not isinstance(cypher, str):
            raise ValueError(
                "cypher must be a string."
            )

        if not callable(validation_function):
            raise ValueError(
                "validation_function must be callable."
            )

        original_cypher = cypher
        original_validation_report = (
            validation_report
        )

        current_cypher = cypher
        current_parsed_query = parsed_query
        current_validation_report = (
            validation_report
        )

        repair_attempts = []

        # ------------------------------------------------------
        # Query is already valid
        # ------------------------------------------------------

        if self._report_is_valid(
            current_validation_report
        ):
            return {
                "status":
                    "VALID_NO_REPAIR_REQUIRED",

                "success":
                    True,

                "original_cypher":
                    original_cypher,

                "repaired_cypher":
                    original_cypher,

                "repair_applied":
                    False,

                "repair_count":
                    0,

                "attempt_count":
                    0,

                "repairs":
                    [],

                "original_validation_report":
                    self._report_to_dict(
                        original_validation_report
                    ),

                "final_validation_report":
                    self._report_to_dict(
                        original_validation_report
                    ),

                "repair_attempts":
                    []
            }

        # ------------------------------------------------------
        # Repair loop
        # ------------------------------------------------------

        for attempt_number in range(
            1,
            self.maximum_repair_attempts + 1
        ):
            attempt_result = (
                self._run_repair_attempt(
                    attempt_number=
                        attempt_number,

                    cypher=
                        current_cypher,

                    parsed_query=
                        current_parsed_query,

                    validation_report=
                        current_validation_report
                )
            )

            repair_attempts.append(
                attempt_result
            )

            # --------------------------------------------------
            # No repair was applied
            # --------------------------------------------------

            if not attempt_result.get(
                "repair_applied",
                False
            ):
                all_repairs = (
                    self._collect_all_repairs(
                        repair_attempts
                    )
                )

                return {
                    "status":
                        "REPAIR_NOT_APPLIED",

                    "success":
                        False,

                    "original_cypher":
                        original_cypher,

                    "repaired_cypher":
                        current_cypher,

                    "repair_applied":
                        len(all_repairs) > 0,

                    "repair_count":
                        len(all_repairs),

                    "attempt_count":
                        len(repair_attempts),

                    "repairs":
                        all_repairs,

                    "original_validation_report":
                        self._report_to_dict(
                            original_validation_report
                        ),

                    "final_validation_report":
                        self._report_to_dict(
                            current_validation_report
                        ),

                    "repair_attempts":
                        repair_attempts,

                    "reason":
                        attempt_result.get(
                            "reason",
                            "No repair could be applied."
                        )
                }

            repaired_cypher = (
                attempt_result[
                    "repaired_cypher"
                ]
            )

            # --------------------------------------------------
            # Revalidate repaired Cypher
            #
            # ValidationManager.validate() performs parsing
            # internally and returns:
            #
            # validation_report, parsed_query
            # --------------------------------------------------

            try:
                (
                    repaired_validation_report,
                    repaired_parsed_query
                ) = validation_function(
                    repaired_cypher
                )

            except Exception as error:
                attempt_result[
                    "revalidation_success"
                ] = False

                attempt_result[
                    "revalidation_error"
                ] = str(error)

                all_repairs = (
                    self._collect_all_repairs(
                        repair_attempts
                    )
                )

                return {
                    "status":
                        "REVALIDATION_FAILED",

                    "success":
                        False,

                    "original_cypher":
                        original_cypher,

                    "repaired_cypher":
                        repaired_cypher,

                    "repair_applied":
                        True,

                    "repair_count":
                        len(all_repairs),

                    "attempt_count":
                        len(repair_attempts),

                    "repairs":
                        all_repairs,

                    "original_validation_report":
                        self._report_to_dict(
                            original_validation_report
                        ),

                    "final_validation_report":
                        None,

                    "repair_attempts":
                        repair_attempts,

                    "reason":
                        str(error)
                }

            attempt_result[
                "revalidation_success"
            ] = True

            # --------------------------------------------------
            # Add repair records to new validation report
            # --------------------------------------------------

            self._add_repairs_to_report(
                report=
                    repaired_validation_report,

                repairs=
                    attempt_result.get(
                        "repairs",
                        []
                    )
            )

            attempt_result[
                "validation_after_repair"
            ] = self._report_to_dict(
                repaired_validation_report
            )

            # --------------------------------------------------
            # Update current query state
            # --------------------------------------------------

            current_cypher = (
                repaired_cypher
            )

            current_parsed_query = (
                repaired_parsed_query
            )

            current_validation_report = (
                repaired_validation_report
            )

            # --------------------------------------------------
            # Repair successful
            # --------------------------------------------------

            if self._report_is_valid(
                repaired_validation_report
            ):
                all_repairs = (
                    self._collect_all_repairs(
                        repair_attempts
                    )
                )

                return {
                    "status":
                        "REPAIR_SUCCESSFUL",

                    "success":
                        True,

                    "original_cypher":
                        original_cypher,

                    "repaired_cypher":
                        repaired_cypher,

                    "repair_applied":
                        True,

                    "repair_count":
                        len(all_repairs),

                    "attempt_count":
                        len(repair_attempts),

                    "repairs":
                        all_repairs,

                    "original_validation_report":
                        self._report_to_dict(
                            original_validation_report
                        ),

                    "final_validation_report":
                        self._report_to_dict(
                            repaired_validation_report
                        ),

                    "repair_attempts":
                        repair_attempts
                }

            # If the repaired query remains invalid, the loop
            # continues using the newly returned ParsedQuery and
            # ValidationReport.

        # ------------------------------------------------------
        # Maximum attempts reached
        # ------------------------------------------------------

        all_repairs = (
            self._collect_all_repairs(
                repair_attempts
            )
        )

        return {
            "status":
                "MAXIMUM_REPAIR_ATTEMPTS_REACHED",

            "success":
                False,

            "original_cypher":
                original_cypher,

            "repaired_cypher":
                current_cypher,

            "repair_applied":
                len(all_repairs) > 0,

            "repair_count":
                len(all_repairs),

            "attempt_count":
                len(repair_attempts),

            "repairs":
                all_repairs,

            "original_validation_report":
                self._report_to_dict(
                    original_validation_report
                ),

            "final_validation_report":
                self._report_to_dict(
                    current_validation_report
                ),

            "repair_attempts":
                repair_attempts,

            "reason": (
                "The query remained invalid after the maximum "
                "number of repair attempts."
            )
        }

    # ==========================================================
    # Run one repair attempt
    # ==========================================================

    def _run_repair_attempt(
        self,
        attempt_number: int,
        cypher: str,
        parsed_query: Any,
        validation_report: Any
    ) -> dict[str, Any]:
        """
        Run one interpretation, candidate retrieval, candidate
        ranking, and Cypher repair cycle.
        """

        # ------------------------------------------------------
        # 1. Interpret validation errors
        # ------------------------------------------------------

        repair_requests = (
            self.error_interpreter.interpret(
                query=parsed_query,
                report=validation_report
            )
        )

        if not repair_requests:
            return {
                "attempt_number":
                    attempt_number,

                "input_cypher":
                    cypher,

                "repair_applied":
                    False,

                "repair_count":
                    0,

                "repair_requests":
                    [],

                "candidate_results":
                    [],

                "ranked_results":
                    [],

                "repairs":
                    [],

                "repaired_cypher":
                    cypher,

                "reason": (
                    "No path-related validation errors were "
                    "available for repair."
                )
            }

        # ------------------------------------------------------
        # 2. Retrieve schema candidates
        # ------------------------------------------------------

        candidate_results = (
            self.candidate_retriever.retrieve(
                repair_requests
            )
        )

        # ------------------------------------------------------
        # 3. Rank candidates
        # ------------------------------------------------------

        ranked_results = (
            self.candidate_ranker.rank(
                candidate_results
            )
        )

        # ------------------------------------------------------
        # 4. Apply selected candidates
        # ------------------------------------------------------

        repair_result = (
            self.path_repairer.repair(
                cypher=cypher,
                ranked_results=ranked_results
            )
        )

        return {
            "attempt_number":
                attempt_number,

            "input_cypher":
                cypher,

            "repair_requests":
                repair_requests,

            "candidate_results":
                candidate_results,

            "ranked_results":
                ranked_results,

            "repair_applied":
                repair_result.get(
                    "repair_applied",
                    False
                ),

            "repair_count":
                repair_result.get(
                    "repair_count",
                    0
                ),

            "repaired_cypher":
                repair_result.get(
                    "repaired_cypher",
                    cypher
                ),

            "repairs":
                repair_result.get(
                    "repairs",
                    []
                ),

            "reason": (
                "Repair candidates were applied."
                if repair_result.get(
                    "repair_applied",
                    False
                )
                else
                "No candidate could be applied."
            )
        }

    # ==========================================================
    # ValidationReport helpers
    # ==========================================================

    def _report_is_valid(
        self,
        report: Any
    ) -> bool:
        """
        Read the valid value from either a ValidationReport object
        or a dictionary.
        """

        if report is None:
            return False

        if isinstance(report, dict):
            return bool(
                report.get(
                    "valid",
                    False
                )
            )

        return bool(
            getattr(
                report,
                "valid",
                False
            )
        )

    def _report_to_dict(
        self,
        report: Any
    ) -> Optional[dict[str, Any]]:
        """
        Convert a ValidationReport object into a dictionary.
        """

        if report is None:
            return None

        if isinstance(report, dict):
            return dict(report)

        to_dict_method = getattr(
            report,
            "to_dict",
            None
        )

        if callable(to_dict_method):
            return to_dict_method()

        return {
            "valid":
                getattr(
                    report,
                    "valid",
                    False
                ),

            "errors":
                list(
                    getattr(
                        report,
                        "errors",
                        []
                    )
                ),

            "warnings":
                list(
                    getattr(
                        report,
                        "warnings",
                        []
                    )
                ),

            "repairs":
                list(
                    getattr(
                        report,
                        "repairs",
                        []
                    )
                )
        }

    def _add_repairs_to_report(
        self,
        report: Any,
        repairs: list[dict[str, Any]]
    ) -> None:
        """
        Add repair records to ValidationReport.repairs.

        Supports ValidationReport objects and dictionaries.
        """

        if report is None:
            return

        for repair in repairs:

            if not isinstance(
                repair,
                dict
            ):
                continue

            repair_entry = {
                "code":
                    "PATH_REPAIR_APPLIED",

                "message":
                    self._build_repair_message(
                        repair
                    ),

                "details":
                    repair
            }

            # --------------------------------------------------
            # Dictionary report
            # --------------------------------------------------

            if isinstance(report, dict):

                report.setdefault(
                    "repairs",
                    []
                )

                if repair_entry not in report["repairs"]:
                    report["repairs"].append(
                        repair_entry
                    )

                continue

            # --------------------------------------------------
            # ValidationReport with add_repair()
            # --------------------------------------------------

            add_repair_method = getattr(
                report,
                "add_repair",
                None
            )

            if callable(add_repair_method):
                self._call_add_repair(
                    add_repair_method=
                        add_repair_method,

                    repair_entry=
                        repair_entry
                )

                continue

            # --------------------------------------------------
            # ValidationReport with repairs list only
            # --------------------------------------------------

            if not hasattr(
                report,
                "repairs"
            ):
                report.repairs = []

            if repair_entry not in report.repairs:
                report.repairs.append(
                    repair_entry
                )

    def _call_add_repair(
        self,
        add_repair_method: Callable,
        repair_entry: dict[str, Any]
    ) -> None:
        """
        Support different ValidationReport.add_repair() method
        signatures.

        Supported forms:

            add_repair(code, message, details)

            add_repair(message, details)

            add_repair(repair_dictionary)
        """

        try:
            add_repair_method(
                repair_entry["code"],
                repair_entry["message"],
                repair_entry["details"]
            )

            return

        except TypeError:
            pass

        try:
            add_repair_method(
                repair_entry["message"],
                repair_entry["details"]
            )

            return

        except TypeError:
            pass

        add_repair_method(
            repair_entry
        )

    def _build_repair_message(
        self,
        repair: dict[str, Any]
    ) -> str:
        """
        Build a readable repair description.
        """

        incorrect_relationship = (
            repair.get(
                "incorrect_relationship"
            )
        )

        selected_relationship = (
            repair.get(
                "selected_relationship"
            )
        )

        repair_kind = repair.get(
            "repair_kind",
            "PATH_REPAIR"
        )

        if (
            incorrect_relationship
            and selected_relationship
        ):
            return (
                f"Replaced relationship "
                f"'{incorrect_relationship}' with "
                f"'{selected_relationship}' using "
                f"{repair_kind}."
            )

        return (
            f"Applied path repair using "
            f"{repair_kind}."
        )

    # ==========================================================
    # General helpers
    # ==========================================================

    def _collect_all_repairs(
        self,
        repair_attempts: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Collect repair records from every repair attempt.
        """

        repairs = []

        for attempt in repair_attempts:

            attempt_repairs = attempt.get(
                "repairs",
                []
            )

            for repair in attempt_repairs:
                repairs.append(
                    repair
                )

        return repairs