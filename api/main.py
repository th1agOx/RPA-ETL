"""
FastAPI application entry point.
Handles PDF ingestion with strict separation of concerns:
- API validates input and dispatches
- Orchestrator makes all business decisions
- No persistence or fiscal validation at API layer
"""
from datetime import datetime
from typing import Annotated
from fastapi import FastAPI, UploadFile, File, Form, Depends, HTTPException, status
from fastapi.responses import JSONResponse

from rpa_config import settings
from api.schemas import ProcessResponse, HealthResponse, BusinessContext, AuditTrailResponse
from api.dependencies import validate_pdf_file, parse_business_context
from robot.audit_store import audit_store

# Initialize FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="RPA ETL API for fiscal document extraction and orchestration",
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
)


@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    """
    Health check endpoint.
    Returns service status and basic diagnostics.
    """
    # TODO: Add actual health checks (Redis, DB, etc.) in future milestones
    return HealthResponse(
        status="healthy",
        version=settings.APP_VERSION,
        checks={
            "api": True,
            # "redis": False,  # Will be added in Milestone 4
            # "audit_store": False,  # Will be added in Milestone 2
        }
    )


@app.post("/v1/process/pdf", response_model=ProcessResponse, status_code=status.HTTP_202_ACCEPTED, tags=["Processing"])
async def process_pdf(
    file: Annotated[UploadFile, File(description="PDF file to process")],
    context: Annotated[BusinessContext, Depends(parse_business_context)]
):
    """
    Process a PDF document through the complete RPA pipeline.
    
    **Request Format (multipart/form-data):**
    - `file`: PDF file (max 10MB)
    - `context`: JSON string with business context
    
    **Example:**
    ```bash
    curl -X POST http://localhost:8000/v1/process/pdf \\
      -F "file=@invoice.pdf" \\
      -F 'context={"tenant_id":"acme-corp","pipeline":"enterprise"}'
    ```
    
    **Flow:**
    1. Validate file format and size
    2. Parse and validate business context
    3. Execute Orchestrator pipeline (READ → NORMALIZE → PARSE → VALIDATE)
    4. Persist audit events to Redis
    5. Return 202 Accepted with execution details
    
    **Observability:**
    - All stages emit OpenTelemetry spans (Milestone 3 Phase 2)
    - Events stored in audit trail (7-day TTL)
    - Trust score calculated and returned
    """
    try:
        pdf_bytes = await validate_pdf_file(file)

        from robot.orchestrator import Orchestrator
        
        # Initialize Orchestrator
        orchestrator = Orchestrator()
        
        # Execute pipeline
        result = orchestrator.process(
            input_data=pdf_bytes,
            context={
                "trace_id": context.trace_id,
                "execution_id": context.execution_id,
                "tenant_id": context.tenant_id
            }
        )
        
        # Persist audit events to Redis (hot layer)
        audit_store.save_events(
            execution_id=result.execution_id,
            events=result.events
        )
        
        # Determine response message based on result
        response_message = f"Processing completed with status '{result.status}'"
        
        if result.status == "success":
            response_message += f" | Trust Score: {result.trust_score:.2f}"
        elif result.status == "partial":
            response_message += f" | Trust Score: {result.trust_score:.2f} | {len(result.validation_issues)} issues detected"
        elif result.status == "error":
            response_message += " | Check audit trail for error details"

        status_mapping = {
            "success" : "completed",
            "partial" : "completed",
            "error" : "failed"
        }

        api_status = status_mapping.get(result.status, "failed")
        
        return ProcessResponse(
            execution_id=result.execution_id,
            status=api_status,
            message=response_message,
            trace_id=result.trace_id,
            timestamp=result.end_time or datetime.now()
        )
        
    except HTTPException:
        raise
    except Exception as e:
        # Log unexpected errors but still return structured response
        import traceback
        error_detail = traceback.format_exc() if settings.DEBUG else str(e)
        
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal processing error: {error_detail}"
        )
  

@app.get("/v1/audit/{execution_id}", response_model=AuditTrailResponse, tags=["Audit"])
async def get_audit_trail(execution_id: str):
    """
    Recupera a trilha de auditoria imutável de uma execução.
    
    **Fonte de Verdade para Event Sourcing:**
    - Eventos ordenados por event_index (proteção contra timestamps idênticos)
    - Redis como hot layer (TTL: 7 dias mínimo)
    - Interface pluggable preparada para migração futura
    
    **Retorna:**
    - Lista completa de eventos
    - Status final derivado dos eventos
    - Trust score calculado a partir dos detalhes de validação
    """
    events = audit_store.get_events(execution_id)
    
    if not events:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution ID '{execution_id}' not found or expired. Check Redis TTL configuration."
        )
    
    # Deriva status final dos eventos
    final_status = "success"
    if any(e.status == "FAILURE" for e in events):
        final_status = "error"
    elif any(e.status == "WARNING" for e in events):
        final_status = "partial"
    
    # Extrai trust_score do evento VALIDATE (se existir)
    trust_score = 1.0
    validate_events = [e for e in events if e.stage == "VALIDATE" and e.status == "SUCCESS"]
    if validate_events:
        trust_score = validate_events[-1].details.get("trust_score", 1.0)

    formatted_event = [evt.model_dump() for evt in events]
    
    return AuditTrailResponse(
        execution_id=execution_id,
        tenant_id="derived-from-context",  # TODO: Extrair de metadata quando disponível
        trace_id="derived-from-context",   # TODO: Extrair de metadata quando disponível
        start_time=events[0].timestamp,
        end_time=events[-1].timestamp,
        final_status=final_status,
        trust_score=trust_score,
        events=formatted_event
    )


@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    """
    Global exception handler for unexpected errors.
    """
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": "Internal server error",
            "error": str(exc) if settings.DEBUG else "An unexpected error occurred"
        }
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "api.main:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=settings.DEBUG
    )
