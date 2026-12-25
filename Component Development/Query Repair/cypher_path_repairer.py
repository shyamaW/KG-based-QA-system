import re
from typing import Any, Optional


class CypherPathRepairer:
    """
    Repairs invalid Cypher relationship paths using ranked
    schema candidates.

    Input:
        - Original Cypher query.
        - Ranked candidate results produced by
          PathCandidateRanker.

    Output:
        - Repaired Cypher query.
        - Detailed repair records.

    Supported repairs:
        1. Direct relationship replacement.
        2. Relationship-direction correction.
        3. Multi-hop path replacement.

    This class does not:
        - validate the repaired query;
        - rank candidates;
        - retrieve schema paths;
        - execute the query.
    """

    def __init__(
        self,
        intermediate_variable_prefix: str = "repair_node"
    ):
        """
        Parameters
        ----------
        intermediate_variable_prefix:
            Prefix used when generating variables for intermediate
            nodes in multi-hop path repairs.
        """

        self.intermediate_variable_prefix = (
            intermediate_variable_prefix
        )

    # ==========================================================
    # Public methods
    # ==========================================================

    def repair(
        self,
        cypher: str,
        ranked_results: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """
        Apply all selected path repairs to a Cypher query.

        Parameters
        ----------
        cypher:
            Original Cypher query.

        ranked_results:
            Results returned by PathCandidateRanker.rank().

        Returns
        -------
        dict:
            {
                "original_cypher": ...,
                "repaired_cypher": ...,
                "repair_applied": True/False,
                "repair_count": ...,
                "repairs": [...]
            }
        """

        if not isinstance(cypher, str):
            raise ValueError(
                "cypher must be a string."
            )

        if not isinstance(ranked_results, list):
            raise ValueError(
                "ranked_results must be a list."
            )

        original_cypher = cypher
        repaired_cypher = cypher
        repairs = []

        # Process later relationships first where possible.
        #
        # This reduces the chance that an earlier replacement
        # changes string positions needed by a later repair.
        sorted_results = sorted(
            ranked_results,
            key=lambda result: (
                result.get(
                    "relationship_index",
                    -1
                )
                if result.get(
                    "relationship_index"
                ) is not None
                else -1
            ),
            reverse=True
        )

        for ranked_result in sorted_results:

            if not isinstance(ranked_result, dict):
                continue

            repair_result = self.repair_one(
                cypher=repaired_cypher,
                ranked_result=ranked_result
            )

            repaired_cypher = repair_result[
                "repaired_cypher"
            ]

            if repair_result["repair_applied"]:
                repairs.append(
                    repair_result["repair_record"]
                )

        repairs.reverse()

        return {
            "original_cypher":
                original_cypher,

            "repaired_cypher":
                repaired_cypher,

            "repair_applied":
                len(repairs) > 0,

            "repair_count":
                len(repairs),

            "repairs":
                repairs
        }

    def repair_one(
        self,
        cypher: str,
        ranked_result: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Apply one ranked path repair.
        """

        if not isinstance(cypher, str):
            raise ValueError(
                "cypher must be a string."
            )

        if not isinstance(ranked_result, dict):
            raise ValueError(
                "ranked_result must be a dictionary."
            )

        best_candidate = ranked_result.get(
            "best_candidate"
        )

        if not best_candidate:
            return self._no_repair_result(
                cypher=cypher,
                ranked_result=ranked_result,
                reason=(
                    "No best candidate was available."
                )
            )

        start_variable = ranked_result.get(
            "start_variable"
        )

        end_variable = ranked_result.get(
            "end_variable"
        )

        start_label = ranked_result.get(
            "start_label"
        )

        end_label = ranked_result.get(
            "end_label"
        )

        incorrect_relationship = ranked_result.get(
            "incorrect_relationship"
        )

        if not start_variable or not end_variable:
            return self._no_repair_result(
                cypher=cypher,
                ranked_result=ranked_result,
                reason=(
                    "Start or end variables are missing."
                )
            )

        candidate_type = best_candidate.get(
            "candidate_type"
        )

        if candidate_type in {
            "DIRECT",
            "DIRECTION_ONLY"
        }:

            return self._repair_direct_relationship(
                cypher=cypher,
                ranked_result=ranked_result,
                candidate=best_candidate,
                start_variable=start_variable,
                start_label=start_label,
                end_variable=end_variable,
                end_label=end_label,
                incorrect_relationship=
                    incorrect_relationship
            )

        if candidate_type == "MULTI_HOP":

            return self._repair_multi_hop_path(
                cypher=cypher,
                ranked_result=ranked_result,
                candidate=best_candidate,
                start_variable=start_variable,
                start_label=start_label,
                end_variable=end_variable,
                end_label=end_label,
                incorrect_relationship=
                    incorrect_relationship
            )

        return self._no_repair_result(
            cypher=cypher,
            ranked_result=ranked_result,
            reason=(
                f"Unsupported candidate type: "
                f"{candidate_type}"
            )
        )

    # ==========================================================
    # Direct relationship repair
    # ==========================================================

    def _repair_direct_relationship(
        self,
        cypher: str,
        ranked_result: dict[str, Any],
        candidate: dict[str, Any],
        start_variable: str,
        start_label: Optional[str],
        end_variable: str,
        end_label: Optional[str],
        incorrect_relationship: Optional[str]
    ) -> dict[str, Any]:
        """
        Replace one invalid relationship with a valid direct
        relationship.
        """

        candidate_relationship = candidate.get(
            "relationship"
        )

        candidate_direction = candidate.get(
            "cypher_direction",
            "OUTGOING"
        )

        if not candidate_relationship:
            return self._no_repair_result(
                cypher=cypher,
                ranked_result=ranked_result,
                reason=(
                    "The selected candidate does not contain "
                    "a relationship type."
                )
            )

        located_path = self._find_relationship_path(
            cypher=cypher,
            start_variable=start_variable,
            end_variable=end_variable,
            incorrect_relationship=
                incorrect_relationship
        )

        if not located_path:
            return self._no_repair_result(
                cypher=cypher,
                ranked_result=ranked_result,
                reason=(
                    "The invalid relationship fragment could "
                    "not be found in the Cypher query."
                )
            )

        original_fragment = located_path[
            "full_fragment"
        ]

        start_node_text = located_path[
            "start_node"
        ]

        end_node_text = located_path[
            "end_node"
        ]

        relationship_properties = located_path.get(
            "relationship_properties"
        )

        relationship_variable = located_path.get(
            "relationship_variable"
        )

        new_relationship_pattern = (
            self._build_relationship_pattern(
                relationship_type=
                    candidate_relationship,
                direction=candidate_direction,
                relationship_variable=
                    relationship_variable,
                relationship_properties=
                    relationship_properties
            )
        )

        replacement_fragment = (
            start_node_text
            + new_relationship_pattern
            + end_node_text
        )

        repaired_cypher = (
            cypher[:located_path["start_position"]]
            + replacement_fragment
            + cypher[located_path["end_position"]:]
        )

        repair_record = self._build_repair_record(
            ranked_result=ranked_result,
            candidate=candidate,
            repair_kind="DIRECT_PATH_REPAIR",
            original_fragment=original_fragment,
            replacement_fragment=
                replacement_fragment
        )

        return {
            "original_cypher":
                cypher,

            "repaired_cypher":
                repaired_cypher,

            "repair_applied":
                True,

            "repair_record":
                repair_record,

            "reason":
                "Direct relationship repair applied."
        }

    # ==========================================================
    # Multi-hop path repair
    # ==========================================================

    def _repair_multi_hop_path(
        self,
        cypher: str,
        ranked_result: dict[str, Any],
        candidate: dict[str, Any],
        start_variable: str,
        start_label: Optional[str],
        end_variable: str,
        end_label: Optional[str],
        incorrect_relationship: Optional[str]
    ) -> dict[str, Any]:
        """
        Replace an invalid direct relationship with a valid
        multi-hop schema path.
        """

        steps = candidate.get(
            "steps",
            []
        )

        labels = candidate.get(
            "labels",
            []
        )

        if not steps:
            return self._no_repair_result(
                cypher=cypher,
                ranked_result=ranked_result,
                reason=(
                    "The selected multi-hop candidate has "
                    "no path steps."
                )
            )

        located_path = self._find_relationship_path(
            cypher=cypher,
            start_variable=start_variable,
            end_variable=end_variable,
            incorrect_relationship=
                incorrect_relationship
        )

        if not located_path:
            return self._no_repair_result(
                cypher=cypher,
                ranked_result=ranked_result,
                reason=(
                    "The invalid relationship fragment could "
                    "not be found in the Cypher query."
                )
            )

        original_fragment = located_path[
            "full_fragment"
        ]

        start_node_text = located_path[
            "start_node"
        ]

        end_node_text = located_path[
            "end_node"
        ]

        intermediate_labels = candidate.get(
            "intermediate_labels",
            []
        )

        if not intermediate_labels and len(labels) > 2:
            intermediate_labels = labels[1:-1]

        intermediate_variables = (
            self._generate_intermediate_variables(
                cypher=cypher,
                relationship_index=ranked_result.get(
                    "relationship_index"
                ),
                count=len(steps) - 1
            )
        )

        replacement_fragment = (
            self._build_multi_hop_fragment(
                start_node_text=start_node_text,
                end_node_text=end_node_text,
                steps=steps,
                intermediate_labels=
                    intermediate_labels,
                intermediate_variables=
                    intermediate_variables
            )
        )

        repaired_cypher = (
            cypher[:located_path["start_position"]]
            + replacement_fragment
            + cypher[located_path["end_position"]:]
        )

        repair_record = self._build_repair_record(
            ranked_result=ranked_result,
            candidate=candidate,
            repair_kind="MULTI_HOP_PATH_REPAIR",
            original_fragment=original_fragment,
            replacement_fragment=
                replacement_fragment
        )

        repair_record["generated_variables"] = (
            intermediate_variables
        )

        return {
            "original_cypher":
                cypher,

            "repaired_cypher":
                repaired_cypher,

            "repair_applied":
                True,

            "repair_record":
                repair_record,

            "reason":
                "Multi-hop path repair applied."
        }

    # ==========================================================
    # Cypher fragment location
    # ==========================================================

    def _find_relationship_path(
        self,
        cypher: str,
        start_variable: str,
        end_variable: str,
        incorrect_relationship: Optional[str]
    ) -> Optional[dict[str, Any]]:
        """
        Find a relationship path between two known variables.

        Supports:

            (a:Label)-[:TYPE]->(b:Label)

            (a)<-[:TYPE]-(b)

            (a)-[r:TYPE]->(b)

            (a)-[r:TYPE {property: value}]->(b)

            (a)-[:TYPE]-(b)
        """

        escaped_start_variable = re.escape(
            start_variable
        )

        escaped_end_variable = re.escape(
            end_variable
        )

        # Node patterns are intentionally permissive.
        #
        # They preserve the complete original node text,
        # including labels and properties.
        start_node_pattern = (
            rf"\(\s*{escaped_start_variable}"
            rf"\b[^)]*\)"
        )

        end_node_pattern = (
            rf"\(\s*{escaped_end_variable}"
            rf"\b[^)]*\)"
        )

        relationship_pattern = (
            r"(?P<left_arrow><-|-)"
            r"\s*"
            r"\["
            r"(?P<relationship_content>[^\]]*)"
            r"\]"
            r"\s*"
            r"(?P<right_arrow>->|-)"
        )

        complete_pattern = re.compile(
            rf"(?P<start_node>{start_node_pattern})"
            rf"\s*"
            rf"{relationship_pattern}"
            rf"\s*"
            rf"(?P<end_node>{end_node_pattern})",
            re.IGNORECASE | re.DOTALL
        )

        for match in complete_pattern.finditer(
            cypher
        ):

            relationship_content = match.group(
                "relationship_content"
            )

            parsed_relationship = (
                self._parse_relationship_content(
                    relationship_content
                )
            )

            relationship_type = (
                parsed_relationship.get(
                    "relationship_type"
                )
            )

            if (
                incorrect_relationship
                and relationship_type
                and relationship_type.upper()
                != incorrect_relationship.upper()
            ):
                continue

            return {
                "start_position":
                    match.start(),

                "end_position":
                    match.end(),

                "full_fragment":
                    match.group(0),

                "start_node":
                    match.group(
                        "start_node"
                    ),

                "end_node":
                    match.group(
                        "end_node"
                    ),

                "left_arrow":
                    match.group(
                        "left_arrow"
                    ),

                "right_arrow":
                    match.group(
                        "right_arrow"
                    ),

                "relationship_content":
                    relationship_content,

                "relationship_variable":
                    parsed_relationship.get(
                        "relationship_variable"
                    ),

                "relationship_type":
                    relationship_type,

                "relationship_properties":
                    parsed_relationship.get(
                        "relationship_properties"
                    )
            }

        return None

    def _parse_relationship_content(
        self,
        relationship_content: str
    ) -> dict[str, Optional[str]]:
        """
        Parse the content inside a Cypher relationship pattern.

        Examples:

            :AFFECT

            r:AFFECT

            r:AFFECT {confidence: 0.9}

            :AFFECT {source: 'document'}
        """

        content = relationship_content.strip()

        relationship_properties = None

        property_match = re.search(
            r"(\{.*\})",
            content,
            re.DOTALL
        )

        if property_match:
            relationship_properties = (
                property_match.group(1).strip()
            )

            content_without_properties = (
                content[:property_match.start()]
                + content[property_match.end():]
            ).strip()

        else:
            content_without_properties = content

        relationship_variable = None
        relationship_type = None

        if ":" in content_without_properties:

            before_colon, after_colon = (
                content_without_properties.split(
                    ":",
                    1
                )
            )

            before_colon = before_colon.strip()
            after_colon = after_colon.strip()

            if before_colon:
                relationship_variable = before_colon

            # Remove alternative relationship types or
            # variable-length suffix if present.
            relationship_type = re.split(
                r"[|*]",
                after_colon,
                maxsplit=1
            )[0].strip()

        elif content_without_properties:

            relationship_variable = (
                content_without_properties.strip()
            )

        return {
            "relationship_variable":
                relationship_variable,

            "relationship_type":
                relationship_type,

            "relationship_properties":
                relationship_properties
        }

    # ==========================================================
    # Cypher construction
    # ==========================================================

    def _build_relationship_pattern(
        self,
        relationship_type: str,
        direction: str,
        relationship_variable: Optional[str] = None,
        relationship_properties: Optional[str] = None
    ) -> str:
        """
        Construct a Cypher relationship pattern.
        """

        relationship_content = ""

        if relationship_variable:
            relationship_content += (
                relationship_variable
            )

        relationship_content += (
            f":{relationship_type}"
        )

        if relationship_properties:
            relationship_content += (
                f" {relationship_properties}"
            )

        normalized_direction = (
            direction
            or "OUTGOING"
        ).upper()

        if normalized_direction == "INCOMING":
            return (
                f"<-[{relationship_content}]-"
            )

        if normalized_direction == "UNDIRECTED":
            return (
                f"-[{relationship_content}]-"
            )

        return (
            f"-[{relationship_content}]->"
        )

    def _build_multi_hop_fragment(
        self,
        start_node_text: str,
        end_node_text: str,
        steps: list[dict[str, Any]],
        intermediate_labels: list[str],
        intermediate_variables: list[str]
    ) -> str:
        """
        Construct a complete multi-hop Cypher path.
        """

        fragment = start_node_text

        for step_index, step in enumerate(steps):

            relationship_type = step.get(
                "relationship"
            )

            direction = step.get(
                "cypher_direction",
                "OUTGOING"
            )

            relationship_pattern = (
                self._build_relationship_pattern(
                    relationship_type=
                        relationship_type,
                    direction=direction
                )
            )

            is_last_step = (
                step_index
                == len(steps) - 1
            )

            if is_last_step:
                next_node = end_node_text

            else:
                intermediate_variable = (
                    intermediate_variables[
                        step_index
                    ]
                )

                intermediate_label = (
                    intermediate_labels[
                        step_index
                    ]
                    if step_index
                    < len(intermediate_labels)
                    else None
                )

                next_node = self._build_node_pattern(
                    variable=intermediate_variable,
                    label=intermediate_label
                )

            fragment += (
                relationship_pattern
                + next_node
            )

        return fragment

    def _build_node_pattern(
        self,
        variable: str,
        label: Optional[str]
    ) -> str:
        """
        Construct a Cypher node pattern.
        """

        if label:
            return f"({variable}:{label})"

        return f"({variable})"

    # ==========================================================
    # Variable generation
    # ==========================================================

    def _generate_intermediate_variables(
        self,
        cypher: str,
        relationship_index: Optional[int],
        count: int
    ) -> list[str]:
        """
        Generate unique variables for inserted intermediate nodes.
        """

        generated_variables = []

        existing_variables = set(
            re.findall(
                r"\(\s*([A-Za-z_][A-Za-z0-9_]*)",
                cypher
            )
        )

        safe_relationship_index = (
            relationship_index
            if relationship_index is not None
            else 0
        )

        for position in range(count):

            base_variable = (
                f"{self.intermediate_variable_prefix}_"
                f"{safe_relationship_index}_"
                f"{position + 1}"
            )

            variable = base_variable
            suffix = 1

            while variable in existing_variables:
                variable = (
                    f"{base_variable}_{suffix}"
                )
                suffix += 1

            existing_variables.add(variable)

            generated_variables.append(
                variable
            )

        return generated_variables

    # ==========================================================
    # Repair records
    # ==========================================================

    def _build_repair_record(
        self,
        ranked_result: dict[str, Any],
        candidate: dict[str, Any],
        repair_kind: str,
        original_fragment: str,
        replacement_fragment: str
    ) -> dict[str, Any]:
        """
        Build a detailed repair record.
        """

        return {
            "relationship_index":
                ranked_result.get(
                    "relationship_index"
                ),

            "repair_kind":
                repair_kind,

            "start_variable":
                ranked_result.get(
                    "start_variable"
                ),

            "start_label":
                ranked_result.get(
                    "start_label"
                ),

            "end_variable":
                ranked_result.get(
                    "end_variable"
                ),

            "end_label":
                ranked_result.get(
                    "end_label"
                ),

            "incorrect_relationship":
                ranked_result.get(
                    "incorrect_relationship"
                ),

            "selected_relationship":
                candidate.get(
                    "relationship"
                ),

            "selected_candidate_type":
                candidate.get(
                    "candidate_type"
                ),

            "selected_direction":
                candidate.get(
                    "cypher_direction"
                ),

            "selected_path":
                candidate.get(
                    "text"
                ),

            "candidate_score":
                candidate.get(
                    "score"
                ),

            "candidate_rank":
                candidate.get(
                    "rank"
                ),

            "original_fragment":
                original_fragment,

            "replacement_fragment":
                replacement_fragment,

            "error_codes":
                ranked_result.get(
                    "error_codes",
                    []
                ),

            "selection_reason":
                ranked_result.get(
                    "selection_reason"
                )
        }

    def _no_repair_result(
        self,
        cypher: str,
        ranked_result: dict[str, Any],
        reason: str
    ) -> dict[str, Any]:
        """
        Return a result when no repair can be applied.
        """

        return {
            "original_cypher":
                cypher,

            "repaired_cypher":
                cypher,

            "repair_applied":
                False,

            "repair_record":
                None,

            "relationship_index":
                ranked_result.get(
                    "relationship_index"
                ),

            "reason":
                reason
        }