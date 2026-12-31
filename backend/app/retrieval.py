"""Rebuildable semantic snapshots with source-message provenance."""

import json
import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from functools import cached_property
from hashlib import sha256
from pathlib import Path
from typing import Callable, Protocol
from uuid import uuid4

import httpx
from filelock import FileLock
from sqlalchemy import delete, insert, select

from app.database import ChunkTerm, Conversation, Database, Message, SemanticIndex
from app.lexical import lexical_candidates, terms
from app.observability import work


logger = logging.getLogger(__name__)
RANK_OFFSET = 20
NEW_TOPIC_AFTER = timedelta(hours=3)


MODEL_URL = "https://huggingface.co/onnx-community/gte-multilingual-base/resolve/main/"
MODEL_FILES = {"model.onnx": "onnx/model_quantized.onnx", "tokenizer.json": "tokenizer.json"}
MEDIA = re.compile(
    r"\u200e?\s*(?:<[^>]*(?:omitted|attached)[^>]*>|(?:image|video|audio|sticker|gif|document|contact card) omitted|"
    r"this message was deleted|you deleted this message|null)\.?\s*", re.IGNORECASE)


def usable(message: Message) -> bool:
    """Keep what people wrote. Skip notices, attachments and deleted messages."""
    return bool(message.message_type == "message" and message.text.strip() and not MEDIA.fullmatch(message.text.strip()))


class EmbeddingProvider(Protocol):
    model: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class LocalEmbeddings:
    """A small multilingual model that runs on this computer, including for Urdu and Roman Urdu."""

    model = "onnx/gte-multilingual-base"

    def __init__(self, cache_path: Path):
        self.cache_path = cache_path

    def download(self) -> None:
        self.cache_path.mkdir(parents=True, exist_ok=True)
        for name, source in MODEL_FILES.items():
            path = self.cache_path / name
            if path.exists():
                continue
            partial = path.with_suffix(".part")
            with httpx.stream("GET", MODEL_URL + source, follow_redirects=True, timeout=60) as response:
                response.raise_for_status()
                with partial.open("wb") as file:
                    for block in response.iter_bytes():
                        file.write(block)
            partial.replace(path)

    @cached_property
    def loaded(self):
        import onnxruntime
        from tokenizers import Tokenizer

        self.download()
        onnxruntime.disable_telemetry_events()
        tokenizer = Tokenizer.from_file(str(self.cache_path / "tokenizer.json"))
        tokenizer.enable_truncation(512)
        tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        return tokenizer, onnxruntime.InferenceSession(str(self.cache_path / "model.onnx"),
                                                       providers=["CPUExecutionProvider"])

    def embed(self, texts: list[str]) -> list[list[float]]:
        import numpy

        tokenizer, session = self.loaded
        encoded = tokenizer.encode_batch(texts)
        mask = numpy.array([item.attention_mask for item in encoded], dtype=numpy.int64)
        inputs = {"input_ids": numpy.array([item.ids for item in encoded], dtype=numpy.int64), "attention_mask": mask,
                  "token_type_ids": numpy.zeros_like(mask)}
        names = {item.name for item in session.get_inputs()}
        hidden = session.run(None, {name: value for name, value in inputs.items() if name in names})[0]
        vectors = hidden[:, 0]  # This model puts the meaning of a text in its first token.
        return (vectors / numpy.linalg.norm(vectors, axis=1, keepdims=True)).tolist()


class IndexRequired(ValueError):
    pass


class RetrievalUnavailable(RuntimeError):
    pass


@dataclass
class Chunk:
    text: str
    conversation_id: str
    spans: list[dict]

    @property
    def id(self) -> str:
        return sha256(json.dumps([self.conversation_id, self.text, self.spans], sort_keys=True).encode()).hexdigest()


