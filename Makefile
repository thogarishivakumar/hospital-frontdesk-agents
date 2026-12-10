.PHONY: install demo tools test check clean

install:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

demo:
	.venv/bin/python -m frontdesk.demo

tools:
	.venv/bin/python -m frontdesk.inspect_mcp --db /tmp/frontdesk-inspect.db

test:
	.venv/bin/python -m pytest -q

check: demo test

clean:
	rm -rf .pytest_cache __pycache__ frontdesk/__pycache__ tests/__pycache__ clinic.db
