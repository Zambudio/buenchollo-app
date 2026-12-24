---
title: "Motor de IA unificado con OmniRoute, modelos gratuitos y OpenAI como último recurso"
category: "architecture"
date: "2026-08-12"
status: "active"
---

# Motor de IA Unificado (OmniRoute / OpenCode / Fallback modelos gratuitos)

- **Decisión**: [ADR-013](../../docs/adr/ADR-013-motor-ia-unificado-omniroute-modelos-gratuitos.md).
- **Problema resuelto**: usar modelos gratuitos, y OpenAI solo si fallan, en tareas deterministas de preview de Amazon (`products`) y publicaciones de Telegram (`telegram`).
- **Módulo**: `buenchollo-api/app/modules/ai/`
  - `domain/`: `LLMGenerationResult` y puertos (`LLMClientProtocol`, `TelegramAIServiceProtocol`).
  - `infrastructure/`:
    - `llm_client.py`: `OpenAICompatibleLLMClient` con soporte para cualquier endpoint OpenAI-compatible (**OmniRoute** en `http://127.0.0.1:20128/v1` o Docker en el NAS, **OpenCode**, **Groq**, **OpenRouter**, **Ollama**), **fallback multi-modelo en cascada** (ante 429/timeout) y **parser JSON tolerante** (`extract_json_payload`).
    - `product_enricher.py`: `ProductAIEnricher` para copy (eslogan, markdown web, telegram text) y categorización.
    - `telegram_ai_service.py`: `TelegramAIService` para selección de 1-2 hashtags validados contra el catálogo.
- **Variables de entorno**: `AI_PROVIDER`, `AI_BASE_URL`, `AI_MODEL`, `AI_FALLBACK_MODELS`, `AI_API_KEY`, `AI_TEMPERATURE`, `AI_TIMEOUT_SECONDS`, `AI_MAX_EMPTY_RESPONSES`, `OPENAI_API_KEY`, `OPENAI_MODEL`.
- **Despliegue OmniRoute**: Recomendado como contenedor Docker en el NAS Synology (`20128:20128`, imagen `diegosouzapw/omniroute:latest`) con volumen persistente en `/root/.omniroute`.
- **Tests**: `app/tests/test_ai_llm_client.py`.
- **Chatbot**: el código de recomendación se borró el 2026-11-18; no hay ninguno.

## Validación local (2026-08-15)

Resumen accionable (relato en el histórico de `PROJECT_STATUS.md`):

- **Verificado con logs reales del backend** (no solo config): las llamadas van a
  `http://<IP_NAS>:20128/v1/chat/completions` (OmniRoute real en el NAS), cero a
  `api.openai.com`.
- **Sí hay paso automático a OpenAI** (desde 2026-08-29): si fallan los modelos gratuitos
  (`AI_MAX_EMPTY_RESPONSES`, 3; como mucho 3,5 s cada uno), el último intento va a la API oficial con
  `OPENAI_API_KEY` y `OPENAI_MODEL`. Con el motor «OmniRoute» elegido en el panel no se pasa a OpenAI;
  con «OpenAI», solo se usa OpenAI (`_plan()` en `llm_client.py`).
- **Cuidado con la latencia en cascadas de 2+ llamadas**: `ProductAIEnricher.enrich_product()`
  hacía copywriting + categorización en secuencia (20-45s con modelos gratuitos),
  superando el timeout de 15s de `apiClient`. Se paralelizó con `ThreadPoolExecutor`
  (~14s) y además se subió el timeout de esa ruta concreta a 45s
  (`productsApi.previewFromUrl`). Patrón a repetir si se añaden más llamadas de IA
  encadenadas: paralelizar primero lo independiente, timeout por ruta después.
- **Requisito de entorno para probar en local**: ver [`project_entorno_local_nas_drive.md`](project_entorno_local_nas_drive.md)
  — arrancar `buenchollo-web` siempre desde la letra de unidad del lanzador, no desde la otra.
