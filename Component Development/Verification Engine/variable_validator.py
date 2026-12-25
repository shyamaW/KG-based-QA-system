class VariableValidator:

    def __init__(self, schema):
        self.schema = schema

    def validate(self, query, report):

        declared = set(query.variables.keys())

        # Check RETURN clause variables
        for item in query.return_items:

            if item["type"] == "variable":

                variable = item["variable"]

                if variable not in declared:

                    report.add_error(
                        "UNDEFINED_VARIABLE",
                        f"Variable '{variable}' is not defined."
                    )

            elif item["type"] == "property":

                variable = item["variable"]

                if variable not in declared:

                    report.add_error(
                        "UNDEFINED_VARIABLE",
                        f"Variable '{variable}' is not defined."
                    )

            elif item["type"] == "function":

                arg = item["argument"]

                if arg in query.variables:
                    continue

                report.add_error(
                    "UNDEFINED_VARIABLE",
                    f"Variable '{arg}' is not defined."
                )

    def _is_defined(self, variable, query):
        return variable in query.variables