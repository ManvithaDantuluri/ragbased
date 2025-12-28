"""
Vector Search interface for Qdrant
Auto-creates collection if missing
Uses OpenAI embeddings (v1 API)
"""

import os
import logging
from typing import List, Dict, Any, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Filter,
    FieldCondition,
    MatchValue,
    VectorParams,
    Distance,
)

from openai import OpenAI

logger = logging.getLogger(__name__)


class VectorSearch:
    """Interface for vector similarity search using Qdrant"""

    def __init__(
        self,
        qdrant_host: str = "qdrant",
        qdrant_port: int = 6333,
        collection_name: str = "compliance_documents",
        embedding_model: str = "text-embedding-3-small",
        vector_size: int = 1536,
    ):
        self.collection_name = collection_name
        self.embedding_model = embedding_model
        self.vector_size = vector_size

        # Initialize Qdrant client
        self.qdrant_client = QdrantClient(
            host=qdrant_host,
            port=qdrant_port,
        )

        # Initialize OpenAI client
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")

        self.openai_client = OpenAI(api_key=api_key)

        # Ensure collection exists
        self._ensure_collection()

        logger.info(f"VectorSearch ready (collection='{collection_name}')")

    # ------------------------------------------------------------------
    # Collection management
    # ------------------------------------------------------------------
    def _ensure_collection(self):
        """Create Qdrant collection if it does not exist"""
        try:
            collections = self.qdrant_client.get_collections().collections
            existing = [c.name for c in collections]

            if self.collection_name not in existing:
                logger.info(
                    f"Creating Qdrant collection '{self.collection_name}'"
                )
                self.qdrant_client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(
                        size=self.vector_size,
                        distance=Distance.COSINE,
                    ),
                )
        except Exception as e:
            logger.error(f"Failed to ensure collection: {e}", exc_info=True)
            raise

    # ------------------------------------------------------------------
    # Embeddings
    # ------------------------------------------------------------------
    def _generate_embedding(self, text: str) -> List[float]:
        """Generate embedding using OpenAI"""
        try:
            response = self.openai_client.embeddings.create(
                model=self.embedding_model,
                input=text,
            )
            return response.data[0].embedding
        except Exception as e:
            logger.error(f"Embedding generation failed: {e}", exc_info=True)
            raise

    # ------------------------------------------------------------------
    # Vector search
    # ------------------------------------------------------------------
    def search(
        self,
        query: str,
        top_k: int = 5,
        score_threshold: float = 0.7,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Semantic similarity search"""
        try:
            query_vector = self._generate_embedding(query)

            query_filter = None
            if filters:
                conditions = [
                    FieldCondition(
                        key=f"metadata.{key}",
                        match=MatchValue(value=value),
                    )
                    for key, value in filters.items()
                ]
                query_filter = Filter(must=conditions)

            results = self.qdrant_client.search(
                collection_name=self.collection_name,
                query_vector=query_vector,
                limit=top_k,
                score_threshold=score_threshold,
                query_filter=query_filter,
                with_payload=True,
                with_vectors=False,
            )

            return [
                {
                    "id": point.id,
                    "text": point.payload.get("text", ""),
                    "metadata": point.payload.get("metadata", {}),
                    "score": point.score,
                }
                for point in results
            ]

        except Exception as e:
            logger.error(f"Vector search failed: {e}", exc_info=True)
            return []

    # ------------------------------------------------------------------
    # Metadata-only search
    # ------------------------------------------------------------------
    def search_by_metadata(
        self,
        metadata_filters: Dict[str, Any],
        top_k: int = 10,
    ) -> List[Dict[str, Any]]:
        """Search documents by metadata only"""
        try:
            conditions = [
                FieldCondition(
                    key=f"metadata.{key}",
                    match=MatchValue(value=value),
                )
                for key, value in metadata_filters.items()
            ]

            scroll_filter = Filter(must=conditions)

            points, _ = self.qdrant_client.scroll(
                collection_name=self.collection_name,
                scroll_filter=scroll_filter,
                limit=top_k,
                with_payload=True,
                with_vectors=False,
            )

            return [
                {
                    "id": point.id,
                    "text": point.payload.get("text", ""),
                    "metadata": point.payload.get("metadata", {}),
                    "score": 1.0,
                }
                for point in points
            ]

        except Exception as e:
            logger.error(f"Metadata search failed: {e}", exc_info=True)
            return []

    # ------------------------------------------------------------------
    # Collection stats
    # ------------------------------------------------------------------
    def get_collection_size(self) -> int:
        """Return number of vectors in collection"""
        try:
            info = self.qdrant_client.get_collection(self.collection_name)
            return info.points_count or 0
        except Exception as e:
            logger.warning(f"Collection size unavailable: {e}")
            return 0
