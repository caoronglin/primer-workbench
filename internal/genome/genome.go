package genome

import (
	"bufio"
	"bytes"
	"compress/gzip"
	"crypto/sha256"
	"embed"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/caoronglin/primer/internal/security"
	"github.com/caoronglin/primer/internal/sequence"
)

//go:embed reference_data/*
var DemoReferenceFS embed.FS

// ContigIndex mirrors standard samtools .fai geometry for O(1) random-access seek.
type ContigIndex struct {
	Name        string `json:"name"`
	Description string `json:"description,omitempty"`
	Length      int64  `json:"length"`
	Offset      int64  `json:"offset"`     // Byte offset of first base in FASTA file
	LineBases   int64  `json:"line_bases"` // Bases per line
	LineBytes   int64  `json:"line_bytes"` // Bytes per line (including \n or \r\n)
}

// TrackMeta describes a single attached annotation track (gene/gff, repeat/TE, cdna, bed, vcf, custom).
type TrackMeta struct {
	Key          string `json:"key"`           // "gene", "repeat", "cdna", "bed", "vcf", or custom slug
	Label        string `json:"label"`         // Human-readable track name
	Role         string `json:"role"`          // "gene", "repeat", "cdna", "bed", "vcf", "custom"
	Format       string `json:"format"`        // "gff3", "gtf", "bed", "repeatmasker", "cdna_fasta", "vcf"
	Filename     string `json:"filename"`      // Original uploaded filename
	FeatureCount int    `json:"feature_count"` // Number of parsed features in this track
	UpdatedAt    string `json:"updated_at"`
}

// GenomeMeta holds persisted metadata for a registered genome in PRIMER_DATA_DIR.
// Includes both Go-native and legacy frontend-compatible JSON fields for seamless React UI rendering.
type GenomeMeta struct {
	ID                      string               `json:"id"`
	GenomeID                string               `json:"genome_id"`
	Name                    string               `json:"name"`
	Species                 string               `json:"species"`                  // e.g. "Zea mays"
	SpeciesCommon           string               `json:"species_common"`           // e.g. "玉米"
	SpeciesGroup            string               `json:"species_group"`            // "plant", "animal", "microbe", "vector", "other"
	Assembly                string               `json:"assembly,omitempty"`       // e.g. "Zm-B73-NAM-5.0"
	FastaPath               string               `json:"fasta_path"`
	AnnotationPath          string               `json:"annotation_path,omitempty"`
	TotalLength             int64                `json:"total_length"`
	FileSize                int64                `json:"file_size"`
	GCPercent               float64              `json:"gc_percent"`
	ContigCount             int                  `json:"contig_count"`
	SequenceCount           int                  `json:"sequence_count"`
	SeqIDs                  []string             `json:"seqids"`
	Contigs                 []ContigIndex        `json:"contigs"`
	FeatureCount            int                  `json:"feature_count"`
	FeaturesCount           int                  `json:"features_count"`
	Indexed                 bool                 `json:"indexed"`
	HasFAI                  bool                 `json:"has_fai"`
	HasGFF                  bool                 `json:"has_gff"`
	HasBED                  bool                 `json:"has_bed"`
	HasRepeat               bool                 `json:"has_repeat"`
	HasCDNA                 bool                 `json:"has_cdna"`
	HasVCF                  bool                 `json:"has_vcf"`
	AnnotationTracks        []TrackMeta          `json:"annotation_tracks,omitempty"`
	AnnotationFilenames     map[string]string    `json:"annotation_filenames,omitempty"`
	AnnotationFeatureCounts map[string]int       `json:"annotation_feature_counts,omitempty"`
	AnnotationFormats       map[string]string    `json:"annotation_formats,omitempty"`
	CreatedAt               string               `json:"created_at"`
	IndexBackend            string               `json:"index_backend"`
	IndexTool               string               `json:"index_tool"`
	IsDemoResource          bool                 `json:"is_demo_resource,omitempty"`
	ResourceID              string               `json:"resource_id,omitempty"`
}

// Feature represents a genomic annotation from GFF3/GTF/BED/RepeatMasker/cDNA/VCF (0-based half-open coords).
type Feature struct {
	SeqID           string            `json:"seqid"`
	Source          string            `json:"source,omitempty"`
	Type            string            `json:"type"`
	Start           int               `json:"start"` // 0-based inclusive
	End             int               `json:"end"`   // 0-based exclusive
	Strand          string            `json:"strand"`
	Name            string            `json:"name,omitempty"`
	ID              string            `json:"id,omitempty"`
	FeatureID       string            `json:"feature_id,omitempty"`
	Parent          string            `json:"parent,omitempty"`
	ParentID        string            `json:"parent_id,omitempty"`
	AnnotationTrack string            `json:"annotation_track,omitempty"` // "gene", "repeat", "cdna", "bed", "vcf", or custom
	Score           string            `json:"score,omitempty"`
	Phase           string            `json:"phase,omitempty"`
	Attributes      map[string]string `json:"attributes,omitempty"`
}

// Store manages local genomes, .fai-compatible streaming indexes, and multi-track annotations.
type Store struct {
	baseDir string
	mu      sync.RWMutex
	genomes map[string]*GenomeMeta
	tracks  map[string]map[string][]Feature // genomeID -> trackKey -> features
}

// NewStore opens or initializes the genome library directory.
func NewStore(dataDir string) (*Store, error) {
	dir := filepath.Join(dataDir, "genomes")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return nil, err
	}
	s := &Store{
		baseDir: dir,
		genomes: make(map[string]*GenomeMeta),
		tracks:  make(map[string]map[string][]Feature),
	}
	_ = s.loadExisting()
	return s, nil
}

func (s *Store) loadExisting() error {
	entries, err := os.ReadDir(s.baseDir)
	if err != nil {
		return err
	}
	for _, e := range entries {
		if !e.IsDir() {
			continue
		}
		metaPath := filepath.Join(s.baseDir, e.Name(), "genome_meta.json")
		raw, err := os.ReadFile(metaPath)
		if err != nil {
			continue
		}
		var m GenomeMeta
		if err := json.Unmarshal(raw, &m); err == nil && m.ID != "" {
			s.normalizeMeta(&m)
			s.genomes[m.ID] = &m
		}
	}
	return nil
}

func (s *Store) normalizeMeta(m *GenomeMeta) {
	if m.GenomeID == "" {
		m.GenomeID = m.ID
	}
	if m.SequenceCount == 0 {
		m.SequenceCount = m.ContigCount
	}
	if len(m.SeqIDs) == 0 && len(m.Contigs) > 0 {
		m.SeqIDs = make([]string, len(m.Contigs))
		for i, c := range m.Contigs {
			m.SeqIDs[i] = c.Name
		}
	}
	if m.Species == "" || m.SpeciesGroup == "" {
		sp, common, grp, asm := InferSpecies(m.Name, m.SeqIDs)
		if m.Species == "" {
			m.Species = sp
		}
		if m.SpeciesCommon == "" {
			m.SpeciesCommon = common
		}
		if m.SpeciesGroup == "" {
			m.SpeciesGroup = grp
		}
		if m.Assembly == "" {
			m.Assembly = asm
		}
	}
	m.Indexed = true
	if m.IndexTool == "" {
		m.IndexTool = "go-faidx"
	}
	m.FeaturesCount = m.FeatureCount
}

