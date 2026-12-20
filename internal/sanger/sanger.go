package sanger

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"math"
	"strings"

	"github.com/caoronglin/primer/internal/sequence"
)

// TraceData holds parsed ABIF (.ab1) basecalls, Phred quality scores, and 4-channel fluorescence traces.
type TraceData struct {
	Format        string         `json:"format"` // "ab1" or "fasta/fastq"
	Sequence      string         `json:"sequence"`
	Qualities     []int          `json:"qualities,omitempty"`
	MeanQuality   float64        `json:"mean_quality"`
	ChannelOrder  string         `json:"channel_order,omitempty"` // e.g. "GATC"
	PeakLocations []int          `json:"peak_locations,omitempty"`
	Traces        map[string][]int `json:"traces,omitempty"` // downsampled A,C,G,T trace arrays
}

// Variant describes a single SNP, insertion, or deletion relative to the reference.
type Variant struct {
	Type     string `json:"type"` // "SNP", "INS", "DEL"
	RefPos   int    `json:"ref_pos"`
	ReadPos  int    `json:"read_pos"`
	RefBase  string `json:"ref_base"`
	ReadBase string `json:"read_base"`
	Quality  int    `json:"quality,omitempty"`
}

// AlignResult summarizes Sanger read verification against a reference plasmid/amplicon.
type AlignResult struct {
	Format          string    `json:"format"`
	ReadLength      int       `json:"read_length"`
	TrimmedLength   int       `json:"trimmed_length"`
	MeanQuality     float64   `json:"mean_quality"`
	Strand          string    `json:"strand"` // "+" or "-"
	RefStart        int       `json:"ref_start"`
	RefEnd          int       `json:"ref_end"`
	IdentityPercent float64   `json:"identity_percent"`
	Mismatches      int       `json:"mismatches"`
	Indels          int       `json:"indels"`
	CloneVerified   bool      `json:"clone_verified"`
	Variants        []Variant `json:"variants"`
	AlignedRef      string    `json:"aligned_ref"`
	AlignedRead     string    `json:"aligned_read"`
	Trace           TraceData `json:"trace"`
}

