.PHONY: install test test-cov lint run-api run-crawler run-scheduler docker-up docker-down

install:
	pip install -r requirements.txt

test:
	pytest

test-cov:
	pytest --cov=app --cov-report=term-missing --cov-report=html

lint:
	python -m py_compile $$(find app scripts tests -name "*.py")

run-api:
	uvicorn app.api.main:app --reload

run-crawler:
	python -m scripts.run_crawler

run-scheduler:
	python -m scripts.run_scheduler

docker-up:
	docker compose up --build

docker-down:
	docker compose down
