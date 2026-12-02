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
