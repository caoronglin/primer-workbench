from primer3.web.services.genome_service import _select_promoter_feature


def feature(feature_id, feature_type, start, end, **attributes):
    return {
        "feature_id": feature_id, "type": feature_type, "seqid": "chr1",
        "start": start, "end": end, "strand": "+", "attributes": attributes,
    }


def test_promoter_selection_prefers_mane_transcript_and_uses_its_cds_bounds():
    features = [
        feature("gene1", "gene", 100, 900, ID="gene1"),
        feature("tx1", "mRNA", 100, 500, ID="tx1", Parent="gene1"),
        feature("cds1", "CDS", 120, 320, Parent="tx1"),
        feature("tx2", "mRNA", 400, 900, ID="tx2", Parent="gene1", tag="MANE_Select"),
        feature("cds2", "CDS", 450, 500, Parent="tx2"),
    ]
    selected, transcript_id = _select_promoter_feature(features, "gene1")
    assert transcript_id == "tx2"
    assert (selected["start"], selected["end"]) == (450, 500)


def test_promoter_selection_uses_longest_cds_then_source_order_without_mane():
    features = [
        feature("gene1", "gene", 100, 900, ID="gene1"),
        feature("tx1", "mRNA", 100, 500, ID="tx1", Parent="gene1"),
        feature("cds1", "CDS", 120, 320, Parent="tx1"),
        feature("tx2", "mRNA", 400, 900, ID="tx2", Parent="gene1"),
        feature("cds2", "CDS", 450, 500, Parent="tx2"),
    ]
    selected, transcript_id = _select_promoter_feature(features, "gene1")
    assert transcript_id == "tx1"
    assert (selected["start"], selected["end"]) == (120, 320)
