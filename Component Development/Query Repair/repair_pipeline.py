from __future__ import annotations

import inspect
import re
from copy import deepcopy
from dataclasses import asdict, is_dataclass
from typing import Any, Optional


class RepairPipeline:
    """
    Sequential deterministic Cypher repair pipeline.

    Repair order:
        1. Undefined variables
        2. Unknown labels
        3. Unknown properties
        4. Relationship, direction, source/target and graph-path errors
        5. Invalid property values
        6. RETURN-clause errors

    The combined relationship_path stage may perform several repairs because
    one Cypher query can contain several incorrect relationship occurrences.
    """

    STRUCTURAL_RELATIONSHIP_ERROR_CODES = {
        "UNKNOWN_RELATIONSHIP",
        "INVALID_RELATIONSHIP",
        "INVALID_SCHEMA_CONNECTION",
        "INVALID_DIRECTION",
        "INVALID_SCHEMA_PATH",
    }

    REPAIR_SEQUENCE = [
        "variable",
        "label",
        "property",
        "relationship_path",
        "property_value",
        "return",
    ]

    STAGE_ERROR_CODES = {
        "variable": {
            "UNDEFINED_VARIABLE",
        },
        "label": {
            "UNKNOWN_LABEL",
        },
        "property": {
            "UNKNOWN_PROPERTY",
        },
        "relationship_path": {
            "UNKNOWN_RELATIONSHIP",
            "INVALID_RELATIONSHIP",
            "INVALID_SCHEMA_CONNECTION",
            "INVALID_DIRECTION",
            "INVALID_SCHEMA_PATH",
        },
        "property_value": {
            "UNKNOWN_PROPERTY_VALUE",
            "INVALID_PROPERTY_VALUE",
        },
        "return": {
            "UNDEFINED_RETURN_VARIABLE",
            "UNKNOWN_RETURN_PROPERTY",
            "INVALID_RETURN_PROPERTY",
            "INVALID_RETURN_FUNCTION",
            "INVALID_RETURN_EXPRESSION",
            "DUPLICATE_RETURN_ITEM",
        },
    }

    def __init__(
        self,
        validation_function,
        repair_stages: dict[str, dict[str, Any]],
        error_logger=None,
        maximum_attempts_per_stage: int = 2,
    ):
        self.validation_function = validation_function
        self.repair_stages = repair_stages
        self.error_logger = error_logger
        self.maximum_attempts_per_stage = maximum_attempts_per_stage

        # A query can contain several structural relationship errors.
        self.stage_attempt_limits = {
            "relationship_path": 5,
        }

    # ==========================================================
    # Main pipeline
    # ==========================================================

    def run(
        self,
        cypher: str,
        user_question: Optional[str] = None,
        initial_validation_report: Optional[Any] = None,
        initial_parsed_query: Optional[Any] = None,
    ) -> dict[str, Any]:

        if not isinstance(cypher, str) or not cypher.strip():
            return self._build_final_result(
                success=False,
                original_cypher=cypher,
                current_cypher=cypher,
                parsed_query=None,
                validation_report=None,
                remaining_errors=[],
                repair_history=[],
                stage_summaries=[],
                stop_reason="The Cypher query is empty.",
            )

        original_cypher = cypher
        current_cypher = cypher
        repair_history: list[dict[str, Any]] = []
        stage_summaries: list[dict[str, Any]] = []
        cypher_history = {current_cypher.strip()}

        if (
            initial_validation_report is not None
            and initial_parsed_query is not None
        ):
            validation_report = initial_validation_report
            parsed_query = initial_parsed_query
        else:
            validation_result = self._validate_cypher(current_cypher)

            if not validation_result["success"]:
                error = validation_result["error"]
                return self._final_failure(
                    user_question=user_question,
                    original_cypher=original_cypher,
                    current_cypher=current_cypher,
                    parsed_query=None,
                    validation_report=None,
                    remaining_errors=[error],
                    repair_history=repair_history,
                    stage_summaries=stage_summaries,
                    stop_reason=error["message"],
                )

            validation_report = validation_result["validation_report"]
            parsed_query = validation_result["parsed_query"]

        for stage_name in self.REPAIR_SEQUENCE:
            stage_attempts = 0
            repairs_applied = 0
            stage_status = "skipped"
            stage_message = "No matching validation error was found."
            attempt_limit = self._get_stage_attempt_limit(stage_name)

            while stage_attempts < attempt_limit:
                errors = self._extract_errors(validation_report)
                # ==================================================
                # Do not perform path repair using invalid labels
                # ==================================================
                if stage_name == "relationship_path":

                    unknown_label_errors = [
                        error
                        for error in errors
                        if error.get("code") == "UNKNOWN_LABEL"
                    ]

                    if unknown_label_errors:

                        stage_status = "blocked"

                        stage_message = (
                            "Relationship/path repair was skipped "
                            "because UNKNOWN_LABEL errors remain."
                        )

                        break

                selected_error = self._find_stage_error(
                    stage_name=stage_name,
                    errors=errors,
                    parsed_query=parsed_query,
                )

                if selected_error is None:
                    if repairs_applied:
                        stage_status = "completed"
                        stage_message = (
                            "No matching error remains after repair and revalidation."
                        )
                    break

                stage_attempts += 1

                stage_result = self._run_repair_stage(
                    stage_name=stage_name,
                    selected_error=selected_error,
                    current_cypher=current_cypher,
                    parsed_query=parsed_query,
                    validation_report=validation_report,
                    repair_history=repair_history,
                )

                repair_result = stage_result.get("repair_result", {})

                repair_history.append(
                    {
                        "stage": stage_name,
                        "stage_attempt": stage_attempts,
                        "error": selected_error,
                        "cypher_before_repair": current_cypher,
                        "repair_request": stage_result.get("repair_request"),
                        "candidates": stage_result.get("candidates", []),
                        "ranked_candidates": stage_result.get(
                            "ranked_candidates", []
                        ),
                        "best_candidate_group": stage_result.get(
                            "best_candidate_group"
                        ),
                        "best_candidate": stage_result.get("best_candidate"),
                        "repair_result": repair_result,
                    }
                )

                if not repair_result.get("applied", False):
                    stage_status = "failed"
                    stage_message = repair_result.get(
                        "message",
                        f"The '{stage_name}' repair could not be applied.",
                    )
                    break

                repaired_cypher = repair_result.get("repaired_cypher")

                if (
                    not isinstance(repaired_cypher, str)
                    or not repaired_cypher.strip()
                ):
                    stage_status = "failed"
                    stage_message = (
                        "The repair reported success but did not return "
                        "a valid Cypher string."
                    )
                    break

                if repaired_cypher.strip() == current_cypher.strip():
                    stage_status = "failed"
                    stage_message = "The repair did not change the Cypher query."
                    break

                if repaired_cypher.strip() in cypher_history:
                    stage_status = "failed"
                    stage_message = "A cyclic repair sequence was detected."
                    break

                current_cypher = repaired_cypher
                cypher_history.add(current_cypher.strip())
                repairs_applied += 1

                validation_result = self._validate_cypher(current_cypher)

                if not validation_result["success"]:
                    error = validation_result["error"]
                    return self._final_failure(
                        user_question=user_question,
                        original_cypher=original_cypher,
                        current_cypher=current_cypher,
                        parsed_query=None,
                        validation_report=None,
                        remaining_errors=[error],
                        repair_history=repair_history,
                        stage_summaries=stage_summaries,
                        stop_reason=error["message"],
                    )

                validation_report = validation_result["validation_report"]
                parsed_query = validation_result["parsed_query"]
                stage_status = "revalidated"
                stage_message = (
                    "Repair applied successfully and the query was revalidated."
                )

            if stage_attempts >= attempt_limit:
                latest_errors = self._extract_errors(validation_report)
                remaining_stage_error = self._find_stage_error(
                    stage_name=stage_name,
                    errors=latest_errors,
                    parsed_query=parsed_query,
                )

                if remaining_stage_error is not None:
                    stage_status = "attempt_limit_reached"
                    stage_message = (
                        f"The '{stage_name}' stage reached the maximum of "
                        f"{attempt_limit} repair attempts."
                    )
                else:
                    stage_status = "completed"
                    stage_message = "The stage errors were repaired successfully."

            stage_summaries.append(
                {
                    "stage": stage_name,
                    "status": stage_status,
                    "attempts": stage_attempts,
                    "repairs_applied": repairs_applied,
                    "message": stage_message,
                }
            )

        final_result = self._validate_cypher(current_cypher)

        if not final_result["success"]:
            error = final_result["error"]
            return self._final_failure(
                user_question=user_question,
                original_cypher=original_cypher,
                current_cypher=current_cypher,
                parsed_query=None,
                validation_report=None,
                remaining_errors=[error],
                repair_history=repair_history,
                stage_summaries=stage_summaries,
                stop_reason=error["message"],
            )

        final_parsed_query = final_result["parsed_query"]
        final_validation_report = final_result["validation_report"]
        final_errors = self._extract_errors(final_validation_report)

        if not final_errors:
            return self._build_final_result(
                success=True,
                original_cypher=original_cypher,
                current_cypher=current_cypher,
                parsed_query=final_parsed_query,
                validation_report=final_validation_report,
                remaining_errors=[],
                repair_history=repair_history,
                stage_summaries=stage_summaries,
                stop_reason="The final Cypher query passed all validation stages.",
            )

        return self._final_failure(
            user_question=user_question,
            original_cypher=original_cypher,
            current_cypher=current_cypher,
            parsed_query=final_parsed_query,
            validation_report=final_validation_report,
            remaining_errors=final_errors,
            repair_history=repair_history,
            stage_summaries=stage_summaries,
            stop_reason=(
                "The repair pipeline completed, but some validation errors remain."
            ),
        )

    # ==========================================================
    # Stage execution
    # ==========================================================

    def _run_repair_stage(
        self,
        stage_name: str,
        selected_error: dict[str, Any],
        current_cypher: str,
        parsed_query: Any,
        validation_report: Any,
        repair_history: list[dict[str, Any]],
    ) -> dict[str, Any]:

        stage = self.repair_stages.get(stage_name)

        if stage is None:
            return self._failed_stage_result(
                stage_name,
                f"The repair stage '{stage_name}' is not configured.",
            )

        interpreter = stage.get("interpreter")
        retriever = stage.get("retriever")
        ranker = stage.get("ranker")
        repairer = stage.get("repairer")
        requires_candidate = stage.get("requires_candidate", True)

        if interpreter is None or not hasattr(interpreter, "interpret"):
            return self._failed_stage_result(
                stage_name,
                f"The interpreter for '{stage_name}' must provide interpret().",
            )

        if repairer is None or not hasattr(repairer, "repair"):
            return self._failed_stage_result(
                stage_name,
                f"The repairer for '{stage_name}' must provide repair().",
            )

        repair_requests = self._interpret_repair_errors(
            interpreter=interpreter,
            parsed_query=parsed_query,
            validation_report=validation_report,
            selected_error=selected_error,
            stage_name=stage_name,
        )

        repair_requests = self._normalize_repair_requests(
            repair_requests,
            stage_name,
        )

        if not repair_requests:
            return self._failed_stage_result(
                stage_name,
                f"The '{stage_name}' interpreter produced no repair requests.",
            )

        repair_request = self._select_repair_request(
            repair_requests=repair_requests,
            selected_error=selected_error,
            stage_name=stage_name,
        )

        candidate_results: list[Any] = []

        if retriever is not None:
            if not hasattr(retriever, "retrieve"):
                return self._failed_stage_result(
                    stage_name,
                    f"The retriever for '{stage_name}' must provide retrieve().",
                )

            candidate_results = self._retrieve_repair_candidates(
                retriever=retriever,
                repair_request=repair_request,
                repair_requests=repair_requests,
                parsed_query=parsed_query,
                repair_history=repair_history,
                stage_name=stage_name,
            )

        if requires_candidate and not candidate_results:
            return self._failed_stage_result(
                stage_name,
                f"No repair candidate was found for the '{stage_name}' stage.",
                selected_error=selected_error,
                repair_requests=repair_requests,
                repair_request=repair_request,
            )

        if ranker is not None:
            if not hasattr(ranker, "rank"):
                return self._failed_stage_result(
                    stage_name,
                    f"The ranker for '{stage_name}' must provide rank().",
                )

            ranked_results = self._rank_repair_candidates(
                ranker=ranker,
                repair_request=repair_request,
                candidates=candidate_results,
                parsed_query=parsed_query,
                repair_history=repair_history,
                stage_name=stage_name,
            )
        else:
            ranked_results = candidate_results

        best_candidate_group = ranked_results[0] if ranked_results else None

        # Only the combined path ranker uses an outer candidate group.
        if stage_name == "relationship_path":
            best_candidate = self._extract_inner_best_candidate(
                best_candidate_group
            )
        else:
            best_candidate = best_candidate_group

        if requires_candidate and best_candidate is None:
            return self._failed_stage_result(
                stage_name,
                f"No ranked candidate was found for the '{stage_name}' stage.",
                selected_error=selected_error,
                repair_requests=repair_requests,
                repair_request=repair_request,
                candidates=candidate_results,
                ranked_candidates=ranked_results,
                best_candidate_group=best_candidate_group,
            )

        repair_result = self._apply_repair(
            repairer=repairer,
            current_cypher=current_cypher,
            repair_request=repair_request,
            repair_requests=repair_requests,
            candidates=candidate_results,
            ranked_results=ranked_results,
            best_candidate_group=best_candidate_group,
            best_candidate=best_candidate,
            parsed_query=parsed_query,
            repair_history=repair_history,
            stage_name=stage_name,
        )

        # Path-specific fallback:
        # If the existing CypherPathRepairer found a valid ranked candidate
        # but did not produce a changed query, apply the selected path here.
        if (
            stage_name == "relationship_path"
            and not repair_result.get("applied", False)
            and isinstance(best_candidate, dict)
        ):
            fallback_result = self._apply_path_candidate_fallback(
                current_cypher=current_cypher,
                repair_request=repair_request,
                best_candidate=best_candidate,
                parsed_query=parsed_query,
            )

            if fallback_result.get("applied", False):
                repair_result = fallback_result

        return {
            "selected_error": selected_error,
            "repair_requests": repair_requests,
            "repair_request": repair_request,
            "candidates": candidate_results,
            "ranked_candidates": ranked_results,
            "best_candidate_group": best_candidate_group,
            "best_candidate": best_candidate,
            "repair_result": repair_result,
        }

    # ==========================================================
    # Path fallback
    # ==========================================================

    def _apply_path_candidate_fallback(
        self,
        current_cypher: str,
        repair_request: dict[str, Any],
        best_candidate: dict[str, Any],
        parsed_query: Any,
    ) -> dict[str, Any]:
        """
        Apply a ranked direct, direction-only, or multi-hop path candidate
        when CypherPathRepairer returns no changed query.

        It preserves the original endpoint node patterns, including variables
        and inline properties, and generates variables only for intermediate
        nodes.
        """

        original_relationship = repair_request.get(
            "original_relationship", {}
        )

        if not isinstance(original_relationship, dict):
            original_relationship = self._to_dictionary(
                original_relationship
            )

        if not isinstance(original_relationship, dict):
            return self._path_fallback_failure(
                current_cypher,
                "The repair request does not contain an original relationship.",
            )

        relationship_type = original_relationship.get("type")
        start_label = original_relationship.get("start_label")
        end_label = original_relationship.get("end_label")
        start_variable = original_relationship.get("start")
        end_variable = original_relationship.get("end")

        if not relationship_type or not start_label or not end_label:
            return self._path_fallback_failure(
                current_cypher,
                "The original relationship is missing type or endpoint labels.",
            )

        located = self._locate_relationship_fragment(
            cypher=current_cypher,
            relationship_type=relationship_type,
            start_label=start_label,
            end_label=end_label,
            start_variable=start_variable,
            end_variable=end_variable,
        )

        if located is None:
            return self._path_fallback_failure(
                current_cypher,
                "The original relationship fragment could not be located.",
            )

        original_fragment = located["fragment"]
        start_node = located["start_node"]
        end_node = located["end_node"]

        candidate_type = best_candidate.get("candidate_type")

        if candidate_type in {
            "DIRECTION_ONLY",
            "DIRECT",
            "DIRECT_RELATIONSHIP",
            "RELATIONSHIP_REPLACEMENT",
        }:
            replacement_fragment = self._build_direct_candidate_fragment(
                start_node=start_node,
                end_node=end_node,
                candidate=best_candidate,
            )

        elif candidate_type == "MULTI_HOP":
            replacement_fragment = self._build_multihop_candidate_fragment(
                start_node=start_node,
                end_node=end_node,
                candidate=best_candidate,
            )

        else:
            # Some rankers omit candidate_type but provide steps.
            if isinstance(best_candidate.get("steps"), list):
                replacement_fragment = self._build_multihop_candidate_fragment(
                    start_node=start_node,
                    end_node=end_node,
                    candidate=best_candidate,
                )
            else:
                replacement_fragment = self._build_direct_candidate_fragment(
                    start_node=start_node,
                    end_node=end_node,
                    candidate=best_candidate,
                )

        if not replacement_fragment:
            return self._path_fallback_failure(
                current_cypher,
                "The selected path candidate could not be converted to Cypher.",
            )

        repaired_cypher = current_cypher.replace(
            original_fragment,
            replacement_fragment,
            1,
        )

        if repaired_cypher.strip() == current_cypher.strip():
            return self._path_fallback_failure(
                current_cypher,
                "The path fallback did not change the Cypher query.",
            )

        return {
            "success": True,
            "applied": True,
            "repair_applied": True,
            "repair_stage": "relationship_path",
            "original_cypher": current_cypher,
            "repaired_cypher": repaired_cypher,
            "repair_count": 1,
            "repairs": [
                {
                    "repair_kind": "PIPELINE_PATH_FALLBACK",
                    "candidate_type": candidate_type,
                    "candidate_score": best_candidate.get("score"),
                    "selected_path": best_candidate.get("text"),
                    "original_fragment": original_fragment,
                    "replacement_fragment": replacement_fragment,
                }
            ],
            "message": (
                "The ranked path candidate was converted into a complete "
                "Cypher fragment and applied."
            ),
        }

    def _locate_relationship_fragment(
        self,
        cypher: str,
        relationship_type: str,
        start_label: str,
        end_label: str,
        start_variable: Optional[str],
        end_variable: Optional[str],
    ) -> Optional[dict[str, str]]:
        """
        Locate:
            (start node)-[:REL]->(end node)
            (start node)<-[:REL]-(end node)
            (start node)-[:REL]-(end node)

        Node patterns may contain inline properties.
        """

        node_pattern = r"\([^()]*\)"
        rel = re.escape(str(relationship_type))

        pattern = re.compile(
            rf"(?P<start>{node_pattern})"
            rf"(?P<link><-\s*\[\s*:{rel}[^\]]*\]\s*-|"
            rf"-\s*\[\s*:{rel}[^\]]*\]\s*->|"
            rf"-\s*\[\s*:{rel}[^\]]*\]\s*-)"
            rf"(?P<end>{node_pattern})"
        )

        for match in pattern.finditer(cypher):
            start_node = match.group("start")
            end_node = match.group("end")

            if not self._node_matches_endpoint(
                start_node,
                expected_variable=start_variable,
                expected_label=start_label,
            ):
                continue

            if not self._node_matches_endpoint(
                end_node,
                expected_variable=end_variable,
                expected_label=end_label,
            ):
                continue

            return {
                "fragment": match.group(0),
                "start_node": start_node,
                "end_node": end_node,
            }

        return None

    def _node_matches_endpoint(
        self,
        node_text: str,
        expected_variable: Optional[str],
        expected_label: Optional[str],
    ) -> bool:
        if expected_label and not re.search(
            rf":\s*`?{re.escape(expected_label)}`?\b",
            node_text,
        ):
            return False

        if expected_variable:
            inner = node_text[1:-1].lstrip()
            variable_match = re.match(r"`?([A-Za-z_]\w*)`?", inner)

            if not variable_match:
                return False

            if variable_match.group(1) != expected_variable:
                return False

        return True

    def _build_direct_candidate_fragment(
        self,
        start_node: str,
        end_node: str,
        candidate: dict[str, Any],
    ) -> Optional[str]:

        relationship = candidate.get("relationship")

        if not relationship:
            relationships = candidate.get("relationships", [])
            if isinstance(relationships, list) and relationships:
                relationship = relationships[0]

        if not relationship:
            return None

        direction = (
            candidate.get("cypher_direction")
            or candidate.get("selected_direction")
            or candidate.get("direction")
            or "OUTGOING"
        )

        if direction == "INCOMING":
            return f"{start_node}<-[:{relationship}]-{end_node}"

        if direction == "UNDIRECTED":
            return f"{start_node}-[:{relationship}]-{end_node}"

        return f"{start_node}-[:{relationship}]->{end_node}"

    def _build_multihop_candidate_fragment(
        self,
        start_node: str,
        end_node: str,
        candidate: dict[str, Any],
    ) -> Optional[str]:

        steps = candidate.get("steps")

        if not isinstance(steps, list) or not steps:
            return None

        labels = candidate.get("labels", [])
        if not isinstance(labels, list) or len(labels) != len(steps) + 1:
            labels = [steps[0].get("traversal_start")]

            for step in steps:
                labels.append(step.get("traversal_end"))

        if len(labels) != len(steps) + 1:
            return None

        nodes = [start_node]
        used_variables = self._extract_query_variables(
            start_node + " " + end_node
        )

        for index, label in enumerate(labels[1:-1], start=1):
            if not isinstance(label, str) or not label:
                return None

            variable = self._make_unique_variable(
                label=label,
                index=index,
                used_variables=used_variables,
            )
            used_variables.add(variable)
            nodes.append(f"({variable}:{label})")

        nodes.append(end_node)

        fragment = nodes[0]

        for index, step in enumerate(steps):
            relationship = step.get("relationship")
            direction = step.get("cypher_direction", "OUTGOING")

            if not relationship:
                return None

            if direction == "INCOMING":
                connector = f"<-[:{relationship}]-"
            elif direction == "UNDIRECTED":
                connector = f"-[:{relationship}]-"
            else:
                connector = f"-[:{relationship}]->"

            fragment += connector + nodes[index + 1]

        return fragment

    def _extract_query_variables(self, text: str) -> set[str]:
        variables = set()

        for match in re.finditer(
            r"\(\s*`?([A-Za-z_]\w*)`?\s*(?=:|\{|\))",
            text,
        ):
            variables.add(match.group(1))

        return variables

    def _make_unique_variable(
        self,
        label: str,
        index: int,
        used_variables: set[str],
    ) -> str:
        base = re.sub(r"[^A-Za-z0-9_]", "", label).lower()

        if not base or base[0].isdigit():
            base = f"node_{index}"

        candidate = base

        if candidate not in used_variables:
            return candidate

        suffix = index

        while f"{base}_{suffix}" in used_variables:
            suffix += 1

        return f"{base}_{suffix}"

    def _path_fallback_failure(
        self,
        current_cypher: str,
        message: str,
    ) -> dict[str, Any]:
        return {
            "success": False,
            "applied": False,
            "repair_applied": False,
            "repair_stage": "relationship_path",
            "original_cypher": current_cypher,
            "repaired_cypher": [],
            "repairs": [],
            "repair_count": 0,
            "message": message,
        }

    # ==========================================================
    # Adapters
    # ==========================================================

    def _interpret_repair_errors(
        self,
        interpreter: Any,
        parsed_query: Any,
        validation_report: Any,
        selected_error: Optional[dict[str, Any]],
        stage_name: str,
    ) -> list[Any]:

        method = interpreter.interpret
        parameters = set(inspect.signature(method).parameters)
        arguments: dict[str, Any] = {}

        if "parsed_query" in parameters:
            arguments["parsed_query"] = parsed_query
        elif "query" in parameters:
            arguments["query"] = parsed_query

        if "report" in parameters:
            arguments["report"] = validation_report
        elif "validation_report" in parameters:
            arguments["validation_report"] = validation_report

        if "selected_error" in parameters:
            arguments["selected_error"] = selected_error
        if "error" in parameters:
            arguments["error"] = selected_error
        if "grouped_error" in parameters:
            arguments["grouped_error"] = selected_error

        result = method(**arguments)

        if result is None:
            return []

        return result if isinstance(result, list) else [result]

    def _retrieve_repair_candidates(
        self,
        retriever: Any,
        repair_request: dict[str, Any],
        repair_requests: list[dict[str, Any]],
        parsed_query: Any,
        repair_history: list[dict[str, Any]],
        stage_name: str,
    ) -> list[Any]:

        method = retriever.retrieve
        parameters = set(inspect.signature(method).parameters)
        arguments: dict[str, Any] = {}

        if "repair_request" in parameters:
            arguments["repair_request"] = repair_request
        if "repair_requests" in parameters:
            arguments["repair_requests"] = repair_requests
        if "parsed_query" in parameters:
            arguments["parsed_query"] = parsed_query
        elif "query" in parameters:
            arguments["query"] = parsed_query
        if "repair_history" in parameters:
            arguments["repair_history"] = repair_history

        result = method(**arguments) if arguments else method(repair_requests)

        if result is None:
            return []

        return result if isinstance(result, list) else [result]

    def _rank_repair_candidates(
        self,
        ranker: Any,
        repair_request: dict[str, Any],
        candidates: list[Any],
        parsed_query: Any,
        repair_history: list[dict[str, Any]],
        stage_name: str,
    ) -> list[Any]:

        method = ranker.rank
        parameters = set(inspect.signature(method).parameters)
        arguments: dict[str, Any] = {}

        if "repair_request" in parameters:
            arguments["repair_request"] = repair_request
        if "repair_requests" in parameters:
            arguments["repair_requests"] = [repair_request]

        if "candidates" in parameters:
            arguments["candidates"] = candidates
        elif "candidate_results" in parameters:
            arguments["candidate_results"] = candidates
        elif "retrieval_results" in parameters:
            arguments["retrieval_results"] = candidates
        elif "ranked_candidates" in parameters:
            arguments["ranked_candidates"] = candidates

        if "parsed_query" in parameters:
            arguments["parsed_query"] = parsed_query
        elif "query" in parameters:
            arguments["query"] = parsed_query
        if "repair_history" in parameters:
            arguments["repair_history"] = repair_history

        result = method(**arguments) if arguments else method(candidates)

        if result is None:
            return []

        if not isinstance(result, list):
            raise TypeError(
                f"The '{stage_name}' ranker must return a list, "
                f"but returned {type(result).__name__}."
            )

        return result

    def _apply_repair(
        self,
        repairer: Any,
        current_cypher: str,
        repair_request: dict[str, Any],
        repair_requests: list[dict[str, Any]],
        candidates: list[Any],
        ranked_results: list[Any],
        best_candidate_group: Optional[dict[str, Any]],
        best_candidate: Optional[dict[str, Any]],
        parsed_query: Any,
        repair_history: list[dict[str, Any]],
        stage_name: str,
    ) -> dict[str, Any]:

        method = repairer.repair
        parameters = set(inspect.signature(method).parameters)
        arguments: dict[str, Any] = {}

        if "cypher" in parameters:
            arguments["cypher"] = current_cypher
        elif "current_cypher" in parameters:
            arguments["current_cypher"] = current_cypher
        elif "original_cypher" in parameters:
            arguments["original_cypher"] = current_cypher
        else:
            raise TypeError(
                f"The repairer '{repairer.__class__.__name__}' must define "
                "'cypher', 'current_cypher', or 'original_cypher'."
            )

        if "repair_request" in parameters:
            arguments["repair_request"] = repair_request
        if "repair_requests" in parameters:
            arguments["repair_requests"] = repair_requests

        if "candidates" in parameters:
            arguments["candidates"] = candidates
        if "candidate_results" in parameters:
            arguments["candidate_results"] = candidates
        if "retrieval_results" in parameters:
            arguments["retrieval_results"] = candidates

        if "ranked_results" in parameters:
            arguments["ranked_results"] = ranked_results
        elif "ranking_results" in parameters:
            arguments["ranking_results"] = ranked_results
        elif "ranked_candidates" in parameters:
            arguments["ranked_candidates"] = ranked_results

        if "best_candidate_group" in parameters:
            arguments["best_candidate_group"] = best_candidate_group
        if "candidate_group" in parameters:
            arguments["candidate_group"] = best_candidate_group
        if "best_candidate" in parameters:
            arguments["best_candidate"] = best_candidate
        if "candidate" in parameters:
            arguments["candidate"] = best_candidate

        if "parsed_query" in parameters:
            arguments["parsed_query"] = parsed_query
        elif "query" in parameters:
            arguments["query"] = parsed_query
        if "repair_history" in parameters:
            arguments["repair_history"] = repair_history

        result = method(**arguments)

        if result is None:
            return self._failed_repair_result(
                stage_name,
                "The repairer returned no result.",
            )

        if not isinstance(result, dict):
            result = self._to_dictionary(result)

        repaired_cypher = None

        for key in (
            "repaired_cypher",
            "final_cypher",
            "corrected_cypher",
            "updated_cypher",
            "new_cypher",
        ):
            value = result.get(key)
            if isinstance(value, str) and value.strip():
                repaired_cypher = value
                break

        applied = result.get("applied")
        if applied is None:
            applied = result.get("repair_applied")
        if applied is None:
            applied = result.get("success")
        applied = bool(applied)

        repairs = result.get("repairs", [])
        repair_count = result.get("repair_count", 0)

        if not applied:
            if isinstance(repairs, list) and repairs:
                applied = True
            elif isinstance(repair_count, int) and repair_count > 0:
                applied = True

        if applied and not isinstance(repaired_cypher, str):
            repaired_cypher = self._reconstruct_repaired_cypher(
                original_cypher=current_cypher,
                repairs=repairs,
            )

        changed = (
            isinstance(repaired_cypher, str)
            and repaired_cypher.strip()
            and repaired_cypher.strip() != current_cypher.strip()
        )

        if applied and changed:
            result.update(
                {
                    "success": True,
                    "applied": True,
                    "repair_applied": True,
                    "repair_stage": stage_name,
                    "original_cypher": current_cypher,
                    "repaired_cypher": repaired_cypher,
                }
            )
            return result

        return self._failed_repair_result(
            stage_name,
            result.get(
                "message",
                f"The '{stage_name}' repairer did not produce a changed Cypher query.",
            ),
            original_result=result,
        )

    # ==========================================================
    # Error grouping and selection
    # ==========================================================

    def _find_stage_error(
        self,
        stage_name: str,
        errors: list[dict[str, Any]],
        parsed_query: Any = None,
    ) -> Optional[dict[str, Any]]:

        if stage_name == "relationship_path":
            groups = self._group_structural_errors(errors, parsed_query)
            return groups[0] if groups else None

        allowed_codes = self.STAGE_ERROR_CODES.get(stage_name, set())

        for error in errors:
            if isinstance(error, dict) and error.get("code") in allowed_codes:
                return error

        return None

    def _group_structural_errors(
        self,
        errors: list[dict[str, Any]],
        parsed_query: Any,
    ) -> list[dict[str, Any]]:

        groups: dict[Any, dict[str, Any]] = {}

        for error in errors:
            if not isinstance(error, dict):
                continue

            code = error.get("code")

            if code not in self.STRUCTURAL_RELATIONSHIP_ERROR_CODES:
                continue

            details = error.get("details", {})
            if not isinstance(details, dict):
                details = {}

            relationship_index = details.get("relationship_index")

            if relationship_index is None:
                relationship_index = self._find_relationship_index(
                    parsed_query,
                    details,
                )

            key = (
                ("index", relationship_index)
                if relationship_index is not None
                else (
                    "signature",
                    details.get("start")
                    or details.get("actual_start"),
                    details.get("relationship")
                    or details.get("type"),
                    details.get("end")
                    or details.get("actual_end"),
                )
            )

            if key not in groups:
                groups[key] = {
                    "relationship_index": relationship_index,
                    "error_codes": [],
                    "errors": [],
                    "messages": [],
                    "details": {},
                }

            group = groups[key]

            if code not in group["error_codes"]:
                group["error_codes"].append(code)

            group["errors"].append(deepcopy(error))

            message = error.get("message")
            if message and message not in group["messages"]:
                group["messages"].append(message)

            for name, value in details.items():
                if name not in group["details"] or group["details"][name] is None:
                    group["details"][name] = value

        return list(groups.values())

    def _find_relationship_index(
        self,
        parsed_query: Any,
        details: dict[str, Any],
    ) -> Optional[int]:

        relationships = getattr(parsed_query, "relationships", None)

        if relationships is None and isinstance(parsed_query, dict):
            relationships = parsed_query.get("relationships", [])

        if not isinstance(relationships, list):
            return None

        target_type = details.get("relationship") or details.get("type")
        target_start = details.get("start") or details.get("actual_start")
        target_end = details.get("end") or details.get("actual_end")

        for index, relationship in enumerate(relationships):
            if not isinstance(relationship, dict):
                relationship = self._to_dictionary(relationship)

            if target_type and relationship.get("type") != target_type:
                continue

            if target_start and target_start not in {
                relationship.get("start"),
                relationship.get("start_label"),
            }:
                continue

            if target_end and target_end not in {
                relationship.get("end"),
                relationship.get("end_label"),
            }:
                continue

            return index

        return None

    def _select_repair_request(
        self,
        repair_requests: list[dict[str, Any]],
        selected_error: dict[str, Any],
        stage_name: str,
    ) -> dict[str, Any]:

        if not repair_requests:
            raise ValueError(
                f"No repair request is available for the '{stage_name}' stage."
            )

        selected_index = selected_error.get("relationship_index")
        selected_codes = selected_error.get("error_codes", [])

        details = selected_error.get("details", {})
        if selected_index is None and isinstance(details, dict):
            selected_index = details.get("relationship_index")

        if selected_index is not None:
            for request in repair_requests:
                if request.get("relationship_index") == selected_index:
                    return request

        for request in repair_requests:
            request_codes = request.get("error_codes", [])
            if not isinstance(request_codes, list):
                request_codes = [request_codes]

            if any(code in request_codes for code in selected_codes):
                return request

        return repair_requests[0]

    # ==========================================================
    # Candidate helpers
    # ==========================================================

    def _extract_inner_best_candidate(
        self,
        candidate_group: Any,
    ) -> Optional[dict[str, Any]]:

        if not isinstance(candidate_group, dict):
            candidate_group = self._to_dictionary(candidate_group)

        if not isinstance(candidate_group, dict):
            return None

        nested = candidate_group.get("best_candidate")

        if isinstance(nested, dict):
            return nested

        candidates = candidate_group.get("candidates", [])

        if isinstance(candidates, list) and candidates:
            first = candidates[0]
            return first if isinstance(first, dict) else self._to_dictionary(first)

        if candidate_group.get("text") or candidate_group.get("candidate_type"):
            return candidate_group

        return None

    # ==========================================================
    # Validation and normalization
    # ==========================================================

    def _validate_cypher(self, cypher: str) -> dict[str, Any]:
        try:
            result = self.validation_function(cypher)

            if not isinstance(result, tuple) or len(result) != 2:
                raise ValueError(
                    "validation_function must return "
                    "(validation_report, parsed_query)."
                )

            validation_report, parsed_query = result

            return {
                "success": True,
                "validation_report": validation_report,
                "parsed_query": parsed_query,
                "error": None,
            }

        except Exception as exception:
            return {
                "success": False,
                "validation_report": None,
                "parsed_query": None,
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": str(exception),
                    "details": {"cypher": cypher},
                },
            }

    def _extract_errors(self, validation_report: Any) -> list[dict[str, Any]]:
        if validation_report is None:
            return []

        if isinstance(validation_report, dict):
            errors = validation_report.get("errors", [])
        elif hasattr(validation_report, "to_dict"):
            errors = validation_report.to_dict().get("errors", [])
        elif is_dataclass(validation_report):
            errors = asdict(validation_report).get("errors", [])
        elif hasattr(validation_report, "errors"):
            errors = validation_report.errors
        else:
            return []

        if errors is None:
            return []

        if not isinstance(errors, (list, tuple, set)):
            errors = [errors]

        normalized = []

        for error in errors:
            if isinstance(error, dict):
                item = deepcopy(error)
            else:
                item = self._to_dictionary(error)

            item.setdefault("code", "UNKNOWN_VALIDATION_ERROR")
            item.setdefault("message", str(item["code"]))
            item.setdefault("details", {})
            normalized.append(item)

        return normalized

    def _normalize_repair_requests(
        self,
        repair_requests: Any,
        stage_name: str,
    ) -> list[dict[str, Any]]:

        if repair_requests is None:
            return []

        if not isinstance(repair_requests, list):
            repair_requests = [repair_requests]

        normalized: list[dict[str, Any]] = []

        for item in repair_requests:
            if isinstance(item, list):
                normalized.extend(
                    self._normalize_repair_requests(item, stage_name)
                )
                continue

            if not isinstance(item, dict):
                item = self._to_dictionary(item)

            if not isinstance(item, dict):
                raise TypeError(
                    f"The '{stage_name}' interpreter must produce dictionaries."
                )

            normalized.append(item)

        return normalized

    # ==========================================================
    # Reconstruction and result helpers
    # ==========================================================

    def _reconstruct_repaired_cypher(
        self,
        original_cypher: str,
        repairs: Any,
    ) -> Optional[str]:

        if not isinstance(repairs, list) or not repairs:
            return None

        repaired = original_cypher
        changed = False

        for repair in repairs:
            if not isinstance(repair, dict):
                repair = self._to_dictionary(repair)

            original_fragment = repair.get("original_fragment")
            replacement_fragment = repair.get("replacement_fragment")

            if (
                isinstance(original_fragment, str)
                and isinstance(replacement_fragment, str)
                and original_fragment in repaired
            ):
                repaired = repaired.replace(
                    original_fragment,
                    replacement_fragment,
                    1,
                )
                changed = True

        return repaired if changed and repaired != original_cypher else None

    def _get_stage_attempt_limit(self, stage_name: str) -> int:
        return self.stage_attempt_limits.get(
            stage_name,
            self.maximum_attempts_per_stage,
        )

    def _failed_stage_result(
        self,
        stage_name: str,
        message: str,
        selected_error=None,
        repair_requests=None,
        repair_request=None,
        candidates=None,
        ranked_candidates=None,
        best_candidate_group=None,
    ) -> dict[str, Any]:
        return {
            "selected_error": selected_error,
            "repair_requests": repair_requests or [],
            "repair_request": repair_request,
            "candidates": candidates or [],
            "ranked_candidates": ranked_candidates or [],
            "best_candidate_group": best_candidate_group,
            "best_candidate": None,
            "repair_result": self._failed_repair_result(
                stage_name,
                message,
            ),
        }

    def _failed_repair_result(
        self,
        stage_name: str,
        message: str,
        original_result: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        result = dict(original_result or {})
        result.update(
            {
                "success": False,
                "applied": False,
                "repair_applied": False,
                "repair_stage": stage_name,
                "repaired_cypher": [],
                "message": message,
            }
        )
        return result

    def _final_failure(
        self,
        user_question: Optional[str],
        original_cypher: str,
        current_cypher: str,
        parsed_query: Any,
        validation_report: Any,
        remaining_errors: list[dict[str, Any]],
        repair_history: list[dict[str, Any]],
        stage_summaries: list[dict[str, Any]],
        stop_reason: str,
    ) -> dict[str, Any]:

        self._write_error_log(
            user_question=user_question,
            original_cypher=original_cypher,
            current_cypher=current_cypher,
            remaining_errors=remaining_errors,
            repair_history=repair_history,
            stop_reason=stop_reason,
        )

        return self._build_final_result(
            success=False,
            original_cypher=original_cypher,
            current_cypher=current_cypher,
            parsed_query=parsed_query,
            validation_report=validation_report,
            remaining_errors=remaining_errors,
            repair_history=repair_history,
            stage_summaries=stage_summaries,
            stop_reason=stop_reason,
        )

    def _build_final_result(
        self,
        success: bool,
        original_cypher: str,
        current_cypher: str,
        parsed_query: Any,
        validation_report: Any,
        remaining_errors: list[dict[str, Any]],
        repair_history: list[dict[str, Any]],
        stage_summaries: list[dict[str, Any]],
        stop_reason: str,
    ) -> dict[str, Any]:

        repair_count = sum(
            1
            for item in repair_history
            if item.get("repair_result", {}).get("applied", False)
        )

        changed = (
            isinstance(current_cypher, str)
            and current_cypher.strip()
            and current_cypher.strip()
            != original_cypher.strip()
        )

        return {
            "success": success,
            "fully_repaired": success,
            "original_cypher": original_cypher,

            # Latest query after successful repair operations.
            "corrected_cypher": (
                current_cypher
                if changed
                else []
            ),

            # Kept for compatibility with your existing application.
            "repaired_cypher": (
                current_cypher
                if changed
                else []
            ),

            # Only execute this query when all validators pass.
            "executable_cypher": (
                current_cypher
                if success
                else []
            ),

            "repair_count": repair_count,

            "repair_history": self._make_serializable(
                repair_history
            ),

            "stage_summaries": self._make_serializable(
                stage_summaries
            ),

            "remaining_errors": self._make_serializable(
                remaining_errors
            ),

            "parsed_query": self._make_serializable(
                parsed_query
            ),

            "validation_report": self._make_serializable(
                validation_report
            ),

            "stop_reason": stop_reason,
        }

    # ==========================================================
    # Logging and serialization
    # ==========================================================

    def _write_error_log(
        self,
        user_question: Optional[str],
        original_cypher: str,
        current_cypher: str,
        remaining_errors: list[dict[str, Any]],
        repair_history: list[dict[str, Any]],
        stop_reason: str,
    ) -> None:

        if self.error_logger is None:
            return

        entry = {
            "user_question": user_question,
            "original_cypher": original_cypher,
            "last_corrected_cypher": current_cypher,
            "remaining_errors": self._make_serializable(remaining_errors),
            "repair_history": self._make_serializable(repair_history),
            "stop_reason": stop_reason,
        }

        try:
            for method_name in ("log", "write", "save"):
                if hasattr(self.error_logger, method_name):
                    getattr(self.error_logger, method_name)(entry)
                    return
        except Exception as exception:
            print("Unable to write error-repair log:", str(exception))

    def _to_dictionary(self, value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return deepcopy(value)
        if is_dataclass(value):
            return asdict(value)
        if hasattr(value, "to_dict"):
            return value.to_dict()
        if hasattr(value, "__dict__"):
            return {
                key: self._make_serializable(item)
                for key, item in vars(value).items()
                if not key.startswith("_")
            }
        return {"message": str(value)}

    def _make_serializable(self, value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, dict):
            return {
                key: self._make_serializable(item)
                for key, item in value.items()
            }
        if isinstance(value, (list, tuple, set)):
            return [self._make_serializable(item) for item in value]
        if is_dataclass(value):
            return self._make_serializable(asdict(value))
        if hasattr(value, "to_dict"):
            return self._make_serializable(value.to_dict())
        if hasattr(value, "__dict__"):
            return {
                key: self._make_serializable(item)
                for key, item in vars(value).items()
                if not key.startswith("_")
            }
        return str(value)
