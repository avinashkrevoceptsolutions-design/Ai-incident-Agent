import os
import json
import re
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langchain_community.embeddings import FastEmbedEmbeddings
from langchain_qdrant import QdrantVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams

load_dotenv()




BASE_DIR = Path(__file__).resolve().parents[2]

QDRANT_PATH = BASE_DIR / "qdrant_data"

QDRANT_URL = os.getenv("QDRANT_URL")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")
COLLECTION_NAME = os.getenv("QDRANT_COLLECTION", "company_knowledge")
FEATURE_COLLECTION_NAME = os.getenv("QDRANT_FEATURE_COLLECTION", "Features")



embeddings = FastEmbedEmbeddings(
    model="BAAI/bge-small-en-v1.5"
)




EXPECTED_VECTOR_SIZE = 384
_QDRANT_CLIENT = None


def get_collection_vector_size(collection):
    vectors = getattr(collection.config.params, "vectors", None)
    if isinstance(vectors, dict):
        vector_configs = list(vectors.values())
        if not vector_configs:
            return None
        vector_config = vector_configs[0]
        if isinstance(vector_config, dict):
            return vector_config.get("size")
        return getattr(vector_config, "size", None)
    return getattr(vectors, "size", None)


def get_qdrant_client() -> QdrantClient:
    global _QDRANT_CLIENT

    if _QDRANT_CLIENT is not None:
        return _QDRANT_CLIENT

    if QDRANT_URL:
        if not QDRANT_API_KEY:
            raise ValueError(
                "QDRANT_API_KEY is required when QDRANT_URL is configured"
            )
        _QDRANT_CLIENT = QdrantClient(
            url=QDRANT_URL,
            api_key=QDRANT_API_KEY,
        )
    else:
        try:
            _QDRANT_CLIENT = QdrantClient(path=str(QDRANT_PATH))
        except (PermissionError, RuntimeError) as exc:
            message = str(exc).lower()
            if "already accessed by another instance" not in message and "permission denied" not in message:
                raise
            _QDRANT_CLIENT = QdrantClient(location=":memory:")

    return _QDRANT_CLIENT


def create_collection_if_not_exists(
    client: QdrantClient | None = None,
    collection_name: str = COLLECTION_NAME,
):
    client = client or get_qdrant_client()

    collections = client.get_collections()
    existing_collections = [
        collection.name for collection in collections.collections
    ]

    if collection_name in existing_collections:
        current = client.get_collection(collection_name)
        current_size = get_collection_vector_size(current)

        if current_size is None and QDRANT_URL:
            raise ValueError(
                f"Qdrant collection '{collection_name}' has no dense vector "
                f"configuration. Create it with vector size "
                f"{EXPECTED_VECTOR_SIZE} before indexing knowledge."
            )

        if current_size is not None and current_size != EXPECTED_VECTOR_SIZE:
            if QDRANT_URL:
                raise ValueError(
                    f"Qdrant collection '{collection_name}' has vector size "
                    f"{current_size}; expected {EXPECTED_VECTOR_SIZE}."
                )
            client.delete_collection(collection_name=collection_name)
            existing_collections = []

    if collection_name not in existing_collections:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(
                size=EXPECTED_VECTOR_SIZE,
                distance=Distance.COSINE
            )
        )


def get_vector_store(collection_name: str = COLLECTION_NAME):
    if collection_name == FEATURE_COLLECTION_NAME and (
        FEATURE_COLLECTION_NAME == COLLECTION_NAME
    ):
        raise ValueError(
            "QDRANT_FEATURE_COLLECTION must be different from QDRANT_COLLECTION"
        )

    client = get_qdrant_client()
    create_collection_if_not_exists(client, collection_name)

    return QdrantVectorStore(
        client=client,
        collection_name=collection_name,
        embedding=embeddings,
        validate_collection_config=True,
    )

def load_knowledge_documents():

    knowledge_path = BASE_DIR / "knowledge"

    documents = []

    for file_path in knowledge_path.glob("*.md"):

        text = file_path.read_text(
            encoding="utf-8"
        )

        from langchain_core.documents import Document

        documents.append(
            Document(
                page_content=text,
                metadata={
                    "source": file_path.name
                }
            )
        )

    return documents


def index_knowledge():

    documents = load_knowledge_documents()

    if not documents:
        raise ValueError(
            "No knowledge documents found"
        )

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=800,
        chunk_overlap=100
    )

    chunks = splitter.split_documents(
        documents
    )

    vector_store = get_vector_store()

    vector_store.add_documents(
        chunks
    )

    return len(chunks)
                      