// InferSpecies heuristically classifies a genome into species + taxonomic group from its name or contig headers.
func InferSpecies(name string, seqIDs []string) (species, common, group, assembly string) {
	hay := strings.ToLower(name + " " + strings.Join(seqIDs, " "))
	switch {
	case strings.Contains(hay, "zea") || strings.Contains(hay, "maize") || strings.Contains(hay, "b73") || strings.Contains(hay, "zm000") || strings.Contains(hay, "玉米"):
		return "Zea mays", "玉米", "plant", "Zm-B73-NAM-5.0"
	case strings.Contains(hay, "oryza") || strings.Contains(hay, "rice") || strings.Contains(hay, "irgsp") || strings.Contains(hay, "nipponbare") || strings.Contains(hay, "水稻"):
		return "Oryza sativa", "水稻", "plant", "IRGSP-1.0"
	case strings.Contains(hay, "arabidopsis") || strings.Contains(hay, "tair") || strings.Contains(hay, "col-0") || strings.Contains(hay, "拟南芥"):
		return "Arabidopsis thaliana", "拟南芥", "plant", "TAIR10"
	case strings.Contains(hay, "triticum") || strings.Contains(hay, "wheat") || strings.Contains(hay, "iwgsc") || strings.Contains(hay, "小麦"):
		return "Triticum aestivum", "小麦", "plant", "IWGSC-RefSeq-v2.1"
	case strings.Contains(hay, "glycine") || strings.Contains(hay, "soybean") || strings.Contains(hay, "大豆"):
		return "Glycine max", "大豆", "plant", "Wm82.a4"
	case strings.Contains(hay, "homo") || strings.Contains(hay, "human") || strings.Contains(hay, "grch38") || strings.Contains(hay, "hg38") || strings.Contains(hay, "hg19") || strings.Contains(hay, "人类"):
		return "Homo sapiens", "人类", "animal", "GRCh38.p14"
	case strings.Contains(hay, "musculus") || strings.Contains(hay, "mouse") || strings.Contains(hay, "mm39") || strings.Contains(hay, "grcm39") || strings.Contains(hay, "小鼠"):
		return "Mus musculus", "小鼠", "animal", "GRCm39"
	case strings.Contains(hay, "escherichia") || strings.Contains(hay, "e. coli") || strings.Contains(hay, "ecoli") || strings.Contains(hay, "k-12") || strings.Contains(hay, "mg1655") || strings.Contains(hay, "大肠杆菌"):
		return "Escherichia coli", "大肠杆菌", "microbe", "K-12 MG1655"
	case strings.Contains(hay, "saccharomyces") || strings.Contains(hay, "yeast") || strings.Contains(hay, "s288c") || strings.Contains(hay, "酵母"):
		return "Saccharomyces cerevisiae", "酿酒酵母", "microbe", "R64-1-1"
	case strings.Contains(hay, "puc19") || strings.Contains(hay, "pet") || strings.Contains(hay, "plasmid") || strings.Contains(hay, "vector") || strings.Contains(hay, "质粒") || strings.Contains(hay, "载体") || strings.Contains(hay, "amplicon"):
		return "Synthetic / Vector", "质粒与合成载体", "vector", "Custom"
	default:
		return "Unclassified", "未分类物种", "other", ""
	}
}

// IndexFASTAStream streams an uncompressed FASTA file and builds .fai-compatible byte offsets
// and GC% without loading the full sequence into memory.
func IndexFASTAStream(fastaPath string) ([]ContigIndex, int64, float64, error) {
	f, err := os.Open(fastaPath)
	if err != nil {
		return nil, 0, 0, err
	}
	defer f.Close()

	reader := bufio.NewReaderSize(f, 256*1024)
	var contigs []ContigIndex
	var cur *ContigIndex
	var offset int64
	var totalLen int64
	var gcCount int64

	for {
		line, err := reader.ReadBytes('\n')
		nBytes := int64(len(line))
		if nBytes > 0 {
			if line[0] == '>' {
				if cur != nil {
					contigs = append(contigs, *cur)
				}
				hdr := strings.TrimSpace(string(line[1:]))
				fields := strings.Fields(hdr)
				name := fmt.Sprintf("contig_%d", len(contigs)+1)
				desc := ""
				if len(fields) > 0 {
					name = fields[0]
					if len(fields) > 1 {
						desc = strings.TrimSpace(hdr[len(name):])
					}
				}
				cur = &ContigIndex{
					Name:        name,
					Description: desc,
					Offset:      offset + nBytes,
				}
			} else if cur != nil {
				trimmed := bytes.TrimRight(line, "\r\n")
				nBases := int64(len(trimmed))
				if nBases > 0 {
					if cur.LineBases == 0 {
						cur.LineBases = nBases
						cur.LineBytes = nBytes
					}
					for _, b := range trimmed {
						if b == 'G' || b == 'C' || b == 'g' || b == 'c' {
							gcCount++
						}
					}
					cur.Length += nBases
					totalLen += nBases
				}
			}
			offset += nBytes
		}
		if err == io.EOF {
			break
		}
		if err != nil {
			return nil, 0, 0, err
		}
	}
	if cur != nil {
		contigs = append(contigs, *cur)
	}
	if len(contigs) == 0 {
		return nil, 0, 0, fmt.Errorf("no FASTA records found")
	}
	gcPct := 0.0
	if totalLen > 0 {
		gcPct = float64(gcCount) * 100.0 / float64(totalLen)
	}
	return contigs, totalLen, gcPct, nil
}

// ReadRegion performs O(1) seek-based random access on an indexed FASTA file (0-based half-open).
func ReadRegion(fastaPath string, contig ContigIndex, start, end int64) (string, error) {
	if start < 0 {
		start = 0
	}
	if end > contig.Length {
		end = contig.Length
	}
	if start >= end {
		return "", fmt.Errorf("invalid region [%d, %d) for contig %s (length %d)", start, end, contig.Name, contig.Length)
	}
	want := end - start
	if want > 2_000_000 {
		return "", fmt.Errorf("region too large (%d bp > 2,000,000 bp limit)", want)
	}

	f, err := os.Open(fastaPath)
	if err != nil {
		return "", err
	}
	defer f.Close()

	if contig.LineBases > 0 && contig.LineBytes >= contig.LineBases {
		lineNum := start / contig.LineBases
		col := start % contig.LineBases
		seekPos := contig.Offset + lineNum*contig.LineBytes + col
		if _, err := f.Seek(seekPos, io.SeekStart); err != nil {
			return "", err
		}
		out := make([]byte, 0, want)
		br := bufio.NewReaderSize(f, 64*1024)
		for int64(len(out)) < want {
			b, err := br.ReadByte()
			if err != nil {
				if err == io.EOF {
					break
				}
				return "", err
			}
			if b == '\n' || b == '\r' || b == ' ' || b == '\t' {
				continue
			}
			out = append(out, b)
		}
		return string(out), nil
	}

	if _, err := f.Seek(contig.Offset, io.SeekStart); err != nil {
		return "", err
	}
	br := bufio.NewReaderSize(f, 64*1024)
	var seen int64
	out := make([]byte, 0, want)
	for int64(len(out)) < want {
		b, err := br.ReadByte()
		if err != nil {
			break
		}
		if b == '>' {
			break
		}
		if b == '\n' || b == '\r' || b == ' ' || b == '\t' {
			continue
		}
		if seen >= start {
			out = append(out, b)
		}
		seen++
	}
	return string(out), nil
}

// RegisterOptions lets callers specify species metadata on upload.
type RegisterOptions struct {
	Species       string
	SpeciesCommon string
	SpeciesGroup  string
	Assembly      string
	ResourceID    string
	IsDemo        bool
}

// RegisterFromBytes writes FASTA (auto-gunzipping .gz/.bgz if needed), indexes it, and persists metadata.
func (s *Store) RegisterFromBytes(name string, raw []byte, isGzip bool) (*GenomeMeta, error) {
	return s.RegisterWithOptions(name, raw, isGzip, RegisterOptions{})
}

// RegisterWithOptions registers a FASTA genome with optional species classification metadata.
func (s *Store) RegisterWithOptions(name string, raw []byte, isGzip bool, opts RegisterOptions) (*GenomeMeta, error) {
	if isGzip || (len(raw) >= 2 && raw[0] == 0x1f && raw[1] == 0x8b) {
		gr, err := gzip.NewReader(bytes.NewReader(raw))
		if err != nil {
			return nil, fmt.Errorf("invalid gzip FASTA: %w", err)
		}
		defer gr.Close()
		decompressed, err := io.ReadAll(io.LimitReader(gr, 256*1024*1024))
		if err != nil {
			return nil, err
		}
		raw = decompressed
	}

	trimmed := strings.TrimSpace(string(raw))
	if !strings.HasPrefix(trimmed, ">") {
		clean, err := sequence.CleanDNA(trimmed, true)
		if err != nil {
			return nil, err
		}
		var wrapped strings.Builder
		wrapped.WriteString(">" + sanitizeHeader(name) + "\n")
		for i := 0; i < len(clean); i += 80 {
			end := i + 80
			if end > len(clean) {
				end = len(clean)
			}
			wrapped.WriteString(clean[i:end] + "\n")
		}
		raw = []byte(wrapped.String())
	}

	sum := sha256.Sum256(raw)
	id := "gen_" + hex.EncodeToString(sum[:8])
	if name == "" {
		name = id
	}

	dir, err := security.SafeJoin(s.baseDir, id)
	if err != nil {
		return nil, err
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return nil, err
	}
	fastaPath := filepath.Join(dir, "genome.fasta")
	if err := os.WriteFile(fastaPath, raw, 0o644); err != nil {
		return nil, err
	}

	contigs, totalLen, gcPct, err := IndexFASTAStream(fastaPath)
	if err != nil {
		return nil, err
	}

	var fai strings.Builder
	seqIDs := make([]string, len(contigs))
	for i, c := range contigs {
		seqIDs[i] = c.Name
		fai.WriteString(fmt.Sprintf("%s\t%d\t%d\t%d\t%d\n", c.Name, c.Length, c.Offset, c.LineBases, c.LineBytes))
	}
	_ = os.WriteFile(fastaPath+".fai", []byte(fai.String()), 0o644)

	sp, common, grp, asm := InferSpecies(name, seqIDs)
	if opts.Species != "" {
		sp = opts.Species
	}
	if opts.SpeciesCommon != "" {
		common = opts.SpeciesCommon
	}
	if opts.SpeciesGroup != "" {
		grp = opts.SpeciesGroup
	}
	if opts.Assembly != "" {
		asm = opts.Assembly
	}

	meta := &GenomeMeta{
		ID:                      id,
		GenomeID:                id,
		Name:                    name,
		Species:                 sp,
		SpeciesCommon:           common,
		SpeciesGroup:            grp,
		Assembly:                asm,
		FastaPath:               fastaPath,
		TotalLength:             totalLen,
		FileSize:                int64(len(raw)),
		GCPercent:               gcPct,
		ContigCount:             len(contigs),
		SequenceCount:           len(contigs),
		SeqIDs:                  seqIDs,
		Contigs:                 contigs,
		Indexed:                 true,
		HasFAI:                  true,
		AnnotationFilenames:     map[string]string{},
		AnnotationFeatureCounts: map[string]int{},
		AnnotationFormats:       map[string]string{},
		CreatedAt:               time.Now().UTC().Format(time.RFC3339),
		IndexBackend:            "go-faidx-stream",
		IndexTool:               "go-faidx",
		IsDemoResource:          opts.IsDemo,
		ResourceID:              opts.ResourceID,
	}
	metaJSON, _ := json.MarshalIndent(meta, "", "  ")
	_ = os.WriteFile(filepath.Join(dir, "genome_meta.json"), metaJSON, 0o644)

	s.mu.Lock()
	s.genomes[id] = meta
	s.mu.Unlock()
	return meta, nil
}

