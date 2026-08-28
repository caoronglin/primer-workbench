from primer3.web.genome.gff_parser import parse_gff3


def test_gff3_preserves_transcript_order_and_parent_links(tmp_path):
    annotation = tmp_path / "maize.gff3"
    annotation.write_text(
        "##gff-version 3\n"
        "chr1\tNAM\tgene\t34617\t40204\t.\t+\t.\tID=Zm00001eb000010\n"
        "chr1\tNAM\tmRNA\t34617\t40204\t.\t+\t.\tID=Zm00001eb000010_T002;Parent=Zm00001eb000010\n"
        "chr1\tNAM\tmRNA\t34617\t40204\t.\t+\t.\tID=Zm00001eb000010_T001;Parent=Zm00001eb000010\n"
        "chr1\tNAM\tfive_prime_UTR\t34617\t34721\t.\t+\t.\tParent=Zm00001eb000010_T002\n",
        encoding="utf-8",
    )

    features = list(parse_gff3(annotation))
    transcripts = [feature for feature in features if feature["type"] == "mRNA"]

    assert [feature["feature_id"] for feature in transcripts] == [
        "Zm00001eb000010_T002",
        "Zm00001eb000010_T001",
    ]
    assert features[-1]["attributes"]["Parent"] == "Zm00001eb000010_T002"
