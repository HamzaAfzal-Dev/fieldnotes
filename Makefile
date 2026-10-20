.PHONY: eval-retrieval-public eval-semantic-public eval-hybrid-public bench-retrieval-load bench-retrieval setup infra migrate seed dev api web check format format-check lint typecheck test test-db e2e build worker worker-once worker-check sweep-blobs parser-build docs-check migration-check eval-retrieval semantic-setup dev-semantic embeddings-retry eval-hybrid eval-semantic eval-retrieval-stress eval-hybrid-stress eval-semantic-stress
setup:
	bun install --frozen-lockfile
	uv sync --project services/api --locked
	$(MAKE) infra parser-build migrate seed
infra:
	docker compose -f infra/compose.yml up -d --wait
parser-build:
	uv run --inexact --project services/api python -m fieldnotes.ingestion.build_parser
migrate:
	cd services/api && uv run --inexact alembic upgrade head
seed:
	uv run --inexact --project services/api python -m fieldnotes.seed
dev:
	bun scripts/dev.mjs
api:
	uv run --inexact --project services/api uvicorn fieldnotes.api.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
web:
	bun run dev
format:
	bun run format
	cd services/api && uv run --inexact ruff format fieldnotes migrations tests
format-check:
	bun run format:check
	cd services/api && uv run --inexact ruff format --check fieldnotes migrations tests
lint:
	cd services/api && uv run --inexact ruff check fieldnotes migrations tests
typecheck:
	bun run check
	cd services/api && uv run --inexact mypy fieldnotes
check: format-check lint typecheck test eval-retrieval eval-retrieval-stress eval-answers-check eval-answers-tuning-check eval-answers-candidates-check docs-check migration-check build
test-db:
	sh scripts/test-database.sh
test: test-db
	uv run --inexact --project services/api pytest services/api/tests

e2e:
	sh scripts/e2e.sh
build:
	bun run build
worker:
	uv run --inexact --project services/api python -m fieldnotes.worker.main
worker-once:
	uv run --inexact --project services/api python -m fieldnotes.worker.main --once
worker-check:
	uv run --inexact --project services/api python -m fieldnotes.worker.main --check
sweep-blobs:
	uv run --inexact --project services/api python -m fieldnotes.worker.main --sweep
docs-check:
	python3 scripts/validate_docs.py

migration-check:
	cd services/api && uv run --inexact alembic check

eval-retrieval:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.evaluation_runner

# Explicit download; ordinary setup/check never requires a model or hosted account.
semantic-setup:
	uv sync --project services/api --locked --extra semantic
	uv run --inexact --project services/api python -m fieldnotes.providers.local_embeddings setup

dev-semantic:
	FIELDNOTES_EMBEDDING_BACKEND=local bun scripts/dev.mjs

embeddings-retry:
	FIELDNOTES_EMBEDDING_BACKEND=local uv run --inexact --project services/api python -m fieldnotes.providers.local_embeddings retry-failed

eval-hybrid:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.evaluation_runner --mode hybrid

eval-semantic:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.evaluation_runner --mode semantic

# Larger synthetic regression corpus; real local model modes remain opt-in.
eval-retrieval-stress:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.evaluation_runner --suite stress

eval-hybrid-stress:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.evaluation_runner --suite stress --mode hybrid

eval-semantic-stress:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.evaluation_runner --suite stress --mode semantic

# Licensed public research sample; labels await independent review, no acceptance baseline.
eval-retrieval-public:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.evaluation_runner --suite public

eval-semantic-public:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.evaluation_runner --suite public --mode semantic

eval-hybrid-public:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.evaluation_runner --suite public --mode hybrid

# Opt-in 100,000-chunk synthetic database/API capacity diagnostic; no model inference.
bench-retrieval:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.capacity

# Same isolated corpus plus four concurrent tabs in shared/separate workspace phases.
bench-retrieval-load:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.capacity --users 4 --rounds 8 --output .data/evals/load-capacity-latest.json

# Opt-in real local model, loopback HTTP, concurrent saves and separate indexing process.
.PHONY: bench-inference-load
bench-inference-load:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.http_load

# Explicit second real asset installation; never changes the configured/default root.
.PHONY: semantic-stage-fp32 validate-model-parity validate-profile-migration
semantic-stage-fp32:
	uv sync --project services/api --locked --extra semantic
	FIELDNOTES_EMBEDDING_ROOT=.data/embedding-model-fp32 uv run --inexact --project services/api python -m fieldnotes.providers.local_embeddings setup --variant fp32

validate-model-parity:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.model_validation parity --output .data/evals/onnx-parity-latest.json

validate-profile-migration:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.model_validation migration --output .data/evals/real-profile-migration-latest.json

# Built-app deployment on this machine; isolated persistent local database/originals.
.PHONY: local-deploy-setup local-deploy local-deploy-check bench-local-deployment
local-deploy-setup: infra build
	uv run --inexact --project services/api python -m fieldnotes.local_deployment setup

local-deploy:
	uv run --inexact --project services/api python -m fieldnotes.local_deployment run

local-deploy-check:
	bun run test:deployment

bench-local-deployment:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.http_load --built-gateway --readers 3 --rounds 20 --output .data/evals/built-local-deployment-load.json

# Explicit download/service for optional local generation; normal CI uses deterministic fakes.
.PHONY: generation-setup generation-serve
generation-setup:
	uv run --inexact --project services/api python -m fieldnotes.providers.ollama_answers setup
generation-serve:
	uv run --inexact --project services/api python -m fieldnotes.providers.ollama_answers serve

