"""Same-display-name genome entries: how the library tells them apart.

Storage is content-addressed, so two entries sharing a name lose nothing: each
keeps its own content hash, and a design that referenced a `genome_id` still
resolves to the right bytes. The damage is entirely in the list the user reads
— two rows that say the same thing, with a delete button on each, where
choosing wrongly destroys a run's output with no way back.

So nothing here rejects or renames anything on the user's behalf. The service
reports which names are ambiguous; the list uses that to tell the rows apart.
"""
from primer3.web.services.genome_service import get_genome_service

SEQ_A = "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGATCGTAGCTAGCATCGATCGATCG"
SEQ_B = "TTGACCATGCAGGTACCGATTCGATCAGTACCGATGATCGGCATTCGACCGGTTAACCGGTT"
SEQ_C = "CCTAGGTTACCGATCAGTTCGGAACCTTAGGCTAACGTTCAGGATTCGCTTAACCGGATTA"


def _store(client, name, sequence):
    r = client.post(
        "/api/v1/genomes/from-sequence",
        json={"name": name, "sequence": sequence},
    )
    assert r.status_code == 200, r.text
    genome_id = r.json()["genome_id"]
    get_genome_service().index_uploaded_genome(genome_id)
    return genome_id


class TestNameCollisionReporting:
    def test_two_entries_may_share_a_name(self, client):
        """The collision is reachable, not hypothetical: dedup is by content."""
        a = _store(client, "Induced line 7 run 1", SEQ_A)
        b = _store(client, "Induced line 7 run 1", SEQ_B)
        assert a != b, "different sequences must not collapse into one entry"

    def test_reports_the_colliding_name_and_how_many_share_it(self, client):
        # Same name on purpose, different bytes so these are two entries.
        _store(client, "Reported pair", SEQ_A)
        _store(client, "Reported pair", SEQ_B)

        entries = client.get("/api/v1/genomes").json()["genomes"]
        collided = [e for e in entries if e["name"] == "Reported pair"]
        assert len(collided) == 2
        # Without this the list cannot tell the user which row is which.
        assert all(e["name_conflict_count"] == 2 for e in collided)
        assert all(e["name_conflict"] is True for e in collided)

    def test_an_uncontested_name_is_marked_explicitly(self, client):
        # The service is a module-level singleton and its data dir lives for the
        # whole session, so every test here uses names no other test uses.
        _store(client, "Sole probe", SEQ_A)
        # Different sequences, so these are two entries rather than one entry
        # renamed: content addressing, not the name, decides identity.
        _store(client, "Sole neighbour", SEQ_B)
        _store(client, "Sole neighbour far", SEQ_C)

        entries = {e["name"]: e for e in client.get("/api/v1/genomes").json()["genomes"]}
        assert entries["Sole probe"]["name_conflict"] is False
        assert entries["Sole probe"]["name_conflict_count"] == 1

    def test_renaming_one_onto_another_is_reported_not_blocked(self, client):
        """A rename is a deliberate choice, so it is allowed — and marked."""
        a = _store(client, "First", SEQ_A)
        b = _store(client, "Second", SEQ_B)

        r = client.patch(f"/api/v1/genomes/{b}", json={"name": "First"})
        assert r.status_code == 200, r.text

        entries = {e["genome_id"]: e for e in client.get("/api/v1/genomes").json()["genomes"]}
        assert entries[b]["name_conflict_count"] == 2
        assert entries[a]["name_conflict_count"] == 2
        # Renaming back must clear it; the count is derived, not sticky.
        client.patch(f"/api/v1/genomes/{b}", json={"name": "Second"})
        entries = {e["genome_id"]: e for e in client.get("/api/v1/genomes").json()["genomes"]}
        assert entries[b]["name_conflict_count"] == 1

    def test_the_conflict_survives_a_restart_of_the_list_cache(self, client):
        """The list is cached; a stale cache that drops the count re-hides it."""
        a = _store(client, "Cached", SEQ_A)
        b = _store(client, "Cached", SEQ_B)
        service = get_genome_service()
        with service._meta_lock:
            service._list_cache = None
        entries = {e["genome_id"]: e for e in client.get("/api/v1/genomes").json()["genomes"]}
        assert entries[a]["name_conflict_count"] == 2
        assert entries[b]["name_conflict_count"] == 2
