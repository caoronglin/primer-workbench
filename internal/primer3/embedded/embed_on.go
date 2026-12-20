//go:build embed_primer3

package embedded

import (
	"crypto/sha256"
	"embed"
	"encoding/hex"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
)

//go:embed all:bundle
var bundleFS embed.FS

var (
	extractOnce sync.Once
	extractDir  string
	extractErr  error
)

func isExecutableAsset(rel string) bool {
	base := strings.ToLower(filepath.Base(rel))
	if strings.HasSuffix(base, ".exe") {
		return true
	}
	switch base {
	case "primer3_core", "ntthal", "oligotm", "ntdpal", "amplicon3_core", "seqkit", "blastn", "bowtie":
		return true
	}
	return false
}

// EnsureExtracted unpacks embedded Primer3 2.6.1 C binaries, primer3_config/,
// and any bundled CLI tools into a versioned user cache directory once per process.
func EnsureExtracted() (string, bool, error) {
	extractOnce.Do(func() {
		h := sha256.New()
		fileCount := 0
		err := fs.WalkDir(bundleFS, "bundle", func(path string, d fs.DirEntry, werr error) error {
			if werr != nil {
				return werr
			}
			if d.IsDir() {
				return nil
			}
			base := filepath.Base(path)
			if base == ".gitkeep" || base == ".gitignore" {
				return nil
			}
			data, rerr := bundleFS.ReadFile(path)
			if rerr != nil {
				return rerr
			}
			_, _ = h.Write([]byte(path))
			_, _ = h.Write(data)
			fileCount++
			return nil
		})
		if err != nil {
			extractErr = err
			return
		}
		if fileCount == 0 {
			extractErr = fmt.Errorf("embed_primer3 enabled but bundle directory is empty")
			return
		}

		tag := fmt.Sprintf("%s_%s_%s", runtime.GOOS, runtime.GOARCH, hex.EncodeToString(h.Sum(nil))[:12])
		cacheRoot, cerr := os.UserCacheDir()
		if cerr != nil || cacheRoot == "" {
			cacheRoot = os.TempDir()
		}
		target := filepath.Join(cacheRoot, "primer3-workbench", tag)
		marker := filepath.Join(target, ".extracted_ok")
		if _, stErr := os.Stat(marker); stErr == nil {
			extractDir = target
			return
		}

		if mkErr := os.MkdirAll(target, 0o755); mkErr != nil {
			// Fallback to TempDir if UserCacheDir is read-only
			target = filepath.Join(os.TempDir(), "primer3-workbench", tag)
			marker = filepath.Join(target, ".extracted_ok")
			if _, stErr := os.Stat(marker); stErr == nil {
				extractDir = target
				return
			}
			if mkErr2 := os.MkdirAll(target, 0o755); mkErr2 != nil {
				extractErr = mkErr2
				return
			}
		}

		err = fs.WalkDir(bundleFS, "bundle", func(path string, d fs.DirEntry, werr error) error {
			if werr != nil {
				return werr
			}
			rel, _ := filepath.Rel("bundle", path)
			if rel == "." || rel == "" {
				return nil
			}
			base := filepath.Base(rel)
			if base == ".gitkeep" || base == ".gitignore" {
				return nil
			}
			dst := filepath.Join(target, rel)
			if d.IsDir() {
				return os.MkdirAll(dst, 0o755)
			}
			if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
				return err
			}
			data, rerr := bundleFS.ReadFile(path)
			if rerr != nil {
				return rerr
			}
			mode := os.FileMode(0o644)
			if isExecutableAsset(rel) {
				mode = 0o755
			}
			tmp := dst + ".tmp"
			if werr := os.WriteFile(tmp, data, mode); werr != nil {
				return werr
			}
			if err := os.Chmod(tmp, mode); err != nil {
				return err
			}
			return os.Rename(tmp, dst)
		})
		if err != nil {
			extractErr = err
			return
		}
		_ = os.WriteFile(marker, []byte(tag+"\n"), 0o644)
		extractDir = target
	})

	if extractErr != nil {
		return "", false, extractErr
	}
	if extractDir == "" {
		return "", false, nil
	}
	return extractDir, true, nil
}