// InstallResource installs one of the bundled multi-species reference datasets by ID.
func (s *Store) InstallResource(resourceID string) (*GenomeMeta, error) {
	switch strings.ToLower(strings.TrimSpace(resourceID)) {
	case "", "demo", "demo_amplicon":
		return s.InstallDemoResource()
	case "maize_zmra3", "zea_mays":
		return s.installMaizeZmRA3Demo()
	case "arabidopsis_act2", "arabidopsis":
		return s.installArabidopsisDemo()
	case "ecoli_lacz", "ecoli":
		return s.installEcoliDemo()
	default:
		return s.InstallDemoResource()
	}
}

// InstallDemoResource installs the bundled demo amplicon FASTA + GFF3 into the genome store.
func (s *Store) InstallDemoResource() (*GenomeMeta, error) {
	fastaBytes, err := DemoReferenceFS.ReadFile("reference_data/demo_amplicon_v1.fasta")
	if err != nil {
		return nil, err
	}
	meta, err := s.RegisterWithOptions("Demo Amplicon v1", fastaBytes, false, RegisterOptions{
		Species:       "Synthetic / Vector",
		SpeciesCommon: "质粒与合成载体",
		SpeciesGroup:  "vector",
		Assembly:      "Demo-v1",
		ResourceID:    "demo",
		IsDemo:        true,
	})
	if err != nil {
		return nil, err
	}
	if gffBytes, gerr := DemoReferenceFS.ReadFile("reference_data/demo_amplicon_v1.gff3"); gerr == nil {
		_, _ = s.AttachTrack(meta.ID, TrackAttachOptions{
			TrackKey: "gene",
			Label:    "Gene Model (GFF3)",
			Role:     "gene",
			Format:   "gff3",
			Filename: "demo_amplicon_v1.gff3",
			Data:     gffBytes,
		})
	}
	return meta, nil
}

// installMaizeZmRA3Demo installs a rich Maize (Zea mays B73) ZmRA3 locus with 5'-UTR, CDS, introns,
// 3'-UTR, TE (LTR_retrotransposon), and cDNA tracks for immediate gene-view & primer testing.
func (s *Store) installMaizeZmRA3Demo() (*GenomeMeta, error) {
	seq := ">chr7_ZmRA3_locus Zea mays B73 NAM-5.0 Zm00001eb312340 (RA3 trehalose-6-phosphate phosphatase)\n" +
		// 1..300: upstream + Gypsy LTR TE fragment (40..220)
		"CGTACGTAGCTAATGCATCGATGCTAGCTAGCATCGATCGATCGATCGTACGATCGTAGCTAATGCATCGATGCTAGCTAGCATCGATCG" +
		"TACGATCGTAGCTAGCTAATGCATCGATGCTAGCTAGCATCGATCGATCGTACGATCGTAGCTAATGCATCGATGCTAGCTAGCATCGAT" +
		"GCTAGCATCGATCGTACGATCGTAGCTAATGCATCGATGCTAGCTAGCATCGATCGATCGTACGATCGTAGCTAATGCATCGATGCTAGC" +
		"TAGCATCGATCGATCGTACGATCGTAGCTA" +
		// 301..420: 5'-UTR (Exon 1 start)
		"ACACACACTTGCAAGCTTGCTAGCTGATCGATCGATCGTTGCAAGCTTGCTAGCTGATCGATCGATCGTTCGATCGATCGTTGCAA" +
		"GCTTGCTAGCTGATCGATCGATCGTTCGATCGAT" +
		// 421..600: CDS Exon 1 (starts with ATG)
		"ATGGCCACCACCACCGCCGCCTCCACCTCCGCCGCCTCCGTCCGCCTCGCCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCC" +
		"GACGCCGACCTCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCCGACGCCGACCTCGTCG" +
		"TCGGCGCCGACGCCGACCTCGTCGTC" +
		// 601..840: Intron 1 (GT...AG) with internal MITE TE
		"GTAAGTCTAGCTAGCTGATCGATCGATCGATGCTAGCTAGCTGATCGATCGATCGTACGATCGTAGCTAGCTGATCGATCGATCGATG" +
		"CTAGCTAGCTGATCGATCGATCGTACGATCGTAGCTAGCTGATCGATCGATCGATGCTAGCTAGCTGATCGATCGATCGTACGATCGT" +
		"AGCTAGCTGATCGATCGATCGATGCTAGCTAGCTGATCGATCGATCGTACGATCGTTGCAG" +
		// 841..1080: CDS Exon 2
		"CTCGCCGTCGTCCGCCGCCTCCGCCGCCTCCGTCCGCCTCGCCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCCGACGCCGA" +
		"CCTCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCC" +
		"GACGCCGACCTCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCCGACGCCGACCTCG" +
		// 1081..1260: Intron 2 (GT...AG)
		"GTGAGTCTAGCTAGCTGATCGATCGATCGATGCTAGCTAGCTGATCGATCGATCGTACGATCGTAGCTAGCTGATCGATCGATCGATG" +
		"CTAGCTAGCTGATCGATCGATCGTACGATCGTAGCTAGCTGATCGATCGATCGATGCTAGCTAGCTGATCGATCGATCGTACGATCAG" +
		// 1261..1410: CDS Exon 3 (ends with TGA)
		"GTCGGCGCCGACGCCGACCTCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCCGACGCCG" +
		"ACCTCGTCGTCGGCGCCGACGCCGACCTCGTCGTCGGCGCCGACGCCGACCTCGTCGTCTGA" +
		// 1411..1590: 3'-UTR (poly-A signal AATAAA)
		"GCTAGCTGATCGATCGAATAAGCTAGCTGATCGATCGATCGTTGCAAGCTTGCTAGCTGATCGATCGATCGTTGCAAGCTTGCTAGCT" +
		"GATCGATCGATCGTTGCAAGCTTGCTAGCTGATCGATCGATCGAATAAAGCTAGCTGATCGATCGATCGTTGCAAGCTTGCTAGCTGAT" +
		// 1591..1800: downstream
		"CGATCGATCGTACGATCGTAGCTAATGCATCGATGCTAGCTAGCATCGATCGATCGTACGATCGTAGCTAATGCATCGATGCTAGCTA" +
		"GCATCGATCGATCGTACGATCGTAGCTAATGCATCGATGCTAGCTAGCATCGATCGATCGTACGATCGTAGCTAATGCATCGATGCTA" +
		"GCTAGCATCGATCGATCGTACGATCGTAGC\n"

	meta, err := s.RegisterWithOptions("Zea mays B73 ZmRA3 Locus (NAM-5.0)", []byte(seq), false, RegisterOptions{
		Species:       "Zea mays",
		SpeciesCommon: "玉米",
		SpeciesGroup:  "plant",
		Assembly:      "Zm-B73-NAM-5.0",
		ResourceID:    "maize_zmra3",
		IsDemo:        true,
	})
	if err != nil {
		return nil, err
	}

	gff := strings.Join([]string{
		"##gff-version 3",
		"chr7_ZmRA3_locus\tNAM5\tgene\t301\t1590\t.\t+\t.\tID=Zm00001eb312340;Name=ZmRA3;description=Trehalose-6-phosphate phosphatase RA3",
		"chr7_ZmRA3_locus\tNAM5\tmRNA\t301\t1590\t.\t+\t.\tID=Zm00001eb312340_T001;Parent=Zm00001eb312340;Name=ZmRA3.1",
		"chr7_ZmRA3_locus\tNAM5\texon\t301\t600\t.\t+\t.\tID=ZmRA3_E1;Parent=Zm00001eb312340_T001",
		"chr7_ZmRA3_locus\tNAM5\tfive_prime_UTR\t301\t420\t.\t+\t.\tID=ZmRA3_5UTR;Parent=Zm00001eb312340_T001;Name=5'-UTR",
		"chr7_ZmRA3_locus\tNAM5\tCDS\t421\t600\t.\t+\t0\tID=ZmRA3_CDS1;Parent=Zm00001eb312340_T001;Name=CDS1",
		"chr7_ZmRA3_locus\tNAM5\texon\t841\t1080\t.\t+\t.\tID=ZmRA3_E2;Parent=Zm00001eb312340_T001",
		"chr7_ZmRA3_locus\tNAM5\tCDS\t841\t1080\t.\t+\t0\tID=ZmRA3_CDS2;Parent=Zm00001eb312340_T001;Name=CDS2",
		"chr7_ZmRA3_locus\tNAM5\texon\t1261\t1590\t.\t+\t.\tID=ZmRA3_E3;Parent=Zm00001eb312340_T001",
		"chr7_ZmRA3_locus\tNAM5\tCDS\t1261\t1410\t.\t+\t0\tID=ZmRA3_CDS3;Parent=Zm00001eb312340_T001;Name=CDS3",
		"chr7_ZmRA3_locus\tNAM5\tthree_prime_UTR\t1411\t1590\t.\t+\t.\tID=ZmRA3_3UTR;Parent=Zm00001eb312340_T001;Name=3'-UTR",
	}, "\n")
	_, _ = s.AttachTrack(meta.ID, TrackAttachOptions{
		TrackKey: "gene",
		Label:    "Gene Structure (5'UTR/CDS/3'UTR)",
		Role:     "gene",
		Format:   "gff3",
		Filename: "ZmRA3_NAM5.gff3",
		Data:     []byte(gff),
	})

	teGFF := strings.Join([]string{
		"##gff-version 3",
		"chr7_ZmRA3_locus\tEDTA\tLTR_retrotransposon\t41\t220\t.\t+\t.\tID=TE_RLG_001;Name=Gypsy_LTR_01;classification=LTR/Gypsy",
		"chr7_ZmRA3_locus\tEDTA\tDNA_transposon\t640\t790\t.\t-\t.\tID=TE_DTH_002;Name=PIF_Harbinger_MITE;classification=DNA/DTH",
	}, "\n")
	_, _ = s.AttachTrack(meta.ID, TrackAttachOptions{
		TrackKey: "repeat",
		Label:    "TE / Repeat Overlay (EDTA)",
		Role:     "repeat",
		Format:   "gff3",
		Filename: "ZmRA3_TE_EDTA.gff3",
		Data:     []byte(teGFF),
	})

	cdnaGFF := strings.Join([]string{
		"##gff-version 3",
		"chr7_ZmRA3_locus\tFL-cDNA\tcDNA_match\t301\t600\t100\t+\t.\tID=cDNA_ZmRA3_E1;Name=FLcDNA_ZmRA3_01;Target=FLcDNA_ZmRA3_01 1 300",
		"chr7_ZmRA3_locus\tFL-cDNA\tcDNA_match\t841\t1080\t100\t+\t.\tID=cDNA_ZmRA3_E2;Name=FLcDNA_ZmRA3_01;Target=FLcDNA_ZmRA3_01 301 540",
		"chr7_ZmRA3_locus\tFL-cDNA\tcDNA_match\t1261\t1590\t100\t+\t.\tID=cDNA_ZmRA3_E3;Name=FLcDNA_ZmRA3_01;Target=FLcDNA_ZmRA3_01 541 870",
	}, "\n")
	_, _ = s.AttachTrack(meta.ID, TrackAttachOptions{
		TrackKey: "cdna",
		Label:    "Full-Length cDNA Alignment",
		Role:     "cdna",
		Format:   "gff3",
		Filename: "ZmRA3_FLcDNA.gff3",
		Data:     []byte(cdnaGFF),
	})
	return s.genomes[meta.ID], nil
}

