class PathValidator:

    def __init__(self, schema_graph):
        self.graph = schema_graph

    def validate(self, query, report):

        for rel in query.relationships:

            start = rel["start_label"]
            end = rel["end_label"]
            rel_type = rel["type"]

            if not rel_type:
                continue

            # check direct schema edges
            neighbors = self.graph.get_neighbors(start)

            valid = False

            for (target, rtype) in neighbors:

                if target == end and rtype == rel_type:
                    valid = True
                    break

            if not valid:

                report.add_error(
                    "INVALID_SCHEMA_PATH",
                    f"No valid path for '{start}-[{rel_type}]->{end}'",
                    {
                        "start": start,
                        "relationship": rel_type,
                        "end": end
                    }
                )