.PHONY: validate-generation
validate-generation:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.generation_validation --output .data/evals/local-generation-smoke.json

# Offline artifact integrity is distinct from the intentionally failing quality gate.
.PHONY: eval-answers-check eval-answers-gate eval-answers-live
eval-answers-check:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_review verify

eval-answers-gate:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_review verify --require-pass

# Opt-in real loopback model job; synthetic evidence only, separate explicit budget.
eval-answers-live:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_evaluation generate --resume --output .data/evals/answers-v2-candidate.json --max-reserved-tokens 300000

.PHONY: eval-answers-tuning eval-answers-tuning-check
eval-answers-tuning:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_evaluation generate --selection tuning --resume --output .data/evals/answer-v2-tuning.json --max-reserved-tokens 120000

eval-answers-tuning-check:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_review verify --run evals/answers/prompt-v2-tuning/run.json --review evals/answers/prompt-v2-tuning/review.json --output evals/answers/prompt-v2-tuning/measurement.json --report evals/answers/prompt-v2-tuning/report.md

# Isolated candidate assets and fixed synthetic tuning; never selects a deployed model.
.PHONY: stage-generation-candidate eval-answers-8b-tuning eval-answers-candidates-check validate-grounding
stage-generation-candidate:
	uv run --inexact --project services/api python -m fieldnotes.providers.candidate_answers setup

eval-answers-8b-tuning:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_evaluation generate --candidate --selection tuning --timeout-seconds 3600 --resume --output .data/evals/answer-8b-extended-tuning.json --max-reserved-tokens 180000

eval-answers-candidates-check:
	uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_review verify --run evals/answers/prompt-v3-tuning/run.json --review evals/answers/prompt-v3-tuning/review.json --output evals/answers/prompt-v3-tuning/measurement.json --report evals/answers/prompt-v3-tuning/report.md
	uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_review verify --run evals/answers/prompt-v4-tuning/run.json --review evals/answers/prompt-v4-tuning/review.json --output evals/answers/prompt-v4-tuning/measurement.json --report evals/answers/prompt-v4-tuning/report.md
	uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_review verify --run evals/answers/prompt-v5-tuning/run.json --review evals/answers/prompt-v5-tuning/review.json --output evals/answers/prompt-v5-tuning/measurement.json --report evals/answers/prompt-v5-tuning/report.md

	uv run --inexact --project services/api python -m fieldnotes.retrieval.answer_review verify --run evals/answers/model-4b-tuning/run.json --review evals/answers/model-4b-tuning/review.json --output evals/answers/model-4b-tuning/measurement.json --report evals/answers/model-4b-tuning/report.md

validate-grounding:
	FIELDNOTES_LIVE_GROUNDING=1 uv run --inexact --project services/api pytest services/api/tests/test_answer_grounding_live.py -q

# One synthetic runtime probe, not a semantic acceptance gate; owns/stops its daemon.
.PHONY: probe-generation-8b
probe-generation-8b:
	uv run --inexact --project services/api python evals/answers/model-8b-tuning/runtime_probe.py --cache-type q8_0 --json-output --timeout-seconds 3600 --output .data/evals/answer-8b-runtime-probe.json

# Explicit multi-model installation; retains all existing assets.
.PHONY: generation-models-setup generation-models-serve
generation-models-setup:
	uv run --inexact --project services/api python -m fieldnotes.providers.answer_models setup
generation-models-serve:
	uv run --inexact --project services/api python -m fieldnotes.providers.answer_models serve

# Frozen quotation holdout: integrity is CI-safe; the separate quality gate may fail.
.PHONY: eval-quotation-holdout-check eval-quotation-holdout-gate
eval-quotation-holdout-check:
	uv run --inexact --project services/api python evals/answers/qwen35-quotation-holdout-v1/score.py

eval-quotation-holdout-gate:
	uv run --inexact --project services/api python evals/answers/qwen35-quotation-holdout-v1/score.py --gate

# Explicit external provider selection; built local-deploy also defaults to Groq.
.PHONY: local-deploy-groq
local-deploy-groq:
	FIELDNOTES_LOCAL_ANSWER_BACKEND=groq uv run --inexact --project services/api python -m fieldnotes.local_deployment run

# Retained Groq tuning result: integrity is CI-safe, quality is a separate gate.
.PHONY: eval-groq-tuning-check eval-groq-tuning-gate
eval-groq-tuning-check:
	uv run --inexact --project services/api python evals/answers/groq-tuning/score.py

eval-groq-tuning-gate:
	uv run --inexact --project services/api python evals/answers/groq-tuning/score.py --gate

# Rejected versioned candidates: retain truthful failures without live CI calls.
.PHONY: eval-groq-prompt-trials-check
eval-groq-prompt-trials-check:
	uv run --inexact --project services/api python evals/answers/groq-v2-tuning/score.py
	uv run --inexact --project services/api python evals/answers/groq-v3-tuning/score.py
	uv run --inexact --project services/api python evals/answers/groq-v4-tuning/score.py

# Gemini candidates remain evaluation-only; these checks make no Google calls.
.PHONY: eval-gemini-tuning-check
eval-gemini-tuning-check:
	uv run --inexact --project services/api python evals/answers/gemini-tuning/score.py
	uv run --inexact --project services/api python evals/answers/gemini-tuning/score.py --folder evals/answers/gemini-flashlite-tuning

# Additive fictional data for the running built loopback application.
.PHONY: showcase showcase-answers
showcase:
	uv run --inexact --project services/api python -m fieldnotes.showcase

showcase-answers:
	uv run --inexact --project services/api python -m fieldnotes.showcase --answers
