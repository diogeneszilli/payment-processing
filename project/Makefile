.PHONY: up down build migrate migrate-create seed logs test init

up:
	docker compose up -d --build

down:
	docker compose down

build:
	docker compose build

migrate:
	docker compose exec backend alembic upgrade head

migrate-create:
	docker compose exec backend alembic revision --autogenerate -m "$(msg)"

seed:
	docker compose exec backend python -m backend.seed

init: up
	@echo "Waiting for services..."
	@sleep 3
	$(MAKE) migrate
	$(MAKE) seed
	@echo "Ready! API: http://localhost:8000/docs  Frontend: http://localhost:3000"

logs:
	docker compose logs -f

logs-backend:
	docker compose logs -f backend

logs-celery:
	docker compose logs -f celery-worker celery-beat

test:
	docker compose exec backend python -m pytest tests/ -v

test-local:
	python -m pytest tests/ -v
