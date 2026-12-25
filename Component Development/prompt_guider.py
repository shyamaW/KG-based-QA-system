import json
import re

class PromptGuider:
    # ============================================================
    # SCHEMA GUIDANCE
    # ============================================================

    def load_json_file(self, file_path):
        """
        Safely loads a JSON file.

        Returns an empty dictionary when the file cannot be loaded.
        """

        try:
            with open(file_path, "r", encoding="utf-8") as file:
                return json.load(file)

        except FileNotFoundError:
            print(f"JSON file not found: {file_path}")
            return {}

        except json.JSONDecodeError as e:
            print(f"Invalid JSON file {file_path}: {e}")
            return {}

        except Exception as e:
            print(f"Error loading JSON file {file_path}: {e}")
            return {}


    def normalize_text(self, value):
        """
        Normalises text for comparison.

        Example:
            tom_ejc     -> tom ejc
            Bean        -> bean
            control-method -> control method
        """

        if value is None:
            return ""

        value = str(value).lower().strip()

        value = value.replace("_", " ")
        value = value.replace("-", " ")

        value = re.sub(r"[^\w\s]", " ", value)
        value = re.sub(r"\s+", " ", value)

        return value.strip()


    def contains_complete_phrase(self, question, phrase):
        """
        Checks whether a complete word or phrase occurs in the question.

        This prevents:
            rice matching price
            pest matching pesticide accidentally
        """

        normalized_question = self.normalize_text(question)
        normalized_phrase = self.normalize_text(phrase)

        if not normalized_phrase:
            return False

        pattern = (
            r"(?<!\w)"
            + re.escape(normalized_phrase)
            + r"(?!\w)"
        )

        return re.search(pattern, normalized_question) is not None


    def identify_schema_value_matches(
        self,
        question,
        schema_cache,
        properties_to_check=None
    ):
        """
        Finds actual property values mentioned in the question and resolves
        their most appropriate schema labels using the surrounding wording.

        Examples:
            "potato varieties"
                potato    -> Crop.name
                varieties -> Variety keyword entity

            "diseases affecting mango"
                mango -> Crop.name

            "tom_ejc growing season"
                tom_ejc -> Variety.name

        The function first collects all exact KB value matches. It then
        resolves ambiguous values using agriculture-specific sentence
        patterns.
        """

        if properties_to_check is None:
            properties_to_check = ["name"]

        labels = schema_cache.get("labels", {})

        normalized_question = self.normalize_text(question)

        all_matches = []

        # ============================================================
        # 1. FIND ALL EXACT VALUE MATCHES
        # ============================================================

        for label, label_details in labels.items():

            if not isinstance(label_details, dict):
                continue

            values_dictionary = label_details.get("values", {})

            if not isinstance(values_dictionary, dict):
                continue

            for property_name, property_values in values_dictionary.items():

                if property_name not in properties_to_check:
                    continue

                if not isinstance(property_values, list):
                    continue

                for stored_value in property_values:

                    if stored_value is None:
                        continue

                    normalized_value = self.normalize_text(stored_value)

                    if not normalized_value:
                        continue

                    if not self.contains_complete_phrase(
                        normalized_question,
                        normalized_value
                    ):
                        continue

                    match = {
                        "question_value": normalized_value,
                        "stored_value": str(stored_value),
                        "label": label,
                        "property": property_name,
                        "resolution_reason": "Exact knowledge-base value match"
                    }

                    if match not in all_matches:
                        all_matches.append(match)

        if not all_matches:
            return []

        # ============================================================
        # 2. GROUP IDENTICAL VALUES
        # ============================================================

        grouped_matches = {}

        for match in all_matches:

            value = match["question_value"]

            if value not in grouped_matches:
                grouped_matches[value] = []

            grouped_matches[value].append(match)

        resolved_matches = []

        # ============================================================
        # 3. CONTEXT-AWARE DISAMBIGUATION
        # ============================================================

        for value, matches in grouped_matches.items():

            available_labels = {
                match["label"]
                for match in matches
            }

            selected_label = None
            resolution_reason = None

            escaped_value = re.escape(value)

            # --------------------------------------------------------
            # Pattern:
            # potato varieties
            # mango varieties
            # rice varieties
            #
            # The named value represents Crop, while "varieties"
            # represents the related Variety entity.
            # --------------------------------------------------------

            crop_variety_pattern = (
                rf"(?<!\w){escaped_value}(?!\w)"
                rf"(?:\s+\w+){{0,2}}\s+"
                rf"(?:variety|varieties|cultivar|cultivars)(?!\w)"
            )

            if (
                "Crop" in available_labels
                and re.search(crop_variety_pattern, normalized_question)
            ):
                selected_label = "Crop"
                resolution_reason = (
                    f'The phrase "{value} varieties" identifies '
                    f'"{value}" as a Crop and varieties as related '
                    f'Variety entities.'
                )

            # --------------------------------------------------------
            # Pattern:
            # varieties of potato
            # varieties for potato
            # cultivars of rice
            # --------------------------------------------------------

            variety_of_crop_pattern = (
                rf"(?<!\w)"
                rf"(?:variety|varieties|cultivar|cultivars)"
                rf"(?:\s+\w+){{0,2}}\s+"
                rf"(?:of|for)\s+"
                rf"{escaped_value}(?!\w)"
            )

            if (
                selected_label is None
                and "Crop" in available_labels
                and re.search(
                    variety_of_crop_pattern,
                    normalized_question
                )
            ):
                selected_label = "Crop"
                resolution_reason = (
                    f'The phrase "varieties of {value}" identifies '
                    f'"{value}" as a Crop.'
                )

            # --------------------------------------------------------
            # Pattern:
            # potato diseases
            # mango pests
            # rice symptoms
            # potato fertiliser
            #
            # The named value normally represents the Crop.
            # --------------------------------------------------------

            crop_related_terms = (
                r"disease|diseases|pest|pests|symptom|symptoms|"
                r"problem|problems|growing problem|growing problems|"
                r"fertiliser|fertilisers|fertilizer|fertilizers|"
                r"nutrient|nutrients|deficiency|deficiencies|"
                r"season|seasons|soil|soils"
            )

            crop_related_pattern = (
                rf"(?<!\w){escaped_value}(?!\w)"
                rf"(?:\s+\w+){{0,2}}\s+"
                rf"(?:{crop_related_terms})(?!\w)"
            )

            if (
                selected_label is None
                and "Crop" in available_labels
                and re.search(crop_related_pattern, normalized_question)
            ):
                selected_label = "Crop"
                resolution_reason = (
                    f'The value "{value}" modifies a crop-related '
                    f'concept in the question.'
                )

            # --------------------------------------------------------
            # Pattern:
            # season for tom_ejc
            # season of bg_352
            #
            # When the value only occurs as Variety.name, preserve it
            # as Variety.
            # --------------------------------------------------------

            if (
                selected_label is None
                and len(available_labels) == 1
            ):
                selected_label = next(iter(available_labels))
                resolution_reason = (
                    "The value exists under only one schema label."
                )

            # --------------------------------------------------------
            # Crop has priority for unresolved agricultural entity
            # ambiguity because crop names commonly appear in questions
            # such as "potato varieties" or "mango diseases".
            # --------------------------------------------------------

            if (
                selected_label is None
                and "Crop" in available_labels
            ):
                selected_label = "Crop"
                resolution_reason = (
                    f'The value "{value}" occurs under multiple labels; '
                    f'Crop was selected as the agricultural subject.'
                )

            # --------------------------------------------------------
            # Otherwise keep the first available exact match.
            # --------------------------------------------------------

            if selected_label is None:
                selected_label = matches[0]["label"]
                resolution_reason = (
                    "The first exact knowledge-base value match was used."
                )

            # Keep only matches belonging to the resolved label.
            for match in matches:

                if match["label"] != selected_label:
                    continue

                resolved_match = dict(match)
                resolved_match["resolution_reason"] = resolution_reason

                if resolved_match not in resolved_matches:
                    resolved_matches.append(resolved_match)

        return resolved_matches


    def identify_keyword_entities(
        self,
        question,
        entity_keywords
    ):
        """
        Detects schema concepts using entity keywords.

        Example:
            varieties -> Variety
            symptoms  -> Symptom
            control methods -> Controlmethod
        """

        detected_entities = []

        for label, keywords in entity_keywords.items():

            if not isinstance(keywords, list):
                continue

            # Longer phrases are checked first.
            sorted_keywords = sorted(
                keywords,
                key=lambda keyword: len(str(keyword)),
                reverse=True
            )

            for keyword in sorted_keywords:

                if self.contains_complete_phrase(question, keyword):

                    if label not in detected_entities:
                        detected_entities.append(label)

                    break

        return detected_entities


    def group_value_matches_by_text(self, value_matches):
        """
        Groups matches having the same property value.

        Example:
            bean -> Crop.name
            bean -> Variety.name

        produces:
            {
                "bean": [
                    {...Crop...},
                    {...Variety...}
                ]
            }
        """

        grouped_matches = {}

        for match in value_matches:

            question_value = match["question_value"]

            if question_value not in grouped_matches:
                grouped_matches[question_value] = []

            grouped_matches[question_value].append(match)

        return grouped_matches


    def get_resolved_value_labels(self, value_matches):
        """
        Returns labels discovered through actual KB values.

        Example:
            bean -> Crop.name

        returns:
            ["Crop"]
        """

        resolved_labels = []

        for match in value_matches:

            label = match["label"]

            if label not in resolved_labels:
                resolved_labels.append(label)

        return resolved_labels


    def merge_detected_entities(
        self,
        keyword_entities,
        value_matches
    ):
        """
        Combines keyword-based labels and value-based labels.

        Actual value matches are placed first because they are more
        specific than general concept keywords.
        """

        detected_entities = []

        value_labels = self.get_resolved_value_labels(
            value_matches
        )

        for label in value_labels:
            if label not in detected_entities:
                detected_entities.append(label)

        for label in keyword_entities:
            if label not in detected_entities:
                detected_entities.append(label)

        return detected_entities


    def find_relevant_schema_paths(
        self,
        detected_entities,
        schema_paths,
        maximum_paths=5
    ):
        """
        Finds predefined paths that contain the detected entities.

        First:
            Select paths matching at least two detected entities.

        Fallback:
            If no such path exists, select paths matching one entity.

        No ranking or intent detection is performed.
        """

        if not detected_entities:
            return []

        detected_set = set(detected_entities)

        strong_matches = []
        fallback_matches = []

        for path_definition in schema_paths:

            path_entities = set(
                path_definition.get("entities", [])
            )

            matched_entities = detected_set.intersection(
                path_entities
            )

            path_value = path_definition.get("path")

            if not path_value:
                continue

            result = {
                "name": path_definition.get(
                    "name",
                    "Unnamed schema path"
                ),
                "entities": path_definition.get(
                    "entities",
                    []
                ),
                "path": path_value,
                "matched_entities": list(matched_entities)
            }

            if len(matched_entities) >= 2:
                strong_matches.append(result)

            elif len(matched_entities) == 1:
                fallback_matches.append(result)

        if strong_matches:
            return strong_matches[:maximum_paths]

        return fallback_matches[:maximum_paths]


    def create_value_guidance(
        self,
        value_matches
    ):
        """
        Creates explicit LLM guidance from actual KB value matches.

        Example:
            "bean" matches Crop.name

        Guidance:
            Treat "bean" as Crop.
            Do not treat it as Variety.
            Filter c.name = "bean".
        """

        if not value_matches:
            return []

        lines = [
            "Resolved knowledge-base values:"
        ]

        grouped_matches = self.group_value_matches_by_text(
            value_matches
        )

        for question_value, matches in grouped_matches.items():

            unique_labels = []

            for match in matches:
                if match["label"] not in unique_labels:
                    unique_labels.append(match["label"])

            # Only one label contains this value.
            if len(unique_labels) == 1:

                match = matches[0]

                label = match["label"]
                property_name = match["property"]
                stored_value = match["stored_value"]


                lines.append(
                    f'- "{question_value}" is an existing value of '
                    f'{label}.{property_name}.'
                )

                lines.append(
                    f'- Treat "{question_value}" as a {label} entity.'
                )

            # The value genuinely exists under multiple labels.
            else:
                label_descriptions = []

                for match in matches:
                    description = (
                        f'{match["label"]}.{match["property"]}'
                    )

                    if description not in label_descriptions:
                        label_descriptions.append(description)

                lines.append(
                    f'- "{question_value}" occurs under multiple schema '
                    f'entities: {", ".join(label_descriptions)}.'
                )

                lines.append(
                    f'- Use the question wording and provided schema paths '
                    f'to select the appropriate entity for '
                    f'"{question_value}".'
                )

        return lines


    def generate_schema_guidance(
        self,
        question,
        schema_cache_path="/var/www/html/schema_cache.json",
        schema_path_file="/var/www/html/schema_path.json"
    ):
        """
        Main guidance-generation method.

        It:
            1. Loads schema_cache.json.
            2. Loads schema_path.json.
            3. Finds actual KB values in the question.
            4. Finds schema concepts using keywords.
            5. Selects relevant predefined paths.
            6. Produces concise guidance for the LLM.
        """

        schema_cache = self.load_json_file(
            schema_cache_path
        )

        path_data = self.load_json_file(
            schema_path_file
        )

        if not schema_cache:
            return {
                "guidance_text": (
                    "Schema-cache guidance is unavailable. "
                    "Use only the Neo4j schema provided by LangChain."
                ),
                "value_matches": [],
                "keyword_entities": [],
                "detected_entities": [],
                "relevant_paths": []
            }

        entity_keywords = path_data.get(
            "entity_keywords",
            {}
        )

        schema_paths = path_data.get(
            "paths",
            []
        )

        # --------------------------------------------------------
        # 1. Find actual values, such as bean -> Crop.name
        # --------------------------------------------------------
        value_matches = self.identify_schema_value_matches(
            question=question,
            schema_cache=schema_cache,
            properties_to_check=["name"]
        )

        # --------------------------------------------------------
        # 2. Find concepts, such as varieties -> Variety
        # --------------------------------------------------------
        keyword_entities = self.identify_keyword_entities(
            question=question,
            entity_keywords=entity_keywords
        )

        # --------------------------------------------------------
        # 3. Combine both sources
        # --------------------------------------------------------
        detected_entities = self.merge_detected_entities(
            keyword_entities=keyword_entities,
            value_matches=value_matches
        )

        # --------------------------------------------------------
        # 4. Find possible paths
        # --------------------------------------------------------
        relevant_paths = self.find_relevant_schema_paths(
            detected_entities=detected_entities,
            schema_paths=schema_paths,
            maximum_paths=5
        )

        # --------------------------------------------------------
        # 5. Format guidance
        # --------------------------------------------------------
        guidance_lines = []

        value_guidance = self.create_value_guidance(
            value_matches
        )

        if value_guidance:
            guidance_lines.extend(value_guidance)
            guidance_lines.append("")

        if detected_entities:
            guidance_lines.append(
                "Possible schema entities detected:"
            )

            guidance_lines.append(
                "- " + ", ".join(detected_entities)
            )

        else:
            guidance_lines.append(
                "No question-specific schema entities were detected."
            )

        if relevant_paths:
            guidance_lines.append("")
            guidance_lines.append(
                "Possible schema paths:"
            )

            for index, path_details in enumerate(
                relevant_paths,
                start=1
            ):
                guidance_lines.append(
                    f'{index}. {path_details["path"]}'
                )

            guidance_lines.append("")
            guidance_lines.append(
                "Use these paths only when they are relevant to "
                "the user question."
            )

            guidance_lines.append(
                "Preserve the labels, relationships, intermediate "
                "nodes, and relationship directions exactly."
            )

        else:
            guidance_lines.append("")
            guidance_lines.append(
                "No predefined schema path was identified. "
                "Use the provided Neo4j schema."
            )

        guidance_lines.append("")
        guidance_lines.append(
            "Do not invent labels, relationships, properties, "
            "or relationship directions."
        )

        guidance_text = "\n".join(
            guidance_lines
        )

        return {
            "guidance_text": guidance_text,
            "value_matches": value_matches,
            "keyword_entities": keyword_entities,
            "detected_entities": detected_entities,
            "relevant_paths": relevant_paths
        }