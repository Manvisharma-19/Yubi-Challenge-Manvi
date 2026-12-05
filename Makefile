IMAGE := yubi-bond-engine

.PHONY: run test bench local-run local-test web clean

## One command: build the container (runs all tests) and run end to end on sample data
run:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE)

## Run the test suite inside the container
test:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE) python -m pytest -q -p no:cacheprovider

## Larger benchmark: 100k quotes
bench:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE) python -m bondengine bench --n 100000

## Without Docker (needs Python 3.11+ and: pip install -r requirements.txt)
local-run:
	PYTHONPATH=src python -m bondengine run

local-test:
	python -m pytest

## Web UI on http://localhost:8501 (needs: pip install -r app/requirements.txt)
web:
	streamlit run app/streamlit_app.py

clean:
	rm -rf output .pytest_cache .hypothesis
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
