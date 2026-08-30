from primer3.web.genome.promoter import compute_promoter_region


def test_promoter_region_reports_actual_clamped_upstream_and_truncation():
    region = compute_promoter_region("chr1", 5, 20, "+", upstream=2000, downstream=200, seq_length=100)
    assert region.start == 1
    assert region.end == 100
    assert region.actual_upstream == 4
    assert region.actual_downstream == 96
    assert region.upstream_bp == region.actual_upstream
    assert region.downstream_bp == region.actual_downstream
    assert region.truncated is True


def test_reverse_promoter_uses_actual_downstream_after_clamp():
    region = compute_promoter_region("chr1", 80, 95, "-", upstream=200, downstream=50, seq_length=100)
    assert region.start == 46
    assert region.end == 100
    assert region.actual_upstream == 5
    assert region.actual_downstream == 50
    assert region.truncated is True
