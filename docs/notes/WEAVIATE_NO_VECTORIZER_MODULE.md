# Weaviate runs no vectorizer module

Recorded 2026-12-20, ruling 2026-12-20d item 8. This removes `transformers-inference` together with Weaviate's `text2vec-transformers` setting.

## Why it was safe to remove

- **Both collections have no vectorizer.** `CommentaryChunk` and `TheologicalEntity` are created with `Configure.Vectorizer.none()`, in `pipeline/scripts/setup_weaviate_schema.py` and `pipeline/scripts/copy_test_to_prod.py`. The live schema showed the same on 2026-12-20: vectorizer none, no module config.
- **Vectors come from outside Weaviate.** Ingest makes its vectors with `qwen3-embedding`, and the API embeds each query through LiteLLM and passes the vector to `near_vector` and `hybrid`.
- **No code runs `near_text`**, the one query that needs a vectorizer module.
- **The module was a start-up risk for nothing.** While it was enabled, Weaviate 1.34.0 waited for the inference pod at start-up (`modules/text2vec-transformers/module.go`, `WaitForStartup`). A Weaviate restart while that pod was down would have failed every search, for a module no collection used.

`charts/test_weaviate_modules.py` asserts the first three points over the source, so a change that brings a vectorizer back fails a test, not a visitor.

## The `USE_CLIENT_SIDE_VECTORIZATION=false` path

`ingest.py` still reads this flag. With `false` it inserts objects with **no vector**. Because the collections have no vectorizer, Weaviate does not fill one in, and vector search cannot find those objects.

This was already true before the module was removed. The module was never wired to the collections. It would also have used a different model (mpnet) from the one that embeds queries.

Making ingest refuse `false` is a separate change, not made here.

## Not changed

- `docker-compose.yml` (local development) still starts a transformers container. It does no harm there, and removing it is a separate change.
- The test site's override, `values-ollama-gpu.yaml`, already disables this module. It enables `text2vec-ollama` instead, which no collection uses either. That is a separate change too.
