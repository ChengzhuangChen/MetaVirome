import json
from pathlib import Path
import subprocess
import sys
import types
from unittest.mock import patch

import pytest

from MetaVirome.config import MODULE_ENVIRONMENTS
from MetaVirome.core.executor import CondaExecutor
from MetaVirome.core.provenance import file_fingerprint
from MetaVirome.scripts import build_viral_genome_catalog, finalize_vrhyme_outputs, run_vrhyme
from MetaVirome.virus_binning.cli import _automatic_mapping_config
from MetaVirome.virus_binning.workflow import (
    MAIN_RUN_VIRUS_BINNING_PROFILE,
    VirusBinningConfig,
    build_virus_binning_commands,
    discover_bam_files,
    discover_votu_mapping_bams,
    run_virus_binning,
)


def write_nonempty(path, content="test\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_mapping_manifest(mapping_root, input_fasta):
    write_nonempty(
        mapping_root / "votus_mapping_run.json",
        json.dumps(
            {
                "status": "completed",
                "configuration": {
                    "input_votus_signature": file_fingerprint(input_fasta),
                },
            }
        ),
    )


def make_config(tmp_path, samples=2):
    votus = tmp_path / "vOTUs.fasta"
    write_nonempty(votus, ">v1\n" + "A" * 2500 + "\n>v2\n" + "C" * 2500 + "\n")
    bams = []
    for number in range(1, samples + 1):
        bam = tmp_path / "bam" / f"S{number}.sorted.bam"
        write_nonempty(bam)
        write_nonempty(Path(f"{bam}.bai"))
        bams.append(bam)
    env_root = tmp_path / "envs"
    (env_root / "Virome-vRhyme").mkdir(parents=True)
    return VirusBinningConfig(
        input_votus=votus,
        output_dir=tmp_path / "06_virus_binning",
        conda_environment_root=env_root,
        bam_files=tuple(bams),
        threads=20,
    )


def test_default_vrhyme_chain_and_environment(tmp_path):
    config = make_config(tmp_path)
    commands = build_virus_binning_commands(config)

    assert MODULE_ENVIRONMENTS["virus-binning"] == ("Virome-vRhyme",)
    assert MAIN_RUN_VIRUS_BINNING_PROFILE["min_scaffold_length"] == 2000
    assert MAIN_RUN_VIRUS_BINNING_PROFILE["iterations"] == 20
    assert MAIN_RUN_VIRUS_BINNING_PROFILE["max_redundant_proteins"] == 5
    assert [command.name for command in commands] == [
        "Run vRhyme viral binning",
        "Publish canonical vRhyme outputs",
        "Build binned and unbinned viral genome catalog",
    ]
    assert all(command.environment.name == "Virome-vRhyme" for command in commands)
    vrhyme = commands[0].argv
    assert "--bam-files" in vrhyme
    assert vrhyme[vrhyme.index("--iterations") + 1] == "20"
    assert vrhyme[vrhyme.index("--min-scaffold-length") + 1] == "2000"


def test_bam_directory_discovery_is_top_level_and_deterministic(tmp_path):
    write_nonempty(tmp_path / "bams" / "B.bam")
    write_nonempty(tmp_path / "bams" / "A.bam")
    write_nonempty(tmp_path / "bams" / "nested" / "ignored.bam")

    found = discover_bam_files(tmp_path / "bams")
    assert [path.name for path in found] == ["A.bam", "B.bam"]


def test_votus_mode_discovers_standard_mapping_bam_directory(tmp_path):
    votus = tmp_path / "02_votus_cluster" / "vOTUs.fasta"
    write_nonempty(votus, ">v1\nAAAA\n")
    bam = tmp_path / "05_votu_mapping" / "bam" / "S1.sorted.bam"
    write_nonempty(bam)
    write_nonempty(Path(f"{bam}.bai"))
    write_mapping_manifest(tmp_path / "05_votu_mapping", votus)
    found = discover_votu_mapping_bams(
        votus,
        tmp_path / "06_virus_binning",
    )
    assert found == (bam.resolve(),)


def test_explicit_votus_mapping_root_resolves_its_bam_subdirectory(tmp_path):
    mapping = tmp_path / "custom_mapping"
    bam = mapping / "bam" / "S1.sorted.bam"
    write_nonempty(bam)
    write_nonempty(Path(f"{bam}.bai"))
    votus = tmp_path / "vOTUs.fasta"
    write_nonempty(votus, ">v1\nAAAA\n")
    write_mapping_manifest(mapping, votus)
    found = discover_votu_mapping_bams(
        votus,
        tmp_path / "binning",
        mapping,
    )
    assert found == (bam.resolve(),)


def test_votus_mapping_auto_reuse_rejects_a_different_reference(tmp_path):
    current = tmp_path / "02_votus_cluster" / "vOTUs.fasta"
    write_nonempty(current, ">v1\nAAAA\n")
    old = tmp_path / "old_vOTUs.fasta"
    write_nonempty(old, ">v1\nCCCC\n")
    mapping = tmp_path / "05_votu_mapping"
    bam = mapping / "bam" / "S1.sorted.bam"
    write_nonempty(bam)
    write_nonempty(Path(f"{bam}.bai"))
    write_mapping_manifest(mapping, old)
    with pytest.raises(RuntimeError, match="different vOTU FASTA"):
        discover_votu_mapping_bams(current, tmp_path / "06_virus_binning")


def test_coverage_table_mode_forwards_no_bam_files(tmp_path):
    base = make_config(tmp_path)
    coverage = tmp_path / "coverage.tsv"
    write_nonempty(coverage, "scaffold\tS1_avg\tS1_stdev\nv1\t2\t1\n")
    config = VirusBinningConfig(
        input_votus=base.input_votus,
        output_dir=base.output_dir,
        conda_environment_root=base.conda_environment_root,
        coverage_table=coverage,
    )
    command = build_virus_binning_commands(config)[0].argv
    assert "--coverage-table" in command
    assert "--bam-files" not in command


def test_dry_run_accepts_bams_planned_by_automatic_mapping(tmp_path):
    base = make_config(tmp_path)
    planned_bam = tmp_path / "automatic_mapping" / "bam" / "S.sorted.bam"
    config = VirusBinningConfig(
        input_votus=base.input_votus,
        output_dir=base.output_dir,
        conda_environment_root=base.conda_environment_root,
        bam_files=(planned_bam,),
    )
    commands = run_virus_binning(
        config,
        dry_run=True,
        allow_missing_bams_in_dry_run=True,
    )
    assert str(planned_bam) in commands[0].argv


def test_automatic_mapping_config_uses_dedicated_vrhyme_alignment_profile(tmp_path):
    reads = tmp_path / "reads"
    write_nonempty(reads / "S_R1.fastq.gz")
    write_nonempty(reads / "S_R2.fastq.gz")
    config = _automatic_mapping_config(
        input_fasta=tmp_path / "curated.fasta",
        input_mode="contigs",
        reads=str(reads),
        output_dir=tmp_path / "06_virus_binning",
        conda_environment_root=tmp_path / "envs",
        threads=16,
    )
    assert config.output_dir == tmp_path / "06_virus_binning" / "viral_contig_mapping"
    assert config.calculate_abundance is False
    assert config.bowtie2_no_unal is True
    assert config.bowtie2_no_discordant is True
    assert config.bam_dir / "S.sorted.bam" == (
        tmp_path / "06_virus_binning" / "viral_contig_mapping" / "bam" / "S.sorted.bam"
    )


def test_vrhyme_wrapper_forwards_official_flags_and_validates_outputs(tmp_path):
    votus = tmp_path / "vOTUs.fasta"
    bam = tmp_path / "S.sorted.bam"
    output = tmp_path / "raw"
    write_nonempty(votus, ">v1\n" + "A" * 2500 + "\n")
    write_nonempty(bam)
    captured = []

    def fake_run(command, check=False):
        captured.extend(command)
        output.mkdir()
        write_nonempty(output / "vRhyme_best_bins.4.membership.tsv", "bin\tscaffold\n1\tv1\n")
        write_nonempty(output / "vRhyme_best_bins.4.summary.tsv", "bin\tmembers\n1\t2\n")
        (output / "vRhyme_best_bins_fasta").mkdir()
        return subprocess.CompletedProcess(command, 0)

    argv = [
        "run_vrhyme.py",
        "--input-votus", str(votus),
        "--output-dir", str(output),
        "--bam-files", str(bam),
        "--threads", "8",
        "--min-scaffold-length", "2000",
        "--read-identity", "0.97",
        "--mask", "150",
        "--outliers", "4",
        "--bin-size", "2",
        "--iterations", "20",
        "--max-redundant-proteins", "5",
        "--coverage-threshold", "0.8",
        "--model", "hybrid",
        "--max-gc", "0.2",
        "--min-kmer", "0.6",
        "--penalty-weight", "0.2",
        "--penalty-number", "10",
        "--refine-members", "4",
        "--prefix", "vRhyme_#__",
    ]
    with patch.object(sys, "argv", argv):
        with patch.object(run_vrhyme.shutil, "which", return_value="/env/bin/vRhyme"):
            with patch.object(run_vrhyme, "validate_bam_references"):
                with patch.object(run_vrhyme.subprocess, "run", side_effect=fake_run):
                    assert run_vrhyme.main() == 0
    assert captured[:3] == ["vRhyme", "-i", str(votus)]
    assert captured[captured.index("--red") + 1] == "5"
    assert "-b" in captured
    assert "--verbose" in captured
    marker = json.loads(
        (output / "MetaVirome_vRhyme.completed.json").read_text(encoding="utf-8")
    )
    assert marker["status"] == "completed"
    assert marker["membership"]["path"] == "vRhyme_best_bins.4.membership.tsv"


def test_vrhyme_zero_bin_success_is_explicit_and_allows_unbinned_catalog(tmp_path):
    output = tmp_path / "raw"
    output.mkdir()
    write_nonempty(output / "log_vRhyme_input.log", "No bins were identified.\n")
    membership, summary, bins = run_vrhyme.resolve_best_outputs(output)
    assert membership.read_text(encoding="utf-8") == "bin\tscaffold\n"
    assert summary.read_text(encoding="utf-8") == "bin\tmembers\n"
    assert bins.is_dir()


def test_vrhyme_zero_bin_requires_explicit_main_log_evidence(tmp_path):
    output = tmp_path / "raw"
    output.mkdir()
    write_nonempty(output / "log_vRhyme_input.log", "Run finished.\n")
    with pytest.raises(RuntimeError, match="explicit zero-bin evidence"):
        run_vrhyme.resolve_best_outputs(output)


def test_vrhyme_coverage_table_validation_requires_all_eligible_scaffolds(tmp_path):
    coverage = tmp_path / "coverage.tsv"
    write_nonempty(
        coverage,
        "scaffold\tavg_S1\tstdev_S1\nvirus_1\t2.0\t0.5\n",
    )
    with pytest.raises(ValueError, match="missing_eligible"):
        run_vrhyme.validate_coverage_table(
            coverage,
            {"virus_1": 2500, "virus_2": 3000},
            2000,
        )


def test_vrhyme_rejects_bam_built_from_a_different_reference(tmp_path):
    bam = tmp_path / "sample.sorted.bam"
    write_nonempty(bam)

    class FakeAlignmentFile:
        references = ("virus_1", "obsolete_virus")
        lengths = (2500, 2500)

        def __init__(self, path, mode):
            self.path = path
            self.mode = mode

        def __enter__(self):
            return self

        def __exit__(self, error_type, error, traceback):
            return False

    fake_pysam = types.SimpleNamespace(AlignmentFile=FakeAlignmentFile)
    with patch.dict(sys.modules, {"pysam": fake_pysam}):
        with pytest.raises(ValueError, match="do not exactly match"):
            run_vrhyme.validate_bam_references(
                (bam,), {"virus_1": 2500, "virus_2": 2500}
            )


def test_vrhyme_rejects_bam_reference_length_mismatch(tmp_path):
    bam = tmp_path / "sample.sorted.bam"
    write_nonempty(bam)

    class FakeAlignmentFile:
        references = ("virus_1",)
        lengths = (2400,)

        def __init__(self, path, mode):
            pass

        def __enter__(self):
            return self

        def __exit__(self, error_type, error, traceback):
            return False

    with patch.dict(sys.modules, {"pysam": types.SimpleNamespace(AlignmentFile=FakeAlignmentFile)}):
        with pytest.raises(ValueError, match="length_mismatches"):
            run_vrhyme.validate_bam_references((bam,), {"virus_1": 2500})


def test_finalize_vrhyme_outputs_publishes_stable_names(tmp_path):
    raw = tmp_path / "raw"
    write_nonempty(raw / "vRhyme_best_bins.7.membership.tsv", "bin\tscaffold\n1\tv1\n")
    write_nonempty(raw / "vRhyme_best_bins.7.summary.tsv", "bin\tmembers\n1\t2\n")
    write_nonempty(raw / "vRhyme_best_bins_fasta" / "vRhyme_bin_1.fasta", ">v1\nAAAA\n")
    membership = tmp_path / "out" / "vRhyme_best_bins.membership.tsv"
    summary = tmp_path / "out" / "vRhyme_best_bins.summary.tsv"
    bins = tmp_path / "out" / "vRhyme_best_bins_fasta"
    workflow_summary = tmp_path / "out" / "vRhyme_binning_summary.tsv"
    argv = [
        "finalize_vrhyme_outputs.py",
        "--raw-output", str(raw),
        "--membership", str(membership),
        "--summary", str(summary),
        "--bins-dir", str(bins),
        "--workflow-summary", str(workflow_summary),
    ]
    with patch.object(sys, "argv", argv):
        assert finalize_vrhyme_outputs.main() == 0
    assert membership.is_file()
    assert summary.is_file()
    assert (bins / "vRhyme_bin_1.fasta").is_file()
    assert "bin_fasta_files\t1" in workflow_summary.read_text(encoding="utf-8")


def test_catalog_links_bins_and_preserves_every_unbinned_virus(tmp_path):
    source = tmp_path / "curated.fasta"
    write_nonempty(source, ">a\nAAAA\n>b\nCCCC\n>c\nGGGG\n")
    bins = tmp_path / "bins"
    write_nonempty(bins / "vRhyme_bin_1.fasta", ">vRhyme_1__a\nAAAA\n>vRhyme_1__b\nCCCC\n")
    output = tmp_path / "catalog.fasta"
    checkv_output = tmp_path / "catalog.checkv.fasta"
    genomes_dir = tmp_path / "genomes"
    membership = tmp_path / "catalog.tsv"
    summary = tmp_path / "summary.tsv"
    argv = [
        "build_viral_genome_catalog.py", "--input-fasta", str(source),
        "--bins-dir", str(bins), "--prefix-template", "vRhyme_#__",
        "--linker-length", "5", "--checkv-linker-length", "9",
        "--output-fasta", str(output),
        "--checkv-output-fasta", str(checkv_output),
        "--output-genomes-dir", str(genomes_dir),
        "--output-membership", str(membership), "--summary", str(summary),
    ]
    with patch.object(sys, "argv", argv):
        assert build_viral_genome_catalog.main() == 0
    text = output.read_text(encoding="utf-8")
    assert ">vMAG_000001" in text
    assert "AAAANNNNNCCCC" in text.replace("\n", "")
    assert ">Unbinned_000001\nGGGG" in text
    assert "AAAANNNNNNNNNCCCC" in checkv_output.read_text(encoding="utf-8").replace("\n", "")
    assert (genomes_dir / "vMAG_000001.fasta").is_file()
    assert "catalog_genomes\t2" in summary.read_text(encoding="utf-8")


class CreatingExecutor:
    def __init__(self):
        self.ran = []

    def validate(self, command):
        assert command.environment.is_dir()
        assert command.work_dir.is_dir()

    def run(self, command, dry_run=False):
        self.ran.append(command.name)
        if command.name == "Run vRhyme viral binning":
            raw = command.expected_outputs[0]
            membership = raw / "vRhyme_best_bins.1.membership.tsv"
            summary = raw / "vRhyme_best_bins.1.summary.tsv"
            bins = raw / "vRhyme_best_bins_fasta"
            write_nonempty(membership, "bin\tscaffold\n1\tv1\n")
            write_nonempty(summary, "bin\tmembers\n1\t2\n")
            write_nonempty(bins / "vRhyme_bin_1.fasta", ">v1\nAAAA\n")
            command.expected_outputs[1].write_text(
                json.dumps(
                    {
                        "status": "completed",
                        "membership": {"path": membership.name, "size": membership.stat().st_size},
                        "summary": {"path": summary.name, "size": summary.stat().st_size},
                        "bin_fastas": [
                            {
                                "path": "vRhyme_bin_1.fasta",
                                "size": (bins / "vRhyme_bin_1.fasta").stat().st_size,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
        elif command.name == "Publish canonical vRhyme outputs":
            write_nonempty(command.expected_outputs[0], "bin\tscaffold\n1\tv1\n")
            write_nonempty(command.expected_outputs[1], "bin\tmembers\n1\t2\n")
            write_nonempty(command.expected_outputs[2] / "vRhyme_bin_1.fasta", ">v1\nAAAA\n")
            write_nonempty(
                command.expected_outputs[3],
                "metric\tvalue\nbin_fasta_files\t1\n",
            )
        elif command.name == "Build binned and unbinned viral genome catalog":
            write_nonempty(command.expected_outputs[0], ">vMAG_000001\nAAAA\n")
            write_nonempty(command.expected_outputs[1], ">vMAG_000001\nAAAA\n")
            write_nonempty(command.expected_outputs[2] / "vMAG_000001.fasta", ">v1\nAAAA\n")
            write_nonempty(command.expected_outputs[3], "genome_id\tgenome_type\nvMAG_000001\tbinned_vMAG\n")
            write_nonempty(command.expected_outputs[4], "metric\tvalue\ncatalog_genomes\t1\n")
        else:
            raise AssertionError(command.name)
        step_manifest = command.log_file.with_suffix(command.log_file.suffix + ".json")
        step_manifest.parent.mkdir(parents=True, exist_ok=True)
        step_manifest.write_text(
            json.dumps(
                {
                    "status": "completed",
                    "expected_outputs": [str(path) for path in command.expected_outputs],
                    "hash_expected_output_contents": command.hash_expected_output_contents,
                    "output_validation": CondaExecutor._output_details(
                        command.expected_outputs,
                        hash_contents=command.hash_expected_output_contents,
                    ),
                }
            ),
            encoding="utf-8",
        )


def test_workflow_completes_and_resume_skips_verified_steps(tmp_path):
    config = make_config(tmp_path)
    first = CreatingExecutor()
    run_virus_binning(config, executor=first)
    assert first.ran == [
        "Run vRhyme viral binning", "Publish canonical vRhyme outputs",
        "Build binned and unbinned viral genome catalog",
    ]
    record = json.loads((config.output_dir / "virus_binning_run.json").read_text(encoding="utf-8"))
    assert record["status"] == "completed"

    resumed = CreatingExecutor()
    run_virus_binning(config, executor=resumed, resume=True)
    assert resumed.ran == []


def test_resume_rebuilds_incomplete_raw_and_canonical_outputs(tmp_path):
    config = make_config(tmp_path)
    run_virus_binning(config, executor=CreatingExecutor())

    raw_bin = config.raw_output_dir / "vRhyme_best_bins_fasta" / "vRhyme_bin_1.fasta"
    raw_bin.unlink()
    raw_repair = CreatingExecutor()
    run_virus_binning(config, executor=raw_repair, resume=True)
    assert raw_repair.ran == [
        "Run vRhyme viral binning", "Publish canonical vRhyme outputs",
        "Build binned and unbinned viral genome catalog",
    ]

    canonical_bin = config.canonical_bins_dir / "vRhyme_bin_1.fasta"
    canonical_bin.unlink()
    canonical_repair = CreatingExecutor()
    run_virus_binning(config, executor=canonical_repair, resume=True)
    assert canonical_repair.ran == [
        "Publish canonical vRhyme outputs",
        "Build binned and unbinned viral genome catalog",
    ]


def test_invalid_sources_length_and_fasta_ids_are_rejected(tmp_path):
    base = make_config(tmp_path)
    coverage = tmp_path / "coverage.tsv"
    write_nonempty(coverage)
    both = VirusBinningConfig(
        input_votus=base.input_votus,
        output_dir=base.output_dir,
        conda_environment_root=base.conda_environment_root,
        bam_files=base.bam_files,
        coverage_table=coverage,
    )
    with pytest.raises(ValueError, match="exactly one coverage source"):
        run_virus_binning(both, executor=CreatingExecutor())
    too_short = VirusBinningConfig(
        input_votus=base.input_votus,
        output_dir=base.output_dir,
        conda_environment_root=base.conda_environment_root,
        bam_files=base.bam_files,
        min_scaffold_length=1999,
    )
    with pytest.raises(ValueError, match="2000"):
        run_virus_binning(too_short, executor=CreatingExecutor())
    invalid_fasta = tmp_path / "invalid.fasta"
    write_nonempty(invalid_fasta, ">bad|id\nAAAA\n")
    invalid = VirusBinningConfig(
        input_votus=invalid_fasta,
        output_dir=base.output_dir,
        conda_environment_root=base.conda_environment_root,
        bam_files=base.bam_files,
    )
    with pytest.raises(ValueError, match="cannot contain"):
        run_virus_binning(invalid, executor=CreatingExecutor())


def test_help_source_is_detailed_english_and_exposes_parameters():
    source = (
        Path(__file__).parents[1] / "MetaVirome" / "virus_binning" / "cli.py"
    ).read_text(encoding="utf-8")
    for option in (
        "--input_votus", "--bam-input", "--coverage-table", "--output_dir",
        "--input_reads", "--votu-mapping-dir",
        "--conda_env_dir", "--min-scaffold-length", "--vrhyme-iterations",
        "--vrhyme-max-redundant-proteins", "--vrhyme-model", "--input-mode",
        "--catalog-linker-length", "--checkv-linker-length", "--resume", "--force",
    ):
        assert option in source
    assert "WORKFLOW:" in source
    assert "REQUIRED LAYOUT:" in source
    assert "Detailed English diagnostics" in source
    assert not any("\u4e00" <= character <= "\u9fff" for character in source)
