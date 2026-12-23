PCG_ROOT ?= $(abspath ../ai-capabilities)
PCG_TARGET ?= $(CURDIR)
PCG_BIN := $(CURDIR)/.agents/capabilities
export PCG_ROOT PCG_TARGET PCG_BIN
.PHONY: guard
guard:
	@python3 -IB .agents/capabilities/guard.py verify
	@$(MAKE) --no-print-directory -f "$(PCG_ROOT)/ci/Makefile.guard" guard