def make_chunks(messages: list[Message], max_chars: int = 400, max_messages: int = 4) -> list[Chunk]:
    """Group neighbouring turns; split long text with exact character offsets."""
    chunks: list[Chunk] = []
    parts: list[str] = []
    spans: list[dict] = []
    conversation_id = ""
    previous = None

    def flush():
        if spans:
            chunks.append(Chunk("\n".join(parts), conversation_id, spans.copy()))
            parts.clear()
            spans.clear()

    for message in messages:
        if message.conversation_id != conversation_id:
            flush()
            conversation_id = message.conversation_id
        if not usable(message):
            continue
        # A long silence usually means a new topic.
        if previous and message.timestamp and message.timestamp - previous > NEW_TOPIC_AFTER:
            flush()
        previous = message.timestamp
        # Keep each model input short, including the speaker label.
        label = (message.speaker or "Unknown")[:80] + ": "
        segment_size = max_chars - len(label)
        for start in range(0, len(message.text), segment_size):
            segment = message.text[start:start + segment_size]
            part = label + segment
            if spans and (len(spans) >= max_messages or len("\n".join(parts + [part])) > max_chars):
                flush()
            parts.append(part)
            spans.append({"message_id": message.id, "start_char": start, "end_char": start + len(segment)})
    flush()
    return chunks


def source_fingerprint(session, profile_id: str) -> str:
    records = session.execute(select(Conversation.id, Conversation.source_hash).where(
        Conversation.profile_id == profile_id,
    ).order_by(Conversation.id)).all()
    return sha256(json.dumps(["chunks-lexical-v3", [list(row) for row in records]]).encode()).hexdigest()