def index_incident(incident: dict):
    """Store an incident summary and its identifier in Qdrant."""

    incident_id = incident.get("incident_id")
    if not incident_id:
        raise ValueError("Cannot index an incident without incident_id")

    content = "\n".join(
        (
            f"Incident ID: {incident_id}",
            f"Title: {incident.get('title', '')}",
            f"Description: {incident.get('description', '')}",
            f"Service: {incident.get('service', '')}",
            f"Environment: {incident.get('environment', '')}",
            f"Log Analysis: {incident.get('log_analysis', '')}",
            f"Knowledge Analysis: {incident.get('knowledge_analysis', '')}",
            f"Code Analysis: {incident.get('code_analysis', '')}",
            f"Root Cause: {incident.get('root_cause', '')}",
            f"Root Cause Confidence: {incident.get('root_cause_confidence', '')}",
            f"Proposed Fix: {incident.get('proposed_fix', '')}",
            f"Files to Modify: {incident.get('files_to_modify', '')}",
            f"Fix Reason: {incident.get('fix_reason', '')}",
            f"Fix Risk: {incident.get('fix_risk', '')}",
            f"Testing Plan: {incident.get('testing_plan', '')}",
            f"Status: {incident.get('status', '')}",
        )
    )
    get_vector_store().add_texts(
        [content],
        metadatas=[
            {
                "source_type": "incident",
                "incident_id": incident_id,
                "status": incident.get("status", ""),
                "root_cause_confidence": incident.get("root_cause_confidence", ""),
                "proposed_fix": incident.get("proposed_fix", ""),
                "files_to_modify": incident.get("files_to_modify", ""),
                "fix_reason": incident.get("fix_reason", ""),
                "fix_risk": incident.get("fix_risk", ""),
                "testing_plan": incident.get("testing_plan", ""),
                "test_status": incident.get("test_status", ""),
                "test_summary": incident.get("test_summary", ""),
                "test_run_id": incident.get("test_run_id", ""),
                "test_attempt": incident.get("test_attempt", 0),
                "github_branch": incident.get("github_branch", ""),
                "log_analysis": incident.get("log_analysis", ""),
                "knowledge": incident.get("knowledge", ""),
                "knowledge_analysis": incident.get("knowledge_analysis", ""),
                "code_analysis": incident.get("code_analysis", ""),
            }
        ],
        ids=[str(uuid.uuid5(uuid.NAMESPACE_URL, f"incident:{incident_id}"))],
    )
    return incident_id


def index_feature(feature: dict):
    """Store the latest feature state in Qdrant."""

    feature_id = feature.get("feature_id")
    if not feature_id:
        raise ValueError("Cannot index a feature without feature_id")
    if FEATURE_COLLECTION_NAME == COLLECTION_NAME:
        raise ValueError(
            "QDRANT_FEATURE_COLLECTION must be different from QDRANT_COLLECTION"
        )

    feature_data = dict(feature)
    get_vector_store(FEATURE_COLLECTION_NAME).add_texts(
        [
            f"Feature ID: {feature_id}\n"
            f"{json.dumps(feature_data, default=str, sort_keys=True)}"
        ],
        metadatas=[
            {
                "source_type": "feature",
                "feature_id": feature_id,
                "status": feature.get("status", ""),
                "feature_data": feature_data,
            }
        ],
        ids=[str(uuid.uuid5(uuid.NAMESPACE_URL, f"feature:{feature_id}"))],
    )
    return feature_id


def get_feature_record(feature_id: str):
    """Load a saved feature state from Qdrant by feature ID."""

    if FEATURE_COLLECTION_NAME == COLLECTION_NAME:
        raise ValueError(
            "QDRANT_FEATURE_COLLECTION must be different from QDRANT_COLLECTION"
        )

    # Ensure the feature collection exists before retrieving from it.
    get_vector_store(FEATURE_COLLECTION_NAME)
    point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"feature:{feature_id}"))
    client = get_qdrant_client()
    points = client.retrieve(
        collection_name=FEATURE_COLLECTION_NAME,
        ids=[point_id],
        with_payload=True,
    )

    if points:
        payload = points[0].payload or {}
        metadata = payload.get("metadata", payload)
        feature_data = metadata.get("feature_data")
        return dict(feature_data) if isinstance(feature_data, dict) else None

   
    legacy_points = client.retrieve(
        collection_name=COLLECTION_NAME,
        ids=[point_id],
        with_payload=True,
    )
    if not legacy_points:
        return None

    payload = legacy_points[0].payload or {}
    metadata = payload.get("metadata", payload)
    feature_data = metadata.get("feature_data")
    if not isinstance(feature_data, dict):
        return None

    feature_data = dict(feature_data)
    index_feature(feature_data)
    return feature_data


def get_incident_record(incident_id: str):
    """Load a saved incident record from Qdrant by incident ID."""
    point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"incident:{incident_id}"))
    points = get_qdrant_client().retrieve(
        collection_name=COLLECTION_NAME,
        ids=[point_id],
        with_payload=True,
    )
    if not points:
        return None

    payload = points[0].payload or {}
    metadata = payload.get("metadata", payload)
    page_content = payload.get("page_content", "")
    content_fields = {
        "incident_id": "Incident ID",
        "status": "Status",
        "log_analysis": "Log Analysis",
        "knowledge_analysis": "Knowledge Analysis",
        "code_analysis": "Code Analysis",
        "root_cause_confidence": "Root Cause Confidence",
        "proposed_fix": "Proposed Fix",
        "files_to_modify": "Files to Modify",
        "fix_reason": "Fix Reason",
        "fix_risk": "Fix Risk",
        "testing_plan": "Testing Plan",
    }
    labels_pattern = "|".join(
        re.escape(label) for label in content_fields.values()
    )
    for match in re.finditer(
        rf"(?m)^({labels_pattern}):[ \t]*(.*?)(?=^(?:{labels_pattern}):|\Z)",
        page_content,
        re.DOTALL,
    ):
        field = next(
            key for key, label in content_fields.items()
            if label == match.group(1)
        )
        if not metadata.get(field):
            metadata[field] = match.group(2).strip()
    return metadata



def get_incident_analyses(incident_id: str):
    """Load saved RAG context and analyses for an incident."""

    metadata = get_incident_record(incident_id)
    if metadata is None:
        return None

    return {
        "log_analysis": metadata.get("log_analysis", ""),
        "knowledge": metadata.get("knowledge", ""),
        "knowledge_analysis": metadata.get("knowledge_analysis", ""),
        "code_analysis": metadata.get("code_analysis", ""),
    }


def search_knowledge( query: str, k: int = 4):

    vector_store = get_vector_store()

    results = vector_store.similarity_search(
        query,
        k=k
    )

    return results