"""Opt-in real-model smoke evaluation: python -m scripts.evaluate_retrieval.

Downloads the model on first use. Uses fictional data and a temporary database.
This small ranking check is not a representative retrieval benchmark.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.main import create_app
from app.retrieval import LocalEmbeddings
from app.database import SemanticIndex


CASES = [
    ("Let's book a table at the Italian restaurant and order pasta tonight.",
     "Where are we going for our evening meal?"),
    ("The taxi is collecting us at six before our flight.",
     "How will we travel to the airport?"),
    ("Tomorrow we will study Python functions and practice programming together.",
     "What are our plans for learning to code?"),
    ("سالگرہ کا کیک شام کو لے آنا۔", "Salgirah ka cake?"),
    ("Imtehan Monday ko hai.", "امتحان کب ہے؟"),
    ("پرواز صبح چھ بجے ہے۔", "Parwaaz kab hai?"),
    ("The spare locker reference is QZ-8147.", "QZ-8147"),
]


def main():
    backend = Path(__file__).resolve().parents[1]
    embedder = LocalEmbeddings(backend / "data/profiles/models/all-MiniLM-L6-v2")
    with TemporaryDirectory(prefix="echo-evaluation-") as directory:
        with TestClient(create_app(Path(directory) / "echo.db", embedder=embedder)) as client:
            response = client.post("/profiles", json={"name": "Fictional retrieval evaluation"})
            response.raise_for_status()
            pid = response.json()["id"]
            conversations = []
            for i, (text, _) in enumerate(CASES):
                response = client.post(f"/profiles/{pid}/imports", json={
                    "title": f"Evaluation topic {i + 1}", "date_order": "day-first",
                    "transcript": f"{14 + i}/10/2026, 09:00 - Ali: {text}",
                })
                response.raise_for_status()
                conversations.append(response.json()["id"])
            response = client.post(f"/profiles/{pid}/memories/index")
            if response.status_code != 200:
                # Include the underlying cause for a developer running this diagnostic.
                response.raise_for_status()
            print("Index:", response.json())
            retrieval = client.app.state.retrieval
            with retrieval.database.sessions() as session:
                name = session.get(SemanticIndex, pid).collection_name
            collection = retrieval.client.get_collection(name, embedding_function=None)
            baseline = hybrid = 0
            for (_, query), expected in zip(CASES, conversations, strict=True):
                response = client.get(f"/profiles/{pid}/memories/search", params={
                    "q": query, "limit": 1, "min_score": 0,
                })
                response.raise_for_status()
                hit = response.json()["items"][0]
                dense = collection.query(query_embeddings=retrieval.vectors([query]), n_results=1,
                                         include=["metadatas"])
                baseline += dense["metadatas"][0][0]["conversation_id"] == expected
                correct = hit["conversation_id"] == expected
                hybrid += correct
                assert hit["messages"] and hit["spans"]
                print(f"{'PASS' if correct else 'MISS'} ({hit['score']:.3f}): {query} -> {hit['text']}")
            print(f"Top-1 accuracy: vector-only {baseline}/{len(CASES)}, hybrid {hybrid}/{len(CASES)}")
            if hybrid != len(CASES):
                raise SystemExit(1)


if __name__ == "__main__":
    main()
