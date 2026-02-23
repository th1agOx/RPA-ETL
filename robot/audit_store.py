"""
Audit Store - Interface pluggable para persistência de eventos.
Redis atua como camada quente (hot layer) com TTL configurável.
Preparado para migração futura para banco definitivo (PostgreSQL).
"""
import redis
from abc import ABC, abstractmethod
from datetime import timedelta
from typing import List

from robot.schema.orchestrator_models import OrchestratorEvent
from rpa_config import settings


class AuditStoreInterface(ABC):
    """Interface abstrata para diferentes backends de audit store."""
    
    @abstractmethod
    def save_events(self, execution_id: str, events: List[OrchestratorEvent]) -> None:
        """Persiste eventos de forma append-only."""
        pass
    
    @abstractmethod
    def get_events(self, execution_id: str) -> List[OrchestratorEvent]:
        """Recupera eventos ordenados por event_index."""
        pass


class RedisAuditStore(AuditStoreInterface):
    """
    Implementação Redis como hot layer.
    - Append-only via RPUSH
    - TTL configurável (mínimo 7 dias)
    - Ordenação garantida por event_index
    """
    
    def __init__(self, redis_url: str, ttl_seconds: int):
        self.redis_url = redis_url
        self.ttl = timedelta(seconds=ttl_seconds)
        try:
            self.redis = redis.from_url(redis_url, decode_responses=True)
            self.redis.ping()  # Testa conexão
            self.enabled = True
        except Exception as e:
            print(f"⚠️ Redis não disponível ({e}). Usando fallback in-memory.")
            self.memory_store = {}
            self.enabled = False
    
    def save_events(self, execution_id: str, events: List[OrchestratorEvent]) -> None:
        """
        Salva eventos de forma atômica e append-only.
        Garante que eventos nunca sejam sobrescritos.
        """
        if not events:
            return
        
        if self.enabled:
            key = f"audit:{execution_id}"
            
            # Serializa eventos mantendo ordem
            serialized_events = [event.model_dump_json() for event in events]
            
            # Pipeline atômico: RPUSH + EXPIRE
            pipe = self.redis.pipeline()
            pipe.rpush(key, *serialized_events)  # Append-only
            pipe.expire(key, self.ttl)  # Renova TTL a cada escrita
            pipe.execute()
        else:
            # Fallback in-memory (apenas dev/test)
            if execution_id not in self.memory_store:
                self.memory_store[execution_id] = []
            self.memory_store[execution_id].extend(events)
    
    def get_events(self, execution_id: str) -> List[OrchestratorEvent]:
        """
        Recupera eventos ordenados por event_index.
        Fonte de verdade para Event Sourcing.
        """
        if self.enabled:
            key = f"audit:{execution_id}"
            raw_events = self.redis.lrange(key, 0, -1)
            
            if not raw_events:
                return []
            
            events = [OrchestratorEvent.model_validate_json(e) for e in raw_events]
        else:
            events = self.memory_store.get(execution_id, [])
        
        # Ordenação garantida por event_index (proteção contra timestamps idênticos)
        return sorted(events, key=lambda x: x.event_index)


class InMemoryAuditStore(AuditStoreInterface):
    """
    Implementação in-memory para testes.
    NÃO usar em produção.
    """
    
    def __init__(self):
        self.store = {}
    
    def save_events(self, execution_id: str, events: List[OrchestratorEvent]) -> None:
        if execution_id not in self.store:
            self.store[execution_id] = []
        self.store[execution_id].extend(events)
    
    def get_events(self, execution_id: str) -> List[OrchestratorEvent]:
        events = self.store.get(execution_id, [])
        return sorted(events, key=lambda x: x.event_index)


# Factory: cria instância baseada em configuração
def create_audit_store() -> AuditStoreInterface:
    """
    Factory para criar AuditStore apropriado.
    Facilita migração futura para PostgreSQL.
    """
    try:
        return RedisAuditStore(
            redis_url=settings.REDIS_EVENTBUS_URL,
            ttl_seconds=settings.AUDIT_EVENT_TTL_SECONDS
        )
    except Exception:
        print("⚠️ Fallback para InMemoryAuditStore")
        return InMemoryAuditStore()


# Singleton global
audit_store: AuditStoreInterface = create_audit_store()