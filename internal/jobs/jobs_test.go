package jobs

import (
	"context"
	"sync/atomic"
	"testing"
	"time"
)

func TestManagerLifecycleCancelAndPanicRecovery(t *testing.T) {
	m, err := NewManager(t.TempDir())
	if err != nil {
		t.Fatalf("NewManager: %v", err)
	}

	// 1. Normal completion + SSE subscriber
	j := m.Submit("test", "normal", func(ctx context.Context, update func(int, string)) (any, error) {
		update(50, "halfway")
		return map[string]int{"ok": 1}, nil
	})
	ch, unsub := m.Subscribe(j.ID)
	defer unsub()

	deadline := time.After(3 * time.Second)
	for {
		cur, _ := m.Get(j.ID)
		if cur.Status == StatusCompleted {
			break
		}
		select {
		case <-ch:
		case <-deadline:
			t.Fatalf("timeout waiting for job completion, status=%s", cur.Status)
		}
	}

	// 2. Cancellation
	var started atomic.Bool
	j2 := m.Submit("test", "cancellable", func(ctx context.Context, update func(int, string)) (any, error) {
		started.Store(true)
		<-ctx.Done()
		return nil, ctx.Err()
	})
	for i := 0; i < 50 && !started.Load(); i++ {
		time.Sleep(10 * time.Millisecond)
	}
	if !m.Cancel(j2.ID) {
		t.Fatalf("expected Cancel to return true")
	}
	time.Sleep(80 * time.Millisecond)
	if cur, _ := m.Get(j2.ID); cur.Status != StatusCancelled {
		t.Fatalf("expected StatusCancelled, got %s", cur.Status)
	}

	// 3. Panic recovery
	j3 := m.Submit("test", "panic", func(ctx context.Context, update func(int, string)) (any, error) {
		panic("boom")
	})
	time.Sleep(80 * time.Millisecond)
	if cur, _ := m.Get(j3.ID); cur.Status != StatusFailed {
		t.Fatalf("expected StatusFailed after panic, got %s", cur.Status)
	}

	stats := m.QueueStats()
	if stats.MaxConcurrent < 2 || stats.TotalJobs < 3 {
		t.Fatalf("unexpected queue stats: %+v", stats)
	}
}
