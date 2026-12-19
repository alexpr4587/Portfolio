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
