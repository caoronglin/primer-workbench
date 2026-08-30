from primer3.web.repositories.preset_repository import BUILTIN_PRESETS, PresetRepository


def test_all_builtin_presets_expose_explicit_chemistry_conditions(tmp_path):
    repository = PresetRepository(tmp_path / "presets.json")
    assert "promoter" in BUILTIN_PRESETS
    for preset in repository.list_presets():
        if preset["builtin"]:
            args = preset["global_args"]
            assert args["PRIMER_SALT_MONOVALENT"] == 50.0
            assert args["PRIMER_SALT_DIVALENT"] == 1.5
            assert args["PRIMER_DNTP_CONC"] == 0.25
            assert args["PRIMER_DNA_CONC"] == 50.0
