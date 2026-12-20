//go:build !embed_primer3

package embedded

// EnsureExtracted returns ("", false, nil) when Primer3 C binaries are not embedded.
func EnsureExtracted() (string, bool, error) {
	return "", false, nil
}
