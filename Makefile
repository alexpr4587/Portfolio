.PHONY: dev sync research service docker-up docker-down docker-logs ibkr-live-up ibkr-live-down ibkr-live-logs tailscale

dev:
	./scripts/run_dev.sh

service:
	./scripts/install_service.sh

sync:
	./scripts/sync.sh

research:
	jupyter lab research/notebooks

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f portfolio

ibkr-live-up:
	docker compose -f docker-compose.ibkr-live.yml up -d

ibkr-live-down:
	docker compose -f docker-compose.ibkr-live.yml down

ibkr-live-logs:
	docker compose -f docker-compose.ibkr-live.yml logs -f

tailscale:
	./scripts/install_tailscale_proxy.sh

PYTHON ?= python3
RESEARCH_PYTHONPATH = research/notebooks/Phases:.

setup:
	$(PYTHON) -m pip install -r requirements-research.txt

snapshot:
	PYTHONPATH="$(RESEARCH_PYTHONPATH)" $(PYTHON) -c "from phase_utils import load_snapshot; print('snapshot:', load_snapshot(refresh=True)['date'])"

run:
	$(PYTHON) scripts/run_all.py

smoke:
	$(PYTHON) scripts/run_all.py --smoke --manifest /tmp/quant_research_run_manifest.json

test:
	$(PYTHON) -m pytest -q

docs:
	$(PYTHON) scripts/render_features.py

check:
	$(PYTHON) scripts/check_consistency.py --write-report research/results/consistency_report.json

check-ci:
	$(PYTHON) scripts/check_consistency.py --skip-data --write-report /tmp/consistency_report.json

verify: run check test
