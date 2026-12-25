from typing import Any, Optional, Callable
from query_repairs.repair_config import RepairConfig
from query_repairs.repair_pipeline import RepairPipeline
from query_repairs.schema_graph import SchemaGraph
#from query_repairs.repair_manager import RepairManager


class RepairAgent:

    def repair_run (self, user_question, schema_path, generated_cypher, validation_report, parsed_query, validation_function):

        schema_graph= SchemaGraph (schema_path)
        repair_config = RepairConfig ()
        print ("repair stages!!!")
        repair_stages = repair_config.build_repair_stages(
            schema_graph=schema_graph,
        )
    
        '''
        #---------------------- REPAIR ENGINE---------------------
        #repair engine for PATH related problem
        #---------------------------------------------------------
       
        repair_manager = RepairManager(
            schema_graph=schema_graph,
            max_path_length=7,
            max_candidates=14,
            maximum_repair_attempts=2
        )
        repair_result = (
        repair_manager.repair_and_revalidate(
            cypher=generated_cypher,
            parsed_query=parsed_query,
            validation_report=
                validation_report,
            validation_function=
                validation_function
        )
        )
'''
        print ("repair pipeline!!!")
        repair_pipeline = RepairPipeline(
            validation_function=validation_function,
            repair_stages=repair_stages,
            error_logger=None,
            maximum_attempts_per_stage=2,
        )

        pipeline_result = repair_pipeline.run(
            cypher=generated_cypher,
            user_question=user_question,
            # Reuse the validation already performed by the caller.
            initial_validation_report=validation_report,
            initial_parsed_query=parsed_query,
        )
        
        return pipeline_result