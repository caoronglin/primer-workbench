# Copyright (C) 2014-2026. Ben Pruitt & Nick Conway
# See LICENSE for full GPLv2 license.
'''
primer3.analysis
~~~~~~~~~~~~~~~~

Small analysis helpers used by the local Primer workbench.

'''
import io
import json
import re
from typing import (
    Any,
    Callable,
    Dict,
    Iterable,
    Iterator,
    List,
    Mapping,
    Optional,
    Tuple,
    cast,
)

import pandas as pd

import primer3

VALID_BASES = set('ACGTN')

THERMO_THRESHOLDS = {
    'max_tm_difference_c': 2.0,
    'warning_dg_kcal_per_mol': -3.0,
    'fail_dg_kcal_per_mol': -6.0,
}

DESIGN_PRESETS = {
    'qpcr': {
        'id': 'qpcr',
        'name': 'qPCR 定量检测',
        'description': '短扩增子、窄 Tm 区间，适合实时荧光定量 PCR。',
        'template_type': 'cDNA / 基因组 DNA',
        'global_args': {
            'PRIMER_NUM_RETURN': 3,
            'PRIMER_PRODUCT_SIZE_RANGE': [[70, 220]],
            'PRIMER_OPT_SIZE': 20,
            'PRIMER_MIN_SIZE': 18,
            'PRIMER_MAX_SIZE': 24,
            'PRIMER_OPT_TM': 60.0,
            'PRIMER_MIN_TM': 57.0,
            'PRIMER_MAX_TM': 63.0,
            'PRIMER_MIN_GC': 35.0,
            'PRIMER_MAX_GC': 65.0,
        },
    },
    'standard_pcr': {
        'id': 'standard_pcr',
        'name': '常规 PCR 扩增',
        'description': '通用模板扩增，适合常规验证和片段检测。',
        'template_type': '普通 DNA 模板',
        'global_args': {
            'PRIMER_NUM_RETURN': 3,
            'PRIMER_PRODUCT_SIZE_RANGE': [[100, 500]],
            'PRIMER_OPT_SIZE': 20,
            'PRIMER_MIN_SIZE': 18,
            'PRIMER_MAX_SIZE': 27,
            'PRIMER_OPT_TM': 60.0,
            'PRIMER_MIN_TM': 57.0,
            'PRIMER_MAX_TM': 63.0,
            'PRIMER_MIN_GC': 35.0,
            'PRIMER_MAX_GC': 65.0,
        },
    },
    'cloning': {
        'id': 'cloning',
        'name': '克隆构建扩增',
        'description': '较长扩增子与更宽松长度，便于克隆片段获取。',
        'template_type': '质粒 / 基因组片段',
        'global_args': {
            'PRIMER_NUM_RETURN': 3,
            'PRIMER_PRODUCT_SIZE_RANGE': [[300, 3000]],
            'PRIMER_OPT_SIZE': 24,
            'PRIMER_MIN_SIZE': 20,
            'PRIMER_MAX_SIZE': 32,
            'PRIMER_OPT_TM': 62.0,
            'PRIMER_MIN_TM': 58.0,
            'PRIMER_MAX_TM': 66.0,
            'PRIMER_MIN_GC': 35.0,
            'PRIMER_MAX_GC': 70.0,
        },
    },
    'sequencing': {
        'id': 'sequencing',
        'name': '测序验证引物',
        'description': '中等长度产物，适合 Sanger 测序验证。',
        'template_type': 'PCR 产物 / 质粒',
        'global_args': {
            'PRIMER_NUM_RETURN': 3,
            'PRIMER_PRODUCT_SIZE_RANGE': [[400, 900]],
            'PRIMER_OPT_SIZE': 21,
            'PRIMER_MIN_SIZE': 18,
            'PRIMER_MAX_SIZE': 26,
            'PRIMER_OPT_TM': 60.0,
            'PRIMER_MIN_TM': 56.0,
            'PRIMER_MAX_TM': 64.0,
        },
    },
    'vector_screening': {
        'id': 'vector_screening',
        'name': '质粒/载体鉴定',
        'description': '用于菌落 PCR、载体插入片段鉴定和构建确认。',
        'template_type': '质粒载体',
        'global_args': {
            'PRIMER_NUM_RETURN': 3,
            'PRIMER_PRODUCT_SIZE_RANGE': [[300, 1200]],
            'PRIMER_OPT_SIZE': 22,
            'PRIMER_MIN_SIZE': 18,
            'PRIMER_MAX_SIZE': 28,
            'PRIMER_OPT_TM': 60.0,
            'PRIMER_MIN_TM': 57.0,
            'PRIMER_MAX_TM': 64.0,
        },
    },
    'cds_full': {
        'id': 'cds_full',
        'name': 'CDS 全长扩增',
        'description': '识别开放阅读框后设计覆盖完整 CDS 的扩增引物。',
        'template_type': 'CDS / ORF 序列',
        'global_args': {
            'PRIMER_NUM_RETURN': 3,
            'PRIMER_PRODUCT_SIZE_RANGE': [[300, 3000]],
            'PRIMER_OPT_SIZE': 22,
            'PRIMER_MIN_SIZE': 20,
            'PRIMER_MAX_SIZE': 28,
            'PRIMER_OPT_TM': 62.0,
            'PRIMER_MIN_TM': 58.0,
            'PRIMER_MAX_TM': 66.0,
            'PRIMER_MIN_GC': 35.0,
            'PRIMER_MAX_GC': 70.0,
        },
    },
    'cds_internal': {
        'id': 'cds_internal',
        'name': 'CDS 内部鉴定',
        'description': '在 CDS 内部选择检测片段，适合表达验证和片段鉴定。',
        'template_type': 'CDS / cDNA 模板',
        'global_args': {
            'PRIMER_NUM_RETURN': 3,
            'PRIMER_PRODUCT_SIZE_RANGE': [[120, 600]],
            'PRIMER_OPT_SIZE': 21,
            'PRIMER_MIN_SIZE': 18,
            'PRIMER_MAX_SIZE': 26,
            'PRIMER_OPT_TM': 60.0,
            'PRIMER_MIN_TM': 57.0,
            'PRIMER_MAX_TM': 64.0,
            'PRIMER_MIN_GC': 35.0,
            'PRIMER_MAX_GC': 70.0,
        },
    },
    'cds_start_stop': {
        'id': 'cds_start_stop',
        'name': 'CDS 起止密码子验证',
        'description': '围绕起始或终止密码子设计验证片段。',
        'template_type': 'CDS 边界验证',
        'global_args': {
            'PRIMER_NUM_RETURN': 3,
            'PRIMER_PRODUCT_SIZE_RANGE': [[150, 500]],
            'PRIMER_OPT_SIZE': 21,
            'PRIMER_MIN_SIZE': 18,
            'PRIMER_MAX_SIZE': 26,
            'PRIMER_OPT_TM': 60.0,
            'PRIMER_MIN_TM': 57.0,
            'PRIMER_MAX_TM': 64.0,
            'PRIMER_MIN_GC': 35.0,
            'PRIMER_MAX_GC': 70.0,
        },
    },
}

