# `make demo` prints JSON by default.
# Run `make demo ARGS="350 350 OF --verbose"` for a readable report.
ARGS ?= 350 350 OF

.PHONY: test setup demo app

test:
	uv run --locked python -B -m unittest discover -s tests -v

setup:
	uv sync --locked --extra app

demo:
	@uv run --locked python -B demo.py $(ARGS)

PORT ?= 8501
app:
	@echo "http://127.0.0.1:$(PORT) — arrêt par Ctrl+C"
	uv run --locked --extra app streamlit run app.py --server.address=127.0.0.1 --server.port="$(PORT)" --server.headless=true --browser.gatherUsageStats=false
