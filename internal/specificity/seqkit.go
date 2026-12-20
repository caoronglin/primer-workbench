package specificity

import (
	"bufio"
	"bytes"
	"context"
	"fmt"
	"os/exec"
	"strconv"
	"strings"
	"time"
)

// CheckSeqKit checks if seqkit is installed in bin/seqkit or PATH.
func CheckSeqKit() ToolStatus {
	return checkTool("PRIMER_SEQKIT_BIN", "seqkit", "version")
}

// ScreenWithSeqKit performs fast in-silico PCR specificity screening against a FASTA/FASTA.GZ file
// using `seqkit amplicon -F <fwd> -R <rev> -m <max_mm> --bed`.
// If seqkit is unavailable, returns an error so callers can transparently fall back to ScreenFASTA.
func ScreenWithSeqKit(ctx context.Context, fastaPath, fwdRaw, revRaw string, opts Options) (*LocalReport, error) {
	st := CheckSeqKit()
	if !st.Available {
		return nil, fmt.Errorf("seqkit unavailable: %s", st.Message)
	}
	fwd, err := cleanPrimerIUPAC(fwdRaw)
	if err != nil {
		return nil, fmt.Errorf("invalid forward primer: %w", err)
	}
	rev, err := cleanPrimerIUPAC(revRaw)
	if err != nil {
		return nil, fmt.Errorf("invalid reverse primer: %w", err)
	}
	opts = opts.normalize()
	startTime := time.Now()

	args := []string{
		"amplicon",
		"-F", fwd,
		"-R", rev,
		"-m", strconv.Itoa(opts.MaxMismatches),
		"--bed",
		fastaPath,
	}
	cmd := exec.CommandContext(ctx, st.Binary, args...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		return nil, fmt.Errorf("seqkit amplicon failed: %v (%s)", err, strings.TrimSpace(stderr.String()))
	}

	var amps []LocalAmplicon
	sc := bufio.NewScanner(&stdout)
	sc.Buffer(make([]byte, 64*1024), 4*1024*1024)
	contigs := make(map[string]struct{})
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		fields := strings.Split(line, "\t")
		if len(fields) < 3 {
			continue
		}
		contig := fields[0]
		sPos, err1 := strconv.Atoi(fields[1])
		ePos, err2 := strconv.Atoi(fields[2])
		if err1 != nil || err2 != nil || ePos <= sPos {
			continue
		}
		size := ePos - sPos
		if size < opts.MinAmplicon || size > opts.MaxAmplicon {
			continue
		}
		contigs[contig] = struct{}{}
		pairType := "F-R"
		if len(fields) >= 6 && fields[5] == "-" {
			pairType = "R-F"
		}
		amps = append(amps, LocalAmplicon{
			Contig:    contig,
			PairType:  pairType,
			Start:     sPos,
			End:       ePos,
			Size:      size,
			RiskLevel: "high",
			IsPrimary: len(amps) == 0,
		})
	}

	status := "no_binding"
	offTargets := 0
	if len(amps) == 1 {
		status = "specific"
	} else if len(amps) > 1 {
		status = "off_target_detected"
		offTargets = len(amps) - 1
	}

	return &LocalReport{
		Status:                 status,
		Engine:                 "seqkit-amplicon",
		ContigsScanned:         len(contigs),
		ElapsedMs:              float64(time.Since(startTime).Microseconds()) / 1000.0,
		ForwardHits:            []LocalHit{},
		ReverseHits:            []LocalHit{},
		Amplicons:              amps,
		OffTargetCount:         offTargets,
		HighRiskOffTargetCount: offTargets,
		Note:                   fmt.Sprintf("Screened via %s (%s) with max_mismatches=%d.", st.Binary, st.Version, opts.MaxMismatches),
	}, nil
}
