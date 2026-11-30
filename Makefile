.PHONY: all build test bench fmt vet
NO ?= tmp/nolang-v0.4.41/bin/no

all: build

build:
	sh scripts/dev.sh --help >/dev/null

test:
	sh scripts/test.sh

bench:
	sh scripts/benchmark.sh $(BENCH_ARGS)

fmt:
	$(NO) fmt -w noedit

vet:
	cd noedit && $(abspath $(NO)) vet --strict
