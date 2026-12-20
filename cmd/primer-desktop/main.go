package main

import (
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"time"

	"github.com/caoronglin/primer/internal/api"
	"github.com/caoronglin/primer/internal/primer3"
	"github.com/egoist/mygo"
)

// DesktopBridge exposes typed native desktop metadata to the MyGo WebView frontend.
type DesktopBridge struct {
	AppVersion    string
	EngineVersion string
	APIURL        string
}

// GetInfo returns desktop runtime and Primer3 C engine info.
func (b DesktopBridge) GetInfo() map[string]string {
	return map[string]string{
		"app_version":    b.AppVersion,
		"engine_version": b.EngineVersion,
		"api_url":        b.APIURL,
		"framework":      "mygo",
	}
}

func main() {
	dataDir := os.Getenv("PRIMER_DATA_DIR")
	if dataDir == "" {
		if home, err := os.UserHomeDir(); err == nil {
			dataDir = filepath.Join(home, ".primer3-workbench")
		} else {
			dataDir = "./primer-data"
		}
	}

	cfg := primer3.DiscoverConfig()
	eng, err := primer3.NewEngine(cfg)
	if err != nil {
		log.Fatalf("Primer3 C engine failed to start: %v", err)
	}
	defer eng.Close()

	srv, err := api.NewServer(dataDir, eng)
	if err != nil {
		log.Fatalf("Workbench server failed to initialize: %v", err)
	}

	// Bind ephemeral loopback port so multiple instances never collide
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		log.Fatalf("failed to bind loopback port: %v", err)
	}
	apiURL := fmt.Sprintf("http://%s", ln.Addr().String())

	httpServer := &http.Server{
		Handler:           srv.Handler(),
		ReadHeaderTimeout: 10 * time.Second,
		IdleTimeout:       120 * time.Second,
	}
	go func() {
		if err := httpServer.Serve(ln); err != nil && err != http.ErrServerClosed {
			log.Printf("local API server error: %v", err)
		}
	}()

	mygo.Bind(DesktopBridge{
		AppVersion:    api.AppVersion,
		EngineVersion: eng.Version(),
		APIURL:        apiURL,
	})

	mygo.App.WhenReady(func() {
		mygo.NewWindow(mygo.WindowOptions{
			Title:  "Primer3 Workbench",
			URL:    apiURL,
			Width:  1360,
			Height: 860,
		})
	})

	if err := mygo.App.Run(); err != nil {
		log.Fatal(err)
	}
}