func (s *Store) installArabidopsisDemo() (*GenomeMeta, error) {
	seq := ">Chr3_AT3G18780 Arabidopsis thaliana TAIR10 ACT2 (minus strand)\n" +
		strings.Repeat("GCTAGCTAGCATCGATCGATCGTACGATCGTAGCTAATGCATCGATGCTAGCTAGCATCG", 18) + "\n"
	meta, err := s.RegisterWithOptions("Arabidopsis thaliana TAIR10 ACT2", []byte(seq), false, RegisterOptions{
		Species:       "Arabidopsis thaliana",
		SpeciesCommon: "拟南芥",
		SpeciesGroup:  "plant",
		Assembly:      "TAIR10",
		ResourceID:    "arabidopsis_act2",
		IsDemo:        true,
	})
	if err != nil {
		return nil, err
	}
	gff := strings.Join([]string{
		"##gff-version 3",
		"Chr3_AT3G18780\tTAIR10\tgene\t101\t960\t.\t-\t.\tID=AT3G18780;Name=ACT2;description=Actin 2 reference gene",
		"Chr3_AT3G18780\tTAIR10\tmRNA\t101\t960\t.\t-\t.\tID=AT3G18780.1;Parent=AT3G18780;Name=ACT2.1",
		"Chr3_AT3G18780\tTAIR10\tthree_prime_UTR\t101\t220\t.\t-\t.\tID=ACT2_3UTR;Parent=AT3G18780.1;Name=3'-UTR",
		"Chr3_AT3G18780\tTAIR10\texon\t101\t420\t.\t-\t.\tID=ACT2_E2;Parent=AT3G18780.1",
		"Chr3_AT3G18780\tTAIR10\tCDS\t221\t420\t.\t-\t0\tID=ACT2_CDS2;Parent=AT3G18780.1",
		"Chr3_AT3G18780\tTAIR10\texon\t601\t960\t.\t-\t.\tID=ACT2_E1;Parent=AT3G18780.1",
		"Chr3_AT3G18780\tTAIR10\tCDS\t601\t840\t.\t-\t0\tID=ACT2_CDS1;Parent=AT3G18780.1",
		"Chr3_AT3G18780\tTAIR10\tfive_prime_UTR\t841\t960\t.\t-\t.\tID=ACT2_5UTR;Parent=AT3G18780.1;Name=5'-UTR",
	}, "\n")
	_, _ = s.AttachTrack(meta.ID, TrackAttachOptions{
		TrackKey: "gene",
		Label:    "TAIR10 Gene Model",
		Role:     "gene",
		Format:   "gff3",
		Filename: "TAIR10_ACT2.gff3",
		Data:     []byte(gff),
	})
	return s.genomes[meta.ID], nil
}

func (s *Store) installEcoliDemo() (*GenomeMeta, error) {
	seq := ">NC_000913_lacZ Escherichia coli K-12 MG1655 lacZ operon\n" +
		strings.Repeat("ATGACCATGATTACGGATTCACTGGCCGTCGTTTTACAACGTCGTGACTGGGAAAACCCT", 15) + "\n"
	meta, err := s.RegisterWithOptions("E. coli K-12 MG1655 lacZ", []byte(seq), false, RegisterOptions{
		Species:       "Escherichia coli",
		SpeciesCommon: "大肠杆菌",
		SpeciesGroup:  "microbe",
		Assembly:      "K-12 MG1655",
		ResourceID:    "ecoli_lacz",
		IsDemo:        true,
	})
	if err != nil {
		return nil, err
	}
	gff := strings.Join([]string{
		"##gff-version 3",
		"NC_000913_lacZ\tRefSeq\tgene\t61\t840\t.\t+\t.\tID=b0344;Name=lacZ;description=beta-galactosidase",
		"NC_000913_lacZ\tRefSeq\tCDS\t61\t840\t.\t+\t0\tID=cds_b0344;Parent=b0344;Name=lacZ",
	}, "\n")
	_, _ = s.AttachTrack(meta.ID, TrackAttachOptions{
		TrackKey: "gene",
		Label:    "RefSeq CDS",
		Role:     "gene",
		Format:   "gff3",
		Filename: "ecoli_lacZ.gff3",
		Data:     []byte(gff),
	})
	return s.genomes[meta.ID], nil
}

