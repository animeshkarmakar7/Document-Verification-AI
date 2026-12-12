from langchain_text_splitters import RecursiveCharacterTextSplitter


def main() -> None:
    splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
        chunk_size=900,
        chunk_overlap=120,
    )
    chunks = splitter.split_text("Legal document smoke test. " * 200)
    assert chunks, "splitter returned no chunks"
    assert all(chunk.strip() for chunk in chunks), "splitter returned an empty chunk"
    print(f"splitter ready: {len(chunks)} non-empty chunks")


if __name__ == "__main__":
    main()
