.PHONY: install test lint clean build

# Installation
install:
	pip install -e ".[dev]"

# Testing
test:
	python -m pytest tests/ -v --cov=cron_manager

test-cov:
	python -m pytest tests/ -v --cov=cron_manager --cov-report=html --cov-report=term

# Linting
lint:
	flake8 cron_manager/ tests/

# Cleanup
clean:
	rm -rf build/ dist/ *.egg-info/ __pycache__/
	find . -name '*.pyc' -delete
	find . -name '__pycache__' -type d -delete
	rm -rf .pytest_cache/ .coverage htmlcov/

# Build distribution packages
build: clean
	python -m build

# Release
release: clean
	python -m build
	python -m twine upload dist/*

# Run the manager
run:
	cron-manager run config.yaml

# Show help
help:
	@echo "Cron Manager Makefile"
	@echo ""
	@echo "Targets:"
	@echo "  install    Install package with dev dependencies"
	@echo "  test       Run test suite"
	@echo "  test-cov   Run tests with coverage report"
	@echo "  lint       Run flake8 linter"
	@echo "  clean      Remove build artifacts"
	@echo "  build      Build distribution packages"
	@echo "  release    Build and upload to PyPI"
	@echo "  run        Run cron-manager with config.yaml"
