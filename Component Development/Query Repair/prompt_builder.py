import json


class PromptBuilder:

    """
    Builds the prompt for the Semantic Repair Agent.

    Inputs:
        - Original Cypher query
        - Validation report
        - Schema cache

    Output:
        - Prompt string
    """

    def build(self, cypher, validation_report, schema_cache):

        prompt = []

        # ============================================================
        # ROLE
        # ============================================================
        prompt.append(
            "You are an expert Neo4j Cypher query repair assistant."
        )

        prompt.append(
            "Your task is to repair ONLY the errors reported by the validator."
        )

        prompt.append(
            "Preserve the original user intent."
        )

        prompt.append(
            "Do NOT introduce new labels, relationships or properties."
        )

        prompt.append(
            "Return ONLY the corrected Cypher query."
        )

        # ============================================================
        # ORIGINAL QUERY
        # ============================================================

        prompt.append("\n==============================")
        prompt.append("ORIGINAL CYPHER QUERY")
        prompt.append("==============================")

        prompt.append(cypher)

        # ============================================================
        # VALIDATION REPORT
        # ============================================================

        prompt.append("\n==============================")
        prompt.append("VALIDATION REPORT")
        prompt.append("==============================")

        prompt.extend(
            self._format_validation_report(validation_report)
        )

        # ============================================================
        # GRAPH SCHEMA
        # ============================================================

        prompt.append("\n==============================")
        prompt.append("GRAPH SCHEMA")
        prompt.append("==============================")

        prompt.extend(
            self._format_schema(schema_cache)
        )

        # ============================================================
        # REPAIR RULES
        # ============================================================

        prompt.append("\n==============================")
        prompt.append("REPAIR RULES")
        prompt.append("==============================")

        prompt.append(
            "1. Fix ONLY the reported errors."
        )

        prompt.append(
            "2. Do NOT modify correct parts of the query."
        )

        prompt.append(
            "3. Preserve variable names whenever possible."
        )

        prompt.append(
            "4. Preserve query structure unless a structural error is reported."
        )

        prompt.append(
            "5. If property value suggestions are available, prefer the first suggestion."
        )

        prompt.append(
            "6. Do not explain your reasoning."
        )

        prompt.append(
            "7. Return ONLY the corrected Cypher query."
        )

        return "\n".join(prompt)

    # ============================================================
    # VALIDATION REPORT
    # ============================================================

    def _format_validation_report(self, report):

        lines = []

        if report.valid:
            lines.append("Validator Status : VALID")
        else:
            lines.append("Validator Status : INVALID")

        if report.errors:

            lines.append("\nErrors:")

            for error in report.errors:

                lines.extend(
                    self._format_issue(error)
                )

        if report.warnings:

            lines.append("\nWarnings:")

            for warning in report.warnings:

                lines.extend(
                    self._format_issue(warning)
                )

        return lines

    # ============================================================
    # FORMAT ONE ISSUE
    # ============================================================

    def _format_issue(self, issue):

        lines = []

        lines.append("--------------------------------")

        lines.append(
            f"Code : {issue['code']}"
        )

        lines.append(
            f"Message : {issue['message']}"
        )

        details = issue.get("details", {})

        for key, value in details.items():

            lines.append(
                f"{key} : {value}"
            )

        return lines

    # ============================================================
    # SCHEMA
    # ============================================================

    def _format_schema(self, schema):

        lines = []

        # -----------------------
        # Labels
        # -----------------------

        lines.append("Node Labels")

        for label in sorted(schema.labels):

            props = sorted(
                schema.properties.get(label, [])
            )

            lines.append(
                f"- {label}"
            )

            if props:

                lines.append(
                    f"    Properties : {', '.join(props)}"
                )

        # -----------------------
        # Relationships
        # -----------------------

        lines.append("\nRelationships")

        for rel, info in schema.relationships.items():

            lines.append(

                f"- ({info['start']})"
                f"-[:{rel}]->"
                f"({info['end']})"

            )

        return lines