// List returns all registered genomes sorted by creation time descending.
func (s *Store) List() []*GenomeMeta {
	s.mu.RLock()
	defer s.mu.RUnlock()
	out := make([]*GenomeMeta, 0, len(s.genomes))
	for _, g := range s.genomes {
		out = append(out, g)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAt > out[j].CreatedAt })
	return out
}

// ListGroupedBySpecies returns genomes organized into species groups (plant, animal, microbe, vector, other).
func (s *Store) ListGroupedBySpecies() map[string]any {
	all := s.List()
	groupMeta := []struct {
		Key   string
		Label string
	}{
		{"plant", "植物 (Plants)"},
		{"animal", "动物 (Animals)"},
		{"microbe", "微生物 (Microbes)"},
		{"vector", "质粒与合成载体 (Vectors)"},
		{"other", "其他物种 (Other)"},
	}
	byGroup := make(map[string][]*GenomeMeta)
	speciesCounts := make(map[string]int)
	for _, g := range all {
		grp := g.SpeciesGroup
		if grp == "" {
			grp = "other"
		}
		byGroup[grp] = append(byGroup[grp], g)
		speciesCounts[g.Species]++
	}
	groups := make([]map[string]any, 0, len(groupMeta))
	for _, gm := range groupMeta {
		items := byGroup[gm.Key]
		if items == nil {
			items = []*GenomeMeta{}
		}
		groups = append(groups, map[string]any{
			"group":   gm.Key,
			"label":   gm.Label,
			"count":   len(items),
			"genomes": items,
		})
	}
	return map[string]any{
		"total":          len(all),
		"species_counts": speciesCounts,
		"groups":         groups,
		"genomes":        all,
	}
}

// Get retrieves a genome by ID.
func (s *Store) Get(id string) (*GenomeMeta, bool) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	g, ok := s.genomes[id]
	return g, ok
}

