# Convenience wrapper. The C++ build lives in src/Makefile.

.PHONY: all build test clean convert

all: build

# Build the ptdump_json extractor (C++; links vendored libptformat).
build:
	$(MAKE) -C src

# Run the end-to-end converter test (no real .ptx required).
test:
	python3 tests/test_convert.py

# Example conversion. Override with: make convert PTX=path/to.ptx OUT=out.dawproject TEMPO=120
PTX ?=
OUT ?= out.dawproject
TEMPO ?=
convert: build
	@if [ -z "$(PTX)" ]; then echo "usage: make convert PTX=<session.ptx> [OUT=out.dawproject] [TEMPO=120]"; exit 2; fi
	python3 src/ptx2dawproject.py "$(PTX)" "$(OUT)" $(if $(TEMPO),--tempo $(TEMPO),)

clean:
	$(MAKE) -C src clean
