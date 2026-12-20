package primer3

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/caoronglin/primer/internal/primer3/embedded"
)

// Config holds paths and pool sizing for the Primer3 C engine.
type Config struct {
	Primer3CoreBin string
	OligoTmBin     string
	NtthalBin      string
	Amplicon3Bin   string
	ConfigDir      string
	PoolSize       int
	DefaultTimeout time.Duration
}

// DiscoverConfig locates compiled Primer3 C binaries and primer3_config/.
func DiscoverConfig() Config {
	cfg := Config{
		PoolSize:       runtime.NumCPU(),
		DefaultTimeout: 30 * time.Second,
	}
	if cfg.PoolSize < 2 {
		cfg.PoolSize = 2
	}
	if cfg.PoolSize > 8 {
		cfg.PoolSize = 8
	}

	exePath, _ := os.Executable()
	exeDir := filepath.Dir(exePath)
	wd, _ := os.Getwd()

	embeddedDir := ""
	if dir, ok, err := embedded.EnsureExtracted(); err == nil && ok {
		embeddedDir = dir
	}

	searchDirs := []string{
		os.Getenv("PRIMER3_BIN_DIR"),
		embeddedDir,
		filepath.Join(exeDir, "bin", "primer3"),
		filepath.Join(exeDir, "primer3"),
		filepath.Join(wd, "bin", "primer3"),
		filepath.Join(wd, "third_party", "primer3"),
		filepath.Join(wd, "..", "..", "bin", "primer3"),
		filepath.Join(wd, "..", "..", "third_party", "primer3"),
		filepath.Join(wd, "..", "bin", "primer3"),
	}

	findBin := func(envKey, name string) string {
		if v := os.Getenv(envKey); v != "" {
			if _, err := os.Stat(v); err == nil {
				return v
			}
		}
		if runtime.GOOS == "windows" {
			name += ".exe"
		}
		for _, dir := range searchDirs {
			if dir == "" {
				continue
			}
			cand := filepath.Join(dir, name)
			if st, err := os.Stat(cand); err == nil && !st.IsDir() {
				abs, _ := filepath.Abs(cand)
				return abs
			}
		}
		if p, err := exec.LookPath(name); err == nil {
			return p
		}
		return ""
	}

	cfg.Primer3CoreBin = findBin("PRIMER3_CORE_BIN", "primer3_core")
	cfg.OligoTmBin = findBin("PRIMER3_OLIGOTM_BIN", "oligotm")
	cfg.NtthalBin = findBin("PRIMER3_NTTHAL_BIN", "ntthal")
	cfg.Amplicon3Bin = findBin("PRIMER3_AMPLICON3_BIN", "amplicon3_core")

	if v := os.Getenv("PRIMER3_CONFIG_DIR"); v != "" {
		cfg.ConfigDir = v
	} else {
		for _, dir := range searchDirs {
			if dir == "" {
				continue
			}
			cand := filepath.Join(dir, "primer3_config")
			if st, err := os.Stat(cand); err == nil && st.IsDir() {
				abs, _ := filepath.Abs(cand)
				cfg.ConfigDir = abs + string(filepath.Separator)
				break
			}
		}
	}
	return cfg
}

type worker struct {
	cmd    *exec.Cmd
	stdin  io.WriteCloser
	stdout *bufio.Reader
	alive  bool
}

func (w *worker) close() {
	if !w.alive {
		return
	}
	w.alive = false
	_ = w.stdin.Close()
	if w.cmd != nil && w.cmd.Process != nil {
		_ = w.cmd.Process.Kill()
		_ = w.cmd.Wait()
	}
}

// Engine manages a persistent pool of primer3_core C processes plus thermo helpers.
type Engine struct {
	cfg     Config
	version string
	workers chan *worker
	closed  atomic.Bool
	mu      sync.Mutex
	thermo  *ThermoEngine
}

// NewEngine initializes the Primer3 C engine pool and validates primer3_core.
func NewEngine(cfg Config) (*Engine, error) {
	if cfg.Primer3CoreBin == "" {
		return nil, errors.New("primer3_core C binary not found; run 'make primer3' first")
	}
	if cfg.PoolSize <= 0 {
		cfg.PoolSize = 4
	}
	if cfg.DefaultTimeout <= 0 {
		cfg.DefaultTimeout = 30 * time.Second
	}

	// Probe version via --about
	out, err := exec.Command(cfg.Primer3CoreBin, "--about").CombinedOutput()
	if err != nil {
		return nil, fmt.Errorf("primer3_core --about failed: %w (%s)", err, string(out))
	}
	ver := strings.TrimSpace(string(out))

	e := &Engine{
		cfg:     cfg,
		version: ver,
		workers: make(chan *worker, cfg.PoolSize),
		thermo:  NewThermoEngine(cfg),
	}

	for i := 0; i < cfg.PoolSize; i++ {
		w, err := e.spawnWorker()
		if err != nil {
			e.Close()
			return nil, fmt.Errorf("failed to spawn primer3_core worker %d: %w", i, err)
		}
		e.workers <- w
	}
	return e, nil
}

