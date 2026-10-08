import io

import pandas as pd
import pytest

from primer3.analysis import (
    DESIGN_PRESETS,
    batch_design_primers,
    clean_sequence,
    clean_sequence_strict,
    design_cds_targets,
    find_orf_candidates,
    genome_specificity_report_from_fasta_stream,
    local_specificity_report,
    parse_annotation_file,
    parse_sequence_file,
    primer_results_to_rows,
    read_sequence_table,
    reverse_complement,
    sequence_metrics,
    subsequence,
    translate_cds,
    write_table,
)


def test_clean_sequence_removes_fasta_headers_and_whitespace():
    sequence = clean_sequence('>seq1\nat gc\nNN\t')

    assert sequence == 'ATGCNN'


def test_parse_sequence_file_reads_fasta_and_fastq():
    fasta = b'>seq1\nATGC\nNN\n>seq2\nGGCC\n'
    fastq = b'@read1\nATGCNN\n+\n!!!!!!\n@read2\nGGCC\n+\n!!!!\n'

    fasta_records = parse_sequence_file(fasta, 'input.fasta')
    fastq_records = parse_sequence_file(fastq, 'reads.fastq')

    assert fasta_records == [
        {'id': 'seq1', 'sequence': 'ATGCNN'},
        {'id': 'seq2', 'sequence': 'GGCC'},
    ]
    assert fastq_records == [
        {'id': 'read1', 'sequence': 'ATGCNN'},
        {'id': 'read2', 'sequence': 'GGCC'},
    ]


def test_sequence_metrics_reports_gc_and_invalid_characters():
    metrics = sequence_metrics('ATGCNX?', window_size=4)

    assert metrics['sequence'] == 'ATGCNX?'
    assert metrics['length'] == 7
    assert metrics['gc_count'] == 2
    assert metrics['gc_percent'] == pytest.approx(28.5714, rel=1e-4)
    assert metrics['n_count'] == 1
    assert metrics['invalid_count'] == 2
    assert metrics['invalid_characters'] == ['?', 'X']
    assert metrics['windows'][0]['start'] == 0
    assert metrics['windows'][0]['end'] == 4
    assert metrics['windows'][0]['gc_percent'] == 50.0


def test_clean_sequence_strict_removes_invalid_characters_and_reports_them():
    cleaned, removed = clean_sequence_strict('ATG Cxx---taa123')

    assert cleaned == 'ATGCTAA'
    assert removed == ['-', '1', '2', '3', 'X']


class _FakeThermoResult:

    def __init__(self, dg, structure_found=True, tm=42.0):
        self.structure_found = structure_found
        self.tm = tm
        self.dg = dg
        self.dh = -1000.0
        self.ds = -10.0


