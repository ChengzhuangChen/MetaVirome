from argparse import Namespace
from dataclasses import replace
import json
from pathlib import Path

import pytest

from MetaVirome.config import MODULE_ENVIRONMENTS
from MetaVirome.scripts.prepare_metapop_inputs import (
    parse_fasta,
    validate_metapop_environment,
    write_normalized_fasta,
)
from MetaVirome.scripts.run_metapop import shell_wrapper, validate_metapop_outputs
from MetaVirome.virus_binning.workflow import discover_votu_mapping_bams
from MetaVirome.votus_diversity.workflow import (
    MAIN_RUN_VOTU_DIVERSITY_PROFILE,
    VOTUDiversityConfig,
    _metapop_result_is_valid,
    bam_sample_id,
    build_votu_diversity_commands,
    run_votu_diversity,
)
from MetaVirome.votus_mapping.workflow import ReadPair


def make_config(tmp_path):
    votus = tmp_path / "vOTUs.fasta"
    votus.write_text(">vOTU_1\nACGTACGT\n", encoding="utf-8")
    bam = tmp_path / "Sample1.sorted.bam"
    bam.write_bytes(b"placeholder")
    read1 = tmp_path / "Sample1_R1.fastq"
    read2 = tmp_path / "Sample1_R2.fastq"
    read1.write_text("@r1\nACGT\n+\nIIII\n", encoding="utf-8")
    read2.write_text("@r1\nTGCA\n+\nIIII\n", encoding="utf-8")
    environment_root = tmp_path / "envs"
    (environment_root / "Virome-metapop").mkdir(parents=True, exist_ok=True)
    return VOTUDiversityConfig(
        input_votus=votus,
        bam_files=(bam,),
        output_dir=tmp_path / "07_votu_diversity",
        conda_environment_root=environment_root,
        read_pairs=(ReadPair("Sample1", read1, read2),),
    )


def test_metapop_environment_name_and_main_profile():
    assert MODULE_ENVIRONMENTS["votus-diversity"] == ("Virome-metapop",)
    assert MAIN_RUN_VOTU_DIVERSITY_PROFILE["analysis_mode"] == "full"
    assert MAIN_RUN_VOTU_DIVERSITY_PROFILE["id_min"] == 95.0
    assert MAIN_RUN_VOTU_DIVERSITY_PROFILE["min_alignment_length"] == 50
    assert MAIN_RUN_VOTU_DIVERSITY_PROFILE["min_observations"] == 2


def test_bam_sample_id_removes_mapping_suffixes(tmp_path):
    assert bam_sample_id(tmp_path / "A.sorted.bam") == "A"
    assert bam_sample_id(tmp_path / "B.sort.bam") == "B"
    assert bam_sample_id(tmp_path / "C.bam") == "C"


def test_commands_stage_reference_directory_and_run_full_metapop(tmp_path):
    config = make_config(tmp_path)
    prepare, metapop = build_votu_diversity_commands(config)

    assert prepare.environment.name == "Virome-metapop"
    assert "prepare_metapop_inputs.py" in prepare.argv[1]
    assert "--read-pair" in prepare.argv
    reference_index = metapop.argv.index("--reference")
    assert Path(metapop.argv[reference_index + 1]) == config.staged_reference_dir
    assert metapop.argv[metapop.argv.index("--analysis-mode") + 1] == "full"
    assert metapop.expected_outputs == (
        config.metapop_output_dir,
        config.completion_marker,
    )


def test_metapop_reference_is_normalized_without_changing_records(tmp_path):
    source = tmp_path / "source.fasta"
    source.write_text(
        ">vOTU_1 description\nacgt\nn\n>vOTU_2\nTT\nA\n",
        encoding="utf-8",
    )
    destination = tmp_path / "reference" / "vOTUs.fasta"

    source_records = parse_fasta(source)
    staged_records = write_normalized_fasta(source, destination)

    assert staged_records == source_records == {"vOTU_1": 5, "vOTU_2": 3}
    assert parse_fasta(destination) == source_records
    assert destination.read_text(encoding="utf-8") == (
        ">vOTU_1 description\nACGTN\n>vOTU_2\nTTA\n"
    )
    assert not destination.is_symlink()
    assert source.read_text(encoding="utf-8").endswith("TT\nA\n")


