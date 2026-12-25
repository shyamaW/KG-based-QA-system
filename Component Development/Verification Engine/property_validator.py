class PropertyValidator:

    def __init__(self, schema):
        self.schema = schema

    def validate(self, query, report):

        for node in query.properties:

            label = node["label"]

            if label not in self.schema.properties:
                continue

            valid_properties = self.schema.properties[label]

            for prop in node["properties"]:

                if prop not in valid_properties:

                    report.add_error(
                        "UNKNOWN_PROPERTY",
                        f"Property '{prop}' does not exist on label '{label}'.",
                        {
                            "label": label,
                            "property": prop,
                            "variable": node["variable"]
                        }
                    )