class DirectionValidator:

    def __init__(self, schema_cache):
        self.schema = schema_cache

    def validate(self, query, report):

        for rel in query.relationships:

            start_label = rel["start_label"]
            end_label = rel["end_label"]
            rel_type = rel["type"]

            if not rel_type:
                continue

            schema_rel = self.schema.relationships.get(rel_type)

            if not schema_rel:
                continue

            # ==========================================================
            # Support both old and new schema formats
            # ==========================================================
            if isinstance(schema_rel, dict):
                schema_rel = [schema_rel]

            # ----------------------------------------------------------
            # CASE 1:
            # Is this an exact valid connection?
            # ----------------------------------------------------------
            if any(
                start_label == r["start"] and end_label == r["end"]
                for r in schema_rel
            ):
                continue

            # ----------------------------------------------------------
            # CASE 2:
            # Is this a reversed version of a valid connection?
            # ----------------------------------------------------------
            reversed_match = None

            for r in schema_rel:

                if (
                    start_label == r["end"]
                    and end_label == r["start"]
                ):
                    reversed_match = r
                    break

            if reversed_match:

                report.add_error(
                    "INVALID_DIRECTION",
                    f"Relationship '{rel_type}' has wrong direction between '{start_label}' and '{end_label}'",
                    {
                        "relationship": rel_type,
                        "expected_start": reversed_match["start"],
                        "expected_end": reversed_match["end"],
                        "actual_start": start_label,
                        "actual_end": end_label
                    }
                )

                continue

            # ----------------------------------------------------------
            # CASE 3:
            # Labels cannot be connected by this relationship
            # ----------------------------------------------------------
            report.add_error(
                "INVALID_SCHEMA_CONNECTION",
                f"Relationship '{rel_type}' cannot connect '{start_label}' and '{end_label}'",
                {
                    "relationship": rel_type,
                    "start": start_label,
                    "end": end_label
                }
            )