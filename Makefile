.PHONY: dev agent db-up db-down db-reset test fmt

dev:
	uvicorn app.main:app --reload --port 8000

agent:
	python -m app.scheduler

db-up:
	docker run -d --name zhc-postgres \
		-e POSTGRES_USER=zhc -e POSTGRES_PASSWORD=zhc -e POSTGRES_DB=zhc \
		-p 5432:5432 postgres:16-alpine

db-down:
	docker rm -f zhc-postgres

db-reset: db-down db-up

test:
	pytest -q