// Delete removes a genome and its files safely.
func (s *Store) Delete(id string) error {
	if err := security.ValidateID(id); err != nil {
		return err
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, ok := s.genomes[id]; !ok {
		return fmt.Errorf("genome %q not found", id)
	}
	dir, err := security.SafeJoin(s.baseDir, id)
	if err != nil {
		return err
	}
	delete(s.genomes, id)
	delete(s.tracks, id)
	return os.RemoveAll(dir)
}

// GetRegion reads a genomic slice (0-based half-open) from a registered genome.
func (s *Store) GetRegion(id, seqID string, start, end int64) (string, error) {
	g, ok := s.Get(id)
	if !ok {
		return "", fmt.Errorf("genome %q not found", id)
	}
	for _, c := range g.Contigs {
		if c.Name == seqID || (seqID == "" && len(g.Contigs) == 1) {
			return ReadRegion(g.FastaPath, c, start, end)
		}
	}
	return "", fmt.Errorf("contig %q not found in genome %q", seqID, id)
}

// TrackAttachOptions configures attaching an annotation track (GFF3/GTF/BED/RepeatMasker/cDNA/VCF).
type TrackAttachOptions struct {
	TrackKey string // "gene", "repeat", "cdna", "bed", "vcf", or custom slug
	Label    string
	Role     string // "gene", "repeat", "cdna", "bed", "vcf", "custom"
	Format   string // "auto", "gff3", "gtf", "bed", "repeatmasker", "cdna_fasta", "vcf"
	Filename string
	Data     []byte
	Append   bool
}

// AttachAnnotations keeps backwards compatibility by delegating to AttachTrack on the "gene" track.
func (s *Store) AttachAnnotations(id, text, format string) (int, error) {
	return s.AttachTrack(id, TrackAttachOptions{
		TrackKey: "gene",
		Label:    "Gene Annotation",
		Role:     "gene",
		Format:   format,
		Filename: "annotations." + strings.ToLower(format),
		Data:     []byte(text),
	})
}

func gunzipIfNeeded(raw []byte) ([]byte, error) {
	if len(raw) >= 2 && raw[0] == 0x1f && raw[1] == 0x8b {
		gr, err := gzip.NewReader(bytes.NewReader(raw))
		if err != nil {
			return nil, fmt.Errorf("invalid gzip annotation: %w", err)
		}
		defer gr.Close()
		return io.ReadAll(io.LimitReader(gr, 128*1024*1024))
	}
	return raw, nil
}

func detectAnnotationFormat(format, filename, text string) string {
	f := strings.ToLower(strings.TrimSpace(format))
	if f != "" && f != "auto" {
		return f
	}
	fn := strings.ToLower(filename)
	fn = strings.TrimSuffix(fn, ".gz")
	fn = strings.TrimSuffix(fn, ".bgz")
	fn = strings.TrimSuffix(fn, ".bgzf")
	switch {
	case strings.HasSuffix(fn, ".bed"):
		return "bed"
	case strings.HasSuffix(fn, ".gtf"):
		return "gtf"
	case strings.HasSuffix(fn, ".gff") || strings.HasSuffix(fn, ".gff3"):
		return "gff3"
	case strings.HasSuffix(fn, ".out"):
		return "repeatmasker"
	case strings.HasSuffix(fn, ".vcf"):
		return "vcf"
	case strings.HasSuffix(fn, ".fa") || strings.HasSuffix(fn, ".fasta") || strings.HasSuffix(fn, ".fna") || strings.HasSuffix(fn, ".cdna"):
		return "cdna_fasta"
	}
	trimmed := strings.TrimSpace(text)
	if strings.HasPrefix(trimmed, ">") {
		return "cdna_fasta"
	}
	if strings.HasPrefix(trimmed, "##fileformat=VCF") {
		return "vcf"
	}
	if strings.HasPrefix(trimmed, "##gff-version") {
		return "gff3"
	}
	if strings.Contains(trimmed, "SW   perc") || strings.Contains(trimmed, "score  div. del. ins.") {
		return "repeatmasker"
	}
	// Peek first non-comment line
	for _, line := range strings.Split(trimmed, "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		cols := strings.Split(line, "\t")
		if len(cols) >= 9 {
			return "gff3"
		}
		if len(cols) >= 3 && len(cols) <= 12 {
			if _, err := strconv.Atoi(cols[1]); err == nil {
				return "bed"
			}
		}
		break
	}
	return "gff3"
}

func sanitizeTrackKey(k string) string {
	k = strings.ToLower(strings.TrimSpace(k))
	var b strings.Builder
	for _, r := range k {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '_' || r == '-' {
			b.WriteRune(r)
		} else if r == ' ' || r == '/' {
			b.WriteByte('_')
		}
	}
	out := b.String()
	if out == "" {
		return "custom"
	}
	return out
}

// AttachTrack parses and attaches an independent annotation track (gene, repeat/TE, cdna, bed, vcf, custom)
// without overwriting other tracks on the same genome.
func (s *Store) AttachTrack(id string, opts TrackAttachOptions) (int, error) {
	if err := security.ValidateID(id); err != nil {
		return 0, err
	}
	raw, err := gunzipIfNeeded(opts.Data)
	if err != nil {
		return 0, err
	}
	text := string(raw)

	s.mu.RLock()
	g, ok := s.genomes[id]
	s.mu.RUnlock()
	if !ok {
		return 0, fmt.Errorf("genome %q not found", id)
	}

	role := strings.ToLower(strings.TrimSpace(opts.Role))
	if role == "" {
		role = "gene"
	}
	trackKey := sanitizeTrackKey(opts.TrackKey)
	if opts.TrackKey == "" {
		trackKey = sanitizeTrackKey(role)
	}
	detectedFmt := detectAnnotationFormat(opts.Format, opts.Filename, text)

	var parsed []Feature
	switch detectedFmt {
	case "bed":
		parsed = ParseBED(text, role)
	case "repeatmasker", "rm", "out":
		parsed = ParseRepeatMaskerOut(text)
		role = "repeat"
		if opts.TrackKey == "" {
			trackKey = "repeat"
		}
	case "vcf":
		parsed = ParseVCF(text)
		role = "vcf"
		if opts.TrackKey == "" {
			trackKey = "vcf"
		}
	case "cdna_fasta", "cdna", "fasta":
		parsed, err = s.MapCDNAFASTA(id, text)
		if err != nil {
			return 0, err
		}
		role = "cdna"
		if opts.TrackKey == "" {
			trackKey = "cdna"
		}
	default:
		parsed = ParseGFF(text)
	}

	// Tag every feature with its track name and ensure feature_id / parent_id parity
	for i := range parsed {
		parsed[i].AnnotationTrack = trackKey
		if parsed[i].FeatureID == "" {
			if parsed[i].ID != "" {
				parsed[i].FeatureID = parsed[i].ID
			} else {
				parsed[i].FeatureID = fmt.Sprintf("%s_%d", trackKey, i+1)
			}
		}
		if parsed[i].ID == "" {
			parsed[i].ID = parsed[i].FeatureID
		}
		if parsed[i].ParentID == "" && parsed[i].Parent != "" {
			parsed[i].ParentID = parsed[i].Parent
		}
		if role == "repeat" && !strings.Contains(strings.ToLower(parsed[i].Type), "repeat") && !strings.Contains(strings.ToLower(parsed[i].Type), "transpos") {
			if parsed[i].Attributes == nil {
				parsed[i].Attributes = map[string]string{}
			}
			parsed[i].Attributes["original_type"] = parsed[i].Type
		}
	}

	s.mu.Lock()
	defer s.mu.Unlock()
	g, ok = s.genomes[id]
	if !ok {
		return 0, fmt.Errorf("genome %q not found", id)
	}
	if s.tracks[id] == nil {
		s.tracks[id] = make(map[string][]Feature)
	}
	if opts.Append {
		s.tracks[id][trackKey] = append(s.tracks[id][trackKey], parsed...)
	} else {
		s.tracks[id][trackKey] = parsed
	}

	dir, err := security.SafeJoin(s.baseDir, id)
	if err != nil {
		return 0, err
	}
	tracksDir := filepath.Join(dir, "tracks")
	if err := os.MkdirAll(tracksDir, 0o755); err != nil {
		return 0, err
	}
	trackPath := filepath.Join(tracksDir, trackKey+".json")
	tb, _ := json.Marshal(s.tracks[id][trackKey])
	_ = os.WriteFile(trackPath, tb, 0o644)

	// Update track catalog on GenomeMeta
	label := strings.TrimSpace(opts.Label)
	if label == "" {
		switch role {
		case "repeat":
			label = "TE / 重复序列"
		case "cdna":
			label = "cDNA / 转录本"
		case "vcf":
			label = "SNP / 变异位点 (VCF)"
		case "bed":
			label = "BED 区间"
		default:
			label = "基因结构注释 (GFF/GTF)"
		}
	}
	tm := TrackMeta{
		Key:          trackKey,
		Label:        label,
		Role:         role,
		Format:       detectedFmt,
		Filename:     opts.Filename,
		FeatureCount: len(s.tracks[id][trackKey]),
		UpdatedAt:    time.Now().UTC().Format(time.RFC3339),
	}
	updated := false
	for i := range g.AnnotationTracks {
		if g.AnnotationTracks[i].Key == trackKey {
			g.AnnotationTracks[i] = tm
			updated = true
			break
		}
	}
	if !updated {
		g.AnnotationTracks = append(g.AnnotationTracks, tm)
	}
	s.recomputeTrackSummaryLocked(g, dir)
	return len(parsed), nil
}

// DeleteTrack removes a single annotation track without touching other tracks.
func (s *Store) DeleteTrack(id, trackKey string) error {
	if err := security.ValidateID(id); err != nil {
		return err
	}
	trackKey = sanitizeTrackKey(trackKey)
	s.mu.Lock()
	defer s.mu.Unlock()
	g, ok := s.genomes[id]
	if !ok {
		return fmt.Errorf("genome %q not found", id)
	}
	if s.tracks[id] != nil {
		delete(s.tracks[id], trackKey)
	}
	filtered := make([]TrackMeta, 0, len(g.AnnotationTracks))
	for _, t := range g.AnnotationTracks {
		if t.Key != trackKey {
			filtered = append(filtered, t)
		}
	}
	g.AnnotationTracks = filtered
	dir, err := security.SafeJoin(s.baseDir, id)
	if err != nil {
		return err
	}
	_ = os.Remove(filepath.Join(dir, "tracks", trackKey+".json"))
	s.recomputeTrackSummaryLocked(g, dir)
	return nil
}

func (s *Store) recomputeTrackSummaryLocked(g *GenomeMeta, dir string) {
	g.HasGFF = false
	g.HasBED = false
	g.HasRepeat = false
	g.HasCDNA = false
	g.HasVCF = false
	g.AnnotationFilenames = map[string]string{}
	g.AnnotationFeatureCounts = map[string]int{}
	g.AnnotationFormats = map[string]string{}
	total := 0
	for _, tm := range g.AnnotationTracks {
		total += tm.FeatureCount
		switch tm.Role {
		case "repeat":
			g.HasRepeat = true
			g.AnnotationFilenames["repeat"] = tm.Filename
			g.AnnotationFeatureCounts["repeat"] = tm.FeatureCount
			g.AnnotationFormats["repeat"] = tm.Format
		case "cdna":
			g.HasCDNA = true
			g.AnnotationFilenames["cdna"] = tm.Filename
			g.AnnotationFeatureCounts["cdna"] = tm.FeatureCount
			g.AnnotationFormats["cdna"] = tm.Format
		case "vcf":
			g.HasVCF = true
			g.AnnotationFilenames["vcf"] = tm.Filename
			g.AnnotationFeatureCounts["vcf"] = tm.FeatureCount
			g.AnnotationFormats["vcf"] = tm.Format
		case "bed":
			g.HasBED = true
			g.AnnotationFilenames["bed"] = tm.Filename
			g.AnnotationFeatureCounts["bed"] = tm.FeatureCount
			g.AnnotationFormats["bed"] = tm.Format
		default:
			if tm.Format == "bed" {
				g.HasBED = true
				g.AnnotationFilenames["bed"] = tm.Filename
				g.AnnotationFeatureCounts["bed"] = tm.FeatureCount
				g.AnnotationFormats["bed"] = tm.Format
			} else {
				g.HasGFF = true
				g.AnnotationFilenames["gff"] = tm.Filename
				g.AnnotationFeatureCounts["gff"] = tm.FeatureCount
				g.AnnotationFormats["gff"] = tm.Format
			}
		}
	}
	g.FeatureCount = total
	g.FeaturesCount = total
	g.AnnotationPath = filepath.Join(dir, "tracks")
	metaJSON, _ := json.MarshalIndent(g, "", "  ")
	_ = os.WriteFile(filepath.Join(dir, "genome_meta.json"), metaJSON, 0o644)
}

func (s *Store) loadAllFeatures(id string) []Feature {
	s.mu.RLock()
	trackMap, loaded := s.tracks[id]
	g := s.genomes[id]
	s.mu.RUnlock()

	if !loaded && g != nil {
		dir, err := security.SafeJoin(s.baseDir, id)
		if err == nil {
			loadedMap := make(map[string][]Feature)
			tracksDir := filepath.Join(dir, "tracks")
			if entries, derr := os.ReadDir(tracksDir); derr == nil {
				for _, e := range entries {
					if e.IsDir() || !strings.HasSuffix(e.Name(), ".json") {
						continue
					}
					key := strings.TrimSuffix(e.Name(), ".json")
					if raw, rerr := os.ReadFile(filepath.Join(tracksDir, e.Name())); rerr == nil {
						var fs []Feature
						if json.Unmarshal(raw, &fs) == nil {
							loadedMap[key] = fs
						}
					}
				}
			}
			// Legacy single annotations.json fallback
			if len(loadedMap) == 0 && g.AnnotationPath != "" && strings.HasSuffix(g.AnnotationPath, ".json") {
				if raw, rerr := os.ReadFile(g.AnnotationPath); rerr == nil {
					var fs []Feature
					if json.Unmarshal(raw, &fs) == nil {
						loadedMap["gene"] = fs
					}
				}
			}
			s.mu.Lock()
			s.tracks[id] = loadedMap
			trackMap = loadedMap
			s.mu.Unlock()
		}
	}

	var all []Feature
	for _, fs := range trackMap {
		all = append(all, fs...)
	}
	return all
}

// QueryFeaturesResult wraps paginated genomic features for GenomeContextPanel & API consumers.
type QueryFeaturesResult struct {
	Features []Feature `json:"features"`
	Total    int       `json:"total"`
	Page     int       `json:"page"`
	PageSize int       `json:"page_size"`
}

// QueryFeatures queries features by optional seqID, featureType, track, strand, search query, and interval.
func (s *Store) QueryFeatures(id, seqID, featType, query string, start, end, limit int) []Feature {
	res := s.QueryFeaturesPaged(id, seqID, featType, "", "", query, start, end, 1, limit)
	return res.Features
}

// QueryFeaturesPaged supports track filtering, strand filtering, and pagination.
func (s *Store) QueryFeaturesPaged(id, seqID, featType, track, strand, query string, start, end, page, pageSize int) QueryFeaturesResult {
	feats := s.loadAllFeatures(id)
	if page < 1 {
		page = 1
	}
	if pageSize <= 0 || pageSize > 2000 {
		pageSize = 200
	}
	q := strings.ToLower(strings.TrimSpace(query))
	ft := strings.ToLower(strings.TrimSpace(featType))
	tr := strings.ToLower(strings.TrimSpace(track))
	st := strings.TrimSpace(strand)

	var matched []Feature
	for _, f := range feats {
		if seqID != "" && f.SeqID != seqID {
			continue
		}
		if ft != "" && strings.ToLower(f.Type) != ft {
			continue
		}
		if tr != "" && strings.ToLower(f.AnnotationTrack) != tr {
			continue
		}
		if st != "" && f.Strand != st {
			continue
		}
		if end > 0 && (f.End <= start || f.Start >= end) {
			continue
		}
		if q != "" && !strings.Contains(strings.ToLower(f.Name), q) && !strings.Contains(strings.ToLower(f.ID), q) && !strings.Contains(strings.ToLower(f.FeatureID), q) {
			continue
		}
		matched = append(matched, f)
	}

	total := len(matched)
	offset := (page - 1) * pageSize
	if offset >= total {
		return QueryFeaturesResult{Features: []Feature{}, Total: total, Page: page, PageSize: pageSize}
	}
	hi := offset + pageSize
	if hi > total {
		hi = total
	}
	return QueryFeaturesResult{
		Features: matched[offset:hi],
		Total:    total,
		Page:     page,
		PageSize: pageSize,
	}
}

// ParseGFF parses GFF3/GTF into 0-based half-open Feature records with full Parent/ID/UTR/TE fidelity.
func ParseGFF(text string) []Feature {
	var out []Feature
	for _, line := range strings.Split(text, "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		cols := strings.Split(line, "\t")
		if len(cols) < 9 {
			continue
		}
		start1, err1 := strconv.Atoi(cols[3])
		end1, err2 := strconv.Atoi(cols[4])
		if err1 != nil || err2 != nil || start1 < 1 || end1 < start1 {
			continue
		}
		attrs := make(map[string]string)
		for _, kv := range strings.Split(cols[8], ";") {
			kv = strings.TrimSpace(kv)
			if kv == "" {
				continue
			}
			if idx := strings.IndexByte(kv, '='); idx > 0 {
				attrs[strings.TrimSpace(kv[:idx])] = strings.Trim(strings.TrimSpace(kv[idx+1:]), `"`)
			} else if parts := strings.SplitN(kv, " ", 2); len(parts) == 2 {
				attrs[strings.TrimSpace(parts[0])] = strings.Trim(strings.TrimSpace(parts[1]), `"`)
			}
		}
		id := attrs["ID"]
		if id == "" {
			id = attrs["transcript_id"]
		}
		if id == "" {
			id = attrs["gene_id"]
		}
		parent := attrs["Parent"]
		if parent == "" {
			parent = attrs["transcript_id"]
		}
		if parent == "" && strings.ToLower(cols[2]) != "gene" {
			parent = attrs["gene_id"]
		}
		name := attrs["Name"]
		if name == "" {
			name = attrs["gene_name"]
		}
		if name == "" {
			name = id
		}
		strand := cols[6]
		if strand == "" {
			strand = "."
		}
		out = append(out, Feature{
			SeqID:      cols[0],
			Source:     cols[1],
			Type:       cols[2],
			Start:      start1 - 1, // Convert GFF 1-based inclusive -> 0-based half-open
			End:        end1,
			Strand:     strand,
			Name:       name,
			ID:         id,
			FeatureID:  id,
			Parent:     parent,
			ParentID:   parent,
			Score:      cols[5],
			Phase:      cols[7],
			Attributes: attrs,
		})
	}
	return out
}

// ParseBED parses BED3–BED12 (0-based half-open) into Feature records.
func ParseBED(text string, role string) []Feature {
	featType := "region"
	switch role {
	case "repeat":
		featType = "transposable_element"
	case "cdna":
		featType = "cDNA_match"
	}
	var out []Feature
	for idx, line := range strings.Split(text, "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "#") || strings.HasPrefix(line, "track") || strings.HasPrefix(line, "browser") {
			continue
		}
		cols := strings.Split(line, "\t")
		if len(cols) < 3 {
			cols = strings.Fields(line)
		}
		if len(cols) < 3 {
			continue
		}
		s0, e1 := strconv.Atoi(cols[1])
		e0, e2 := strconv.Atoi(cols[2])
		if e1 != nil || e2 != nil || s0 < 0 || e0 <= s0 {
			continue
		}
		name := fmt.Sprintf("%s_%d", featType, idx+1)
		if len(cols) >= 4 && cols[3] != "" && cols[3] != "." {
			name = cols[3]
		}
		strand := "+"
		if len(cols) >= 6 && (cols[5] == "+" || cols[5] == "-" || cols[5] == ".") {
			strand = cols[5]
		}
		out = append(out, Feature{
			SeqID:     cols[0],
			Source:    "BED",
			Type:      featType,
			Start:     s0,
			End:       e0,
			Strand:    strand,
			Name:      name,
			ID:        name,
			FeatureID: name,
		})
	}
	return out
}

