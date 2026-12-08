# Prep-only environment for building the demo data package in a cloud session (source it from backend/).
# Every writable runtime folder goes under $ARP_DEMO_STATE, so `scripts/demo_pack.py export` can pack exactly that folder.
export ARP_DEMO_STATE=${ARP_DEMO_STATE:-/home/user/demo-state}
export ARP_POSTGRES_DSN=${ARP_POSTGRES_DSN:-postgresql+psycopg://arp:arp@localhost:5432/arp_demo}
for d in runs documents xbrl publish blobs review_quality review_analytics value_chain_recipes reports report_images \
         report_templates stewardship_streams scorecards; do mkdir -p "$ARP_DEMO_STATE/$d"; done
export ARP_RUNS_DIR=$ARP_DEMO_STATE/runs ARP_DOCUMENTS_DIR=$ARP_DEMO_STATE/documents ARP_XBRL_DIR=$ARP_DEMO_STATE/xbrl \
  ARP_PUBLISH_STATE_DIR=$ARP_DEMO_STATE/publish ARP_BLOB_STORE_DIR=$ARP_DEMO_STATE/blobs \
  ARP_REVIEW_QUALITY_DIR=$ARP_DEMO_STATE/review_quality ARP_REVIEW_ANALYTICS_DIR=$ARP_DEMO_STATE/review_analytics \
  ARP_VALUE_CHAIN_RECIPES_DIR=$ARP_DEMO_STATE/value_chain_recipes ARP_REPORTS_DIR=$ARP_DEMO_STATE/reports \
  ARP_REPORT_IMAGES_DIR=$ARP_DEMO_STATE/report_images ARP_REPORT_TEMPLATES_DIR=$ARP_DEMO_STATE/report_templates \
  ARP_STEWARDSHIP_STREAMS_DIR=$ARP_DEMO_STATE/stewardship_streams ARP_SCORECARDS_DIR=$ARP_DEMO_STATE/scorecards
# Cache folders stay out of the package.
export ARP_CACHE_DIR=/home/user/demo-cache/cache ARP_DOCUMENT_STORE_DIR=/home/user/demo-cache/document_store
# Model calls go through demo-data/prep/claude_cli_llm.py (no Gemini or Anthropic key here); the key only selects
# the Claude branch of build_llm_client. huggingface.co is blocked here, so no local embeddings.
export ARP_ANTHROPIC_API_KEY=prep-claude-cli ARP_GEMINI_API_KEY= ARP_HYBRID_RETRIEVAL_ENABLED=false
export ARP_LLM_MODEL=claude-sonnet-5-5 ARP_LLM_VERIFIER_MODEL=claude-opus-5-5
export ARP_USERS_FILE=${ARP_USERS_FILE:-$(cd .. && pwd)/config/users.e2e.json}
export PYTHONPATH=$(cd .. && pwd)/demo-data/prep${PYTHONPATH:+:$PYTHONPATH}
