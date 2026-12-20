package jobs

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"sync"
	"time"
)

// Status represents the lifecycle state of a background job.
type Status string

const (
	StatusQueued      Status = "queued"
	StatusRunning     Status = "running"
	StatusCompleted   Status = "completed"
	StatusFailed      Status = "failed"
	StatusCancelled   Status = "cancelled"
	StatusInterrupted Status = "interrupted"
)

// Job represents a tracked asynchronous operation (batch design, indexing, specificity, etc.).
type Job struct {
	ID        string    `json:"id"`
	Type      string    `json:"type"`
	Title     string    `json:"title"`
	Status    Status    `json:"status"`
	Progress  int       `json:"progress"` // 0-100
	Message   string    `json:"message,omitempty"`
	Result    any       `json:"result,omitempty"`
	Error     string    `json:"error,omitempty"`
	CreatedAt time.Time `json:"created_at"`
	UpdatedAt time.Time `json:"updated_at"`
}

// QueueStats summarizes current job queue capacity and load.
type QueueStats struct {
	Running       int `json:"running"`
	Queued        int `json:"queued"`
	MaxConcurrent int `json:"max_concurrent"`
	TotalJobs     int `json:"total_jobs"`
}

// Manager runs asynchronous jobs with bounded concurrency, cancellation, panic recovery,
// SSE broadcasting, and atomic disk persistence.
type Manager struct {
	filePath      string
	mu            sync.RWMutex
	jobs          map[string]*Job
	cancels       map[string]context.CancelFunc
	subs          map[string][]chan Job
	sem           chan struct{}
	maxConcurrent int
	maxJobs       int
}

// NewManager initializes the job manager and marks any previously unfinished jobs as interrupted.
func NewManager(dataDir string) (*Manager, error) {
	if err := os.MkdirAll(dataDir, 0o755); err != nil {
		return nil, err
	}
	workers := runtime.NumCPU()
	if workers < 2 {
		workers = 2
	}
	if workers > 8 {
		workers = 8
	}
	m := &Manager{
		filePath:      filepath.Join(dataDir, "jobs.json"),
		jobs:          make(map[string]*Job),
		cancels:       make(map[string]context.CancelFunc),
		subs:          make(map[string][]chan Job),
		sem:           make(chan struct{}, workers),
		maxConcurrent: workers,
		maxJobs:       500,
	}
	if raw, err := os.ReadFile(m.filePath); err == nil {
		var list []*Job
		if json.Unmarshal(raw, &list) == nil {
			for _, j := range list {
				if j.Status == StatusQueued || j.Status == StatusRunning {
					j.Status = StatusInterrupted
					j.Message = "Interrupted by process restart"
				}
				m.jobs[j.ID] = j
			}
		}
	}
	return m, nil
}

// QueueStats returns real-time queue depth and worker utilization.
func (m *Manager) QueueStats() QueueStats {
	m.mu.RLock()
	defer m.mu.RUnlock()
	var running, queued int
	for _, j := range m.jobs {
		switch j.Status {
		case StatusRunning:
			running++
		case StatusQueued:
			queued++
		}
	}
	return QueueStats{
		Running:       running,
		Queued:        queued,
		MaxConcurrent: m.maxConcurrent,
		TotalJobs:     len(m.jobs),
	}
}

// Submit launches a background job through the bounded concurrency pool and returns its snapshot immediately.
func (m *Manager) Submit(jobType, title string, fn func(ctx context.Context, update func(progress int, msg string)) (any, error)) *Job {
	now := time.Now().UTC()
	id := fmt.Sprintf("job_%d", now.UnixNano())
	j := &Job{
		ID:        id,
		Type:      jobType,
		Title:     title,
		Status:    StatusQueued,
		Progress:  0,
		Message:   "Queued",
		CreatedAt: now,
		UpdatedAt: now,
	}
	ctx, cancel := context.WithCancel(context.Background())

	m.mu.Lock()
	m.jobs[id] = j
	m.cancels[id] = cancel
	m.compactLocked()
	m.persistLocked()
	snap := *j
	m.mu.Unlock()

	go func() {
		defer cancel()
		// Wait for worker slot or early cancellation while queued
		select {
		case m.sem <- struct{}{}:
			defer func() { <-m.sem }()
		case <-ctx.Done():
			m.update(id, StatusCancelled, -1, "Cancelled while queued", nil, "")
			return
		}

		// Re-check cancellation right after acquiring slot
		if ctx.Err() != nil {
			m.update(id, StatusCancelled, -1, "Cancelled by user", nil, "")
			return
		}

		m.update(id, StatusRunning, 5, "Running", nil, "")

		var (
			res any
			err error
		)
		func() {
			defer func() {
				if r := recover(); r != nil {
					err = fmt.Errorf("internal job panic: %v", r)
				}
			}()
			res, err = fn(ctx, func(progress int, msg string) {
				if progress < 0 {
					progress = 0
				}
				if progress > 99 {
					progress = 99
				}
				m.update(id, StatusRunning, progress, msg, nil, "")
			})
		}()

		if ctx.Err() != nil {
			m.update(id, StatusCancelled, -1, "Cancelled by user", nil, "")
			return
		}
		if err != nil {
			m.update(id, StatusFailed, 100, "Failed", nil, err.Error())
			return
		}
		m.update(id, StatusCompleted, 100, "Completed", res, "")
	}()

	return &snap
}

