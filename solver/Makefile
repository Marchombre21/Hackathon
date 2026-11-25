# `make demo` prints JSON by default.
# Run `make demo ARGS="350 350 OF --verbose"` for a readable report.
ARGS ?= 350 350 OF

.PHONY: test setup demo app

test:
	uv run --locked python -B -m unittest discover -s tests -v

setup:
	uv sync --locked

demo:
	@uv run --locked python -B demo.py $(ARGS)

# uv installs Streamlit in the app environment on the first run.
app:
	uv run --locked --with 'streamlit>=1.40,<2' streamlit run app.py
