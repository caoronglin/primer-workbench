package sanger

import (
	"bytes"
	"encoding/binary"
	"testing"
)

// buildSyntheticAB1 creates a valid ABIF v1.01 binary buffer with PBAS, PCON, FWO_, and DATA9..12.
func buildSyntheticAB1(seq string, qual byte) []byte {
	type entry struct {
		tag      string
		num      uint32
		elemType uint16
		elemSize uint16
		count    uint32
		data     []byte
	}
	qBytes := bytes.Repeat([]byte{qual}, len(seq))
	traceBuf := make([]byte, len(seq)*4)
	for i := 0; i < len(seq)*2; i++ {
		binary.BigEndian.PutUint16(traceBuf[i*2:i*2+2], uint16(100+i%50))
	}
	entries := []entry{
		{tag: "FWO_", num: 1, elemType: 2, elemSize: 1, count: 4, data: []byte("GATC")},
		{tag: "PBAS", num: 2, elemType: 2, elemSize: 1, count: uint32(len(seq)), data: []byte(seq)},
		{tag: "PCON", num: 2, elemType: 2, elemSize: 1, count: uint32(len(qBytes)), data: qBytes},
		{tag: "DATA", num: 9, elemType: 4, elemSize: 2, count: uint32(len(traceBuf) / 2), data: traceBuf},
		{tag: "DATA", num: 10, elemType: 4, elemSize: 2, count: uint32(len(traceBuf) / 2), data: traceBuf},
		{tag: "DATA", num: 11, elemType: 4, elemSize: 2, count: uint32(len(traceBuf) / 2), data: traceBuf},
		{tag: "DATA", num: 12, elemType: 4, elemSize: 2, count: uint32(len(traceBuf) / 2), data: traceBuf},
	}

	header := make([]byte, 128)
	copy(header[0:4], "ABIF")
	binary.BigEndian.PutUint16(header[4:6], 101)
	copy(header[6:10], "tdir")
	binary.BigEndian.PutUint32(header[18:22], uint32(len(entries)))

	var payload bytes.Buffer
	payload.Write(header)

	offsets := make([]uint32, len(entries))
	for i, e := range entries {
		if len(e.data) > 4 {
			offsets[i] = uint32(payload.Len())
			payload.Write(e.data)
		}
	}
	dirOffset := uint32(payload.Len())
	for i, e := range entries {
		var rec [28]byte
		copy(rec[0:4], e.tag)
		binary.BigEndian.PutUint32(rec[4:8], e.num)
		binary.BigEndian.PutUint16(rec[8:10], e.elemType)
		binary.BigEndian.PutUint16(rec[10:12], e.elemSize)
		binary.BigEndian.PutUint32(rec[12:16], e.count)
		binary.BigEndian.PutUint32(rec[16:20], uint32(len(e.data)))
		if len(e.data) <= 4 {
			copy(rec[20:24], e.data)
		} else {
			binary.BigEndian.PutUint32(rec[20:24], offsets[i])
		}
		payload.Write(rec[:])
	}
	out := payload.Bytes()
	binary.BigEndian.PutUint32(out[26:30], dirOffset)
	return out
}

func TestParseAB1AndDetectSNP(t *testing.T) {
	ref := "ATGGGGAAGGTGAAGGTCGGAGTCAACGGATTTGGTCGTATTGGGCGCCTGGTCACCAGGGCTGCTTTTAACTCTGGTAAAGTGGATATTGTTGCCATCA"
	// Introduce 1 point mutation at index 40 (A -> C)
	mutated := ref[:40] + "C" + ref[41:]
	ab1 := buildSyntheticAB1(mutated, 42)

	res, err := AlignToReference(ab1, ref, 20)
	if err != nil {
		t.Fatalf("AlignToReference(.ab1) failed: %v", err)
	}
	if res.Format != "ab1" || res.MeanQuality < 40 {
		t.Fatalf("unexpected format/quality: %s / %.1f", res.Format, res.MeanQuality)
	}
	if res.Mismatches != 1 || len(res.Variants) != 1 || res.Variants[0].Type != "SNP" || res.Variants[0].RefPos != 40 {
		t.Fatalf("expected 1 SNP at pos 40, got mismatches=%d variants=%+v", res.Mismatches, res.Variants)
	}
	if len(res.Trace.Traces) != 4 {
		t.Fatalf("expected 4 fluorescence trace channels, got %d", len(res.Trace.Traces))
	}
}
