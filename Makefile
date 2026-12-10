.PHONY: up down logs demo test test-backend test-frontend e2e evals lint data

up:            ## Build and start the full stack
	docker compose up --build -d

down:          ## Stop the stack (keeps the database volume)
	docker compose down

logs:
	docker compose logs -f

demo:          ## Run one full growth loop against the running stack
	docker compose exec backend python scripts/demo.py

evals:         ## Run the agent evaluation suite inside the backend container
	docker compose exec backend python -m app.evals.suite

test: test-backend test-frontend

test-backend:  ## Needs a local PostgreSQL (see README)
	cd backend && ruff check app tests scripts && pytest --cov=app && python -m app.evals.suite

test-frontend:
	cd frontend && npm run typecheck && npm test && npm run build

e2e:           ## Browser tests against the running stack
	cd frontend && npx playwright test

data:          ## Regenerate the synthetic datasets (deterministic)
	cd backend && python scripts/generate_synthetic_data.py && python scripts/generate_eval_dataset.py