func (m *Manager) update(id string, status Status, progress int, msg string, result any, errMsg string) {
	m.mu.Lock()
	j, ok := m.jobs[id]
	if !ok {
		m.mu.Unlock()
		return
	}
	j.Status = status
	if progress >= 0 {
		j.Progress = progress
	}
	j.Message = msg
	if result != nil {
		j.Result = result
	}
	j.Error = errMsg
	j.UpdatedAt = time.Now().UTC()
	snap := *j

	subs := append([]chan Job(nil), m.subs[id]...)
	if status == StatusCompleted || status == StatusFailed || status == StatusCancelled {
		delete(m.cancels, id)
		m.persistLocked()
	}
	m.mu.Unlock()

	for _, ch := range subs {
		select {
		case ch <- snap:
		default:
		}
	}
}

// Get returns a snapshot of a job by ID.
func (m *Manager) Get(id string) (*Job, bool) {
	m.mu.RLock()
	defer m.mu.RUnlock()
	j, ok := m.jobs[id]
	if !ok {
		return nil, false
	}
	cp := *j
	return &cp, true
}

// List returns recent jobs sorted newest first.
func (m *Manager) List() []Job {
	m.mu.RLock()
	defer m.mu.RUnlock()
	out := make([]Job, 0, len(m.jobs))
	for _, j := range m.jobs {
		out = append(out, *j)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAt.After(out[j].CreatedAt) })
	return out
}

// Cancel cancels a running or queued job.
func (m *Manager) Cancel(id string) bool {
	m.mu.Lock()
	cancel, ok := m.cancels[id]
	m.mu.Unlock()
	if ok {
		cancel()
		return true
	}
	return false
}

// Subscribe opens a channel receiving updates for a job ID.
func (m *Manager) Subscribe(id string) (chan Job, func()) {
	ch := make(chan Job, 16)
	m.mu.Lock()
	m.subs[id] = append(m.subs[id], ch)
	m.mu.Unlock()
	unsub := func() {
		m.mu.Lock()
		list := m.subs[id]
		for i, c := range list {
			if c == ch {
				m.subs[id] = append(list[:i], list[i+1:]...)
				break
			}
		}
		m.mu.Unlock()
	}
	return ch, unsub
}

func (m *Manager) compactLocked() {
	if len(m.jobs) <= m.maxJobs {
		return
	}
	all := make([]*Job, 0, len(m.jobs))
	for _, j := range m.jobs {
		all = append(all, j)
	}
	sort.Slice(all, func(i, j int) bool { return all[i].CreatedAt.After(all[j].CreatedAt) })
	for i := m.maxJobs; i < len(all); i++ {
		delete(m.jobs, all[i].ID)
	}
}

func (m *Manager) persistLocked() {
	list := make([]*Job, 0, len(m.jobs))
	for _, j := range m.jobs {
		list = append(list, j)
	}
	data, err := json.Marshal(list)
	if err != nil {
		return
	}
	tmp := m.filePath + ".tmp"
	if os.WriteFile(tmp, data, 0o644) == nil {
		_ = os.Rename(tmp, m.filePath)
	}
}

// CleanupReport summarizes garbage collection of stale jobs and temporary files.
type CleanupReport struct {
	PrunedJobs        int   `json:"pruned_jobs"`
	RemainingJobs     int   `json:"remaining_jobs"`
	RemovedTempFiles  int   `json:"removed_temp_files"`
	ReclaimedBytes    int64 `json:"reclaimed_bytes"`
}

// Prune removes finished/failed/cancelled/interrupted jobs older than maxAge and compacts jobs.json.
func (m *Manager) Prune(maxAge time.Duration) (pruned int, remaining int) {
	if maxAge <= 0 {
		maxAge = 24 * time.Hour
	}
	cutoff := time.Now().Add(-maxAge)
	m.mu.Lock()
	defer m.mu.Unlock()
	for id, j := range m.jobs {
		if j.Status == StatusQueued || j.Status == StatusRunning {
			continue
		}
		if j.UpdatedAt.Before(cutoff) {
			delete(m.jobs, id)
			pruned++
		}
	}
	if pruned > 0 {
		m.persistLocked()
	}
	return pruned, len(m.jobs)
}

// CleanupTempFiles sweeps stale primer-seqkit-*.fa / primer-tmp-* files from os.TempDir()
// and orphaned .tmp files from dataDir older than maxAge.
func CleanupTempFiles(dataDir string, maxAge time.Duration) (removed int, reclaimed int64) {
	if maxAge <= 0 {
		maxAge = time.Hour
	}
	cutoff := time.Now().Add(-maxAge)

	// Sweep OS temp directory for our own prefixed temp files only
	if entries, err := os.ReadDir(os.TempDir()); err == nil {
		for _, e := range entries {
			if e.IsDir() {
				continue
			}
			name := e.Name()
			if (len(name) >= 14 && name[:14] == "primer-seqkit-") || (len(name) >= 11 && name[:11] == "primer-tmp-") {
				if info, err := e.Info(); err == nil && info.ModTime().Before(cutoff) {
					full := filepath.Join(os.TempDir(), name)
					if os.Remove(full) == nil {
						removed++
						reclaimed += info.Size()
					}
				}
			}
		}
	}

	// Sweep orphaned .tmp files in dataDir
	if dataDir != "" {
		if entries, err := os.ReadDir(dataDir); err == nil {
			for _, e := range entries {
				if e.IsDir() {
					continue
				}
				name := e.Name()
				if len(name) > 4 && name[len(name)-4:] == ".tmp" {
					if info, err := e.Info(); err == nil && info.ModTime().Before(cutoff) {
						full := filepath.Join(dataDir, name)
						if os.Remove(full) == nil {
							removed++
							reclaimed += info.Size()
						}
					}
				}
			}
		}
	}
	return removed, reclaimed
}
