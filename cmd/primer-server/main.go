package main

import (
	"context"
	"flag"
	"fmt"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/caoronglin/primer/internal/api"
	"github.com/caoronglin/primer/internal/primer3"
	"github.com/caoronglin/primer/internal/security"
)

func main() {
	host := flag.String("host", envOr("PRIMER_WEB_HOST", "127.0.0.1"), "listen host (loopback recommended)")
	port := flag.Int("port", 8000, "listen port")
	dataDir := flag.String("data-dir", envOr("PRIMER_DATA_DIR", "./primer-data"), "persistent workspace directory")
	allowRemote := flag.Bool("allow-remote", false, "explicitly allow binding to non-loopback address")
	flag.Parse()

	if !*allowRemote && !security.IsLoopbackHost(*host) {
		log.Fatalf("refusing to bind non-loopback host %q without --allow-remote (see SECURITY.md)", *host)
	}

	cfg := primer3.DiscoverConfig()
	eng, err := primer3.NewEngine(cfg)
	if err != nil {
		log.Fatalf("failed to initialize Primer3 C engine: %v", err)
	}
	defer eng.Close()

	srv, err := api.NewServer(*dataDir, eng)
	if err != nil {
		log.Fatalf("failed to initialize API server: %v", err)
	}

	addr := fmt.Sprintf("%s:%d", *host, *port)
	httpServer := &http.Server{
		Addr:              addr,
		Handler:           srv.Handler(),
		ReadHeaderTimeout: 10 * time.Second,
		IdleTimeout:       120 * time.Second,
	}

	go func() {
		sigCh := make(chan os.Signal, 1)
		signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)
		<-sigCh
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		_ = httpServer.Shutdown(ctx)
	}()

	log.Printf("Primer3 Workbench %s (%s) listening on http://%s", api.AppVersion, eng.Version(), addr)
	if err := httpServer.ListenAndServe(); err != nil && err != http.ErrServerClosed {
		log.Fatalf("server error: %v", err)
	}
}

func envOr(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}
