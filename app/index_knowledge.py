from app.services.qdrant_service import index_knowledge


if __name__ == "__main__":

    count = index_knowledge()

    print(
        f"Successfully indexed {count} document chunks."
    )