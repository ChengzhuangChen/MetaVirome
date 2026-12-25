from argparse import Namespace
from pathlib import Path

from MetaVirome.scripts.run_gtdbtk import (
    build_command,
    combine_summaries,
    discover_genomes,
    write_batch_file,
)
from MetaVirome.workflows.gtdb import (
    GTDBClassificationConfig,
    build_gtdb_command,
)


def test_gtdb_batch_supports_multiple_fasta_suffixes(tmp_path):
    genome_dir = tmp_path / "MAGs"
    genome_dir.mkdir()
    (genome_dir / "MAG A.fa").write_text(">a\nACGT\n", encoding="utf-8")
    (genome_dir / "MAG-B.fasta").write_text(">b\nACGT\n", encoding="utf-8")
    (genome_dir / "ignored.txt").write_text("ignored\n", encoding="utf-8")

    genomes = discover_genomes(genome_dir)
    batch_file = tmp_path / "batch.tsv"
    genome_map = write_batch_file(genomes, batch_file)

    assert tuple(genome_map) == ("MAG_A", "MAG-B")
    assert len(batch_file.read_text(encoding="utf-8").splitlines()) == 2


def test_gtdb_command_uses_batch_file(tmp_path):
    args = Namespace(
        out_dir=tmp_path / "out",
        prefix="gtdbtk",
        cpus=16,
        full_tree=False,
        force=False,
    )
    command = build_command(args, tmp_path / "batch.tsv")

    assert command[:2] == ["gtdbtk", "classify_wf"]
    assert "--batchfile" in command
    assert "--full_tree" not in command


def test_gtdb_domain_summaries_are_combined(tmp_path):
    header = "user_genome\tclassification\n"
    (tmp_path / "gtdbtk.bac120.summary.tsv").write_text(
        header + "MAG1\td__Bacteria\n", encoding="utf-8"
    )
    (tmp_path / "gtdbtk.ar53.summary.tsv").write_text(
        header + "MAG2\td__Archaea\n", encoding="utf-8"
    )

    combined, sources = combine_summaries(tmp_path, "gtdbtk")
    content = combined.read_text(encoding="utf-8")

    assert len(sources) == 2
    assert content.count("user_genome") == 1
    assert "d__Bacteria" in content
    assert "d__Archaea" in content


def test_gtdb_adapter_resolves_environment_and_database(tmp_path):
    config = GTDBClassificationConfig(
        genome_dir=tmp_path / "MAGs",
        output_dir=tmp_path / "out" / "09_gtdb_classification",
        database_root=tmp_path / "MetaVirome_db",
        conda_environment_root=tmp_path / "envs",
        threads=24,
    )
    command = build_gtdb_command(config)

    assert command.environment == tmp_path / "envs" / "Virome-gtdb-tk"
    assert str(tmp_path / "MetaVirome_db" / "GTDB_R232_db") in command.argv
    assert command.expected_outputs == (config.combined_summary,)
