class ReturnValidator:

    def __init__(self, schema_cache):
        self.schema = schema_cache

    def validate(self, query, report):

        for item in query.return_items:

            item_type = item.get("type")

            # ----------------------------
            # CASE 1: VARIABLE
            # ----------------------------
            if item_type == "variable":

                var = item.get("variable")

                if var not in query.variables:

                    report.add_error(
                        "UNDEFINED_RETURN_VARIABLE",
                        f"Variable '{var}' in RETURN is not defined in MATCH.",
                        {
                            "location": "RETURN",
                            "variable": var
                        }
                    )

            # ----------------------------
            # CASE 2: PROPERTY
            # ----------------------------
            elif item_type == "property":

                var = item.get("variable")
                prop = item.get("property")

                label = query.variables.get(var)

                if not label:

                    report.add_error(
                        "UNDEFINED_VARIABLE",
                        f"Variable '{var}' in RETURN is not defined.",
                        {"location": "RETURN","variable": var}
                    )
                    continue

                # check schema property
                allowed_props = self.schema.properties.get(label, set())

                if prop not in allowed_props:

                    report.add_error(
                        "UNKNOWN_PROPERTY",
                        f"Property '{prop}' does not exist on label '{label}'.",
                        {
                            "location": "RETURN",
                            "label": label,
                            "property": prop,
                            "variable": var
                        }
                    )

            # ----------------------------
            # CASE 3: FUNCTION
            # ----------------------------
            elif item_type == "function":

                func = item.get("function")

                allowed_functions = {
                    "count", "collect", "sum", "avg", "min", "max"
                }

                if func not in allowed_functions:

                    report.add_error(
                        "UNKNOWN_FUNCTION",
                        f"Function '{func}' is not supported.",
                        {
                            "location": "RETURN",
                            "function": func
                        }
                    )

            # ----------------------------
            # CASE 4: RAW / fallback
            # ----------------------------
            else:
                # safe fallback: treat as variable check
                var = item.get("variable")

                if var and var not in query.variables:

                    report.add_error(
                        "INVALID_RETURN_EXPRESSION",
                        f"Invalid RETURN expression '{var}'.",
                        {
                            "location": "RETURN",
                            "expression": var
                        }
                    )