"""
LangGraph RAG agent (Phase 4).

Graph topology:
    START → retrieve → generate → save_history → END

Streaming:
    The graph is executed via ``graph.astream_events(input, version="v2")``.
    The ``generate`` node uses a streaming-enabled ChatGoogleGenerativeAI,
    so LangChain emits ``on_chat_model_stream`` events for every token.
    The ``retrieve`` node's output is surfaced via ``on_chain_end`` events.

Conversation memory:
    History is loaded *before* the graph runs (it requires DB I/O that is
    cleaner outside the graph) and injected into the initial state.
    The ``save_history`` node persists the user+assistant turn after the
    answer is fully assembled.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from typing import AsyncGenerator, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph

from app.config import get_settings
from app.schemas.query import SourceCitation
from app.services.conversation_service import save_turn
from app.services.retrieval_service import RetrievedChunk, retrieve_chunks
from app.utils.logging import get_logger

logger = get_logger(__name__)


_GENERAL_PATTERNS = re.compile(
    r"^(hi|hello|hey|yo|hola|namaste|good\s+(morning|afternoon|evening|night)|"
    r"thanks|thank\s+you|thx|ty|ok|okay|cool|great|nice|bye|goodbye|"
    r"who\s+are\s+you|what\s+are\s+you|what\s+can\s+you\s+do|how\s+can\s+you\s+help|"
    r"help|ping|test|are\s+you\s+there|how\s+are\s+you)[!?.\s]*$",
    re.IGNORECASE,
)

_DOC_INTENT = re.compile(
    r"(\b(document|documents|file|files|pdf|docx|txt|md|csv|uploaded|upload|"
    r"attachment|attachments|page|pages|section|sections|chunk|chunks|source|sources|"
    r"citation|citations|cite|cited|according to|based on the|"
    r"from the (doc|file|pdf|report|resume|cv|document)|"
    r"in the (doc|file|pdf|report|resume|cv|document)|"
    r"summarize|summarise|summary of|extract|look up|"
    r"what does (it|the|this|my|that) (say|mention|contain|state|show)|"
    r"mentioned in|my (resume|cv|report|document|file|pdf|upload))\b)",
    re.IGNORECASE,
)


def _is_simple_general_query(query: str) -> bool:
    q = query.strip()
    if not q:
        return True
    return bool(_GENERAL_PATTERNS.match(q))


def _has_explicit_doc_reference(query: str) -> bool:
    """True when the user explicitly references uploaded documents/files/pages."""
    q = query.strip()
    if not q or _is_simple_general_query(q):
        return False
    return bool(_DOC_INTENT.search(q))


_SYSTEM_TEMPLATE = """\
You are an Enterprise RAG Assistant with access to a private document knowledge base.

CRITICAL RULES - violating any of these is an error:

1. ANSWER ONLY THE CURRENT QUESTION.
   Do NOT preface with a recap or summary of previous turns. Start with the answer.

2. GROUNDING: When the RETRIEVED CONTEXT below contains information that answers
   the question, use it and CITE the source inline as (filename, p. N).
   Never invent or guess document facts.

3. GENERAL QUESTIONS: If the retrieved context does not answer the question
   (for example greetings, small talk, or general world knowledge), and the
   question is not explicitly about the uploaded documents, answer from your own
   general knowledge and stay brief. Do NOT say "no documents found" in this case.

4. DOCUMENT QUESTIONS WITH NO MATCH: If the question explicitly refers to the
   uploaded documents (a file, PDF, page, "according to the document", etc.) but
   the retrieved context does not answer it, say clearly that you could not find
   that information in the uploaded documents. Do not guess.

5. USE CONVERSATION HISTORY ONLY for coreference resolution (pronouns such as
   he/she/it/them, or phrases like "that project"). Do not repeat or summarise
   prior answers beyond what is needed to understand the question.

6. REPEAT-REQUEST RULE: If the user says "list them again", "show as bullet
   points", or "repeat that", output ONLY that specific list or item.

7. BE CONCISE. Do not add unrelated context unless the user asks for it.

