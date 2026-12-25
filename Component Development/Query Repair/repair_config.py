from query_repairs.label_error_interpreter import LabelErrorInterpreter
from query_repairs.label_candidate_retriever import LabelCandidateRetriever
from query_repairs.label_candidate_ranker import LabelCandidateRanker
from query_repairs.cypher_label_repairer import CypherLabelRepairer
from query_repairs.property_error_interpreter import PropertyErrorInterpreter
from query_repairs.property_candidate_retriever import PropertyCandidateRetriever
from query_repairs.property_candidate_ranker import PropertyCandidateRanker
from query_repairs.cypher_property_repairer import CypherPropertyRepairer
from query_repairs.path_error_interpreter import PathErrorInterpreter
from query_repairs.path_candidate_retriever import PathCandidateRetriever
from query_repairs.path_candidate_ranker import PathCandidateRanker
from query_repairs.cypher_path_repairer import CypherPathRepairer
from query_repairs.return_error_interpreter import ReturnErrorInterpreter
from query_repairs.return_candidate_retriever import ReturnCandidateRetriever
from query_repairs.return_candidate_ranker import ReturnCandidateRanker
from query_repairs.cypher_return_repairer import CypherReturnRepairer
from query_repairs.value_error_interpreter import ValueErrorInterpreter
from query_repairs.value_candidate_retriever import ValueCandidateRetriever
from query_repairs.value_candidate_ranker import ValueCandidateRanker
from query_repairs.cypher_value_repairer import CypherValueRepairer

class RepairConfig:

    def build_repair_stages(self,
        schema_graph
    ):
        """
        Create and return all repair-stage components.
        """

        # ==========================================================
        # Label repair
        # ==========================================================

        label_error_interpreter = (LabelErrorInterpreter())
        label_candidate_retriever = (LabelCandidateRetriever(schema_graph=schema_graph))
        label_candidate_ranker = (LabelCandidateRanker())
        cypher_label_repairer = (CypherLabelRepairer())

        # ==========================================================
        # Property repair
        # ==========================================================

        property_error_interpreter = (PropertyErrorInterpreter() )
        property_candidate_retriever = (PropertyCandidateRetriever(schema_graph=schema_graph))
        property_candidate_ranker = (PropertyCandidateRanker())
        cypher_property_repairer = (CypherPropertyRepairer())

        # ==========================================================
        # path relation repair
        # ==========================================================

        path_error_interpreter = (PathErrorInterpreter())
        path_candidate_retriever = (PathCandidateRetriever(schema_graph=schema_graph))
        path_candidate_ranker = (PathCandidateRanker())
        cypher_path_repairer = (CypherPathRepairer())


        # ==========================================================
        # RETURN repair
        # ==========================================================

        return_error_interpreter = (ReturnErrorInterpreter())
        return_candidate_retriever = (ReturnCandidateRetriever(schema_graph=schema_graph))
        return_candidate_ranker = (ReturnCandidateRanker())
        cypher_return_repairer = (CypherReturnRepairer())

        # ==========================================================
        # Propety-Value repair
        # ==========================================================

        value_error_interpreter = ValueErrorInterpreter()
        value_candidate_retriever = ValueCandidateRetriever()
        value_candidate_ranker = ValueCandidateRanker()
        cypher_value_repairer = CypherValueRepairer()

        return {
            "variable": {
                "interpreter": return_error_interpreter,
                "retriever": return_candidate_retriever,
                "ranker": return_candidate_ranker,
                "repairer": cypher_return_repairer,
                "requires_candidate": True,
            },

            "label": {
                "interpreter": label_error_interpreter,
                "retriever": label_candidate_retriever,
                "ranker": label_candidate_ranker,
                "repairer": cypher_label_repairer,
                "requires_candidate": True,
            },

            "property": {
                "interpreter": property_error_interpreter,
                "retriever": property_candidate_retriever,
                "ranker": property_candidate_ranker,
                "repairer": cypher_property_repairer,
                "requires_candidate": True,
            },
            
            "return": {
                "interpreter": return_error_interpreter,
                "retriever": return_candidate_retriever,
                "ranker": return_candidate_ranker,
                "repairer": cypher_return_repairer,
                "requires_candidate": True,
            },

            "property_value": {
                "interpreter": value_error_interpreter,
                "retriever": value_candidate_retriever,
                "ranker": value_candidate_ranker,
                "repairer": cypher_value_repairer,
                "requires_candidate": True,
            },

            "relationship_path": {
                "interpreter": path_error_interpreter,
                "retriever": path_candidate_retriever,
                "ranker": path_candidate_ranker,
                "repairer": cypher_path_repairer,
                "requires_candidate": True,
            },

        }