_PRESET_I18N = {
    'qpcr': {
        'display_name': {'zh': 'qPCR 定量检测', 'en': 'qPCR quantification'},
        'description_i18n': {
            'zh': '短扩增子、窄 Tm 区间，适合实时荧光定量 PCR。',
            'en': 'Short amplicons with a narrow Tm range for real-time qPCR.',
        },
    },
    'standard_pcr': {
        'display_name': {'zh': '常规 PCR 扩增', 'en': 'Standard PCR'},
        'description_i18n': {
            'zh': '通用模板扩增，适合常规验证和片段检测。',
            'en': 'General-purpose template amplification for validation and '
                  'fragment checks.',
        },
    },
    'cloning': {
        'display_name': {'zh': '克隆构建扩增', 'en': 'Cloning amplification'},
        'description_i18n': {
            'zh': '较长扩增子与更宽松长度，便于克隆片段获取。',
            'en': 'Longer amplicons and wider size limits for cloning inserts.',
        },
    },
    'sequencing': {
        'display_name': {
            'zh': '测序验证引物',
            'en': 'Sanger validation primers',
        },
        'description_i18n': {
            'zh': '中等长度产物，适合 Sanger 测序验证。',
            'en': 'Medium-length products for Sanger sequencing validation.',
        },
    },
    'vector_screening': {
        'display_name': {
            'zh': '质粒/载体鉴定',
            'en': 'Plasmid/vector screening',
        },
        'description_i18n': {
            'zh': '用于菌落 PCR、载体插入片段鉴定和构建确认。',
            'en': 'For colony PCR, vector insert screening, and construct '
                  'confirmation.',
        },
    },
    'cds_full': {
        'display_name': {
            'zh': 'CDS 全长扩增',
            'en': 'Full-length CDS amplification',
        },
        'description_i18n': {
            'zh': '识别开放阅读框后设计覆盖完整 CDS 的扩增引物。',
            'en': 'Design primers covering the full CDS after ORF detection.',
        },
    },
    'cds_internal': {
        'display_name': {
            'zh': 'CDS 内部鉴定',
            'en': 'Internal CDS validation',
        },
        'description_i18n': {
            'zh': '在 CDS 内部选择检测片段，适合表达验证和片段鉴定。',
            'en': 'Select an internal CDS fragment for expression or fragment '
                  'validation.',
        },
    },
    'cds_start_stop': {
        'display_name': {
            'zh': 'CDS 起止密码子验证',
            'en': 'CDS start/stop validation',
        },
        'description_i18n': {
            'zh': '围绕起始或终止密码子设计验证片段。',
            'en': 'Design validation products around start or stop codons.',
        },
    },
}

for _preset_id, _preset_i18n in _PRESET_I18N.items():
    DESIGN_PRESETS[_preset_id].update(_preset_i18n)

STOP_CODONS = {'TAA', 'TAG', 'TGA'}
GENETIC_CODE = {
    'TTT': 'F', 'TTC': 'F', 'TTA': 'L', 'TTG': 'L',
    'TCT': 'S', 'TCC': 'S', 'TCA': 'S', 'TCG': 'S',
    'TAT': 'Y', 'TAC': 'Y', 'TAA': '*', 'TAG': '*',
    'TGT': 'C', 'TGC': 'C', 'TGA': '*', 'TGG': 'W',
    'CTT': 'L', 'CTC': 'L', 'CTA': 'L', 'CTG': 'L',
    'CCT': 'P', 'CCC': 'P', 'CCA': 'P', 'CCG': 'P',
    'CAT': 'H', 'CAC': 'H', 'CAA': 'Q', 'CAG': 'Q',
    'CGT': 'R', 'CGC': 'R', 'CGA': 'R', 'CGG': 'R',
    'ATT': 'I', 'ATC': 'I', 'ATA': 'I', 'ATG': 'M',
    'ACT': 'T', 'ACC': 'T', 'ACA': 'T', 'ACG': 'T',
    'AAT': 'N', 'AAC': 'N', 'AAA': 'K', 'AAG': 'K',
    'AGT': 'S', 'AGC': 'S', 'AGA': 'R', 'AGG': 'R',
    'GTT': 'V', 'GTC': 'V', 'GTA': 'V', 'GTG': 'V',
    'GCT': 'A', 'GCC': 'A', 'GCA': 'A', 'GCG': 'A',
    'GAT': 'D', 'GAC': 'D', 'GAA': 'E', 'GAG': 'E',
    'GGT': 'G', 'GGC': 'G', 'GGA': 'G', 'GGG': 'G',
}


def clean_sequence(sequence: str) -> str:
    '''Normalize FASTA/plain DNA input into an uppercase sequence string.'''
    lines = []
    for line in str(sequence).splitlines():
        if line.lstrip().startswith('>'):
            continue
        lines.append(line)
    return ''.join(''.join(lines).split()).upper()


def clean_sequence_strict(sequence: str) -> Tuple[str, List[str]]:
    '''Return a Primer3-safe sequence plus sorted removed invalid characters.'''
    cleaned = clean_sequence(sequence)
    removed = sorted(set(cleaned) - VALID_BASES)
    primer3_sequence = ''.join(base for base in cleaned if base in VALID_BASES)
    return primer3_sequence, removed


def parse_sequence_file(data: bytes, filename: str) -> List[Dict[str, str]]:
    '''Parse FASTA, FASTQ, or plain sequence bytes into sequence records.'''
    text = data.decode('utf-8-sig')
    lower_name = filename.lower()
    stripped = text.lstrip()
    if lower_name.endswith(('.fastq', '.fq')) or stripped.startswith('@'):
        return _parse_fastq(text)
    fasta_ext = lower_name.endswith(('.fasta', '.fa', '.fna'))
    if fasta_ext or stripped.startswith('>'):
        return _parse_fasta(text)
    sequence = clean_sequence(text)
    if not sequence:
        raise ValueError('Sequence file is empty')
    return [{
        'id': filename.rsplit('.', 1)[0] or 'sequence',
        'sequence': sequence,
    }]


def sequence_metrics(sequence: str, window_size: int = 60) -> Dict[str, Any]:
    '''Return simple metrics for a normalized DNA sequence.'''
    cleaned = clean_sequence(sequence)
    primer3_sequence, removed = clean_sequence_strict(sequence)
    length = len(cleaned)
    gc_count = cleaned.count('G') + cleaned.count('C')
    n_count = cleaned.count('N')
    invalid = sorted(set(cleaned) - VALID_BASES)

    if window_size < 1:
        raise ValueError('window_size must be at least 1')

    windows = []
    if cleaned:
        for start in range(0, length, window_size):
            window = cleaned[start:start + window_size]
            window_gc = window.count('G') + window.count('C')
            windows.append({
                'start': start,
                'end': start + len(window),
                'gc_percent': _percent(window_gc, len(window)),
            })

    return {
        'sequence': cleaned,
        'length': length,
        'gc_count': gc_count,
        'gc_percent': _percent(gc_count, length),
        'n_count': n_count,
        'invalid_count': sum(1 for base in cleaned if base not in VALID_BASES),
        'invalid_characters': invalid,
        'primer3_sequence': primer3_sequence,
        'primer3_length': len(primer3_sequence),
        'removed_invalid_characters': removed,
        'windows': windows,
    }


