.PHONY: all primer3 stage-deps frontend build test bench lint run desktop clean

PRIMER3_DIR := third_party/primer3
BIN_DIR := bin
PRIMER3_OUT := $(BIN_DIR)/primer3
EMBED_BUNDLE := internal/primer3/embedded/bundle

all: primer3 frontend build

primer3:
	$(MAKE) -C $(PRIMER3_DIR) all
	mkdir -p $(PRIMER3_OUT)/primer3_config
	cp $(PRIMER3_DIR)/primer3_core $(PRIMER3_DIR)/ntthal $(PRIMER3_DIR)/oligotm $(PRIMER3_DIR)/ntdpal $(PRIMER3_DIR)/amplicon3_core $(PRIMER3_OUT)/
	cp -r $(PRIMER3_DIR)/primer3_config/* $(PRIMER3_OUT)/primer3_config/

stage-deps: primer3
	rm -rf $(EMBED_BUNDLE)/primer3_core $(EMBED_BUNDLE)/ntthal $(EMBED_BUNDLE)/oligotm $(EMBED_BUNDLE)/ntdpal $(EMBED_BUNDLE)/amplicon3_core $(EMBED_BUNDLE)/seqkit $(EMBED_BUNDLE)/primer3_config
	mkdir -p $(EMBED_BUNDLE)/primer3_config
	cp $(PRIMER3_OUT)/primer3_core $(PRIMER3_OUT)/ntthal $(PRIMER3_OUT)/oligotm $(PRIMER3_OUT)/ntdpal $(PRIMER3_OUT)/amplicon3_core $(EMBED_BUNDLE)/
	cp -r $(PRIMER3_OUT)/primer3_config/* $(EMBED_BUNDLE)/primer3_config/
	if [ -f $(BIN_DIR)/seqkit/seqkit ]; then cp $(BIN_DIR)/seqkit/seqkit $(EMBED_BUNDLE)/seqkit; fi

frontend:
	cd frontend && pnpm install --frozen-lockfile && pnpm build

build: stage-deps
	CGO_ENABLED=0 go build -tags embed_primer3 -trimpath -ldflags="-s -w" -o $(BIN_DIR)/primer-server ./cmd/primer-server
	CGO_ENABLED=0 go build -tags embed_primer3 -trimpath -ldflags="-s -w" -o $(BIN_DIR)/primer-desktop ./cmd/primer-desktop

test:
	go test -v -race ./...
	cd frontend && pnpm test:run

bench:
	go test -bench=. -benchmem ./internal/primer3

lint:
	go vet ./...
	cd frontend && pnpm lint

run: build
	./$(BIN_DIR)/primer-server --host 127.0.0.1 --port 8000

desktop: build
	./$(BIN_DIR)/primer-desktop

clean:
	$(MAKE) -C $(PRIMER3_DIR) clean || true
	rm -rf $(BIN_DIR)
	rm -rf $(EMBED_BUNDLE)/primer3_core $(EMBED_BUNDLE)/ntthal $(EMBED_BUNDLE)/oligotm $(EMBED_BUNDLE)/ntdpal $(EMBED_BUNDLE)/amplicon3_core $(EMBED_BUNDLE)/seqkit $(EMBED_BUNDLE)/primer3_config