// ParseRepeatMaskerOut parses standard RepeatMasker .out files into TE/repeat Feature records.
func ParseRepeatMaskerOut(text string) []Feature {
	var out []Feature
	for idx, line := range strings.Split(text, "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "SW") || strings.HasPrefix(line, "score") || strings.HasPrefix(line, "#") {
			continue
		}
		fields := strings.Fields(line)
		if len(fields) < 11 {
			continue
		}
		// Standard RepeatMasker .out columns:
		// 0:SW_score 1:div 2:del 3:ins 4:query_seq 5:begin(1-based) 6:end(1-based) 7:(left) 8:strand(+ or C) 9:repeat_name 10:class/family
		start1, err1 := strconv.Atoi(fields[5])
		end1, err2 := strconv.Atoi(fields[6])
		if err1 != nil || err2 != nil || start1 < 1 || end1 < start1 {
			continue
		}
		strand := "+"
		if fields[8] == "C" || fields[8] == "-" {
			strand = "-"
		}
		repName := fields[9]
		repClass := fields[10]
		id := fmt.Sprintf("RM_%d_%s", idx+1, repName)
		out = append(out, Feature{
			SeqID:     fields[4],
			Source:    "RepeatMasker",
			Type:      "transposable_element",
			Start:     start1 - 1,
			End:       end1,
			Strand:    strand,
			Name:      repName,
			ID:        id,
			FeatureID: id,
			Score:     fields[0],
			Attributes: map[string]string{
				"repeat_family":  repClass,
				"classification": repClass,
				"divergence":     fields[1],
			},
		})
	}
	return out
}

// ParseVCF parses VCF 4.x variant records into SNP/InDel Feature records for the Gene View & SNP-avoidance.
func ParseVCF(text string) []Feature {
	var out []Feature
	for idx, line := range strings.Split(text, "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		cols := strings.Split(line, "\t")
		if len(cols) < 5 {
			continue
		}
		pos1, err := strconv.Atoi(cols[1])
		if err != nil || pos1 < 1 {
			continue
		}
		ref := cols[3]
		alt := cols[4]
		varID := cols[2]
		if varID == "" || varID == "." {
			varID = fmt.Sprintf("var_%s_%d_%d", cols[0], pos1, idx+1)
		}
		vType := "SNP"
		if len(ref) != len(alt) {
			vType = "indel"
		}
		out = append(out, Feature{
			SeqID:     cols[0],
			Source:    "VCF",
			Type:      vType,
			Start:     pos1 - 1,
			End:       pos1 - 1 + len(ref),
			Strand:    "+",
			Name:      fmt.Sprintf("%s (%s>%s)", varID, ref, alt),
			ID:        varID,
			FeatureID: varID,
			Attributes: map[string]string{
				"ref": ref,
				"alt": alt,
			},
		})
	}
	return out
}