def primer_results_to_rows(
        result: Dict[str, Any],
        row_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    '''Convert Primer3 result dictionaries into UI/table rows.'''
    pair_count = int(result.get('PRIMER_PAIR_NUM_RETURNED', 0) or 0)
    rows = []
    for index in range(pair_count):
        left = _location(result.get(f'PRIMER_LEFT_{index}'))
        right = _location(result.get(f'PRIMER_RIGHT_{index}'))
        left_sequence = result.get(f'PRIMER_LEFT_{index}_SEQUENCE')
        right_sequence = result.get(f'PRIMER_RIGHT_{index}_SEQUENCE')
        left_tm = result.get(f'PRIMER_LEFT_{index}_TM')
        right_tm = result.get(f'PRIMER_RIGHT_{index}_TM')
        rows.append({
            'row_id': row_id,
            'pair_index': index,
            'left_sequence': left_sequence,
            'right_sequence': right_sequence,
            'left_start': left[0],
            'left_length': left[1],
            'right_start': right[0],
            'right_length': right[1],
            'left_tm': left_tm,
            'right_tm': right_tm,
            'product_size': result.get(f'PRIMER_PAIR_{index}_PRODUCT_SIZE'),
            'penalty': result.get(f'PRIMER_PAIR_{index}_PENALTY'),
            'left_self_any': result.get(f'PRIMER_LEFT_{index}_SELF_ANY_TH'),
            'left_self_end': result.get(f'PRIMER_LEFT_{index}_SELF_END_TH'),
            'right_self_any': result.get(f'PRIMER_RIGHT_{index}_SELF_ANY_TH'),
            'right_self_end': result.get(f'PRIMER_RIGHT_{index}_SELF_END_TH'),
            'left_gc_percent': result.get(f'PRIMER_LEFT_{index}_GC_PERCENT'),
            'right_gc_percent': result.get(f'PRIMER_RIGHT_{index}_GC_PERCENT'),
            'pair_compl_any': result.get(f'PRIMER_PAIR_{index}_COMPL_ANY_TH'),
            'pair_compl_end': result.get(f'PRIMER_PAIR_{index}_COMPL_END_TH'),
            'quality': _quality_label(
                result.get(f'PRIMER_PAIR_{index}_PENALTY'),
            ),
            'quality_score': _quality_score(
                result.get(f'PRIMER_PAIR_{index}_PENALTY'),
            ),
            'thermo_report': primer_pair_thermo_report(
                left_sequence,
                right_sequence,
                left_tm,
                right_tm,
            ),
        })
    return rows


def primer_thermo_report(sequence: str) -> Dict[str, Any]:
    '''Return Tm, hairpin, and self-dimer quality for one primer.'''
    cleaned = clean_sequence(sequence)
    hairpin = thermo_result_to_dict(primer3.calc_hairpin(cleaned))
    homodimer = thermo_result_to_dict(primer3.calc_homodimer(cleaned))
    warnings = []
    for label, item in (('hairpin', hairpin), ('homodimer', homodimer)):
        if item['risk'] == '高风险':
            warnings.append(
                f'{label} ΔG {item["dg_kcal_per_mol"]:.2f} kcal/mol，'
                '低于 -6 kcal/mol。',
            )
    return {
        'sequence': cleaned,
        'tm': primer3.calc_tm(cleaned),
        'hairpin': hairpin,
        'homodimer': homodimer,
        'risk_level': _combined_risk([hairpin['risk'], homodimer['risk']]),
        'warnings': warnings,
    }


def primer_pair_thermo_report(
        left_sequence: Any,
        right_sequence: Any,
        left_tm: Any = None,
        right_tm: Any = None,
) -> Dict[str, Any]:
    '''Return thermodynamic risk details for a primer pair.'''
    thresholds = dict(THERMO_THRESHOLDS)
    if not left_sequence or not right_sequence:
        return {
            'score': 0.0,
            'risk_level': '未知',
            'tm': _tm_report(left_tm, right_tm),
            'left': None,
            'right': None,
            'heterodimer': None,
            'warnings': ['缺少引物序列，无法计算热力学质量报告。'],
            'thresholds': thresholds,
        }

    left = _primer_pair_side_report(str(left_sequence))
    right = _primer_pair_side_report(str(right_sequence))
    heterodimer = thermo_result_to_dict(
        primer3.calc_heterodimer(str(left_sequence), str(right_sequence)),
    )
    tm = _tm_report(left_tm, right_tm)
    score, risk_level = _thermo_score_and_risk(left, right, heterodimer, tm)
    warnings = _thermo_warnings(left, right, heterodimer, tm)
    return {
        'score': score,
        'risk_level': risk_level,
        'tm': tm,
        'left': left,
        'right': right,
        'heterodimer': heterodimer,
        'warnings': warnings,
        'thresholds': thresholds,
    }


def local_specificity_report(
        sequence: str,
        pairs: List[Dict[str, Any]],
) -> Dict[str, Any]:
    '''Check exact primer binding occurrences within the submitted template.'''
    template, removed = clean_sequence_strict(sequence)
    if not template:
        raise ValueError('Sequence is empty')

    reports = []
    for index, pair in enumerate(pairs):
        left, _left_removed = clean_sequence_strict(
            str(pair.get('left_sequence') or ''),
        )
        right, _right_removed = clean_sequence_strict(
            str(pair.get('right_sequence') or ''),
        )
        left_positions = _find_all_occurrences(template, left) if left else []
        right_binding = reverse_complement(right) if right else ''
        right_positions = (
            _find_all_occurrences(template, right_binding)
            if right_binding else []
        )
        products = _specificity_products(
            left_positions,
            right_positions,
            len(right_binding),
        )
        warnings = _specificity_warnings(
            left,
            right,
            left_positions,
            right_positions,
            products,
        )
        status = 'pass' if not warnings else 'warning'
        reports.append({
            'pair_index': int(pair.get('pair_index', index) or index),
            'left_sequence': left,
            'right_sequence': right,
            'right_binding_sequence': right_binding,
            'left_match_count': len(left_positions),
            'right_match_count': len(right_positions),
            'left_positions': left_positions,
            'right_positions': right_positions,
            'product_count': len(products),
            'products': products,
            'expected_product_size': pair.get('product_size'),
            'status': status,
            'warnings': warnings,
        })

    pass_count = sum(1 for report in reports if report['status'] == 'pass')
    return {
        'status': 'ok',
        'template_length': len(template),
        'primer3_sequence': template,
        'removed_invalid_characters': removed,
        'pair_count': len(reports),
        'pass_count': pass_count,
        'warning_count': len(reports) - pass_count,
        'reports': reports,
    }


def parse_annotation_file(data: bytes, filename: str) -> List[Dict[str, Any]]:
    '''Parse GFF/GTF/BED-style annotations into 0-based intervals.'''
    text = data.decode('utf-8-sig')
    lower_name = filename.lower()
    features = []
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        parts = line.split('\t')
        try:
            if lower_name.endswith(('.bed', '.bed6', '.bed12')):
                feature = _parse_bed_feature(parts, line_number)
            elif len(parts) >= 9:
                feature = _parse_gff_feature(parts, line_number)
            elif len(parts) >= 3:
                feature = _parse_bed_feature(parts, line_number)
            else:
                continue
        except ValueError:
            continue
        features.append(feature)
    return features


def genome_specificity_report(
        genome_records: List[Dict[str, str]],
        pairs: List[Dict[str, Any]],
        annotations: Optional[List[Dict[str, Any]]] = None,
        te_annotations: Optional[List[Dict[str, Any]]] = None,
        left_allowed_region: str = '',
        right_allowed_region: str = '',
        avoid_cds: bool = False,
        mask_te: bool = True,
        require_unique: bool = True,
) -> Dict[str, Any]:
    '''Check primer binding sites against a reference genome and annotations.'''
    records = _normalise_reference_records(genome_records)
    if not records:
        raise ValueError('Reference genome is empty')
    if not pairs:
        raise ValueError('No primer pairs were provided')

    annotations = annotations or []
    te_annotations = te_annotations or []
    annotation_index = _features_by_seqid(annotations)
    te_index = _features_by_seqid(te_annotations)
    left_allowed = _parse_allowed_region(left_allowed_region)
    right_allowed = _parse_allowed_region(right_allowed_region)

    reports = []
    for index, pair in enumerate(pairs):
        left = clean_sequence(str(pair.get('left_sequence') or ''))
        right = clean_sequence(str(pair.get('right_sequence') or ''))
        left_forward = _find_primer_sites(records, left, '+') if left else []
        left_reverse = (
            _find_primer_sites(records, reverse_complement(left), '-')
            if left else []
        )
        right_forward = _find_primer_sites(records, right, '+') if right else []
        right_reverse = (
            _find_primer_sites(records, reverse_complement(right), '-')
            if right else []
        )
        left_sites = left_forward + left_reverse
        right_sites = right_forward + right_reverse
        products = _genome_products(left_forward, right_reverse)
        warnings = _genome_specificity_warnings(
            left,
            right,
            left_sites,
            right_sites,
            products,
            annotation_index,
            te_index,
            left_allowed,
            right_allowed,
            avoid_cds,
            mask_te,
            require_unique,
        )
        reports.append({
            'pair_index': int(pair.get('pair_index', index) or index),
            'left_sequence': left,
            'right_sequence': right,
            'left_site_count': len(left_sites),
            'right_site_count': len(right_sites),
            'oriented_product_count': len(products),
            'product_count': len(products),
            'left_sites': left_sites[:30],
            'right_sites': right_sites[:30],
            'products': products[:30],
            'status': 'pass' if not warnings else 'warning',
            'warnings': warnings,
        })

    pass_count = sum(1 for report in reports if report['status'] == 'pass')
    return {
        'status': 'ok',
        'reference_count': len(records),
        'reference_length': sum(len(record['sequence']) for record in records),
        'annotation_count': len(annotations),
        'te_annotation_count': len(te_annotations),
        'pair_count': len(reports),
        'pass_count': pass_count,
        'warning_count': len(reports) - pass_count,
        'settings': {
            'left_allowed_region': left_allowed_region,
            'right_allowed_region': right_allowed_region,
            'avoid_cds': avoid_cds,
            'mask_te': mask_te,
            'require_unique': require_unique,
        },
        'reports': reports,
    }


def genome_specificity_report_from_fasta_stream(
        stream: Any,
        pairs: List[Dict[str, Any]],
        annotations: Optional[List[Dict[str, Any]]] = None,
        te_annotations: Optional[List[Dict[str, Any]]] = None,
        left_allowed_region: str = '',
        right_allowed_region: str = '',
        avoid_cds: bool = False,
        mask_te: bool = True,
        require_unique: bool = True,
        site_limit: int = 500,
        window_size: int = 1048576,
) -> Dict[str, Any]:
    '''Stream a FASTA reference genome and check exact primer binding sites.'''
    pair_states = _stream_pair_states(pairs)
    if not pair_states:
        raise ValueError('No primer pairs were provided')
    site_limit = max(1, int(site_limit or 500))
    window_size = max(1, int(window_size or 1048576))

    max_query_length = max(
        [1] + [
            len(query)
            for state in pair_states
            for query, _store_key, _count_key, _strand in state['queries']
            if query
        ],
    )
    annotations = annotations or []
    te_annotations = te_annotations or []
    annotation_index = _features_by_seqid(annotations)
    te_index = _features_by_seqid(te_annotations)
    left_allowed = _parse_allowed_region(left_allowed_region)
    right_allowed = _parse_allowed_region(right_allowed_region)

    reference_count = 0
    reference_length = 0
    current_record: Optional[int] = None
    record_length = 0
    tail = ''

    for record_index, seqid, chunk in _iter_fasta_windows(
            stream,
            window_size=window_size,
    ):
        if current_record != record_index:
            current_record = record_index
            reference_count += 1
            record_length = 0
            tail = ''
            _reset_stream_pair_record(pair_states)
        tail = _scan_reference_chunk(
            seqid,
            chunk,
            record_length,
            tail,
            pair_states,
            max_query_length,
            site_limit,
            annotation_index,
            te_index,
            left_allowed,
            right_allowed,
            avoid_cds,
            mask_te,
        )
        record_length += len(chunk)
        reference_length += len(chunk)

    if reference_count == 0 or reference_length == 0:
        raise ValueError('Reference genome is empty')

    reports = []
    for state in pair_states:
        left_sites = state['left_forward'] + state['left_reverse']
        right_sites = state['right_forward'] + state['right_reverse']
        products = state['products']
        warnings = _genome_specificity_warnings_with_counts(
            state['left'],
            state['right'],
            left_sites,
            right_sites,
            products,
            annotation_index,
            te_index,
            left_allowed,
            right_allowed,
            avoid_cds,
            mask_te,
            require_unique,
            state['left_site_count'],
            state['right_site_count'],
            state['product_count'],
            state['left_region_outside_count'],
            state['right_region_outside_count'],
            state['cds_overlap_count'],
            state['te_overlap_count'],
        )
        reports.append({
            'pair_index': state['pair_index'],
            'left_sequence': state['left'],
            'right_sequence': state['right'],
            'left_site_count': state['left_site_count'],
            'right_site_count': state['right_site_count'],
            'oriented_product_count': state['product_count'],
            'product_count': state['product_count'],
            'left_sites': left_sites[:30],
            'right_sites': right_sites[:30],
            'products': products[:30],
            'stored_site_limit': site_limit,
            'left_sites_truncated': state['left_site_count'] > len(left_sites),
            'right_sites_truncated': state['right_site_count'] > len(right_sites),
            'products_truncated': state['product_count'] > len(products),
            'left_region_outside_count': state['left_region_outside_count'],
            'right_region_outside_count': state['right_region_outside_count'],
            'cds_overlap_count': state['cds_overlap_count'],
            'te_overlap_count': state['te_overlap_count'],
            'status': 'pass' if not warnings else 'warning',
            'warnings': warnings,
        })

    pass_count = sum(1 for report in reports if report['status'] == 'pass')
    return {
        'status': 'ok',
        'streaming': True,
        'reference_count': reference_count,
        'reference_length': reference_length,
        'annotation_count': len(annotations),
        'te_annotation_count': len(te_annotations),
        'pair_count': len(reports),
        'pass_count': pass_count,
        'warning_count': len(reports) - pass_count,
        'settings': {
            'left_allowed_region': left_allowed_region,
            'right_allowed_region': right_allowed_region,
            'avoid_cds': avoid_cds,
            'mask_te': mask_te,
            'require_unique': require_unique,
            'site_limit': site_limit,
            'window_size': window_size,
        },
        'reports': reports,
    }


def thermo_result_to_dict(result: Any) -> Dict[str, Any]:
    '''Convert a Primer3 ThermoResult into JSON-ready risk fields.'''
    dg = getattr(result, 'dg', None)
    dg_kcal = _dg_kcal_per_mol(dg)
    return {
        'structure_found': bool(getattr(result, 'structure_found', False)),
        'tm': getattr(result, 'tm', None),
        'dg': dg,
        'dg_kcal_per_mol': dg_kcal,
        'dh': getattr(result, 'dh', None),
        'ds': getattr(result, 'ds', None),
        'risk': _dg_risk(dg_kcal),
    }


def reverse_complement(sequence: str) -> str:
    '''Return the reverse complement for DNA/IUPAC sequence text.'''
    complement = str.maketrans({
        'A': 'T', 'T': 'A', 'G': 'C', 'C': 'G', 'N': 'N',
        'R': 'Y', 'Y': 'R', 'S': 'S', 'W': 'W', 'K': 'M', 'M': 'K',
        'B': 'V', 'V': 'B', 'D': 'H', 'H': 'D',
        'a': 't', 't': 'a', 'g': 'c', 'c': 'g', 'n': 'n',
        'r': 'y', 'y': 'r', 's': 's', 'w': 'w', 'k': 'm', 'm': 'k',
        'b': 'v', 'v': 'b', 'd': 'h', 'h': 'd',
    })
    return clean_sequence(sequence).translate(complement)[::-1].upper()


def subsequence(sequence: str, start: int, end: int) -> str:
    '''Return a 0-based, half-open subsequence from cleaned sequence input.'''
    cleaned = clean_sequence(sequence)
    if start < 0 or end < start or end > len(cleaned):
        raise ValueError('Invalid subsequence range')
    return cleaned[start:end]


def translate_cds(sequence: str) -> str:
    '''Translate a CDS nucleotide sequence with the standard genetic code.'''
    cleaned = clean_sequence(sequence)
    amino_acids = []
    for index in range(0, len(cleaned) - 2, 3):
        codon = cleaned[index:index + 3]
        amino_acids.append(GENETIC_CODE.get(codon, 'X'))
    return ''.join(amino_acids)


def find_orf_candidates(
        sequence: str,
        min_orf_length: int = 150,
) -> List[Dict[str, Any]]:
    '''Find complete forward-strand ORFs from ATG to stop codons.'''
    cleaned = clean_sequence(sequence)
    candidates: List[Dict[str, Any]] = []
    for frame in range(3):
        index = frame
        while index <= len(cleaned) - 3:
            codon = cleaned[index:index + 3]
            if codon != 'ATG':
                index += 3
                continue
            stop_index = _find_stop_codon(cleaned, index + 3)
            if stop_index is None:
                # No stop ahead means no later ATG in this frame can find one
                # either. Rescanning to the end from every remaining ATG is what
                # made this quadratic: a stop-free tail measured 4.0x per
                # doubling. The scan regions are disjoint when stops exist, so
                # the terminating case is the only one that needs this.
                break
            end = stop_index + 3
            length = end - index
            if length >= min_orf_length:
                cds = cleaned[index:end]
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
                    'protein_sequence': translate_cds(cds),
                })
            index = stop_index + 3
    candidates.sort(
        key=lambda item: (-int(str(item['length'])), int(str(item['start']))),
    )
    for index, candidate in enumerate(candidates, start=1):
        candidate['id'] = f'ORF{index}'
    return candidates