def test_dry_run_builds_two_steps_without_creating_output(tmp_path):
    config = make_config(tmp_path)

    commands = run_votu_diversity(config, dry_run=True)

    assert [command.name for command in commands] == [
        "Prepare and validate MetaPop inputs",
        "Run MetaPop vOTU diversity analysis",
    ]
    assert not config.output_dir.exists()


def test_micro_mode_does_not_require_or_stage_normalization(tmp_path):
    config = replace(make_config(tmp_path), analysis_mode="micro", read_pairs=())

    prepare, metapop = run_votu_diversity(config, dry_run=True)

    assert config.staged_norm_file not in prepare.expected_outputs
    assert "--norm" not in metapop.argv


def test_full_mode_still_requires_normalization(tmp_path):
    config = replace(make_config(tmp_path), read_pairs=())

    with pytest.raises(ValueError, match="full analysis requires"):
        run_votu_diversity(config, dry_run=True)


def test_metapop_parameter_boundaries_are_checked_before_execution(tmp_path):
    with pytest.raises(ValueError, match="49.9"):
        run_votu_diversity(
            replace(make_config(tmp_path), truncation=49.91),
            dry_run=True,
        )
    with pytest.raises(ValueError, match="must be positive"):
        run_votu_diversity(
            replace(make_config(tmp_path), minimum_bases_for_detection=0),
            dry_run=True,
        )


def test_mode_specific_metapop_output_validation(tmp_path):
    bam_dir = tmp_path / "input_bams"
    bam_dir.mkdir()
    (bam_dir / "Sample1.bam").write_bytes(b"bam")
    metapop_dir = tmp_path / "MetaPop"
    required = (
        metapop_dir / "01.Genomes_and_Genes" / "all_genomes.fasta",
        metapop_dir / "01.Genomes_and_Genes" / "all_genomes.fasta.fai",
        metapop_dir / "03.Breadth_and_Depth" / "Sample1_breadth_and_depth.tsv",
        metapop_dir / "04.Depth_per_Pos" / "Sample1_depth_per_pos.tsv",
        metapop_dir / "10.Microdiversity" / "global_contig_microdiversity.tsv",
        metapop_dir / "10.Microdiversity" / "local_contig_microdiversity.tsv",
        metapop_dir / "11.Macrodiversity" / "raw_abundances_table.tsv",
        metapop_dir / "11.Macrodiversity" / "normalized_abundances_table.tsv",
        metapop_dir / "11.Macrodiversity" / "Alpha_diveristy_stats.tsv",
        metapop_dir / "12.Visualizations" / "summary.pdf",
    )
    for path in required:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("result\n", encoding="utf-8")
    args = Namespace(
        input_samples=bam_dir,
        analysis_mode="full",
        no_visualization=False,
    )

    validation = validate_metapop_outputs(args, metapop_dir)

    assert validation["samples"] == ["Sample1"]
    assert validation["visualization_file_count"] == 1
    (metapop_dir / "11.Macrodiversity" / "normalized_abundances_table.tsv").unlink()
    with pytest.raises(RuntimeError, match="full outputs"):
        validate_metapop_outputs(args, metapop_dir)


def test_environment_preflight_fails_before_input_processing(monkeypatch):
    monkeypatch.setattr(
        "MetaVirome.scripts.prepare_metapop_inputs.shutil.which",
        lambda name: None,
    )

    with pytest.raises(FileNotFoundError, match="metapop.*samtools.*Rscript"):
        validate_metapop_environment()