class RetrievalService:
    batch_size = 32

    def __init__(self, database: Database, embedder: EmbeddingProvider | None = None):
        self.database = database
        self.path = Path(database.engine.url.database).parent
        self.embedder = embedder or LocalEmbeddings(self.path / "models/gte-multilingual-base")
        self.build_lock = FileLock(self.path / "semantic-index.lock")

    @cached_property
    def client(self):
        import chromadb
        from chromadb.config import Settings

        return chromadb.PersistentClient(
            path=str(self.path / "chroma"), settings=Settings(anonymized_telemetry=False),
        )

    def remove_collections(self, profile_id: str, *, current: str | None = None, keep: str | None = None) -> int:
        removed = 0
        for collection in self.client.list_collections():
            if collection.name == keep or not collection.name.startswith("echo-"):
                continue
            owner = (collection.metadata or {}).get("profile_id")
            if owner is None and collection.name != current:
                # Older snapshots only recorded ownership on their chunks.
                records = collection.get(limit=1, include=["metadatas"])
                metadata = records["metadatas"] or []
                owner = metadata[0].get("profile_id") if metadata else None
            if collection.name == current or owner == profile_id:
                self.client.delete_collection(collection.name)
                removed += 1
        return removed

    def vectors(self, texts: list[str]) -> list[list[float]]:
        if stats := work.get():
            stats.embedding_batches += 1
            stats.embedded_texts += len(texts)
        vectors = self.embedder.embed(texts)
        if len(vectors) != len(texts) or not vectors:
            raise ValueError("Embedding provider returned an invalid number of vectors")
        size = len(vectors[0])
        if not size or any(len(v) != size or not all(math.isfinite(x) for x in v) or not any(v) for v in vectors):
            raise ValueError("Embedding provider returned invalid vectors")
        return vectors

    def build(self, profile_id: str, *, progress: Callable[[int, int], None] | None = None) -> dict:
        """Publish only after every vector is stored; keep the previous snapshot on failure."""
        with self.build_lock:
            with self.database.sessions() as session:
                fingerprint = source_fingerprint(session, profile_id)
                messages = list(session.scalars(select(Message).join(Conversation).where(
                    Conversation.profile_id == profile_id,
                ).order_by(Conversation.id, Message.sequence_number)))
                chunks = make_chunks(messages)
            if progress:
                progress(0, len(chunks))
            name = "echo-" + uuid4().hex
            created = False
            try:
                collection = self.client.create_collection(
                    name, embedding_function=None, metadata={"profile_id": profile_id}, configuration={"hnsw": {"space": "cosine"}},
                )
                created = True
                for start in range(0, len(chunks), self.batch_size):
                    batch = chunks[start:start + self.batch_size]
                    vectors = self.vectors([chunk.text for chunk in batch])
                    collection.add(
                        ids=[chunk.id for chunk in batch],
                        embeddings=vectors, documents=[chunk.text for chunk in batch],
                        metadatas=[{
                            "profile_id": profile_id, "conversation_id": chunk.conversation_id,
                            "spans": json.dumps(chunk.spans),
                        } for chunk in batch],
                    )
                    if progress:
                        progress(start + len(batch), len(chunks))
                with self.database.sessions.begin() as session:
                    if source_fingerprint(session, profile_id) != fingerprint:
                        raise IndexRequired("Imports changed during indexing. Build the index again.")
                    session.execute(delete(ChunkTerm).where(ChunkTerm.profile_id == profile_id))
                    for start in range(0, len(chunks), self.batch_size):
                        postings = []
                        for chunk in chunks[start:start + self.batch_size]:
                            chunk_id = chunk.id
                            postings.extend({"profile_id": profile_id, "term": word, "chunk_id": chunk_id}
                                            for word in terms(chunk.text))
                        if postings:
                            session.execute(insert(ChunkTerm), postings)
                    index = session.get(SemanticIndex, profile_id)
                    if index is None:
                        index = SemanticIndex(profile_id=profile_id)
                        session.add(index)
                    previous = index.collection_name
                    index.collection_name = name
                    index.fingerprint = fingerprint
                    index.model = self.embedder.model
                    index.chunk_count = len(chunks)

            except Exception as error:
                if created:
                    try:
                        self.client.delete_collection(name)
                    except Exception:
                        pass  # A failed cache cleanup must not hide the original error.
                if isinstance(error, IndexRequired):
                    raise
                logger.error("Semantic index build failed (details redacted); see the HTTP request reference.")
                raise RetrievalUnavailable("Indexing failed; source messages and the previous index are unchanged.") from error

            try:
                self.remove_collections(profile_id, current=previous, keep=name)
            except Exception as error:
                raise RetrievalUnavailable("Index published but old snapshot cleanup failed. Retry indexing.") from error
            return {"profile_id": profile_id, "chunks": len(chunks), "model": self.embedder.model}

    def search(self, profile_id: str, conversation_id: str, queries: list[str], limit: int) -> list[list[str]]:
        """Return the message IDs of the best passages. Earlier queries count for more."""
        with self.build_lock, self.database.sessions() as session:
            index = session.get(SemanticIndex, profile_id)
            if index is None or index.fingerprint != source_fingerprint(session, profile_id) or index.model != self.embedder.model:
                raise IndexRequired("The chat history isn't ready yet. Prepare it before chatting.")
            if not index.chunk_count:
                return []
            try:
                collection = self.client.get_collection(index.collection_name, embedding_function=None)
                scope = {"conversation_id": conversation_id}
                scores: Counter[str] = Counter()
                found: dict[str, dict] = {}
                for position, query in enumerate(queries):
                    result = collection.query(
                        query_embeddings=self.vectors([query]), where=scope,
                        n_results=min(limit * 2, index.chunk_count), include=["metadatas"],
                    )
                    meaning = result["ids"][0]
                    found.update(zip(meaning, result["metadatas"][0], strict=True))
                    words = list(lexical_candidates(session, profile_id, query, index.chunk_count, limit * 2))
                    if missing := [key for key in words if key not in found]:
                        extra = collection.get(ids=missing, where=scope, include=["metadatas"])
                        found.update(zip(extra["ids"], extra["metadatas"], strict=True))
                    # Combine the two rankings by position, since their scores aren't comparable.
                    for ranking in (meaning, [key for key in words if key in found]):
                        for rank, key in enumerate(ranking):
                            scores[key] += 1 / ((position + 1) * (RANK_OFFSET + rank))
                best = sorted(scores, key=lambda key: (-scores[key], key))[:limit]
                return [list(dict.fromkeys(span["message_id"] for span in json.loads(found[key]["spans"]))) for key in best]
            except Exception as error:
                logger.error("Semantic query failed (details redacted); see the HTTP request reference.")
                raise RetrievalUnavailable("Searching the chat history failed. Try again, or prepare the history again.") from error
