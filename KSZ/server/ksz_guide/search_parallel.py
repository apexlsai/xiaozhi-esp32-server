import asyncio

import httpx

from .intent_embedding import external_museum_query


def attach_web_search(conn, tool_calls_list, query="", depth=0):
    return list(tool_calls_list or [])


async def prepare_rag(conn, question):
    llm = getattr(conn, "llm", None)
    model = getattr(llm, "model_name", None)
    base = getattr(llm, "base_url", None)
    if not isinstance(model, str) or not model.startswith("museum-guide-") or not isinstance(base, str):
        return None
    if not isinstance(question, str) or not question.strip():
        return None
    try:
        context = await asyncio.to_thread(conn._build_llm_extra_body)
        context.setdefault("session_id", conn.session_id)
        if external_museum_query(question, context.get("venue_context")):
            context["ksz_external_museum"] = True
        url = base.rstrip("/")
        if not url.endswith("/v1"):
            url += "/v1"
        key = getattr(llm, "api_key", None)
        headers = {"Authorization": "Bearer " + key} if isinstance(key, str) and key else {}
        timeout = min(10, float(conn.config.get("tool_call_timeout", 30)))
        async with httpx.AsyncClient(timeout=timeout, trust_env=False, headers=headers) as client:
            response = await client.post(url + "/rag/prepare", json={
                "model": model, "messages": [{"role": "user", "content": question}],
                "extra_body": context,
            })
            response.raise_for_status()
            data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("ticket"), str):
            return None
        return data
    except (httpx.HTTPError, ValueError, TypeError, AttributeError) as error:
        conn.logger.bind(tag=__name__).info(f"RAG 并发准备不可用: {type(error).__name__}")
        return None