def test_primer_results_to_rows_normalizes_pairs(monkeypatch):
    monkeypatch.setattr(
        'primer3.analysis.primer3.calc_hairpin',
        lambda sequence: _FakeThermoResult(-2500.0),
    )
    monkeypatch.setattr(
        'primer3.analysis.primer3.calc_homodimer',
        lambda sequence: _FakeThermoResult(-6500.0),
    )
    monkeypatch.setattr(
        'primer3.analysis.primer3.calc_heterodimer',
        lambda left, right: _FakeThermoResult(-7200.0),
    )

    rows = primer_results_to_rows({
        'PRIMER_PAIR_NUM_RETURNED': 1,
        'PRIMER_LEFT_0_SEQUENCE': 'ATGC',
        'PRIMER_RIGHT_0_SEQUENCE': 'GCAT',
        'PRIMER_LEFT_0': [3, 4],
        'PRIMER_RIGHT_0': [20, 4],
        'PRIMER_LEFT_0_TM': 59.1,
        'PRIMER_RIGHT_0_TM': 60.2,
        'PRIMER_PAIR_0_PRODUCT_SIZE': 120,
        'PRIMER_PAIR_0_PENALTY': 1.2,
        'PRIMER_LEFT_0_SELF_ANY_TH': 1.1,
        'PRIMER_RIGHT_0_SELF_END_TH': 2.2,
        'PRIMER_LEFT_0_GC_PERCENT': 50.0,
        'PRIMER_RIGHT_0_GC_PERCENT': 75.0,
        'PRIMER_PAIR_0_COMPL_ANY_TH': 3.3,
        'PRIMER_PAIR_0_COMPL_END_TH': 4.4,
    }, row_id='row-1')

    assert rows == [{
        'row_id': 'row-1',
        'pair_index': 0,
        'left_sequence': 'ATGC',
        'right_sequence': 'GCAT',
        'left_start': 3,
        'left_length': 4,
        'right_start': 20,
        'right_length': 4,
        'left_tm': 59.1,
        'right_tm': 60.2,
        'product_size': 120,
        'penalty': 1.2,
        'left_self_any': 1.1,
        'left_self_end': None,
        'right_self_any': None,
        'right_self_end': 2.2,
        'left_gc_percent': 50.0,
        'right_gc_percent': 75.0,
        'pair_compl_any': 3.3,
        'pair_compl_end': 4.4,
        'quality': '优秀',
        'quality_score': 98.8,
        'thermo_report': {
            'score': 45.0,
            'risk_level': '高风险',
            'tm': {
                'left': 59.1,
                'right': 60.2,
                'difference': 1.1,
                'risk': '低风险',
            },
            'left': {
                'hairpin': {
                    'structure_found': True,
                    'tm': 42.0,
                    'dg': -2500.0,
                    'dg_kcal_per_mol': -2.5,
                    'dh': -1000.0,
                    'ds': -10.0,
                    'risk': '低风险',
                },
                'homodimer': {
                    'structure_found': True,
                    'tm': 42.0,
                    'dg': -6500.0,
                    'dg_kcal_per_mol': -6.5,
                    'dh': -1000.0,
                    'ds': -10.0,
                    'risk': '高风险',
                },
            },
            'right': {
                'hairpin': {
                    'structure_found': True,
                    'tm': 42.0,
                    'dg': -2500.0,
                    'dg_kcal_per_mol': -2.5,
                    'dh': -1000.0,
                    'ds': -10.0,
                    'risk': '低风险',
                },
                'homodimer': {
                    'structure_found': True,
                    'tm': 42.0,
                    'dg': -6500.0,
                    'dg_kcal_per_mol': -6.5,
                    'dh': -1000.0,
                    'ds': -10.0,
                    'risk': '高风险',
                },
            },
            'heterodimer': {
                'structure_found': True,
                'tm': 42.0,
                'dg': -7200.0,
                'dg_kcal_per_mol': -7.2,
                'dh': -1000.0,
                'ds': -10.0,
                'risk': '高风险',
            },
            'warnings': [
                'Left homodimer ΔG -6.50 kcal/mol，低于 -6 kcal/mol。',
                'Right homodimer ΔG -6.50 kcal/mol，低于 -6 kcal/mol。',
                'Heterodimer ΔG -7.20 kcal/mol，低于 -6 kcal/mol。',
            ],
            'thresholds': {
                'max_tm_difference_c': 2.0,
                'warning_dg_kcal_per_mol': -3.0,
                'fail_dg_kcal_per_mol': -6.0,
            },
        },
    }]


def test_primer_results_to_rows_handles_missing_thermo_sequences():
    rows = primer_results_to_rows({
        'PRIMER_PAIR_NUM_RETURNED': 1,
        'PRIMER_PAIR_0_PENALTY': 20.0,
    })

    assert rows[0]['thermo_report']['risk_level'] == '未知'
    assert rows[0]['thermo_report']['score'] == 0.0
    assert '缺少引物序列' in rows[0]['thermo_report']['warnings'][0]


def test_design_presets_include_chinese_vector_use_cases():
    names = {preset['name'] for preset in DESIGN_PRESETS.values()}

    assert 'qPCR 定量检测' in names
    assert '质粒/载体鉴定' in names
    assert 'CDS 全长扩增' in names
    assert 'CDS 内部鉴定' in names
    assert 'CDS 起止密码子验证' in names
    assert DESIGN_PRESETS['cloning']['global_args'][
        'PRIMER_PRODUCT_SIZE_RANGE'
    ] == [[300, 3000]]


def test_translate_cds_uses_standard_genetic_code():
    assert translate_cds('ATGGCCATTGTAATGGGCCGCTGAAAGGGTGCCCGATAG') == (
        'MAIVMGR*KGAR*'
    )


def test_find_orf_candidates_reports_complete_cds_regions():
    sequence = 'CCCATGAAACCCGGGTAAACCATGAAATGA'

    orfs = find_orf_candidates(sequence, min_orf_length=9)

    assert orfs[0]['id'] == 'ORF1'
    assert orfs[0]['start'] == 3
    assert orfs[0]['end'] == 18
    assert orfs[0]['frame'] == 0
    assert orfs[0]['length'] == 15
    assert orfs[0]['protein_length'] == 5
    assert orfs[0]['start_codon'] == 'ATG'
    assert orfs[0]['stop_codon'] == 'TAA'
    assert orfs[0]['complete'] is True
    assert orfs[0]['protein_sequence'] == 'MKPG*'


