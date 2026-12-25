#This validator only checks whether every extracted label exists in the graph schema
class LabelValidator:

    def __init__(self, schema):

        self.schema = schema

    def validate(self, query, report):

        """
        Validate all node labels used in the query.
        """

        for label in query.labels:

            if label not in self.schema.labels:

                report.add_error(

                    "UNKNOWN_LABEL",

                    f"Unknown node label '{label}'."
                )
                
    def add_error(self, code, message, details=None):

        self.valid = False

        self.errors.append({
            "code": code,
            "message": message,
            "details": details or {}
        })