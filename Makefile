PY := .venv/bin/python

.PHONY: setup dev-api dev-web test live clean
setup:
	python3.12 -m venv .venv && .venv/bin/pip install -r requirements.lock && npm --prefix web ci
dev-api:
	$(PY) -m uvicorn api.main:app --host 127.0.0.1 --port 8000
dev-web:
	npm --prefix web run dev
test:
	$(PY) -m pytest -q && npm --prefix web run build
live:
	$(PY) -m pytest -q -m live
clean:  ## delete every local job, frame, audio file and cached model output
	rm -rf data
