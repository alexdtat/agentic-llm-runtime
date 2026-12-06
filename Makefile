.PHONY: test smoke up down
test smoke:
	./scripts/check.sh
up:
	docker compose up --build -d --wait
down:
	docker compose down -v --remove-orphans

.PHONY: demo matrix
demo:
	bash scripts/checkpoint3-demo.sh
matrix:
	@python3 scripts/checkpoint3_matrix.py --published-deepseek

.PHONY: ci ci-images
ci:
	bash scripts/ci-offline.sh
ci-images:
	PROBE_TOKEN=ci-image-build docker compose -f track_a/compose.yaml --profile test build

.PHONY: matrix-final
matrix-final:
	@python3 scripts/final_matrix.py
