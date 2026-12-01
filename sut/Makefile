# Thin wrapper over the Bash scripts, which hold all the logic (they also run in Git Bash on Windows).
# Run from the repo root:  make -C sut up | down | logs | healthcheck | test
# Extra arguments for logs:  make -C sut logs ARGS="-f analytics"
# Test mode (unit|fast|fault|ui|all, default fast):  make -C sut test MODE=unit

SCRIPTS := ../scripts
MODE ?= fast

.PHONY: up down logs healthcheck test

up:
	bash $(SCRIPTS)/up.sh

down:
	bash $(SCRIPTS)/down.sh

logs:
	bash $(SCRIPTS)/logs.sh $(ARGS)

healthcheck:
	bash $(SCRIPTS)/healthcheck.sh

test:
	bash $(SCRIPTS)/test.sh $(MODE)