def design_cds_targets(
        sequence: str,
        orf: Dict[str, Any],
        mode: str = 'full_cds',
        flank: int = 0,
) -> Dict[str, Any]:
    '''Build Primer3 arguments for a selected CDS design mode.'''
    cleaned = clean_sequence(sequence)
    start = int(orf['start'])
    end = int(orf['end'])
    if start < 0 or end <= start or end > len(cleaned):
        raise ValueError('Invalid ORF coordinates')

    seq_args: Dict[str, Any]
    if mode == 'full_cds':
        included_start = max(0, start - max(0, flank))
        included_end = min(len(cleaned), end + max(0, flank))
        preset_id = 'cds_full'
        seq_args = {
            'SEQUENCE_INCLUDED_REGION': [
                included_start,
                included_end - included_start,
            ],
        }
    elif mode == 'internal':
        preset_id = 'cds_internal'
        target_length = min(180, max(60, end - start))
        target_start = start + max(0, (end - start - target_length) // 2)
        seq_args = {
            'SEQUENCE_TARGET': [
                target_start,
                target_length,
            ],
        }
    elif mode == 'start_region':
        preset_id = 'cds_start_stop'
        target_length = min(120, end - start)
        seq_args = {'SEQUENCE_TARGET': [start, target_length]}
    elif mode == 'stop_region':
        preset_id = 'cds_start_stop'
        target_length = min(120, end - start)
        seq_args = {
            'SEQUENCE_TARGET': [
                max(start, end - target_length),
                target_length,
            ],
        }
    else:
        raise ValueError('Unsupported CDS design mode')

    return {
        'mode': mode,
        'preset_id': preset_id,
        'seq_args': seq_args,
        'global_args': dict(
            cast(Mapping[str, Any], DESIGN_PRESETS[preset_id]['global_args']),
        ),
        'orf': orf,
    }


def read_sequence_table(data: bytes, filename: str) -> pd.DataFrame:
    '''Read a CSV, TSV, or XLSX sequence table from uploaded bytes.'''
    lower_name = filename.lower()
    if lower_name.endswith('.csv'):
        return pd.read_csv(io.BytesIO(data))
    if lower_name.endswith(('.tsv', '.tab')):
        return pd.read_csv(io.BytesIO(data), sep='\t')
    if lower_name.endswith(('.xlsx', '.xlsm')):
        return pd.read_excel(io.BytesIO(data))
    raise ValueError('Unsupported table format; use CSV, TSV, or XLSX')


def write_table(
        table: pd.DataFrame,
        output_format: str,
        filename: str = 'primer3-results',
) -> Tuple[bytes, str, str]:
    '''Serialize a table to CSV, TSV, or XLSX bytes.'''
    fmt = output_format.lower()
    base = filename.rsplit('.', 1)[0]
    if fmt == 'csv':
        return (
            table.to_csv(index=False).encode('utf-8'),
            'text/csv',
            f'{base}.csv',
        )
    if fmt == 'tsv':
        return (
            table.to_csv(index=False, sep='\t').encode('utf-8'),
            'text/tab-separated-values',
            f'{base}.tsv',
        )
    if fmt == 'xlsx':
        buffer = io.BytesIO()
        table.to_excel(buffer, index=False)
        return (
            buffer.getvalue(),
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            f'{base}.xlsx',
        )
    raise ValueError('Unsupported export format; use csv, tsv, or xlsx')


def batch_design_primers(
        table: pd.DataFrame,
        sequence_column: str,
        id_column: Optional[str] = None,
        included_region_column: Optional[str] = None,
        product_size_range_column: Optional[str] = None,
        global_args: Optional[Dict[str, Any]] = None,
        design_func: Optional[
            Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]
        ] = None,
) -> Dict[str, Any]:
    '''Run primer design for each table row and isolate row-level errors.'''
    if sequence_column not in table.columns:
        raise ValueError(f'Missing sequence column: {sequence_column}')
    if id_column and id_column not in table.columns:
        raise ValueError(f'Missing ID column: {id_column}')
    if included_region_column and included_region_column not in table.columns:
        raise ValueError(
            f'Missing included region column: {included_region_column}',
        )
    if (
            product_size_range_column
            and product_size_range_column not in table.columns
    ):
        raise ValueError(
            f'Missing product size range column: {product_size_range_column}',
        )

    design = design_func or primer3.design_primers
    default_global_args = dict(DEFAULT_GLOBAL_ARGS)
    default_global_args.update(global_args or {})

    rows = []
    for row_index, row in table.iterrows():
        row_id = _row_value(row, id_column, str(row_index))
        original_sequence = ''
        sequence = ''
        removed_invalid: List[str] = []
        try:
            original_sequence = clean_sequence(str(row[sequence_column]))
            sequence, removed_invalid = clean_sequence_strict(
                str(row[sequence_column]),
            )
            if not sequence:
                raise ValueError('Sequence is empty')
            seq_args: Dict[str, Any] = {
                'SEQUENCE_ID': row_id,
                'SEQUENCE_TEMPLATE': sequence,
            }
            if included_region_column:
                value = _row_value(row, included_region_column)
                if value:
                    seq_args['SEQUENCE_INCLUDED_REGION'] = _parse_region(value)

            row_global_args = dict(default_global_args)
            if product_size_range_column:
                value = _row_value(row, product_size_range_column)
                if value:
                    row_global_args['PRIMER_PRODUCT_SIZE_RANGE'] = (
                        _parse_product_size_range(value)
                    )

            result = design(seq_args, row_global_args)
            rows.append({
                'row_id': row_id,
                'status': 'ok',
                'original_length': len(original_sequence),
                'cleaned_length': len(sequence),
                'removed_invalid_count': max(
                    0,
                    len(original_sequence) - len(sequence),
                ),
                'removed_invalid_characters': removed_invalid,
                'pairs': primer_results_to_rows(result, row_id=row_id),
                'raw': result,
            })
        except Exception as exc:
            rows.append({
                'row_id': row_id,
                'status': 'error',
                'error': str(exc),
                'original_length': len(original_sequence),
                'cleaned_length': len(sequence),
                'removed_invalid_count': max(
                    0,
                    len(original_sequence) - len(sequence),
                ),
                'removed_invalid_characters': removed_invalid,
                'pairs': [],
            })

    successful = sum(1 for row in rows if row['status'] == 'ok')
    return {
        'total_rows': len(rows),
        'successful_rows': successful,
        'failed_rows': len(rows) - successful,
        'columns': list(table.columns),
        'rows': rows,
    }


