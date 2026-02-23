"""
Helper para criar eventos com event_index automático.
Usado internamente pelo Orchestrator.
"""
from typing import Dict, Any, Literal
from datetime import datetime

from robot.schema.orchestrator_models import OrchestratorEvent

def create_event(
    event_index: int,
    stage: Literal["READ", "NORMALIZE", "PARSE", "VALIDATE", "AUDIT"],
    status: Literal["SUCCESS", "FAILURE", "WARNING", "PROCESSING"],
    details: Dict[str, Any],
    error_policy: Literal["ABORT", "CONTINUE", "RETRY"] = "ABORT"
) -> OrchestratorEvent:
    """
    Factory para criar eventos com event_index gerenciado automaticamente.
    Garante ordenação estável mesmo com timestamps idênticos.
    """
    return OrchestratorEvent(
        event_index=event_index,
        stage=stage,
        status=status,
        timestamp=datetime.now(),
        details=details,
        error_policy=error_policy
    )