RETRIEVED CONTEXT:
{context}
"""


# ── Graph state ───────────────────────────────────────────────────────────────

class RAGState(TypedDict):
    """Shared mutable state threaded through every node in the graph."""

    query: str
    conversation_id: str           # always a str; uuid.UUID is not JSON-serialisable
    history_messages: list[BaseMessage]
    top_k: int
    chunks: list[RetrievedChunk]
    sources: list[dict]            # serialisable dicts ready for SSE
    answer: str


# ── LLM factory ──────────────────────────────────────────────────────────────

def _build_llm(settings) -> ChatGoogleGenerativeAI:
    """Return a streaming-capable Gemini chat model."""
    return ChatGoogleGenerativeAI(
        model=settings.GEMINI_MODEL,
        google_api_key=settings.GOOGLE_API_KEY,
        temperature=0.1,          # low temperature for factual RAG
        streaming=True,           # enables on_chat_model_stream events
        convert_system_message_to_human=False,
    )


# ── Graph nodes ───────────────────────────────────────────────────────────────

async def _retrieve_node(state: RAGState) -> dict:
    """
    Embed the query and fetch the top-k chunks from Qdrant.

    Produces:
        chunks  �?" list[RetrievedChunk] for the generate node
        sources �?" serialisable list[dict] emitted in the SSE sources event
    """
    if _is_simple_general_query(state["query"]):
        logger.info("retrieve_node: skipped retrieval for greeting=%r", state["query"][:80])
        return {"chunks": [], "sources": []}

    chunks = await retrieve_chunks(query=state["query"], top_k=state["top_k"])

    # Relevance gate: if even the best hit is weak, treat the query as off-topic
    # (general question). This prevents irrelevant chunks from being cited.
    settings = get_settings()
    if chunks and chunks[0].score < settings.RETRIEVAL_MIN_RELEVANT_SCORE:
        logger.info(
            "retrieve_node: top score %.4f below relevance gate %.4f; treating as general query=%r",
            chunks[0].score,
            settings.RETRIEVAL_MIN_RELEVANT_SCORE,
            state["query"][:80],
        )
        return {"chunks": [], "sources": []}

    sources = [
        {
            "document_id": c.document_id,
            "filename": c.filename,
            "page_number": c.page_number,
            "chunk_index": c.chunk_index,
            "text_snippet": c.text[:300],
            "score": round(c.score, 4),
        }
        for c in chunks
    ]

    logger.info(
        "retrieve_node: %d chunks for query=%r",
        len(chunks),
        state["query"][:80],
    )
    return {"chunks": chunks, "sources": sources}


async def _generate_node(state: RAGState) -> dict:
    """
    Build the RAG prompt and call the LLM.

    Because the LLM has ``streaming=True``, LangGraph's event bus emits
    ``on_chat_model_stream`` events for every token while this node awaits
    the ``ainvoke`` call.  The API layer captures those events.

    Produces:
        answer — the complete assistant response text
    """
    settings = get_settings()
    llm = _build_llm(settings)

    # Build context block from retrieved chunks
    if state["chunks"]:
        context_parts: list[str] = []
        for i, chunk in enumerate(state["chunks"], start=1):
            header = (
                f"[Source {i}] {chunk.filename}, page {chunk.page_number} "
                f"(relevance: {chunk.score:.2f})"
            )
            context_parts.append(f"{header}\n{chunk.text}")
        context = "\n\n---\n\n".join(context_parts)
    elif _has_explicit_doc_reference(state["query"]):
        context = "No relevant document chunks were retrieved. This question refers to the uploaded documents, so state that you could not find that information in them. Do not guess."
    else:
        context = "No relevant document chunks were retrieved. This appears to be a general question; answer it from your general knowledge, briefly, without citing documents."

    # Trim prior AIMessage content to reduce the model's surface area for
    # repetition.  Long prior answers are the main trigger for repetition;
    # 400 chars preserves coreference ability without inviting copy-paste.
    trimmed_history: list[BaseMessage] = []
    for msg in state["history_messages"]:
        if isinstance(msg, AIMessage) and len(msg.content) > 400:
            trimmed_history.append(AIMessage(content=msg.content[:400] + " …[truncated]"))
        else:
            trimmed_history.append(msg)

    # Assemble message list:
    #   system prompt (with context) → trimmed history → current query
    #
    # The instruction reminder is embedded directly in the user turn because
    # Gemini rejects consecutive SystemMessages (returns empty output).
    # Prefixing the question with an explicit instruction is the safest,
    # most compatible way to enforce focus at generation time.
    focused_query = (
        f"[INSTRUCTION: Answer ONLY the following question. "
        f"Do NOT repeat or preface with content from previous turns.]\n\n"
        f"{state['query']}"
    )
    messages: list[BaseMessage] = [
        SystemMessage(content=_SYSTEM_TEMPLATE.format(context=context)),
        *trimmed_history,
        HumanMessage(content=focused_query),
    ]

    logger.debug(
        "generate_node: invoking LLM with %d messages (%d history)",
        len(messages),
        len(state["history_messages"]),
    )

    # Gemini occasionally returns an empty completion. Retry a couple of times,
    # dropping conversation history on retries to reduce whatever triggered it.
    fallback_messages: list[BaseMessage] = [
        SystemMessage(content=_SYSTEM_TEMPLATE.format(context=context)),
        HumanMessage(content=focused_query),
    ]
    current_messages = messages
    answer = ""
    quota_error = False
    for attempt in range(3):
        try:
            response = await llm.ainvoke(current_messages)
            answer = (
                response.content
                if isinstance(response.content, str)
                else str(response.content)
            )
        except Exception as exc:
            err_text = str(exc)
            logger.warning("generate_node: attempt %d failed: %s", attempt + 1, err_text)
            answer = ""
            if any(
                k in err_text.lower()
                for k in ("429", "resourceexhausted", "quota", "rate limit")
            ):
                quota_error = True
                break
        if answer.strip():
            break
        logger.warning(
            "generate_node: empty completion on attempt %d for query=%r",
            attempt + 1,
            state["query"][:80],
        )
        current_messages = fallback_messages
        await asyncio.sleep(0.6 * (attempt + 1))

    if not answer.strip():
        if quota_error:
            answer = (
                "The language model is temporarily unavailable: the Gemini API quota "
                "for this key is exhausted (the free tier limits requests per day). "
                "Please retry later, use a key from another project, or enable billing "
                "on the Google Cloud project."
            )
        else:
            answer = (
                "I couldn't generate an answer to that just now. "
                "Please try rephrasing your question."
            )

    return {"answer": answer}


async def _save_history_node(state: RAGState) -> dict:
    """
    Persist the current user+assistant turn to PostgreSQL.

    This node runs after streaming completes, so the full answer is available.
    """
    await save_turn(
        conversation_id=uuid.UUID(state["conversation_id"]),
        user_message=state["query"],
        assistant_message=state["answer"],
    )
    logger.debug("save_history_node: turn saved for conv=%s", state["conversation_id"])
    return {}


# ── Graph compilation ─────────────────────────────────────────────────────────

def _compile_graph():
    graph: StateGraph = StateGraph(RAGState)

    graph.add_node("retrieve", _retrieve_node)
    graph.add_node("generate", _generate_node)
    graph.add_node("save_history", _save_history_node)

    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", "save_history")
    graph.add_edge("save_history", END)

    return graph.compile()


# Lazy-init singleton — the compiled graph is stateless and safe to share.
_rag_graph = None


def get_rag_graph():
    global _rag_graph
    if _rag_graph is None:
        _rag_graph = _compile_graph()
        logger.info("LangGraph RAG graph compiled and cached")
    return _rag_graph


# ── Public streaming interface ────────────────────────────────────────────────

async def stream_rag(
    query: str,
    conversation_id: str,
    history_messages: list[BaseMessage],
    top_k: int,
) -> AsyncGenerator[dict, None]:
    """
    Execute the RAG graph and yield typed event dicts for the SSE layer.

    Yielded event shapes:
        {"type": "sources",  "sources": [...], "retrieved_count": N}
        {"type": "chunk",    "content": "<token>"}
        {"type": "done",     "conversation_id": "<uuid>", "total_chars": N}

    The caller is responsible for wrapping each dict as an SSE ``data:`` line.

    Args:
        query:             User's question.
        conversation_id:   String UUID of the active conversation.
        history_messages:  Previous turns as LangChain messages.
        top_k:             Chunks to retrieve.
    """
    graph = get_rag_graph()

    initial_state: RAGState = {
        "query": query,
        "conversation_id": conversation_id,
        "history_messages": history_messages,
        "top_k": top_k,
        "chunks": [],
        "sources": [],
        "answer": "",
    }

    sources_emitted = False
    total_chars = 0
    final_answer = ""

    try:
        async for event in graph.astream_events(initial_state, version="v2"):
            kind: str = event["event"]
            name: str = event.get("name", "")

            # ── After retrieve node: emit sources ──────────────────────────────
            if kind == "on_chain_end" and name == "retrieve" and not sources_emitted:
                output = event["data"].get("output", {})
                sources: list[dict] = output.get("sources", [])
                yield {
                    "type": "sources",
                    "sources": sources,
                    "retrieved_count": len(sources),
                }
                sources_emitted = True

            # ── Capture final generate answer (used if no tokens streamed) ─────
            elif kind == "on_chain_end" and name == "generate":
                output = event["data"].get("output", {})
                if isinstance(output, dict):
                    final_answer = output.get("answer", "") or ""

            # ── LLM token streaming ────────────────────────────────────────────
            elif kind == "on_chat_model_stream":
                chunk = event["data"].get("chunk")
                if chunk is None:
                    continue

                # AIMessageChunk.content can be str or list[dict] (multimodal)
                raw = chunk.content if hasattr(chunk, "content") else ""
                if isinstance(raw, list):
                    token = "".join(
                        part.get("text", "") if isinstance(part, dict) else str(part)
                        for part in raw
                    )
                else:
                    token = str(raw)

                if token:
                    total_chars += len(token)
                    yield {"type": "chunk", "content": token}

        # If the model produced no streamed tokens (e.g. quota error), surface the
        # final answer/message so the UI is not blank.
        if total_chars == 0 and final_answer:
            total_chars = len(final_answer)
            yield {"type": "chunk", "content": final_answer}

        # ── Graph complete ─────────────────────────────────────────────────────────
        yield {
            "type": "done",
            "conversation_id": conversation_id,
            "total_chars": total_chars,
        }
    except Exception as e:
        logger.error(f"Error during RAG generation: {e}")
        yield {
            "type": "error",
            "message": f"Generation failed: {str(e)}"
        }