DEFAULT_GLOBAL_ARGS = {
    'PRIMER_NUM_RETURN': 3,
    'PRIMER_PRODUCT_SIZE_RANGE': [[80, 400]],
    'PRIMER_MIN_SIZE': 18,
    'PRIMER_OPT_SIZE': 20,
    'PRIMER_MAX_SIZE': 27,
    'PRIMER_MIN_TM': 56.0,
    'PRIMER_OPT_TM': 60.0,
    'PRIMER_MAX_TM': 64.0,
    'PRIMER_MIN_GC': 30.0,
    'PRIMER_MAX_GC': 70.0,
}


def _percent(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator * 100.0


def _parse_fasta(text: str) -> List[Dict[str, str]]:
    records: List[Dict[str, str]] = []
    current_id = None
    current_lines: List[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith('>'):
            if current_id is not None:
                records.append({
                    'id': current_id,
                    'sequence': clean_sequence('\n'.join(current_lines)),
                })
            current_id = stripped[1:].split()[0] or f'seq{len(records) + 1}'
            current_lines = []
        else:
            current_lines.append(stripped)
    if current_id is not None:
        records.append({
            'id': current_id,
            'sequence': clean_sequence('\n'.join(current_lines)),
        })
    if not records:
        raise ValueError('No FASTA records found')
    return records


def _parse_fastq(text: str) -> List[Dict[str, str]]:
    lines = [line.rstrip('\n\r') for line in text.splitlines() if line.strip()]
    if len(lines) % 4 != 0:
        raise ValueError('FASTQ file must contain complete 4-line records')
    records = []
    for index in range(0, len(lines), 4):
        header, sequence, plus, _quality = lines[index:index + 4]
        if not header.startswith('@') or not plus.startswith('+'):
            raise ValueError('Invalid FASTQ record format')
        records.append({
            'id': header[1:].split()[0] or f'read{index // 4 + 1}',
            'sequence': clean_sequence(sequence),
        })
    if not records:
        raise ValueError('No FASTQ records found')
    return records


def _find_stop_codon(sequence: str, start: int) -> Optional[int]:
    for index in range(start, len(sequence) - 2, 3):
        if sequence[index:index + 3] in STOP_CODONS:
            return index
    return None


def _find_all_occurrences(
        sequence: str,
        needle: str,
        limit: int = 200,
) -> List[int]:
    positions = []
    if not needle:
        return positions
    start = 0
    while len(positions) < limit:
        index = sequence.find(needle, start)
        if index == -1:
            break
        positions.append(index)
        start = index + 1
    return positions


def _specificity_products(
        left_positions: List[int],
        right_positions: List[int],
        right_length: int,
) -> List[Dict[str, int]]:
    products = []
    for left_start in left_positions:
        for right_start in right_positions:
            product_size = right_start + right_length - left_start
            if right_start > left_start and product_size > 0:
                products.append({
                    'left_start': left_start,
                    'right_start': right_start,
                    'product_size': product_size,
                })
    products.sort(key=lambda item: item['product_size'])
    return products[:200]


def _specificity_warnings(
        left: str,
        right: str,
        left_positions: List[int],
        right_positions: List[int],
        products: List[Dict[str, int]],
) -> List[str]:
    warnings = []
    if not left:
        warnings.append('Left primer sequence is empty.')
    if not right:
        warnings.append('Right primer sequence is empty.')
    if left and len(left_positions) == 0:
        warnings.append('Left primer was not found in the template.')
    if right and len(right_positions) == 0:
        warnings.append('Right primer binding site was not found.')
    if len(left_positions) > 1:
        warnings.append('Left primer has multiple exact template matches.')
    if len(right_positions) > 1:
        warnings.append(
            'Right primer binding site has multiple exact template matches.',
        )
    if left_positions and right_positions and not products:
        warnings.append('No forward-orientation amplicon was found.')
    if len(products) > 1:
        warnings.append('Multiple exact-match amplicons are possible.')
    return warnings


def _parse_gff_feature(parts: List[str], line_number: int) -> Dict[str, Any]:
    if len(parts) < 9:
        raise ValueError(f'Invalid GFF/GTF line {line_number}')
    start = int(parts[3]) - 1
    end = int(parts[4])
    if start < 0 or end <= start:
        raise ValueError(f'Invalid feature interval on line {line_number}')
    return {
        'seqid': parts[0],
        'source': parts[1],
        'type': parts[2] or 'feature',
        'start': start,
        'end': end,
        'score': parts[5],
        'strand': parts[6],
        'phase': parts[7],
        'attributes': _parse_feature_attributes(parts[8]),
        'line_number': line_number,
    }


def _parse_bed_feature(parts: List[str], line_number: int) -> Dict[str, Any]:
    if len(parts) < 3:
        raise ValueError(f'Invalid BED line {line_number}')
    start = int(parts[1])
    end = int(parts[2])
    if start < 0 or end <= start:
        raise ValueError(f'Invalid feature interval on line {line_number}')
    name = parts[3] if len(parts) > 3 and parts[3] else 'region'
    return {
        'seqid': parts[0],
        'source': 'BED',
        'type': name,
        'start': start,
        'end': end,
        'score': parts[4] if len(parts) > 4 else '.',
        'strand': parts[5] if len(parts) > 5 else '.',
        'phase': '.',
        'attributes': {'Name': name},
        'line_number': line_number,
    }


def _parse_feature_attributes(text: str) -> Dict[str, str]:
    attributes: Dict[str, str] = {}
    for item in text.strip().strip(';').split(';'):
        item = item.strip()
        if not item:
            continue
        if '=' in item:
            key, value = item.split('=', 1)
        else:
            match = re.match(r'([^\s]+)\s+"?([^"]+)"?', item)
            if not match:
                continue
            key, value = match.group(1), match.group(2)
        attributes[key.strip()] = value.strip().strip('"')
    return attributes


def _normalise_reference_records(
        records: List[Dict[str, str]],
) -> List[Dict[str, str]]:
    normalised = []
    for index, record in enumerate(records, start=1):
        sequence, _removed = clean_sequence_strict(record.get('sequence', ''))
        if not sequence:
            continue
        normalised.append({
            'id': record.get('id') or f'ref{index}',
            'sequence': sequence,
        })
    return normalised


def _features_by_seqid(
        features: List[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    index: Dict[str, List[Dict[str, Any]]] = {}
    for feature in features:
        index.setdefault(str(feature.get('seqid', '')), []).append(feature)
    return index


def _parse_allowed_region(text: str) -> Optional[Dict[str, Any]]:
    value = str(text or '').strip()
    if not value:
        return None
    seqid = None
    coords = value
    if ':' in value:
        seqid, coords = value.split(':', 1)
        seqid = seqid.strip() or None
    if ',' in coords:
        start_text, length_text = coords.split(',', 1)
        start = int(start_text)
        end = start + int(length_text)
    else:
        start_text, end_text = re.split(r'\s*-\s*', coords, maxsplit=1)
        start = max(0, int(start_text) - 1)
        end = int(end_text)
    if end <= start:
        raise ValueError(f'Invalid allowed region: {text}')
    return {'seqid': seqid, 'start': start, 'end': end}


def _find_primer_sites(
        records: List[Dict[str, str]],
        query: str,
        strand: str,
        limit: int = 500,
) -> List[Dict[str, Any]]:
    sites: List[Dict[str, Any]] = []
    if not query:
        return sites
    for record in records:
        for start in _find_all_occurrences(record['sequence'], query, limit):
            sites.append({
                'seqid': record['id'],
                'start': start,
                'end': start + len(query),
                'strand': strand,
            })
            if len(sites) >= limit:
                return sites
    return sites


def _decode_stream_line(raw_line: Any) -> str:
    if isinstance(raw_line, bytes):
        return raw_line.decode('utf-8-sig', errors='ignore')
    return str(raw_line)


def _iter_fasta_windows(
        stream: Any,
        window_size: int = 1048576,
) -> Iterator[Tuple[int, str, str]]:
    '''Yield cleaned FASTA sequence windows without holding full records.

    A small parser is used instead of ``readlines()`` so a 4G genome, or a
    FASTA with one chromosome on a single long line, is still processed in
    bounded memory.  Window boundaries are handled by ``_scan_reference_chunk``
    with a short tail so primer hits spanning two windows are not lost.
    '''
    record_index = 0
    seqid: Optional[str] = None
    header = ''
    in_header = False
    at_line_start = True
    parts: List[str] = []
    length = 0

    def flush() -> Iterator[Tuple[int, str, str]]:
        nonlocal parts, length
        if seqid is not None and length:
            yield record_index, seqid, ''.join(parts)
            parts = []
            length = 0

    while True:
        raw = stream.read(window_size)
        if not raw:
            break
        for char in _decode_stream_line(raw):
            if at_line_start and char == '>':
                yield from flush()
                record_index += 1
                seqid = None
                header = ''
                in_header = True
                at_line_start = False
                continue
            if char in '\r\n':
                if in_header:
                    seqid = header.strip().split()[0] or f'ref{record_index}'
                    in_header = False
                at_line_start = True
                continue
            if in_header:
                header += char
                at_line_start = False
                continue
            base = char.upper()
            if base in VALID_BASES:
                if seqid is None:
                    record_index += 1
                    seqid = f'ref{record_index}'
                parts.append(base)
                length += 1
                if length >= window_size:
                    yield from flush()
            at_line_start = False

    if in_header:
        seqid = header.strip().split()[0] or f'ref{record_index}'
    yield from flush()


def _stream_pair_states(pairs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    states = []
    for index, pair in enumerate(pairs):
        left = clean_sequence(str(pair.get('left_sequence') or ''))
        right = clean_sequence(str(pair.get('right_sequence') or ''))
        queries = []
        if left:
            queries.append((left, 'left_forward', 'left_site_count', '+'))
            queries.append((
                reverse_complement(left),
                'left_reverse',
                'left_site_count',
                '-',
            ))
        if right:
            queries.append((right, 'right_forward', 'right_site_count', '+'))
            queries.append((
                reverse_complement(right),
                'right_reverse',
                'right_site_count',
                '-',
            ))
        states.append({
            'pair_index': int(pair.get('pair_index', index) or index),
            'left': left,
            'right': right,
            'queries': queries,
            'left_forward': [],
            'left_reverse': [],
            'right_forward': [],
            'right_reverse': [],
            'left_site_count': 0,
            'right_site_count': 0,
            'left_forward_seen': 0,
            'product_count': 0,
            'products': [],
            'left_region_outside_count': 0,
            'right_region_outside_count': 0,
            'cds_overlap_count': 0,
            'te_overlap_count': 0,
        })
    return states


def _reset_stream_pair_record(pair_states: List[Dict[str, Any]]) -> None:
    for state in pair_states:
        state['left_forward_seen'] = 0


def _scan_reference_chunk(
        seqid: str,
        chunk: str,
        record_length: int,
        tail: str,
        pair_states: List[Dict[str, Any]],
        max_query_length: int,
        site_limit: int,
        annotation_index: Dict[str, List[Dict[str, Any]]],
        te_index: Dict[str, List[Dict[str, Any]]],
        left_allowed: Optional[Dict[str, Any]],
        right_allowed: Optional[Dict[str, Any]],
        avoid_cds: bool,
        mask_te: bool,
) -> str:
    searchable = tail + chunk
    offset = record_length - len(tail)
    previous_end = record_length
    for state in pair_states:
        events = []
        for query, store_key, count_key, strand in state['queries']:
            start = 0
            while True:
                index = searchable.find(query, start)
                if index == -1:
                    break
                site_start = offset + index
                site_end = site_start + len(query)
                if site_end > previous_end:
                    events.append((
                        site_start,
                        0 if store_key == 'right_reverse' else 1,
                        store_key,
                        count_key,
                        {
                            'seqid': seqid,
                            'start': site_start,
                            'end': site_end,
                            'strand': strand,
                        },
                    ))
                start = index + 1
        for _site_start, _priority, store_key, count_key, site in sorted(
                events,
                key=lambda item: (item[0], item[1], item[2]),
        ):
            _record_stream_site(
                state,
                store_key,
                count_key,
                site,
                site_limit,
                annotation_index,
                te_index,
                left_allowed,
                right_allowed,
                avoid_cds,
                mask_te,
            )
    tail_length = max(0, max_query_length - 1)
    return searchable[-tail_length:] if tail_length else ''


def _record_stream_site(
        state: Dict[str, Any],
        store_key: str,
        count_key: str,
        site: Dict[str, Any],
        site_limit: int,
        annotation_index: Dict[str, List[Dict[str, Any]]],
        te_index: Dict[str, List[Dict[str, Any]]],
        left_allowed: Optional[Dict[str, Any]],
        right_allowed: Optional[Dict[str, Any]],
        avoid_cds: bool,
        mask_te: bool,
) -> None:
    state[count_key] += 1
    if store_key.startswith('left_'):
        if left_allowed and not _site_in_region(site, left_allowed):
            state['left_region_outside_count'] += 1
    elif right_allowed and not _site_in_region(site, right_allowed):
        state['right_region_outside_count'] += 1

    if avoid_cds and _site_overlaps_features(site, annotation_index, {'cds'}):
        state['cds_overlap_count'] += 1
    if mask_te and _site_overlaps_features(site, te_index, None):
        state['te_overlap_count'] += 1

    if store_key == 'right_reverse':
        state['product_count'] += state['left_forward_seen']
        products = state['products']
        if len(products) < site_limit:
            for left in state['left_forward']:
                if left['seqid'] != site['seqid'] or left['start'] >= site['start']:
                    continue
                products.append({
                    'seqid': site['seqid'],
                    'left_start': left['start'],
                    'right_start': site['start'],
                    'start': left['start'],
                    'end': site['end'],
                    'product_size': site['end'] - left['start'],
                })
                if len(products) >= site_limit:
                    break

    sites = state[store_key]
    if len(sites) < site_limit:
        sites.append(site)
    if store_key == 'left_forward':
        state['left_forward_seen'] += 1


def _genome_products(
        left_sites: List[Dict[str, Any]],
        right_sites: List[Dict[str, Any]],
        limit: int = 200,
) -> List[Dict[str, Any]]:
    products = []
    for left in left_sites:
        for right in right_sites:
            if left['seqid'] != right['seqid']:
                continue
            if right['start'] <= left['start']:
                continue
            products.append({
                'seqid': left['seqid'],
                'left_start': left['start'],
                'right_start': right['start'],
                'start': left['start'],
                'end': right['end'],
                'product_size': right['end'] - left['start'],
            })
            if len(products) >= limit:
                return products
    products.sort(key=lambda item: (item['seqid'], item['product_size']))
    return products


def _genome_specificity_warnings(
        left: str,
        right: str,
        left_sites: List[Dict[str, Any]],
        right_sites: List[Dict[str, Any]],
        products: List[Dict[str, Any]],
        annotation_index: Dict[str, List[Dict[str, Any]]],
        te_index: Dict[str, List[Dict[str, Any]]],
        left_allowed: Optional[Dict[str, Any]],
        right_allowed: Optional[Dict[str, Any]],
        avoid_cds: bool,
        mask_te: bool,
        require_unique: bool,
) -> List[str]:
    warnings = []
    if not left:
        warnings.append('Left primer sequence is empty.')
    if not right:
        warnings.append('Right primer sequence is empty.')
    if left and not left_sites:
        warnings.append('Left primer has no reference-genome binding site.')
    if right and not right_sites:
        warnings.append('Right primer has no reference-genome binding site.')
    if require_unique:
        if len(left_sites) != 1:
            warnings.append('Left primer is not unique in the reference.')
        if len(right_sites) != 1:
            warnings.append('Right primer is not unique in the reference.')
        if len(products) != 1:
            warnings.append('Primer pair does not produce one unique locus.')
    _append_region_warnings(warnings, left_sites, left_allowed, 'Left')
    _append_region_warnings(warnings, right_sites, right_allowed, 'Right')
    if avoid_cds:
        _append_feature_warnings(
            warnings,
            left_sites + right_sites,
            annotation_index,
            {'cds'},
            'CDS',
        )
    if mask_te:
        _append_feature_warnings(
            warnings,
            left_sites + right_sites,
            te_index,
            None,
            'TE',
        )
    return warnings


def _genome_specificity_warnings_with_counts(
        left: str,
        right: str,
        left_sites: List[Dict[str, Any]],
        right_sites: List[Dict[str, Any]],
        products: List[Dict[str, Any]],
        annotation_index: Dict[str, List[Dict[str, Any]]],
        te_index: Dict[str, List[Dict[str, Any]]],
        left_allowed: Optional[Dict[str, Any]],
        right_allowed: Optional[Dict[str, Any]],
        avoid_cds: bool,
        mask_te: bool,
        require_unique: bool,
        left_site_count: int,
        right_site_count: int,
        product_count: int,
        left_region_outside_count: int = 0,
        right_region_outside_count: int = 0,
        cds_overlap_count: int = 0,
        te_overlap_count: int = 0,
) -> List[str]:
    warnings = []
    if not left:
        warnings.append('Left primer sequence is empty.')
    if not right:
        warnings.append('Right primer sequence is empty.')
    if left and left_site_count == 0:
        warnings.append('Left primer has no reference-genome binding site.')
    if right and right_site_count == 0:
        warnings.append('Right primer has no reference-genome binding site.')
    if require_unique:
        if left_site_count != 1:
            warnings.append('Left primer is not unique in the reference.')
        if right_site_count != 1:
            warnings.append('Right primer is not unique in the reference.')
        if product_count != 1:
            warnings.append('Primer pair does not produce one unique locus.')
    if left_region_outside_count:
        warnings.append('Left primer has binding site(s) outside region.')
    elif left_allowed:
        _append_region_warnings(warnings, left_sites, left_allowed, 'Left')
    if right_region_outside_count:
        warnings.append('Right primer has binding site(s) outside region.')
    elif right_allowed:
        _append_region_warnings(warnings, right_sites, right_allowed, 'Right')
    if avoid_cds:
        if cds_overlap_count:
            warnings.append('Primer binding site overlaps CDS annotation.')
        else:
            _append_feature_warnings(
                warnings,
                left_sites + right_sites,
                annotation_index,
                {'cds'},
                'CDS',
            )
    if mask_te:
        if te_overlap_count:
            warnings.append('Primer binding site overlaps TE annotation.')
        else:
            _append_feature_warnings(
                warnings,
                left_sites + right_sites,
                te_index,
                None,
                'TE',
            )
    return warnings


def _append_region_warnings(
        warnings: List[str],
        sites: List[Dict[str, Any]],
        allowed: Optional[Dict[str, Any]],
        label: str,
) -> None:
    if not allowed:
        return
    outside = [site for site in sites if not _site_in_region(site, allowed)]
    if outside:
        warnings.append(f'{label} primer has binding site(s) outside region.')


def _site_in_region(site: Dict[str, Any], region: Dict[str, Any]) -> bool:
    seqid = region.get('seqid')
    if seqid and site['seqid'] != seqid:
        return False
    return site['start'] >= region['start'] and site['end'] <= region['end']


def _site_overlaps_features(
        site: Dict[str, Any],
        feature_index: Dict[str, List[Dict[str, Any]]],
        feature_types: Optional[set[str]],
) -> bool:
    for feature in feature_index.get(site['seqid'], []):
        feature_type = str(feature.get('type', '')).lower()
        if feature_types is not None and feature_type not in feature_types:
            continue
        if _intervals_overlap(
                int(site['start']),
                int(site['end']),
                int(feature['start']),
                int(feature['end']),
        ):
            return True
    return False


def _append_feature_warnings(
        warnings: List[str],
        sites: List[Dict[str, Any]],
        feature_index: Dict[str, List[Dict[str, Any]]],
        feature_types: Optional[set[str]],
        label: str,
) -> None:
    if not feature_index:
        return
    overlaps = []
    for site in sites:
        for feature in feature_index.get(site['seqid'], []):
            feature_type = str(feature.get('type', '')).lower()
            if feature_types is not None and feature_type not in feature_types:
                continue
            if _intervals_overlap(
                    int(site['start']),
                    int(site['end']),
                    int(feature['start']),
                    int(feature['end']),
            ):
                overlaps.append((site, feature))
                break
    if overlaps:
        warnings.append(f'Primer binding overlaps {label} annotation.')


def _intervals_overlap(
        start_a: int,
        end_a: int,
        start_b: int,
        end_b: int,
) -> bool:
    return start_a < end_b and start_b < end_a


def _location(value: Any) -> Tuple[Any, Any]:
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return value[0], value[1]
    return None, None


def _quality_score(penalty: Any) -> float:
    try:
        return max(0.0, round(100.0 - float(penalty), 3))
    except (TypeError, ValueError):
        return 0.0


def _quality_label(penalty: Any) -> str:
    score = _quality_score(penalty)
    if score >= 95.0:
        return '优秀'
    if score >= 85.0:
        return '可用'
    return '风险'


def _primer_pair_side_report(sequence: str) -> Dict[str, Any]:
    return {
        'hairpin': thermo_result_to_dict(primer3.calc_hairpin(sequence)),
        'homodimer': thermo_result_to_dict(primer3.calc_homodimer(sequence)),
    }


def _tm_report(left_tm: Any, right_tm: Any) -> Dict[str, Any]:
    left = _optional_float(left_tm)
    right = _optional_float(right_tm)
    difference = None
    risk = '未知'
    if left is not None and right is not None:
        difference = round(abs(left - right), 3)
        risk = '低风险'
        if difference > THERMO_THRESHOLDS['max_tm_difference_c']:
            risk = '中风险'
        if difference > THERMO_THRESHOLDS['max_tm_difference_c'] + 3.0:
            risk = '高风险'
    return {
        'left': left,
        'right': right,
        'difference': difference,
        'risk': risk,
    }


def _thermo_score_and_risk(
        left: Dict[str, Any],
        right: Dict[str, Any],
        heterodimer: Dict[str, Any],
        tm: Dict[str, Any],
) -> Tuple[float, str]:
    risks = [
        left['hairpin']['risk'],
        left['homodimer']['risk'],
        right['hairpin']['risk'],
        right['homodimer']['risk'],
        heterodimer['risk'],
        tm['risk'],
    ]
    score = 100.0
    for risk in risks:
        if risk == '高风险':
            score -= 18.333333333
        elif risk == '中风险':
            score -= 8.0
    score = max(0.0, round(score, 3))
    return score, _combined_risk(risks)


def _thermo_warnings(
        left: Dict[str, Any],
        right: Dict[str, Any],
        heterodimer: Dict[str, Any],
        tm: Dict[str, Any],
) -> List[str]:
    warnings = []
    checks = [
        ('Left hairpin', left['hairpin']),
        ('Left homodimer', left['homodimer']),
        ('Right hairpin', right['hairpin']),
        ('Right homodimer', right['homodimer']),
        ('Heterodimer', heterodimer),
    ]
    for label, item in checks:
        if item['risk'] == '高风险':
            warnings.append(
                f'{label} ΔG {item["dg_kcal_per_mol"]:.2f} kcal/mol，'
                '低于 -6 kcal/mol。',
            )
        elif item['risk'] == '中风险':
            warnings.append(
                f'{label} ΔG {item["dg_kcal_per_mol"]:.2f} kcal/mol，'
                '建议关注。',
            )
    if tm['risk'] != '低风险' and tm['difference'] is not None:
        warnings.append(f'左右引物 Tm 差 {tm["difference"]:.2f}°C，建议不超过 2°C。')
    return warnings


def _combined_risk(risks: Iterable[str]) -> str:
    items = list(risks)
    if '高风险' in items:
        return '高风险'
    if '中风险' in items:
        return '中风险'
    if items and all(item == '低风险' for item in items):
        return '低风险'
    return '未知'


def _dg_risk(dg_kcal: Optional[float]) -> str:
    if dg_kcal is None:
        return '未知'
    if dg_kcal < THERMO_THRESHOLDS['fail_dg_kcal_per_mol']:
        return '高风险'
    if dg_kcal < THERMO_THRESHOLDS['warning_dg_kcal_per_mol']:
        return '中风险'
    return '低风险'


def _dg_kcal_per_mol(dg: Any) -> Optional[float]:
    value = _optional_float(dg)
    if value is None:
        return None
    return round(value / 1000.0, 3)


def _optional_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _row_value(
        row: pd.Series,
        column: Optional[str],
        default: Optional[str] = None,
) -> Optional[str]:
    if column is None:
        return default
    value = row[column]
    if value is None or pd.isna(value) is True:
        return default
    return str(value)


def _parse_region(value: Any) -> List[int]:
    parsed = _parse_json_or_text(value)
    if isinstance(parsed, (list, tuple)) and len(parsed) == 2:
        return [int(parsed[0]), int(parsed[1])]
    raise ValueError('Region must be [start, length]')


def _parse_product_size_range(value: Any) -> List[List[int]]:
    parsed = _parse_json_or_text(value)
    if _is_int_pair(parsed):
        return [[int(parsed[0]), int(parsed[1])]]
    if isinstance(parsed, Iterable) and not isinstance(parsed, (str, bytes)):
        ranges = []
        for item in parsed:
            if not _is_int_pair(item):
                raise ValueError('Product size ranges must contain int pairs')
            ranges.append([int(item[0]), int(item[1])])
        if ranges:
            return ranges
    raise ValueError('Product size range must be [[min, max], ...]')


def _parse_json_or_text(value: Any) -> Any:
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        if stripped[0] in '[{':
            return json.loads(stripped)
        if '-' in stripped:
            return [int(part.strip()) for part in stripped.split('-', 1)]
        if ',' in stripped:
            return [int(part.strip()) for part in stripped.split(',', 1)]
    return value


def _is_int_pair(value: Any) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 2
