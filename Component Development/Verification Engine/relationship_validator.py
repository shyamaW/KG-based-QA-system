class RelationshipValidator:

    def __init__(self, schema_cache):
        self.schema = schema_cache

    def validate(self, query, report):

        for rel in query.relationships:

            start = rel["start_label"]
            rel_type = rel["type"]
            end = rel["end_label"]

            # Get relationship direction from visitor
            direction = rel.get("direction", "OUTGOING")

            if not start or not rel_type or not end:
                continue


            # ==========================================================
            # EDITED:
            # For undirected Cypher relationships:
            #
            # MATCH (A)-[:REL]-(B)
            #
            # Cypher does not define start/end direction.
            # Therefore both:
            #
            # (A)-[:REL]->(B)
            # (B)-[:REL]->(A)
            #
            # should be checked.
            # ==========================================================
            if direction == "UNDIRECTED":

                valid = (
                    (rel_type, start, end) in self.schema.relationship_triples
                    or
                    (rel_type, end, start) in self.schema.relationship_triples
                )

            else:

                # ======================================================
                # Normal directed relationship:
                #
                # MATCH (A)-[:REL]->(B)
                #
                # Must exactly match:
                #
                # REL, A, B
                # ======================================================
                valid = (
                    (rel_type, start, end)
                    in self.schema.relationship_triples
                )


            if not valid:

                report.add_error(
                    "INVALID_RELATIONSHIP",
                    f"Relationship '{rel_type}' is not valid between '{start}' and '{end}'",
                    {
                        "relationship": rel_type,
                        "start": start,
                        "end": end,
                        "direction": direction
                    }
                )