// ParseAB1 parses a standard Applied Biosystems ABIF (.ab1) binary file (CGO_ENABLED=0).
func ParseAB1(raw []byte) (*TraceData, error) {
	if len(raw) < 128 || string(raw[:4]) != "ABIF" {
		return nil, fmt.Errorf("not a valid ABIF (.ab1) binary file")
	}
	// Directory header starts at byte 6:
	// 6..9 tag ("tdir"), 10..13 num, 14..15 elemType, 16..17 elemSize, 18..21 numElems, 22..25 dataSize, 26..29 dataOffset
	numElems := int(binary.BigEndian.Uint32(raw[18:22]))
	dirOffset := int(binary.BigEndian.Uint32(raw[26:30]))
	if dirOffset < 30 || dirOffset+numElems*28 > len(raw) {
		return nil, fmt.Errorf("corrupt ABIF directory offset")
	}

	readEntryBytes := func(off int) (tag string, num int, elemType uint16, elemSize uint16, count int, data []byte) {
		tag = string(raw[off : off+4])
		num = int(binary.BigEndian.Uint32(raw[off+4 : off+8]))
		elemType = binary.BigEndian.Uint16(raw[off+8 : off+10])
		elemSize = binary.BigEndian.Uint16(raw[off+10 : off+12])
		count = int(binary.BigEndian.Uint32(raw[off+12 : off+16]))
		dSize := int(binary.BigEndian.Uint32(raw[off+16 : off+20]))
		if dSize <= 4 {
			data = raw[off+20 : off+20+dSize]
		} else {
			dOff := int(binary.BigEndian.Uint32(raw[off+20 : off+24]))
			if dOff >= 0 && dOff+dSize <= len(raw) {
				data = raw[dOff : dOff+dSize]
			}
		}
		return
	}

	var pbas1, pbas2 string
	var pcon1, pcon2 []int
	var ploc []int
	channelOrder := "GATC"
	rawTraces := make(map[int][]int)

	for i := 0; i < numElems; i++ {
		off := dirOffset + i*28
		tag, num, _, _, _, data := readEntryBytes(off)
		if len(data) == 0 {
			continue
		}
		switch tag {
		case "PBAS":
			s := strings.ToUpper(strings.TrimSpace(string(data)))
			if num == 2 {
				pbas2 = s
			} else if num == 1 {
				pbas1 = s
			}
		case "PCON":
			qs := make([]int, len(data))
			for k, b := range data {
				qs[k] = int(b)
			}
			if num == 2 {
				pcon2 = qs
			} else if num == 1 {
				pcon1 = qs
			}
		case "PLOC":
			if num == 2 || len(ploc) == 0 {
				ploc = readInt16Slice(data)
			}
		case "FWO_":
			if len(data) >= 4 {
				channelOrder = strings.ToUpper(string(data[:4]))
			}
		case "DATA":
			if num >= 9 && num <= 12 {
				rawTraces[num] = readInt16Slice(data)
			}
		}
	}

	seq := pbas2
	if seq == "" {
		seq = pbas1
	}
	if seq == "" {
		return nil, fmt.Errorf("ABIF file contains no PBAS basecalls")
	}
	quals := pcon2
	if len(quals) == 0 {
		quals = pcon1
	}
	meanQ := 0.0
	if len(quals) > 0 {
		sum := 0
		for _, q := range quals {
			sum += q
		}
		meanQ = float64(sum) / float64(len(quals))
	}

	traces := make(map[string][]int, 4)
	for idx := 0; idx < 4 && idx < len(channelOrder); idx++ {
		base := string(channelOrder[idx])
		if arr, ok := rawTraces[9+idx]; ok && len(arr) > 0 {
			traces[base] = downsample(arr, 600)
		}
	}

	return &TraceData{
		Format:        "ab1",
		Sequence:      seq,
		Qualities:     quals,
		MeanQuality:   math.Round(meanQ*10) / 10,
		ChannelOrder:  channelOrder,
		PeakLocations: ploc,
		Traces:        traces,
	}, nil
}

// ParseRead auto-detects ABIF (.ab1) binary, FASTQ, or FASTA text.
func ParseRead(raw []byte) (*TraceData, error) {
	if len(raw) >= 128 && string(raw[:4]) == "ABIF" {
		return ParseAB1(raw)
	}
	txt := strings.TrimSpace(string(bytes.TrimSpace(raw)))
	if txt == "" {
		return nil, fmt.Errorf("empty read input")
	}
	if strings.HasPrefix(txt, "@") {
		lines := strings.Split(txt, "\n")
		if len(lines) >= 4 {
			seq := strings.ToUpper(strings.TrimSpace(lines[1]))
			qStr := strings.TrimSpace(lines[3])
			quals := make([]int, len(qStr))
			sum := 0
			for i := 0; i < len(qStr); i++ {
				q := int(qStr[i]) - 33
				if q < 0 {
					q = 0
				}
				quals[i] = q
				sum += q
			}
			mq := 0.0
			if len(quals) > 0 {
				mq = float64(sum) / float64(len(quals))
			}
			return &TraceData{Format: "fastq", Sequence: seq, Qualities: quals, MeanQuality: math.Round(mq*10) / 10}, nil
		}
	}
	clean, err := sequence.CleanDNA(txt, false)
	if err != nil {
		return nil, err
	}
	return &TraceData{Format: "fasta", Sequence: clean, MeanQuality: 40.0}, nil
}