def _reference_find_orf_candidates(sequence, min_orf_length=150):
    """Pre-index behaviour, kept verbatim so the rewrite can be diffed against it."""
    from primer3.analysis import clean_sequence, translate_cds

    cleaned = clean_sequence(sequence)
    candidates = []
    for frame in range(3):
        index = frame
        while index <= len(cleaned) - 3:
            codon = cleaned[index:index + 3]
            if codon != 'ATG':
                index += 3
                continue
            stop_index = None
            for probe in range(index + 3, len(cleaned) - 2, 3):
                if cleaned[probe:probe + 3] in {'TAA', 'TAG', 'TGA'}:
                    stop_index = probe
                    break
            if stop_index is None:
                index += 3
                continue
            end = stop_index + 3
            length = end - index
            if length >= min_orf_length:
                candidates.append({
                    'id': f'ORF{len(candidates) + 1}',
                    'start': index,
                    'end': end,
                    'frame': frame,
                    'length': length,
                    'protein_length': length // 3,
                    'start_codon': cleaned[index:index + 3],
                    'stop_codon': cleaned[stop_index:end],
                    'complete': True,
                    'protein_sequence': translate_cds(cleaned[index:end]),
                })
            index = stop_index + 3
    candidates.sort(key=lambda item: (-int(str(item['length'])), int(str(item['start']))))
    for number, candidate in enumerate(candidates, start=1):
        candidate['id'] = f'ORF{number}'
    return candidates


def test_find_orf_candidates_matches_the_preindex_implementation_exactly():
    import random

    rng = random.Random(97)
    cases = [
        'CCCATGAAACCCGGGTAAACCATGAAATGA',
        'ATG' + 'GCC' * 120 + 'TGA' + 'N' * 30,
        'ATG' + 'ACG' * 400,                       # no in-frame stop at all
        ''.join(rng.choice('ACGT') for _ in range(1500)),
        'ATGATGATGTAATAG',                          # overlapping starts, early stop
        'ATG' + 'A' * 10 + 'TAG' + 'ATG' + 'C' * 20 + 'TGA',
    ]
    for sequence in cases:
        for min_length in (9, 90, 150):
            assert find_orf_candidates(sequence, min_orf_length=min_length) == _reference_find_orf_candidates(
                sequence, min_orf_length=min_length
            ), (len(sequence), min_length)


def test_find_orf_candidates_stops_repeating_the_same_scan_per_start(monkeypatch):
    """Count scans deterministically; leave wall-clock comparisons to ablations."""
    from primer3 import analysis

    original = analysis._find_stop_codon
    calls = []

    def counted(sequence, start):
        calls.append(start)
        return original(sequence, start)

    monkeypatch.setattr(analysis, '_find_stop_codon', counted)
    for repeats in (2000, 8000):
        calls.clear()
        assert find_orf_candidates('ATG' * repeats, min_orf_length=150) == []
        assert len(calls) == 1  # Other frames have no ATG; this frame scans once.


def test_design_cds_targets_builds_modes_from_selected_orf():
    sequence = 'N' * 20 + 'ATG' + 'GCC' * 120 + 'TGA' + 'N' * 20
    orf = find_orf_candidates(sequence, min_orf_length=90)[0]

    full = design_cds_targets(sequence, orf, mode='full_cds', flank=12)
    internal = design_cds_targets(sequence, orf, mode='internal')
    start = design_cds_targets(sequence, orf, mode='start_region')
    stop = design_cds_targets(sequence, orf, mode='stop_region')

    assert full['seq_args']['SEQUENCE_INCLUDED_REGION'] == [8, 390]
    assert full['global_args']['PRIMER_PRODUCT_SIZE_RANGE'] == [[300, 3000]]
    assert internal['seq_args']['SEQUENCE_TARGET'][0] > orf['start']
    assert internal['global_args']['PRIMER_PRODUCT_SIZE_RANGE'] == [[120, 600]]
    assert start['seq_args']['SEQUENCE_TARGET'][0] == orf['start']
    assert stop['seq_args']['SEQUENCE_TARGET'][0] < orf['end']


def test_reverse_complement_and_subsequence_tools():
    assert reverse_complement('ATGCNN') == 'NNGCAT'
    assert subsequence('AAATTTCCCGGG', 3, 9) == 'TTTCCC'


def test_local_specificity_report_checks_template_exact_matches():
    report = local_specificity_report(
        'AAAATGCGGGGCATTTT',
        [{
            'pair_index': 0,
            'left_sequence': 'ATGC',
            'right_sequence': 'ATGC',
            'product_size': 8,
        }],
    )

    assert report['status'] == 'ok'
    assert report['pass_count'] == 1
    assert report['warning_count'] == 0
    assert report['reports'][0]['left_positions'] == [3]
    assert report['reports'][0]['right_positions'] == [10]
    assert report['reports'][0]['products'][0]['product_size'] == 11


