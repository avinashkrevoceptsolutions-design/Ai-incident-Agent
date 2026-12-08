import uuid
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.services import qdrant_service


class FeaturePersistenceTests(unittest.TestCase):
    def test_index_and_retrieve_feature_record(self):
        feature = {
            "feature_id": "FEAT-12345678",
            "status": "TESTS_RUNNING",
            "implementation_plan": "Add an audit endpoint.",
            "files_to_modify": ["app/api/audit.py"],
        }
        vector_store = Mock()
        client = Mock()
        client.retrieve.return_value = [
            SimpleNamespace(
                payload={"metadata": {"feature_data": feature}},
            )
        ]

        with (
            patch.object(
                qdrant_service,
                "get_vector_store",
                return_value=vector_store,
            ) as get_vector_store,
            patch.object(
                qdrant_service,
                "get_qdrant_client",
                return_value=client,
            ),
        ):
            self.assertEqual(
                qdrant_service.index_feature(feature),
                feature["feature_id"],
            )
            saved_feature = qdrant_service.get_feature_record(feature["feature_id"])

        self.assertEqual(saved_feature, feature)
        self.assertEqual(
            [call.args for call in get_vector_store.call_args_list],
            [
                (qdrant_service.FEATURE_COLLECTION_NAME,),
                (qdrant_service.FEATURE_COLLECTION_NAME,),
            ],
        )
        self.assertEqual(
            client.retrieve.call_args.kwargs["collection_name"],
            qdrant_service.FEATURE_COLLECTION_NAME,
        )
        call = vector_store.add_texts.call_args.kwargs
        self.assertEqual(call["metadatas"][0]["source_type"], "feature")
        self.assertEqual(call["metadatas"][0]["feature_data"], feature)
        self.assertEqual(
            call["ids"],
            [
                str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        "feature:FEAT-12345678",
                    )
                )
            ],
        )

    def test_feature_collection_is_separate_from_incident_collection(self):
        self.assertNotEqual(
            qdrant_service.FEATURE_COLLECTION_NAME,
            qdrant_service.COLLECTION_NAME,
        )

    def test_legacy_feature_record_is_moved_to_feature_collection(self):
        feature = {
            "feature_id": "FEAT-LEGACY",
            "status": "RECEIVED",
            "feature_request": "Add password reset.",
        }
        vector_store = Mock()
        client = Mock()
        client.retrieve.side_effect = [
            [],
            [SimpleNamespace(payload={"metadata": {"feature_data": feature}})],
        ]

        with (
            patch.object(
                qdrant_service,
                "get_vector_store",
                return_value=vector_store,
            ),
            patch.object(
                qdrant_service,
                "get_qdrant_client",
                return_value=client,
            ),
        ):
            saved_feature = qdrant_service.get_feature_record(feature["feature_id"])

        self.assertEqual(saved_feature, feature)
        self.assertEqual(
            [call.kwargs["collection_name"] for call in client.retrieve.call_args_list],
            [
                qdrant_service.FEATURE_COLLECTION_NAME,
                qdrant_service.COLLECTION_NAME,
            ],
        )
        self.assertEqual(
            vector_store.add_texts.call_args.kwargs["metadatas"][0]["feature_data"],
            feature,
        )