// AlignToReference trims low-quality ends, checks both strands, aligns against reference, and calls SNPs/indels.
func AlignToReference(readBytes []byte, refRaw string, minQ int) (*AlignResult, error) {
	td, err := ParseRead(readBytes)
	if err != nil {
		return nil, err
	}
	ref, err := sequence.CleanDNA(refRaw, false)
	if err != nil || len(ref) < 20 {
		return nil, fmt.Errorf("reference sequence must be >= 20 bp valid DNA")
	}
	if minQ <= 0 {
		minQ = 20
	}

	trimmedSeq, trimmedQ := trimLowQuality(td.Sequence, td.Qualities, minQ)
	if len(trimmedSeq) < 15 {
		trimmedSeq = td.Sequence
		trimmedQ = td.Qualities
	}

	// Evaluate + strand and - strand (reverse complement)
	alnPos := semiGlobalAlign(ref, trimmedSeq, trimmedQ)
	rcSeq := sequence.ReverseComplement(trimmedSeq)
	rcQ := reverseInts(trimmedQ)
	alnNeg := semiGlobalAlign(ref, rcSeq, rcQ)

	best := alnPos
	strand := "+"
	if alnNeg.identity > alnPos.identity {
		best = alnNeg
		strand = "-"
	}

	return &AlignResult{
		Format:          td.Format,
		ReadLength:      len(td.Sequence),
		TrimmedLength:   len(trimmedSeq),
		MeanQuality:     td.MeanQuality,
		Strand:          strand,
		RefStart:        best.refStart,
		RefEnd:          best.refEnd,
		IdentityPercent: math.Round(best.identity*100) / 100,
		Mismatches:      best.mismatches,
		Indels:          best.indels,
		CloneVerified:   best.identity >= 99.5 && best.mismatches == 0 && best.indels == 0,
		Variants:        best.variants,
		AlignedRef:      best.alignedRef,
		AlignedRead:     best.alignedRead,
		Trace:           *td,
	}, nil
}

type alnOutcome struct {
	refStart    int
	refEnd      int
	identity    float64
	mismatches  int
	indels      int
	variants    []Variant
	alignedRef  string
	alignedRead string
}