// MapCDNAFASTA maps uploaded cDNA/mRNA FASTA transcripts onto the genome's contigs via exact 15-mer seed
// chaining, producing spliced `cDNA_match` features for Gene View display and exon-junction detection.
func (s *Store) MapCDNAFASTA(genomeID, fastaText string) ([]Feature, error) {
	recs, err := sequence.ParseFASTA(fastaText, false)
	if err != nil || len(recs) == 0 {
		return nil, fmt.Errorf("invalid cDNA FASTA: %v", err)
	}
	g, ok := s.Get(genomeID)
	if !ok {
		return nil, fmt.Errorf("genome %q not found", genomeID)
	}

	const k = 15
	var out []Feature
	for _, contig := range g.Contigs {
		if contig.Length > 2_000_000 {
			continue // Guard memory for huge chromosomes; users should upload GFF3/BED for >2Mb contigs
		}
		cSeq, err := ReadRegion(g.FastaPath, contig, 0, contig.Length)
		if err != nil {
			continue
		}
		cUp := strings.ToUpper(cSeq)
		for _, rec := range recs {
			qSeq := strings.ToUpper(rec.Sequence)
			if len(qSeq) < k {
				continue
			}
			for _, strand := range []string{"+", "-"} {
				probe := qSeq
				if strand == "-" {
					probe = sequence.ReverseComplement(qSeq)
				}
				// Scan probe in non-overlapping k-mer seeds and merge contiguous collinear blocks
				type block struct{ gStart, gEnd, qStart, qEnd int }
				var blocks []block
				for qPos := 0; qPos+k <= len(probe); {
					seed := probe[qPos : qPos+k]
					gIdx := strings.Index(cUp, seed)
					if gIdx < 0 {
						qPos += k
						continue
					}
					// Extend exact match right
					ext := k
					for qPos+ext < len(probe) && gIdx+ext < len(cUp) && probe[qPos+ext] == cUp[gIdx+ext] {
						ext++
					}
					blocks = append(blocks, block{gStart: gIdx, gEnd: gIdx + ext, qStart: qPos, qEnd: qPos + ext})
					qPos += ext
				}
				if len(blocks) > 0 {
					for bi, b := range blocks {
						fid := fmt.Sprintf("cdna_%s_%d", rec.ID, bi+1)
						out = append(out, Feature{
							SeqID:     contig.Name,
							Source:    "cDNA-Map",
							Type:      "cDNA_match",
							Start:     b.gStart,
							End:       b.gEnd,
							Strand:    strand,
							Name:      rec.ID,
							ID:        fid,
							FeatureID: fid,
							Parent:    rec.ID,
							ParentID:  rec.ID,
							Attributes: map[string]string{
								"Target": fmt.Sprintf("%s %d %d", rec.ID, b.qStart+1, b.qEnd),
							},
						})
					}
					break
				}
			}
		}
	}
	return out, nil
}

func sanitizeHeader(s string) string {
	s = strings.TrimSpace(s)
	if s == "" {
		return "sequence"
	}
	return strings.ReplaceAll(strings.ReplaceAll(s, "\n", "_"), "\r", "_")
}

// CDSExtractResult represents a spliced CDS extracted from a genome using GFF3/GTF annotations.
type CDSExtractResult struct {
	GenomeID  string `json:"genome_id"`
	GeneID    string `json:"gene_id"`
	SeqID     string `json:"seqid"`
	Strand    string `json:"strand"`
	ExonCount int    `json:"exon_count"`
	Length    int    `json:"length"`
	Sequence  string `json:"sequence"`
}

// Rename updates the display name (and optional species metadata) of a stored genome.
func (s *Store) Rename(id, newName string) (*GenomeMeta, error) {
	return s.UpdateMeta(id, newName, "", "", "", "")
}

// UpdateMeta updates name and/or species classification metadata on a stored genome.
func (s *Store) UpdateMeta(id, newName, species, speciesCommon, speciesGroup, assembly string) (*GenomeMeta, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	m, ok := s.genomes[id]
	if !ok {
		return nil, fmt.Errorf("genome not found")
	}
	if strings.TrimSpace(newName) != "" {
		m.Name = strings.TrimSpace(newName)
	}
	if strings.TrimSpace(species) != "" {
		m.Species = strings.TrimSpace(species)
	}
	if strings.TrimSpace(speciesCommon) != "" {
		m.SpeciesCommon = strings.TrimSpace(speciesCommon)
	}
	if strings.TrimSpace(speciesGroup) != "" {
		m.SpeciesGroup = strings.TrimSpace(speciesGroup)
	}
	if strings.TrimSpace(assembly) != "" {
		m.Assembly = strings.TrimSpace(assembly)
	}
	raw, err := json.MarshalIndent(m, "", "  ")
	if err != nil {
		return nil, err
	}
	metaPath := filepath.Join(s.baseDir, id, "genome_meta.json")
	if err := os.WriteFile(metaPath, raw, 0o644); err != nil {
		return nil, err
	}
	return m, nil
}

// FeatureTypes returns counts of each annotation feature type (e.g., gene, exon, CDS, five_prime_UTR, three_prime_UTR, TE) for a genome.
func (s *Store) FeatureTypes(id, seqID string) map[string]int {
	feats := s.loadAllFeatures(id)
	counts := make(map[string]int)
	for _, f := range feats {
		if seqID != "" && f.SeqID != seqID {
			continue
		}
		counts[f.Type]++
	}
	return counts
}

// ExtractCDS extracts and splices CDS (or exon/gene fallback) segments for a gene ID or name.
func (s *Store) ExtractCDS(id, geneID string) (*CDSExtractResult, error) {
	geneID = strings.TrimSpace(geneID)
	if geneID == "" {
		return nil, fmt.Errorf("gene_id is required")
	}
	feats := s.loadAllFeatures(id)
	if len(feats) == 0 {
		return nil, fmt.Errorf("no annotations attached to genome %s", id)
	}

	needle := strings.ToLower(geneID)
	matchIDs := map[string]bool{needle: true}
	var geneHit *Feature
	for i := range feats {
		f := &feats[i]
		if strings.ToLower(f.ID) == needle || strings.ToLower(f.Name) == needle {
			if f.ID != "" {
				matchIDs[strings.ToLower(f.ID)] = true
			}
			if geneHit == nil {
				geneHit = f
			}
		}
	}
	for _, f := range feats {
		if f.Parent != "" && matchIDs[strings.ToLower(f.Parent)] && f.ID != "" {
			matchIDs[strings.ToLower(f.ID)] = true
		}
	}

	var cdsParts, exonParts []Feature
	for _, f := range feats {
		belongs := matchIDs[strings.ToLower(f.ID)] || matchIDs[strings.ToLower(f.Parent)] || strings.ToLower(f.Name) == needle
		if !belongs {
			continue
		}
		t := strings.ToLower(f.Type)
		if t == "cds" {
			cdsParts = append(cdsParts, f)
		} else if t == "exon" {
			exonParts = append(exonParts, f)
		}
	}

	parts := cdsParts
	if len(parts) == 0 {
		parts = exonParts
	}
	if len(parts) == 0 && geneHit != nil {
		parts = []Feature{*geneHit}
	}
	if len(parts) == 0 {
		return nil, fmt.Errorf("gene %q not found in annotations", geneID)
	}

	sort.Slice(parts, func(i, j int) bool { return parts[i].Start < parts[j].Start })
	seqID := parts[0].SeqID
	strand := parts[0].Strand
	if strand == "" {
		strand = "+"
	}
	var sb strings.Builder
	for _, p := range parts {
		chunk, err := s.GetRegion(id, p.SeqID, int64(p.Start), int64(p.End))
		if err != nil {
			return nil, err
		}
		sb.WriteString(chunk)
	}
	spliced := sb.String()
	if strand == "-" {
		spliced = sequence.ReverseComplement(spliced)
	}
	return &CDSExtractResult{
		GenomeID:  id,
		GeneID:    geneID,
		SeqID:     seqID,
		Strand:    strand,
		ExonCount: len(parts),
		Length:    len(spliced),
		Sequence:  spliced,
	}, nil
}

// BundledResources describes built-in multi-species reference datasets available for one-click installation.
func (s *Store) BundledResources() []map[string]any {
	return []map[string]any{
		{
			"id":             "maize_zmra3",
			"name":           "Zea mays B73 ZmRA3 Locus (NAM-5.0)",
			"species":        "Zea mays",
			"species_common": "玉米",
			"species_group":  "plant",
			"description":    "含完整 5'-UTR / CDS / Intron / 3'-UTR 基因结构、EDTA 转座子 (TE) 叠加层及全长 cDNA 比对轨。",
			"formats":        []string{"FASTA", "GFF3", "TE/Repeat", "cDNA"},
		},
		{
			"id":             "arabidopsis_act2",
			"name":           "Arabidopsis thaliana TAIR10 ACT2 (负链)",
			"species":        "Arabidopsis thaliana",
			"species_common": "拟南芥",
			"species_group":  "plant",
			"description":    "负链基因模型（含反向 5'-UTR / CDS / 3'-UTR 箭头），适合验证负链 CDS 拼接与内参 qPCR 引物。",
			"formats":        []string{"FASTA", "GFF3"},
		},
		{
			"id":             "ecoli_lacz",
			"name":           "E. coli K-12 MG1655 lacZ",
			"species":        "Escherichia coli",
			"species_common": "大肠杆菌",
			"species_group":  "microbe",
			"description":    "原核单外显子 lacZ 基因座，适合菌落 PCR 与克隆验证。",
			"formats":        []string{"FASTA", "GFF3"},
		},
		{
			"id":             "demo",
			"name":           "Demo Amplicon Reference (v1)",
			"species":        "Synthetic / Vector",
			"species_common": "质粒与合成载体",
			"species_group":  "vector",
			"description":    "轻量内置测试扩增子参考序列与 GFF3 注释。",
			"formats":        []string{"FASTA", "GFF3"},
		},
	}
}