func (e *Engine) spawnWorker() (*worker, error) {
	cmd := exec.Command(e.cfg.Primer3CoreBin, "--io_version=4", "--default_version=2")
	stdin, err := cmd.StdinPipe()
	if err != nil {
		return nil, err
	}
	stdoutPipe, err := cmd.StdoutPipe()
	if err != nil {
		_ = stdin.Close()
		return nil, err
	}
	cmd.Stderr = io.Discard
	if err := cmd.Start(); err != nil {
		_ = stdin.Close()
		return nil, err
	}
	return &worker{
		cmd:    cmd,
		stdin:  stdin,
		stdout: bufio.NewReaderSize(stdoutPipe, 64*1024),
		alive:  true,
	}, nil
}

// Version returns the exact Primer3 C release string (e.g. "libprimer3 release 2.6.1").
func (e *Engine) Version() string { return e.version }

// Config returns the active engine config.
func (e *Engine) Config() Config { return e.cfg }

// Thermo returns the companion C thermodynamic calculator.
func (e *Engine) Thermo() *ThermoEngine { return e.thermo }

// Close shuts down all persistent primer3_core C workers.
func (e *Engine) Close() {
	if e.closed.Swap(true) {
		return
	}
	close(e.workers)
	for w := range e.workers {
		w.close()
	}
}

// RunBoulder executes a single Boulder-IO record against a pooled primer3_core C worker.
// Global Primer3 parameters persist across records in a single process, so we explicitly
// set defaults or reset critical per-request global parameters cleanly.
func (e *Engine) RunBoulder(ctx context.Context, rec Record) (Record, error) {
	if e.closed.Load() {
		return nil, errors.New("primer3 engine is closed")
	}
	if _, hasDeadline := ctx.Deadline(); !hasDeadline {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, e.cfg.DefaultTimeout)
		defer cancel()
	}

	// Ensure thermodynamic parameters path is set if available
	req := make(Record, len(rec)+2)
	for k, v := range rec {
		req[k] = v
	}
	if e.cfg.ConfigDir != "" {
		if _, ok := req["PRIMER_THERMODYNAMIC_PARAMETERS_PATH"]; !ok {
			req["PRIMER_THERMODYNAMIC_PARAMETERS_PATH"] = e.cfg.ConfigDir
		}
	}

	payload, err := EncodeBoulder(req)
	if err != nil {
		return nil, err
	}

	var w *worker
	select {
	case w = <-e.workers:
	case <-ctx.Done():
		return nil, ctx.Err()
	}
	if w == nil || !w.alive {
		var serr error
		w, serr = e.spawnWorker()
		if serr != nil {
			return nil, serr
		}
	}

	type result struct {
		rec Record
		err error
	}
	ch := make(chan result, 1)

	go func() {
		if _, err := io.WriteString(w.stdin, payload); err != nil {
			ch <- result{err: err}
			return
		}
		var sb strings.Builder
		for {
			line, err := w.stdout.ReadString('\n')
			if err != nil {
				ch <- result{err: err}
				return
			}
			sb.WriteString(line)
			if strings.TrimRight(line, "\r\n") == "=" {
				break
			}
		}
		ch <- result{rec: ParseBoulder(sb.String())}
	}()

	select {
	case r := <-ch:
		if r.err != nil {
			w.close()
			if fresh, serr := e.spawnWorker(); serr == nil && !e.closed.Load() {
				e.workers <- fresh
			}
			return nil, fmt.Errorf("primer3_core execution failed: %w", r.err)
		}
		if !e.closed.Load() {
			e.workers <- w
		} else {
			w.close()
		}
		return r.rec, nil
	case <-ctx.Done():
		// Kill hung worker and respawn a clean replacement
		w.close()
		if fresh, serr := e.spawnWorker(); serr == nil && !e.closed.Load() {
			e.workers <- fresh
		}
		return nil, ctx.Err()
	}
}