// semiGlobalAlign anchors read to reference via k-mer seed voting, then runs Needleman-Wunsch on the local window.
func semiGlobalAlign(ref, read string, quals []int) alnOutcome {
	// Anchor offset by 10-mer seed voting
	k := 10
	if len(read) < k {
		k = len(read)
	}
	refIdx := make(map[string][]int)
	for i := 0; i+k <= len(ref); i++ {
		km := ref[i : i+k]
		if len(refIdx[km]) < 8 {
			refIdx[km] = append(refIdx[km], i)
		}
	}
	votes := make(map[int]int)
	bestOff, bestVotes := 0, -1
	for i := 0; i+k <= len(read); i++ {
		for _, pos := range refIdx[read[i:i+k]] {
			off := pos - i
			votes[off]++
			if votes[off] > bestVotes {
				bestVotes = votes[off]
				bestOff = off
			}
		}
	}

	winStart := bestOff - 15
	if winStart < 0 {
		winStart = 0
	}
	winEnd := bestOff + len(read) + 15
	if winEnd > len(ref) {
		winEnd = len(ref)
	}
	if winEnd <= winStart {
		winStart, winEnd = 0, len(ref)
	}
	subRef := ref[winStart:winEnd]

	// Free-end-gap DP on ref (semi-global: read aligned globally inside subRef)
	m, n := len(subRef), len(read)
	const matchScore, misScore, gapScore = 2, -2, -3
	dp := make([][]int, m+1)
	bt := make([][]byte, m+1)
	for i := 0; i <= m; i++ {
		dp[i] = make([]int, n+1)
		bt[i] = make([]byte, n+1)
		dp[i][0] = 0 // free leading gap on ref
		bt[i][0] = 'U'
	}
	for j := 1; j <= n; j++ {
		dp[0][j] = j * gapScore
		bt[0][j] = 'L'
	}
	for i := 1; i <= m; i++ {
		for j := 1; j <= n; j++ {
			sc := misScore
			if subRef[i-1] == read[j-1] {
				sc = matchScore
			}
			diag := dp[i-1][j-1] + sc
			up := dp[i-1][j] + gapScore
			left := dp[i][j-1] + gapScore
			best := diag
			dir := byte('D')
			if up > best {
				best = up
				dir = 'U'
			}
			if left > best {
				best = left
				dir = 'L'
			}
			dp[i][j] = best
			bt[i][j] = dir
		}
	}
	// Free trailing gap on ref: pick best i at j == n
	endI := m
	bestScore := dp[m][n]
	for i := 1; i <= m; i++ {
		if dp[i][n] > bestScore {
			bestScore = dp[i][n]
			endI = i
		}
	}

	var aRef, aRead []byte
	i, j := endI, n
	for j > 0 {
		switch bt[i][j] {
		case 'D':
			aRef = append(aRef, subRef[i-1])
			aRead = append(aRead, read[j-1])
			i--
			j--
		case 'U':
			aRef = append(aRef, subRef[i-1])
			aRead = append(aRead, '-')
			i--
		default:
			aRef = append(aRef, '-')
			aRead = append(aRead, read[j-1])
			j--
		}
	}
	startI := i
	reverseBytes(aRef)
	reverseBytes(aRead)

	var variants []Variant
	matches, mismatches, indels := 0, 0, 0
	rPos, qPos := winStart+startI, 0
	for k := 0; k < len(aRef); k++ {
		rb, qb := aRef[k], aRead[k]
		q := 0
		if qPos < len(quals) {
			q = quals[qPos]
		}
		switch {
		case rb == qb:
			matches++
			rPos++
			qPos++
		case rb == '-':
			indels++
			variants = append(variants, Variant{Type: "INS", RefPos: rPos, ReadPos: qPos, RefBase: "-", ReadBase: string(qb), Quality: q})
			qPos++
		case qb == '-':
			indels++
			variants = append(variants, Variant{Type: "DEL", RefPos: rPos, ReadPos: qPos, RefBase: string(rb), ReadBase: "-", Quality: q})
			rPos++
		default:
			mismatches++
			variants = append(variants, Variant{Type: "SNP", RefPos: rPos, ReadPos: qPos, RefBase: string(rb), ReadBase: string(qb), Quality: q})
			rPos++
			qPos++
		}
	}
	total := len(aRef)
	idPct := 0.0
	if total > 0 {
		idPct = float64(matches) * 100.0 / float64(total)
	}
	return alnOutcome{
		refStart:    winStart + startI,
		refEnd:      winStart + endI,
		identity:    idPct,
		mismatches:  mismatches,
		indels:      indels,
		variants:    variants,
		alignedRef:  string(aRef),
		alignedRead: string(aRead),
	}
}

func trimLowQuality(seq string, quals []int, minQ int) (string, []int) {
	if len(quals) != len(seq) || len(seq) < 20 {
		return seq, quals
	}
	start := 0
	for start < len(quals) && quals[start] < minQ {
		start++
	}
	end := len(quals)
	for end > start && quals[end-1] < minQ {
		end--
	}
	if end-start < 15 {
		return seq, quals
	}
	return seq[start:end], quals[start:end]
}

func readInt16Slice(data []byte) []int {
	n := len(data) / 2
	out := make([]int, n)
	for i := 0; i < n; i++ {
		out[i] = int(int16(binary.BigEndian.Uint16(data[i*2 : i*2+2])))
	}
	return out
}

func downsample(arr []int, maxPoints int) []int {
	if len(arr) <= maxPoints {
		return arr
	}
	out := make([]int, maxPoints)
	step := float64(len(arr)) / float64(maxPoints)
	for i := 0; i < maxPoints; i++ {
		out[i] = arr[int(float64(i)*step)]
	}
	return out
}

func reverseInts(a []int) []int {
	out := make([]int, len(a))
	for i := range a {
		out[i] = a[len(a)-1-i]
	}
	return out
}

func reverseBytes(b []byte) {
	for i, j := 0, len(b)-1; i < j; i, j = i+1, j-1 {
		b[i], b[j] = b[j], b[i]
	}
}