def test_external_tool_wrapper_records_every_nonzero_exit(tmp_path):
    wrapper = tmp_path / "Rscript"
    shell_wrapper(
        wrapper,
        Path("/opt/metapop/bin/Rscript"),
        Path("/opt/metapop/bin/samtools"),
        tmp_path / "external_tool_failures.log",
    )

    content = wrapper.read_text(encoding="utf-8")
    assert "if [[ $status -ne 0 ]]" in content
    assert "failed with status" in content
    assert "arguments:" in content


def test_resume_rechecks_files_recorded_by_completion_marker(tmp_path):
    config = make_config(tmp_path)
    breadth = config.metapop_output_dir / "03.Breadth_and_Depth" / "Sample1_breadth_and_depth.tsv"
    depth = config.metapop_output_dir / "04.Depth_per_Pos" / "Sample1_depth_per_pos.tsv"
    mode_outputs = (
        config.metapop_output_dir / "10.Microdiversity" / "global_contig_microdiversity.tsv",
        config.metapop_output_dir / "10.Microdiversity" / "local_contig_microdiversity.tsv",
        config.metapop_output_dir / "11.Macrodiversity" / "raw_abundances_table.tsv",
        config.metapop_output_dir / "11.Macrodiversity" / "normalized_abundances_table.tsv",
        config.metapop_output_dir / "11.Macrodiversity" / "Alpha_diveristy_stats.tsv",
    )
    visualization = config.metapop_output_dir / "12.Visualizations" / "summary.pdf"
    for path in (breadth, depth, *mode_outputs, visualization):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("result\n", encoding="utf-8")
    config.completion_marker.parent.mkdir(parents=True, exist_ok=True)
    config.completion_marker.write_text(
        json.dumps(
            {
                "status": "completed",
                "analysis_mode": "full",
                "output_validation": {
                    "preprocessing_files": [str(breadth), str(depth)],
                    "mode_required_files": [str(path) for path in mode_outputs],
                    "visualization_files": [str(visualization)],
                },
            }
        ),
        encoding="utf-8",
    )

    assert _metapop_result_is_valid(config)
    mode_outputs[0].unlink()
    assert not _metapop_result_is_valid(config)


def test_cli_help_exposes_detailed_metapop_parameters():
    try:
        from click.testing import CliRunner
        from MetaVirome.votus_diversity.cli import votu_diversity_cmd
    except ImportError:
        return

    result = CliRunner().invoke(votu_diversity_cmd, ["--help"])

    assert result.exit_code == 0
    assert "--mapping-dir" in result.output
    assert "--norm-file" in result.output
    assert "--analysis-mode" in result.output
    assert "--metapop-id-min" in result.output
    assert "--metapop-min-obs" in result.output
    assert "--metapop-no-viz" in result.output
    assert "07_votu_diversity" in result.output
    assert "0<=x<=49.9" in result.output
    assert "Micro and preprocess modes do not require" in " ".join(result.output.split())
    assert "      -> select samples and build the normalization table" in result.output
    assert "    Explicit:  repeat -b for BAM files/directories" in result.output


def test_missing_mapping_error_lists_only_supported_recovery_options(tmp_path):
    votus = tmp_path / "02_votus_cluster" / "vOTUs.fasta"
    votus.parent.mkdir()
    votus.write_text(">vOTU_1\nACGT\n", encoding="utf-8")

    with pytest.raises(FileNotFoundError) as error:
        discover_votu_mapping_bams(votus, tmp_path / "07_votu_diversity")

    message = str(error.value)
    assert "--votu-mapping-dir" in message
    assert "--bam-input" in message
    assert "--coverage-table" not in message
    assert "--input-reads" not in message


def test_metapop_scripts_use_english_comments_only():
    scripts = Path(__file__).resolve().parents[1] / "MetaVirome" / "scripts"
    source = "\n".join(
        (scripts / name).read_text(encoding="utf-8")
        for name in ("prepare_metapop_inputs.py", "run_metapop.py")
    )
    assert "MetaPop" in source
    assert not any("\u4e00" <= character <= "\u9fff" for character in source)