def test_local_specificity_report_warns_on_repeated_matches():
    report = local_specificity_report(
        'ATGCATGCATGCATGC',
        [{
            'left_sequence': 'ATGC',
            'right_sequence': 'GCAT',
        }],
    )

    assert report['pass_count'] == 0
    assert report['warning_count'] == 1
    assert report['reports'][0]['status'] == 'warning'
    assert report['reports'][0]['left_match_count'] > 1
    assert report['reports'][0]['warnings']


def test_genome_specificity_stream_scans_across_small_windows():
    report = genome_specificity_report_from_fasta_stream(
        io.BytesIO(b'>chr1\nAAAATGCCCCCTACGAAA\n'),
        [{
            'pair_index': 0,
            'left_sequence': 'ATGC',
            'right_sequence': 'CGTA',
        }],
        window_size=5,
    )

    assert report['streaming'] is True
    assert report['reference_count'] == 1
    assert report['reference_length'] == 18
    assert report['reports'][0]['left_site_count'] == 1
    assert report['reports'][0]['right_site_count'] == 1
    assert report['reports'][0]['oriented_product_count'] == 1


def test_genome_specificity_stream_counts_full_genome_when_details_truncate():
    report = genome_specificity_report_from_fasta_stream(
        io.BytesIO(b'>chr1\nAAAATGCCCCCTACGAAAATGCCCCCTACGAAA\n'),
        [{
            'pair_index': 0,
            'left_sequence': 'ATGC',
            'right_sequence': 'CGTA',
        }],
        te_annotations=parse_annotation_file(
            b'chr1\t19\t23\tTE1\n',
            'te.bed',
        ),
        left_allowed_region='chr1:1-10',
        mask_te=True,
        require_unique=True,
        site_limit=1,
        window_size=5,
    )

    detail = report['reports'][0]
    assert detail['left_site_count'] == 2
    assert detail['right_site_count'] == 2
    assert detail['product_count'] == 3
    assert detail['oriented_product_count'] == 3
    assert len(detail['left_sites']) == 1
    assert len(detail['products']) == 1
    assert detail['left_sites_truncated'] is True
    assert detail['products_truncated'] is True
    assert detail['left_region_outside_count'] == 1
    assert detail['te_overlap_count'] == 1
    assert any('outside region' in item for item in detail['warnings'])
    assert any('TE' in item for item in detail['warnings'])


def test_read_sequence_table_reads_csv_and_write_table_exports_tsv():
    table = read_sequence_table(b'id,seq\na,ATGC\n', 'input.csv')

    assert list(table.columns) == ['id', 'seq']
    assert table.iloc[0]['seq'] == 'ATGC'

    data, media_type, filename = write_table(table, 'tsv', 'primers')

    assert media_type == 'text/tab-separated-values'
    assert filename == 'primers.tsv'
    assert b'id\tseq' in data


def test_read_sequence_table_reads_xlsx():
    frame = pd.DataFrame([{'id': 'a', 'seq': 'ATGC'}])
    buffer = io.BytesIO()
    frame.to_excel(buffer, index=False)

    table = read_sequence_table(buffer.getvalue(), 'input.xlsx')


    assert table.iloc[0]['id'] == 'a'
    assert table.iloc[0]['seq'] == 'ATGC'


def test_batch_design_primers_isolates_row_errors():
    def fake_design(seq_args, global_args):
        if seq_args['SEQUENCE_ID'] == 'bad':
            raise RuntimeError('cannot design')
        return {
            'PRIMER_PAIR_NUM_RETURNED': 1,
            'PRIMER_LEFT_0_SEQUENCE': 'ATGC',
            'PRIMER_RIGHT_0_SEQUENCE': 'GCAT',
        }

    table = pd.DataFrame([
        {'id': 'ok', 'seq': 'ATGCATGCATGC'},
        {'id': 'bad', 'seq': 'ATGC'},
    ])
    result = batch_design_primers(
        table,
        sequence_column='seq',
        id_column='id',
        global_args={'PRIMER_NUM_RETURN': 1},
        design_func=fake_design,
    )

    assert result['total_rows'] == 2
    assert result['successful_rows'] == 1
    assert result['failed_rows'] == 1
    assert result['rows'][0]['status'] == 'ok'
    assert result['rows'][1]['status'] == 'error'
    assert result['rows'][1]['error'] == 'cannot design'
