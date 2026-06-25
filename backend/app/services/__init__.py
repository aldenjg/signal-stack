# Service classes live here. AI provider access (embeddings, triage) must stay
# behind service classes so the app is not tightly coupled to one vendor.
#   ai_service.py        -> generate_embedding, generate_triage_summary
#   embedding_service.py -> build combined text, store/query vectors
#   similarity_service.py-> vector search + threshold classification
#   triage_service.py    -> orchestrates LLM triage
