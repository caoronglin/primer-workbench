package security

import (
	"fmt"
	"net"
	"net/http"
	"path/filepath"
	"regexp"
	"strings"
)

var (
	validIDRe        = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`)
	validBoulderKey  = regexp.MustCompile(`^[A-Z0-9_]{1,96}$`)
	formulaLeadChars = "=+-@\t\r"
)

// ValidateID checks that an entity ID is safe for filenames and URLs.
func ValidateID(id string) error {
	if !validIDRe.MatchString(id) || strings.Contains(id, "..") {
		return fmt.Errorf("invalid identifier %q", id)
	}
	return nil
}

// SafeJoin ensures target path stays strictly inside baseDir (blocks path traversal).
func SafeJoin(baseDir string, elem ...string) (string, error) {
	absBase, err := filepath.Abs(filepath.Clean(baseDir))
	if err != nil {
		return "", err
	}
	parts := append([]string{absBase}, elem...)
	candidate := filepath.Clean(filepath.Join(parts...))
	rel, err := filepath.Rel(absBase, candidate)
	if err != nil {
		return "", err
	}
	if rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) || filepath.IsAbs(rel) {
		return "", fmt.Errorf("path traversal blocked: %q", candidate)
	}
	return candidate, nil
}

// SanitizeBoulderKey validates a Primer3 Boulder-IO tag key.
func SanitizeBoulderKey(key string) (string, error) {
	k := strings.TrimSpace(strings.ToUpper(key))
	if !validBoulderKey.MatchString(k) {
		return "", fmt.Errorf("invalid Boulder-IO tag key: %q", key)
	}
	return k, nil
}

// SanitizeBoulderValue blocks newline/CR injection into Primer3 Boulder-IO records.
func SanitizeBoulderValue(val string) (string, error) {
	if strings.ContainsAny(val, "\r\n\x00") {
		return "", fmt.Errorf("invalid control character in Boulder-IO value")
	}
	return val, nil
}

// SanitizeCSVCell neutralizes spreadsheet formula injection (=, +, -, @, tab, CR).
func SanitizeCSVCell(cell string) string {
	if cell == "" {
		return cell
	}
	trimmed := strings.TrimLeft(cell, " ")
	if trimmed != "" && strings.ContainsRune(formulaLeadChars, rune(trimmed[0])) {
		return "'" + cell
	}
	return cell
}

// IsLoopbackHost returns true if host resolves to localhost / 127.0.0.1 / ::1.
func IsLoopbackHost(host string) bool {
	h := strings.TrimSpace(strings.ToLower(host))
	if h == "localhost" || h == "127.0.0.1" || h == "::1" {
		return true
	}
	ip := net.ParseIP(h)
	return ip != nil && ip.IsLoopback()
}

// IsAllowedOrigin restricts CORS to loopback and MyGo desktop webview origins.
func IsAllowedOrigin(origin string) bool {
	if origin == "" {
		return true
	}
	o := strings.ToLower(strings.TrimSpace(origin))
	prefixes := []string{
		"http://127.0.0.1",
		"http://localhost",
		"http://[::1]",
		"https://127.0.0.1",
		"https://localhost",
		"mygo://",
		"app://",
	}
	for _, p := range prefixes {
		if strings.HasPrefix(o, p) {
			return true
		}
	}
	return false
}

// Middleware wraps an http.Handler with security headers, CORS allowlist, and body limit.
func Middleware(maxBodyBytes int64, next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		// Security headers
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("X-Frame-Options", "DENY")
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("Cross-Origin-Resource-Policy", "same-site")

		// CORS allowlist
		origin := r.Header.Get("Origin")
		if origin != "" {
			if !IsAllowedOrigin(origin) {
				http.Error(w, `{"error":"origin_not_allowed"}`, http.StatusForbidden)
				return
			}
			w.Header().Set("Access-Control-Allow-Origin", origin)
			w.Header().Set("Vary", "Origin")
			w.Header().Set("Access-Control-Allow-Methods", "GET, POST, PATCH, PUT, DELETE, OPTIONS")
			w.Header().Set("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Requested-With")
		}
		if r.Method == http.MethodOptions {
			w.WriteHeader(http.StatusNoContent)
			return
		}

		// Bound request body size
		if maxBodyBytes > 0 && r.Body != nil {
			r.Body = http.MaxBytesReader(w, r.Body, maxBodyBytes)
		}

		next.ServeHTTP(w, r)
	})
}
