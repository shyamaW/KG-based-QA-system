import json
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Optional


class SchemaGraph:
    """
    Represents the Neo4j schema as a traversable graph.

    This class is used by the repair system to:

    1. Check whether an exact schema connection exists.
    2. Find valid direct relationships between labels.
    3. Find valid multi-hop paths between labels.
    4. Preserve the real relationship direction.
    5. Suggest missing nodes and relationships.

    It does not modify Cypher and does not generate validation errors.
    """

    def __init__(self, schema_file: str):
        self.schema_file = Path(schema_file)

        # All node labels found in the schema.
        self.labels: set[str] = set()

        # All relationship types found in the schema.
        self.relationship_types: set[str] = set()

        # Canonical schema triples.
        #
        # Format:
        # (
        #     start_label,
        #     relationship_type,
        #     end_label
        # )
        self.relationship_triples: set[
            tuple[str, str, str]
        ] = set()

        # Outgoing graph:
        #
        # {
        #     "Crop": [
        #         {
        #             "start": "Crop",
        #             "relationship": "HASFERTILISEREVENT",
        #             "end": "Fertiliserevent"
        #         }
        #     ]
        # }
        self.outgoing: dict[
            str,
            list[dict[str, str]]
        ] = defaultdict(list)

        # Incoming graph:
        #
        # {
        #     "Crop": [
        #         {
        #             "start": "Pest",
        #             "relationship": "AFFECT",
        #             "end": "Crop"
        #         }
        #     ]
        # }
        self.incoming: dict[
            str,
            list[dict[str, str]]
        ] = defaultdict(list)

        # Relationship type to all allowed source-target pairs.
        #
        # This supports relationship types such as AFFECT that may
        # have multiple valid source labels.
        self.relationship_definitions: dict[
            str,
            list[dict[str, str]]
        ] = defaultdict(list)

        self.node_properties = {}
        self._load_schema()

    # ==========================================================
    # Schema loading
    # ==========================================================

    def _load_schema(self) -> None:
        """
        Load labels and relationships from the schema JSON.

        Supported relationship structures:

        Structure 1:

        "AFFECT": {
            "start": "Pest",
            "end": "Crop"
        }

        Structure 2:

        "AFFECT": [
            {
                "start": "Pest",
                "end": "Crop"
            },
            {
                "start": "Disease",
                "end": "Crop"
            }
        ]
        """

        if not self.schema_file.exists():
            raise FileNotFoundError(
                f"Schema file does not exist: "
                f"{self.schema_file}"
            )

        try:
            with self.schema_file.open(
                mode="r",
                encoding="utf-8"
            ) as file:
                schema_data = json.load(file)

        except json.JSONDecodeError as error:
            raise ValueError(
                f"Invalid JSON in schema file "
                f"'{self.schema_file}': {error}"
            ) from error

        if not isinstance(schema_data, dict):
            raise ValueError(
                "The schema JSON root must be an object."
            )

        self._load_labels(
            schema_data.get("labels", {})
        )

        self._load_relationships(
            schema_data.get("relationships", {})
        )

        self._load_properties(schema_data)

    def _load_labels(
        self,
        labels_section: Any
    ) -> None:
        """
        Load node labels from the labels section.

        The expected structure is commonly:

        "labels": {
            "Crop": [...],
            "Pest": [...],
            "Disease": [...]
        }
        """

        if labels_section is None:
            return

        if not isinstance(labels_section, dict):
            raise ValueError(
                "The schema 'labels' section must be "
                "a JSON object."
            )

        for label in labels_section.keys():
            if isinstance(label, str) and label.strip():
                self.labels.add(label.strip())

    def _load_relationships(
        self,
        relationships_section: Any
    ) -> None:
        """
        Load every relationship definition from the schema.
        """

        if relationships_section is None:
            return

        if not isinstance(
            relationships_section,
            dict
        ):
            raise ValueError(
                "The schema 'relationships' section must "
                "be a JSON object."
            )

        for relationship_type, definitions in (
            relationships_section.items()
        ):
            if (
                not isinstance(relationship_type, str)
                or not relationship_type.strip()
            ):
                continue

            relationship_type = (
                relationship_type.strip()
            )

            # Support a single source-target definition.
            if isinstance(definitions, dict):
                definitions = [definitions]

            # Support multiple source-target definitions.
            elif isinstance(definitions, list):
                definitions = definitions

            else:
                raise ValueError(
                    f"Relationship '{relationship_type}' "
                    f"must contain an object or list."
                )

            for definition in definitions:
                self._load_relationship_definition(
                    relationship_type,
                    definition
                )

    def _load_relationship_definition(
        self,
        relationship_type: str,
        definition: Any
    ) -> None:
        """
        Load one relationship source-target definition.
        """

        if not isinstance(definition, dict):
            raise ValueError(
                f"Invalid definition for relationship "
                f"'{relationship_type}'."
            )

        start_label = definition.get("start")
        end_label = definition.get("end")

        if (
            not isinstance(start_label, str)
            or not start_label.strip()
        ):
            raise ValueError(
                f"Relationship '{relationship_type}' "
                f"does not contain a valid start label."
            )

        if (
            not isinstance(end_label, str)
            or not end_label.strip()
        ):
            raise ValueError(
                f"Relationship '{relationship_type}' "
                f"does not contain a valid end label."
            )

        self._add_relationship(
            start_label=start_label.strip(),
            relationship_type=relationship_type,
            end_label=end_label.strip()
        )

    def _add_relationship(
        self,
        start_label: str,
        relationship_type: str,
        end_label: str
    ) -> None:
        """
        Add one canonical relationship to the schema graph.
        """

        triple = (
            start_label,
            relationship_type,
            end_label
        )

        # Prevent duplicate schema definitions.
        if triple in self.relationship_triples:
            return

        self.labels.add(start_label)
        self.labels.add(end_label)
        self.relationship_types.add(
            relationship_type
        )

        self.relationship_triples.add(triple)

        edge = {
            "start": start_label,
            "relationship": relationship_type,
            "end": end_label
        }

        self.outgoing[start_label].append(edge)
        self.incoming[end_label].append(edge)

        self.relationship_definitions[
            relationship_type
        ].append({
            "start": start_label,
            "end": end_label
        })

    # ==========================================================
    # Basic schema access
    # ==========================================================

    def label_exists(
        self,
        label: Optional[str]
    ) -> bool:
        """
        Return True when a label exists in the schema.
        """

        if not label:
            return False

        return label in self.labels

    def relationship_exists(
        self,
        relationship_type: Optional[str]
    ) -> bool:
        """
        Return True when a relationship type exists anywhere
        in the schema.
        """

        if not relationship_type:
            return False

        return (
            relationship_type
            in self.relationship_types
        )

    def get_relationship_definitions(
        self,
        relationship_type: str
    ) -> list[dict[str, str]]:
        """
        Return all valid start/end definitions for a relationship.

        Example result:

        [
            {
                "start": "Disease",
                "end": "Crop"
            },
            {
                "start": "Pest",
                "end": "Crop"
            }
        ]
        """

        return list(
            self.relationship_definitions.get(
                relationship_type,
                []
            )
        )

    # ==========================================================
    # Exact relationship checks
    # ==========================================================

    def has_exact_relationship(
        self,
        start_label: str,
        relationship_type: str,
        end_label: str
    ) -> bool:
        """
        Check the exact relationship and direction.

        Example:

        Pest -[:AFFECT]-> Crop
        """

        return (
            start_label,
            relationship_type,
            end_label
        ) in self.relationship_triples

    def has_reverse_relationship(
        self,
        start_label: str,
        relationship_type: str,
        end_label: str
    ) -> bool:
        """
        Check whether the relationship exists in the opposite
        direction.

        Query connection:

            Crop -[:AFFECT]-> Pest

        Schema connection:

            Pest -[:AFFECT]-> Crop
        """

        return (
            end_label,
            relationship_type,
            start_label
        ) in self.relationship_triples

    # ==========================================================
    # Direct connections
    # ==========================================================

    def find_direct_connections(
        self,
        start_label: str,
        end_label: str,
        allow_reverse: bool = True
    ) -> list[dict[str, str]]:
        """
        Find all one-hop schema connections between two labels.

        The result preserves both:

        - the relationship's stored schema direction;
        - the direction used when traversing from start_label
          to end_label.
        """

        connections: list[dict[str, str]] = []

        # Stored forward:
        #
        # start_label -[:REL]-> end_label
        for edge in self.outgoing.get(
            start_label,
            []
        ):
            if edge["end"] != end_label:
                continue

            connections.append({
                "relationship":
                    edge["relationship"],

                "stored_start":
                    edge["start"],

                "stored_end":
                    edge["end"],

                "traversal_start":
                    start_label,

                "traversal_end":
                    end_label,

                "traversal_direction":
                    "FORWARD"
            })

        if allow_reverse:
            # Stored relationship:
            #
            # end_label -[:REL]-> start_label
            #
            # Traversal:
            #
            # start_label <-[:REL]- end_label
            for edge in self.incoming.get(
                start_label,
                []
            ):
                if edge["start"] != end_label:
                    continue

                connections.append({
                    "relationship":
                        edge["relationship"],

                    "stored_start":
                        edge["start"],

                    "stored_end":
                        edge["end"],

                    "traversal_start":
                        start_label,

                    "traversal_end":
                        end_label,

                    "traversal_direction":
                        "REVERSE"
                })

        return connections

    # ==========================================================
    # Graph traversal
    # ==========================================================

    def _get_neighbours(
        self,
        label: str,
        allow_reverse: bool
    ) -> list[dict[str, str]]:
        """
        Return every schema step that can be traversed from
        the given label.
        """

        neighbours: list[dict[str, str]] = []

        # Follow outgoing relationships in their stored direction.
        for edge in self.outgoing.get(label, []):
            neighbours.append({
                "relationship":
                    edge["relationship"],

                "stored_start":
                    edge["start"],

                "stored_end":
                    edge["end"],

                "traversal_start":
                    label,

                "traversal_end":
                    edge["end"],

                "traversal_direction":
                    "FORWARD"
            })

        if allow_reverse:
            # Traverse an incoming relationship backwards while
            # preserving its stored schema direction.
            for edge in self.incoming.get(label, []):
                neighbours.append({
                    "relationship":
                        edge["relationship"],

                    "stored_start":
                        edge["start"],

                    "stored_end":
                        edge["end"],

                    "traversal_start":
                        label,

                    "traversal_end":
                        edge["start"],

                    "traversal_direction":
                        "REVERSE"
                })

        return neighbours

    def find_shortest_paths(
        self,
        start_label: str,
        end_label: str,
        max_depth: int = 6,
        max_paths: int = 20,
        allow_reverse: bool = True
    ) -> list[list[dict[str, str]]]:
        """
        Find all shortest schema paths between two labels.

        This method is the main foundation for repairing missing
        nodes and relationships.

        Example incorrect query fragment:

            (c:Crop)-[:HASSYMPTOM]->(s:Symptom)

        A possible schema path may be:

            Crop
              <-[:ISVARIETYOF]-
            Variety
              -[:HASGROWINGPROBLEMEVENT]->
            Growingproblemevent
              -[:HASSYMPTOM]->
            Symptom

        Each returned path is a list of relationship steps.
        """

        self._validate_path_search_inputs(
            start_label=start_label,
            end_label=end_label,
            max_depth=max_depth,
            max_paths=max_paths
        )

        if start_label == end_label:
            return [[]]

        # Each queue entry contains:
        #
        # current label,
        # current path,
        # labels visited in this path
        queue = deque([
            (
                start_label,
                [],
                {start_label}
            )
        ])

        completed_paths: list[
            list[dict[str, str]]
        ] = []

        shortest_length: Optional[int] = None

        while queue:
            current_label, current_path, visited = (
                queue.popleft()
            )

            if len(current_path) >= max_depth:
                continue

            # Once the shortest length is known, longer paths
            # are not needed by this method.
            if (
                shortest_length is not None
                and len(current_path)
                >= shortest_length
            ):
                continue

            neighbours = self._get_neighbours(
                label=current_label,
                allow_reverse=allow_reverse
            )

            for step in neighbours:
                next_label = step[
                    "traversal_end"
                ]

                # Prevent cycles in a candidate path.
                if next_label in visited:
                    continue

                new_path = current_path + [step]

                if next_label == end_label:
                    if shortest_length is None:
                        shortest_length = len(new_path)

                    if (
                        len(new_path)
                        == shortest_length
                    ):
                        completed_paths.append(
                            new_path
                        )

                    if (
                        len(completed_paths)
                        >= max_paths
                    ):
                        return completed_paths

                    continue

                queue.append(
                    (
                        next_label,
                        new_path,
                        visited | {next_label}
                    )
                )

        return completed_paths
    
    def find_candidate_paths(
        self,
        start_label: str,
        end_label: str,
        max_depth: int = 6,
        max_paths: int = 50,
        allow_reverse: bool = True
    ) -> list[list[dict[str, str]]]:
        """
        Find multiple simple paths between two labels.

        Unlike find_shortest_paths(), this method may return
        longer alternatives.

        These alternatives will later be ranked using evidence
        from the original generated Cypher.
        """

        self._validate_path_search_inputs(
            start_label=start_label,
            end_label=end_label,
            max_depth=max_depth,
            max_paths=max_paths
        )

        if start_label == end_label:
            return [[]]

        paths: list[
            list[dict[str, str]]
        ] = []

        stack = [
            (
                start_label,
                [],
                {start_label}
            )
        ]

        while stack and len(paths) < max_paths:
            current_label, current_path, visited = (
                stack.pop()
            )

            if len(current_path) >= max_depth:
                continue

            neighbours = self._get_neighbours(
                label=current_label,
                allow_reverse=allow_reverse
            )

            # Stable ordering makes tests repeatable.
            neighbours.sort(
                key=lambda step: (
                    step["relationship"],
                    step["traversal_end"],
                    step["traversal_direction"]
                ),
                reverse=True
            )

            for step in neighbours:
                next_label = step[
                    "traversal_end"
                ]

                if next_label in visited:
                    continue

                new_path = current_path + [step]

                if next_label == end_label:
                    paths.append(new_path)

                    if len(paths) >= max_paths:
                        break

                    continue

                stack.append(
                    (
                        next_label,
                        new_path,
                        visited | {next_label}
                    )
                )

        paths.sort(
            key=lambda path: (
                len(path),
                tuple(
                    step["relationship"]
                    for step in path
                ),
                tuple(
                    step["traversal_end"]
                    for step in path
                )
            )
        )

        return paths

    def _validate_path_search_inputs(
        self,
        start_label: str,
        end_label: str,
        max_depth: int,
        max_paths: int
    ) -> None:
        """
        Validate arguments used for path search.
        """

        if not self.label_exists(start_label):
            raise ValueError(
                f"Start label '{start_label}' "
                f"does not exist in the schema."
            )

        if not self.label_exists(end_label):
            raise ValueError(
                f"End label '{end_label}' "
                f"does not exist in the schema."
            )

        if max_depth < 1:
            raise ValueError(
                "max_depth must be at least 1."
            )

        if max_paths < 1:
            raise ValueError(
                "max_paths must be at least 1."
            )

    # ==========================================================
    # Path utilities
    # ==========================================================

    def get_path_labels(
        self,
        path: list[dict[str, str]]
    ) -> list[str]:
        """
        Return all labels in a path in traversal order.
        """

        if not path:
            return []

        labels = [
            path[0]["traversal_start"]
        ]

        for step in path:
            labels.append(
                step["traversal_end"]
            )

        return labels

    def get_path_relationships(
        self,
        path: list[dict[str, str]]
    ) -> list[str]:
        """
        Return all relationship types in a path.
        """

        return [
            step["relationship"]
            for step in path
        ]

    def path_to_text(
        self,
        path: list[dict[str, str]]
    ) -> str:
        """
        Convert a candidate path into readable Cypher-like text.

        This is for inspection and debugging. It does not assign
        variables and is not yet the final Cypher rewriter.
        """

        if not path:
            return ""

        text = (
            f"({path[0]['traversal_start']})"
        )

        for step in path:
            relationship_type = (
                step["relationship"]
            )

            next_label = step[
                "traversal_end"
            ]

            if (
                step["traversal_direction"]
                == "FORWARD"
            ):
                text += (
                    f"-[:{relationship_type}]->"
                    f"({next_label})"
                )

            else:
                text += (
                    f"<-[:{relationship_type}]-"
                    f"({next_label})"
                )

        return text

    def path_to_dict(
        self,
        path: list[dict[str, str]]
    ) -> dict[str, Any]:
        """
        Convert a path into a structured repair candidate.
        """

        return {
            "length": len(path),
            "labels": self.get_path_labels(path),
            "relationships":
                self.get_path_relationships(path),
            "steps": path,
            "text": self.path_to_text(path)
        }

    def get_summary(self) -> dict[str, int]:
        """
        Return basic schema graph statistics.
        """

        return {
            "label_count":
                len(self.labels),

            "relationship_type_count":
                len(self.relationship_types),

            "relationship_definition_count":
                len(self.relationship_triples)
        }
    
    def get_all_labels(self) -> list[str]:
        return sorted(self.labels)

    def _load_properties(
        self,
        schema_data
    ):
        """
        Load node properties from schema_cache.json.

        Final internal structure:

            {
                "Crop": [
                    {
                        "property": "name",
                        "data_type": "STRING"
                    }
                ]
            }
        """

        self.node_properties = {}

        # Possible top-level property containers.
        property_container = (
            schema_data.get("properties")
            or schema_data.get("node_properties")
            or schema_data.get("label_properties")
            or schema_data.get("property_definitions")
        )

        if isinstance(property_container, dict):

            for label, raw_properties in property_container.items():

                properties = self._normalize_schema_properties(
                    raw_properties
                )

                if properties:
                    self.node_properties[str(label)] = properties

        # Support:
        #
        # {
        #     "nodes": {
        #         "Crop": {
        #             "properties": [...]
        #         }
        #     }
        # }
        node_container = (
            schema_data.get("nodes")
            or schema_data.get("labels")
            or schema_data.get("node_labels")
        )

        if isinstance(node_container, dict):

            for label, node_definition in node_container.items():

                if not isinstance(node_definition, dict):
                    continue

                raw_properties = (
                    node_definition.get("properties")
                    or node_definition.get("property_keys")
                    or node_definition.get(
                        "property_definitions"
                    )
                )

                properties = self._normalize_schema_properties(
                    raw_properties
                )

                if properties:

                    existing = self.node_properties.setdefault(
                        str(label),
                        []
                    )

                    existing.extend(properties)

                    self.node_properties[str(label)] = (
                        self._remove_duplicate_properties(
                            existing
                        )
                    )

    def _normalize_schema_properties(
        self,
        raw_properties
    ):
        """
        Normalize different property formats into a common list.
        """

        if raw_properties is None:
            return []

        normalized = []

        # Example:
        #
        # "name"
        if isinstance(raw_properties, str):

            return [{
                "property": raw_properties,
                "data_type": None
            }]

        # Example:
        #
        # ["name", "description"]
        if isinstance(
            raw_properties,
            (list, set, tuple)
        ):

            for item in raw_properties:

                if isinstance(item, str):

                    normalized.append({
                        "property": item,
                        "data_type": None
                    })

                elif isinstance(item, dict):

                    property_name = (
                        item.get("property")
                        or item.get("property_name")
                        or item.get("name")
                        or item.get("key")
                    )

                    if not property_name:
                        continue

                    definition = dict(item)

                    definition["property"] = property_name

                    normalized.append(definition)

            return self._remove_duplicate_properties(
                normalized
            )

        # Example:
        #
        # {
        #     "name": "STRING",
        #     "description": "STRING"
        # }
        if isinstance(raw_properties, dict):

            # This dictionary may itself be one property definition.
            if any(
                key in raw_properties
                for key in [
                    "property",
                    "property_name",
                    "name",
                    "key"
                ]
            ):

                property_name = (
                    raw_properties.get("property")
                    or raw_properties.get("property_name")
                    or raw_properties.get("name")
                    or raw_properties.get("key")
                )

                definition = dict(raw_properties)

                definition["property"] = property_name

                return [definition]

            # Otherwise assume property-name -> metadata.
            for property_name, metadata in raw_properties.items():

                if isinstance(metadata, dict):

                    definition = dict(metadata)

                    definition["property"] = (
                        definition.get("property")
                        or definition.get("property_name")
                        or definition.get("name")
                        or property_name
                    )

                else:

                    definition = {
                        "property": property_name,
                        "data_type": metadata
                    }

                normalized.append(definition)

        return self._remove_duplicate_properties(
            normalized
        )

    def _remove_duplicate_properties(
        self,
        properties
    ):

        unique_properties = []
        seen = set()

        for property_definition in properties:

            if not isinstance(property_definition, dict):
                continue

            property_name = property_definition.get(
                "property"
            )

            if not property_name:
                continue

            normalized_name = (
                str(property_name)
                .strip()
                .lower()
            )

            if normalized_name in seen:
                continue

            seen.add(normalized_name)

            unique_properties.append(
                property_definition
            )

        return unique_properties

    def get_properties_for_label(
        self,
        label
    ):
        """
        Return properties defined for a particular node label.
        """

        if not label:
            return []

        normalized_label = str(label).strip().lower()

        for schema_label, properties in (
            self.node_properties.items()
        ):

            if (
                str(schema_label).strip().lower()
                == normalized_label
            ):
                return properties

        return []

    def get_node_properties(
        self,
        label
    ):
        return self.get_properties_for_label(
            label
        )