import json
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from MetaVirome.config import MODULE_ENVIRONMENTS
from MetaVirome.core.executor import CondaExecutor
from MetaVirome.scripts import build_bowtie2_index, run_coverm_contig
from MetaVirome.votus_mapping.workflow import (
    MAIN_RUN_VOTUS_MAPPING_PROFILE,
    ReadPair,
    VOTUSMappingConfig,
    build_votus_mapping_commands,
    discover_read_pairs,
    parse_input_reads,
    run_votus_mapping,
)


def write_nonempty(path, content="test\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def make_config(tmp_path, samples=2):
    votus = tmp_path / "vOTUs.fasta"
    write_nonempty(votus, ">votu1\n" + "A" * 1000 + "\n")
    read_pairs = []
    for number in range(1, samples + 1):
        read1 = tmp_path / "reads" / f"S{number}_R1.fastq.gz"
        read2 = tmp_path / "reads" / f"S{number}_R2.fastq.gz"
        write_nonempty(read1)
        write_nonempty(read2)
        read_pairs.append(ReadPair(f"S{number}", read1, read2))
    env_root = tmp_path / "envs"
    (env_root / "Virome-mapping").mkdir(parents=True)
    return VOTUSMappingConfig(
        input_votus=votus,
        read_pairs=tuple(read_pairs),
        output_dir=tmp_path / "05_votu_mapping",
        conda_environment_root=env_root,
        threads=20,
    )


def test_default_mapping_chain_and_environment(tmp_path):
    config = make_config(tmp_path)
    commands = build_votus_mapping_commands(config)

    assert MODULE_ENVIRONMENTS["votus-mapping"] == ("Virome-mapping",)
    assert MAIN_RUN_VOTUS_MAPPING_PROFILE["bowtie2_preset"] == "very-sensitive"
    assert MAIN_RUN_VOTUS_MAPPING_PROFILE["bowtie2_no_unal"] is False
    assert MAIN_RUN_VOTUS_MAPPING_PROFILE["sort_compression_level"] is None
    assert MAIN_RUN_VOTUS_MAPPING_PROFILE["coverm_methods"] == "rpkm,tpm"
    assert config.allocated_sample_jobs == 2
    assert config.per_sample_thread_budget == 10
    assert config.allocated_bowtie2_threads == 8
    assert config.allocated_samtools_threads == 2
    assert [command.name for command in commands] == [
        "Build Bowtie2 vOTU index",
        "Map paired reads: S1",
        "Map paired reads: S2",
        "Calculate per-vOTU abundance with CoverM",
    ]
    assert all(command.environment.name == "Virome-mapping" for command in commands)
    assert "--very-sensitive" not in commands[1].argv
    assert commands[1].argv[commands[1].argv.index("--preset") + 1] == "very-sensitive"
    assert commands[1].argv[commands[1].argv.index("--bowtie2-threads") + 1] == "8"
    assert commands[1].argv[commands[1].argv.index("--samtools-threads") + 1] == "2"
    coverm = commands[-1].argv
    methods = coverm.index("--methods")
    assert coverm[methods + 1:methods + 3] == ("rpkm", "tpm")
    assert config.abundance_table.name == "vOTU_abundance_rpkm_tpm.tsv"


def test_read_parser_supports_strict_multi_sample_syntax(tmp_path):
    paths = []
    for name in (
        "Alpha_R1.fastq.gz", "Alpha_R2.fastq.gz",
        "forward.fastq", "reverse.fastq",
    ):
        path = tmp_path / name
        write_nonempty(path)
        paths.append(path)
    value = f"{paths[0]},{paths[1]};{paths[2]},{paths[3]}"
    pairs = parse_input_reads(value)
    assert [pair.sample_id for pair in pairs] == ["Alpha", "Sample2"]
    assert all(pair.read1.is_absolute() and pair.read2.is_absolute() for pair in pairs)

    repeated = parse_input_reads(
        (f"{paths[0]},{paths[1]}", f"{paths[2]},{paths[3]}")
    )
    assert [pair.sample_id for pair in repeated] == ["Alpha", "Sample2"]


def test_read_parser_rejects_spaces_and_named_syntax_but_accepts_fq(tmp_path):
    read1 = tmp_path / "forward.fastq.gz"
    read2 = tmp_path / "reverse.fastq.gz"
    write_nonempty(read1)
    write_nonempty(read2)
    with pytest.raises(ValueError, match="Spaces"):
        parse_input_reads(f"{read1}, {read2}")
    with pytest.raises(ValueError, match="Named"):
        parse_input_reads(f"S={read1},{read2}")
    fq = tmp_path / "S_R1.fq"
    write_nonempty(fq)
    assert parse_input_reads(f"{fq},{read2}")[0].read1 == fq.resolve()


def test_reads_directory_discovers_strict_pairs(tmp_path):
    reads = tmp_path / "reads"
    write_nonempty(reads / "Beta_R2_001.fastq.gz")
    write_nonempty(reads / "Alpha_R1.fastq.gz")
    write_nonempty(reads / "Beta_R1_001.fastq.gz")
    write_nonempty(reads / "Alpha_R2.fastq.gz")

    pairs = discover_read_pairs(reads)
    parsed = parse_input_reads(str(reads))

    assert [pair.sample_id for pair in pairs] == ["Alpha", "Beta"]
    assert parsed == pairs
    assert pairs[0].read1.name == "Alpha_R1.fastq.gz"
    assert pairs[1].read2.name == "Beta_R2_001.fastq.gz"


def test_reads_directory_rejects_orphan_and_unrecognized_fastq(tmp_path):
    reads = tmp_path / "reads"
    write_nonempty(reads / "Alpha_R1.fastq.gz")
    write_nonempty(reads / "unexpected.fastq.gz")

    with pytest.raises(ValueError, match="unsupported paired-end names"):
        discover_read_pairs(reads)
    with pytest.raises(ValueError, match="Incomplete read pairs"):
        discover_read_pairs(reads)


def test_advanced_options_are_forwarded(tmp_path):
    base = make_config(tmp_path, samples=1)
    config = VOTUSMappingConfig(
        input_votus=base.input_votus,
        read_pairs=base.read_pairs,
        output_dir=base.output_dir,
        conda_environment_root=base.conda_environment_root,
        threads=12,
        sample_jobs=1,
        bowtie2_threads=9,
        samtools_threads=3,
        sort_memory="2G",
        sort_compression_level=3,
        bowtie2_index_offrate=4,
        bowtie2_preset="sensitive",
        bowtie2_local=True,
        bowtie2_no_mixed=True,
        bowtie2_no_discordant=True,
        bowtie2_min_insert=50,
        bowtie2_max_insert=1000,
        bowtie2_k=3,
        bowtie2_seed=42,
        bowtie2_no_unal=True,
        bowtie2_orientation="rf",
        bowtie2_dovetail=True,
        bowtie2_no_contain=True,
        bowtie2_no_overlap=True,
        bowtie2_score_min="L,-0.6,-0.6",
        bowtie2_trim5=2,
        bowtie2_trim3=3,
        coverm_methods="mean,covered_fraction,rpkm,tpm",
        coverm_min_read_aligned_length=75,
        coverm_min_mapq=30,
        coverm_min_read_percent_identity=95,
        coverm_min_read_aligned_percent=90,
        coverm_min_read_aligned_length_pair=140,
        coverm_min_read_percent_identity_pair=94,
        coverm_min_read_aligned_percent_pair=88,
        coverm_exclude_supplementary=True,
        coverm_include_secondary=True,
        coverm_min_covered_fraction=0.1,
        coverm_contig_end_exclusion=0,
        coverm_output_format="sparse",
        coverm_no_zeros=True,
    )
    commands = build_votus_mapping_commands(config)
    mapping = commands[1].argv
    coverm = commands[2].argv
    for option in (
        "--local", "--no-mixed", "--no-discordant", "--min-insert",
        "--max-insert", "--report-k", "--seed", "--no-unal",
        "--orientation", "--dovetail", "--no-contain", "--no-overlap",
        "--score-min", "--trim5", "--trim3", "--sort-compression-level",
    ):
        assert option in mapping
    for option in (
        "--min-read-aligned-length", "--min-mapq", "--min-read-percent-identity",
        "--min-read-aligned-percent", "--proper-pairs-only",
        "--exclude-supplementary", "--include-secondary",
        "--min-covered-fraction", "--contig-end-exclusion", "--no-zeros",
        "--min-read-aligned-length-pair", "--min-read-percent-identity-pair",
        "--min-read-aligned-percent-pair",
    ):
        assert option in coverm
    assert coverm.count("--proper-pairs-only") == 1
    assert config.abundance_table.name == (
        "vOTU_abundance_mean_covered_fraction_rpkm_tpm.tsv"
    )


def test_bowtie2_index_wrapper_accepts_small_index(tmp_path):
    reference = tmp_path / "vOTUs.fasta"
    write_nonempty(reference, ">v1\nAAAA\n")
    prefix = tmp_path / "index" / "vOTUs"
    manifest = tmp_path / "index" / "index_manifest.json"

    def fake_run(command, check=False):
        for suffix in ("1.bt2", "2.bt2", "3.bt2", "4.bt2", "rev.1.bt2", "rev.2.bt2"):
            write_nonempty(Path(f"{prefix}.{suffix}"))
        return subprocess.CompletedProcess(command, 0)

    argv = [
        "build_bowtie2_index.py", "--reference", str(reference),
        "--index-prefix", str(prefix), "--manifest", str(manifest),
    ]
    with patch.object(sys, "argv", argv):
        with patch.object(build_bowtie2_index.shutil, "which", return_value="/env/bin/bowtie2-build"):
            with patch.object(build_bowtie2_index.subprocess, "run", side_effect=fake_run):
                assert build_bowtie2_index.main() == 0
    record = json.loads(manifest.read_text(encoding="utf-8"))
    assert record["status"] == "completed"
    assert len(record["index_files"]) == 6


def test_coverm_wrapper_builds_official_bam_mode_flags(tmp_path):
    bam = tmp_path / "S.sorted.bam"
    bai = tmp_path / "S.sorted.bam.bai"
    output = tmp_path / "abundance.tsv"
    write_nonempty(bam)
    write_nonempty(bai)
    captured = []

    def fake_run(command, check=False):
        captured.extend(command)
        temporary = Path(command[command.index("--output-file") + 1])
        write_nonempty(temporary, "Contig\tS RPKM\tS TPM\nv1\t1\t1000000\n")
        return subprocess.CompletedProcess(command, 0)

    argv = [
        "run_coverm_contig.py", "--bam-files", str(bam),
        "--methods", "rpkm", "tpm", "--output", str(output),
        "--min-mapq", "30",
        "--proper-pairs-only", "--exclude-supplementary",
    ]
    with patch.object(sys, "argv", argv):
        with patch.object(run_coverm_contig.shutil, "which", return_value="/env/bin/coverm"):
            with patch.object(run_coverm_contig.subprocess, "run", side_effect=fake_run):
                assert run_coverm_contig.main() == 0
    assert captured[:2] == ["coverm", "contig"]
    assert "--bam-files" in captured
    assert "--methods" in captured
    assert captured[captured.index("--min-mapq") + 1] == "30"
    assert "--proper-pairs-only" in captured
    assert output.is_file()


class CreatingExecutor:
    def __init__(self):
        self.ran = []

    def validate(self, command):
        assert command.environment.is_dir()
        assert command.work_dir.is_dir()

    def run(self, command, dry_run=False):
        self.ran.append(command.name)
        for output in command.expected_outputs:
            write_nonempty(output)
        if command.name == "Build Bowtie2 vOTU index":
            files = []
            prefix = command.expected_outputs[0].parent / "vOTUs"
            for suffix in ("1.bt2", "2.bt2", "3.bt2", "4.bt2", "rev.1.bt2", "rev.2.bt2"):
                item = Path(f"{prefix}.{suffix}")
                write_nonempty(item)
                files.append(str(item))
            command.expected_outputs[0].write_text(
                json.dumps(
                    {
                        "index_files": files,
                        "index_file_sizes": {
                            item: Path(item).stat().st_size for item in files
                        },
                    }
                ),
                encoding="utf-8",
            )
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


def test_workflow_completes_and_resume_skips_verified_outputs(tmp_path):
    config = make_config(tmp_path)
    first = CreatingExecutor()
    commands = run_votus_mapping(config, executor=first)
    assert first.ran[0] == commands[0].name
    assert first.ran[-1] == commands[-1].name
    assert set(first.ran[1:-1]) == {command.name for command in commands[1:-1]}
    assert (config.output_dir / "samples.tsv").is_file()
    record = json.loads(
        (config.output_dir / "votus_mapping_run.json").read_text(encoding="utf-8")
    )
    assert record["status"] == "completed"

    resumed = CreatingExecutor()
    run_votus_mapping(config, executor=resumed, resume=True)
    assert resumed.ran == []


def test_missing_mapping_environment_fails_before_indexing(tmp_path):
    config = make_config(tmp_path)
    config.environment.rmdir()
    executor = CreatingExecutor()
    with pytest.raises(FileNotFoundError, match="mapping"):
        run_votus_mapping(config, executor=executor)
    assert executor.ran == []


def test_thread_budget_and_trimmed_mean_combinations_are_validated(tmp_path):
    base = make_config(tmp_path)
    excessive_samtools = replace(base, samtools_threads=base.per_sample_thread_budget)
    with pytest.raises(ValueError, match="samtools_threads"):
        run_votus_mapping(excessive_samtools, executor=CreatingExecutor())

    unrelated_trim = replace(base, coverm_trim_min=10)
    with pytest.raises(ValueError, match="require the trimmed_mean method"):
        run_votus_mapping(unrelated_trim, executor=CreatingExecutor())

    valid_trim = replace(
        base,
        coverm_methods="trimmed_mean,rpkm,tpm",
        coverm_trim_min=10,
        coverm_trim_max=90,
    )
    commands = build_votus_mapping_commands(valid_trim)
    assert "--trim-min" in commands[-1].argv
    assert "--trim-max" in commands[-1].argv


def test_help_source_is_detailed_english_and_exposes_parameters():
    source = (
        Path(__file__).parents[1] / "MetaVirome" / "votus_mapping" / "cli.py"
    ).read_text(encoding="utf-8")
    for option in (
        "--input_votus", "--input_reads", "--output_dir", "--sample-jobs",
        "--conda_env_dir", "--bowtie2-preset", "--sort-memory",
        "--coverm-methods", "--coverm-min-read-percent-identity",
        "--coverm-min-mapq",
        "--coverm-min-read-aligned-percent", "--coverm-proper-pairs-only",
        "--coverm-min-covered-fraction", "--resume", "--force",
    ):
        assert option in source
    assert "WORKFLOW:" in source
    assert "RECOMMENDED READS DIRECTORY INPUT:" in source
    assert "Sample1_R1.fastq.gz" in source
    assert "Only the top directory level is scanned" in source
    assert "Detailed English diagnostics" in source
    assert not any("\u4e00" <= character <= "\u9fff" for character in source)
