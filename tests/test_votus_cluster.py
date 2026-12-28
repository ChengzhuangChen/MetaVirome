import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from MetaVirome.config import MODULE_ENVIRONMENTS
from MetaVirome.core.executor import CondaExecutor
from MetaVirome.scripts import (
    filter_checkv_sequences,
    finalize_votu_outputs,
    run_checkv,
    run_mmseqs_votu_cluster,
)
from MetaVirome.votus_cluster.workflow import (
    MAIN_RUN_VOTUS_CLUSTER_PROFILE,
    VOTUClusterConfig,
    build_votus_cluster_commands,
    run_votus_cluster,
)


def write_fasta(path, records):
    with path.open("w", encoding="utf-8") as handle:
        for identifier, sequence in records:
            handle.write(f">{identifier}\n{sequence}\n")


def make_config(tmp_path):
    input_fasta = tmp_path / "final_virus_contigs.fasta"
    write_fasta(input_fasta, [("virus1", "A" * 1000), ("virus2", "C" * 1000)])
    db_root = tmp_path / "MetaVirome_db"
    (db_root / "checkv_db").mkdir(parents=True)
    env_root = tmp_path / "envs"
    (env_root / "Virome-CheckV").mkdir(parents=True)
    (env_root / "Virome-MMseqs2").mkdir(parents=True)
    return VOTUClusterConfig(
        input_viruses=input_fasta,
        output_dir=tmp_path / "votus",
        database_root=db_root,
        conda_environment_root=env_root,
    )


def test_default_command_chain_and_path_resolution(tmp_path):
    config = make_config(tmp_path)
    commands = build_votus_cluster_commands(config)

    assert MODULE_ENVIRONMENTS["votus-cluster"] == (
        "Virome-CheckV",
        "Virome-MMseqs2",
    )
    assert MAIN_RUN_VOTUS_CLUSTER_PROFILE["mmseqs_min_seq_id"] == 0.95
    assert MAIN_RUN_VOTUS_CLUSTER_PROFILE["mmseqs_coverage"] == 0.85
    assert MAIN_RUN_VOTUS_CLUSTER_PROFILE["mmseqs_cluster_reassign"] is True
    for parameter, value in MAIN_RUN_VOTUS_CLUSTER_PROFILE.items():
        if parameter != "filter_rule":
            assert getattr(config, parameter) == value
    assert config.checkv_database == tmp_path / "MetaVirome_db" / "checkv_db"
    assert [command.name for command in commands] == [
        "Initial CheckV quality assessment",
        "Filter viruses using CheckV evidence",
        "MMseqs2 nucleotide vOTU clustering",
        "Publish canonical vOTU outputs",
        "Final CheckV quality assessment for vOTUs",
    ]
    assert commands[0].environment.name == "Virome-CheckV"
    assert commands[1].environment.name == "Virome-CheckV"
    assert commands[2].environment.name == "Virome-MMseqs2"
    assert commands[3].environment.name == "Virome-MMseqs2"
    assert commands[4].environment.name == "Virome-CheckV"

    mmseqs = commands[2].argv
    assert mmseqs[mmseqs.index("--min-seq-id") + 1] == "0.95"
    assert mmseqs[mmseqs.index("--coverage") + 1] == "0.85"
    assert mmseqs[mmseqs.index("--cov-mode") + 1] == "1"
    assert mmseqs[mmseqs.index("--cluster-mode") + 1] == "2"
    assert mmseqs[mmseqs.index("--evalue") + 1] == "1e-05"
    assert "--no-cluster-reassign" not in mmseqs
    assert config.final_fasta in commands[3].expected_outputs
    assert config.final_quality_summary in commands[4].expected_outputs
    assert "--require-complete-id-match" in commands[4].argv


def test_mainrun_stages_split_curating_from_post_binning_clustering(tmp_path):
    base = make_config(tmp_path)
    curate = VOTUClusterConfig(
        input_viruses=base.input_viruses,
        output_dir=base.output_dir,
        database_root=base.database_root,
        conda_environment_root=base.conda_environment_root,
        stage="curate",
    )
    assert [command.name for command in build_votus_cluster_commands(curate)] == [
        "Initial CheckV quality assessment", "Filter viruses using CheckV evidence"
    ]
    catalog = tmp_path / "catalog.fasta"
    write_fasta(catalog, [("vMAG_1", "A" * 3000)])
    cluster = VOTUClusterConfig(
        input_viruses=catalog,
        output_dir=base.output_dir,
        database_root=base.database_root,
        conda_environment_root=base.conda_environment_root,
        stage="cluster",
    )
    commands = build_votus_cluster_commands(cluster)
    assert [command.name for command in commands] == [
        "MMseqs2 nucleotide vOTU clustering", "Publish canonical vOTU outputs",
        "Final CheckV quality assessment for vOTUs",
    ]
    assert str(catalog) in commands[0].argv
    assert str(catalog) in commands[1].argv


def test_cluster_stage_selects_long_linked_representatives_for_checkv(tmp_path):
    base = make_config(tmp_path)
    catalog = tmp_path / "catalog.fasta"
    checkv_catalog = tmp_path / "catalog.checkv.fasta"
    write_fasta(catalog, [("vMAG_1", "AAAANNNNCCCC"), ("Unbinned_1", "GGGG")])
    write_fasta(
        checkv_catalog,
        [("vMAG_1", "AAAA" + "N" * 1500 + "CCCC"), ("Unbinned_1", "GGGG")],
    )
    config = VOTUClusterConfig(
        input_viruses=catalog,
        checkv_input_fasta=checkv_catalog,
        output_dir=base.output_dir,
        database_root=base.database_root,
        conda_environment_root=base.conda_environment_root,
        stage="cluster",
    )
    commands = build_votus_cluster_commands(config)
    assert [command.name for command in commands] == [
        "MMseqs2 nucleotide vOTU clustering",
        "Publish canonical vOTU outputs",
        "Select CheckV-linked vOTU representatives",
        "Final CheckV quality assessment for vOTUs",
    ]
    assert str(checkv_catalog) in commands[2].argv
    assert str(config.final_checkv_input) in commands[3].argv


def test_final_checkv_requires_exact_input_identifier_coverage(tmp_path):
    input_fasta = tmp_path / "vOTUs.fasta"
    write_fasta(input_fasta, [("votu1", "A" * 1000), ("votu2", "C" * 1000)])
    quality = tmp_path / "quality_summary.tsv"
    quality.write_text(
        "contig_id\tviral_genes\thost_genes\tprovirus\n"
        "votu1\t1\t0\tNo\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="identifiers do not match"):
        run_checkv.validate_quality_summary(
            quality,
            run_checkv.fasta_identifiers(input_fasta),
        )


def test_optional_mmseqs_and_tmp_parameters_are_forwarded(tmp_path):
    base = make_config(tmp_path)
    config = VOTUClusterConfig(
        input_viruses=base.input_viruses,
        output_dir=base.output_dir,
        database_root=base.database_root,
        conda_environment_root=base.conda_environment_root,
        checkv_remove_tmp=False,
        checkv_filter_host_evidence=False,
        checkv_require_viral_genes=True,
        checkv_min_completeness=50.0,
        checkv_remove_missing_completeness=True,
        checkv_max_contamination=10.0,
        checkv_allowed_qualities="Complete,High-quality",
        mmseqs_min_seq_id=0.97,
        mmseqs_coverage=0.9,
        mmseqs_cov_mode=0,
        mmseqs_cluster_mode=3,
        mmseqs_evalue=1e-10,
        mmseqs_cluster_reassign=False,
        mmseqs_sensitivity=7.0,
        mmseqs_kmer_size=15,
        mmseqs_max_seqs=1000,
        mmseqs_seq_id_mode=1,
        mmseqs_min_aln_len=500,
        mmseqs_single_step_clustering=True,
        mmseqs_split_memory_limit="32g",
        mmseqs_db_load_mode=2,
        mmseqs_mask_mode=1,
        mmseqs_mask_lower_case=True,
        mmseqs_verbosity=3,
        keep_mmseqs_tmp=True,
    )
    commands = build_votus_cluster_commands(config)

    assert "--keep-tmp" in commands[0].argv
    assert "--keep-tmp" in commands[4].argv
    assert "--no-host-evidence-filter" in commands[1].argv
    assert "--require-viral-genes" in commands[1].argv
    assert "--min-completeness" in commands[1].argv
    assert "--remove-missing-completeness" in commands[1].argv
    assert "--max-contamination" in commands[1].argv
    assert "--allowed-qualities" in commands[1].argv
    assert "--no-cluster-reassign" in commands[2].argv
    assert "--keep-tmp" in commands[2].argv
    assert "--sensitivity" in commands[2].argv
    assert "--kmer-size" in commands[2].argv
    assert "--max-seqs" in commands[2].argv
    assert "--seq-id-mode" in commands[2].argv
    assert "--min-aln-len" in commands[2].argv
    assert "--single-step-clustering" in commands[2].argv
    assert "--split-memory-limit" in commands[2].argv
    assert commands[2].argv[commands[2].argv.index("--split-memory-limit") + 1] == "32G"
    assert "--db-load-mode" in commands[2].argv
    assert "--mask-mode" in commands[2].argv
    assert "--mask-lower-case" in commands[2].argv
    assert "0.97" in commands[2].argv
    assert "0.9" in commands[2].argv


def test_default_filter_excludes_undetermined_even_with_viral_genes(tmp_path):
    input_fasta = tmp_path / "viruses.fasta"
    quality = tmp_path / "quality_summary.tsv"
    output = tmp_path / "filtered.fasta"
    output_quality = tmp_path / "filtered_quality.tsv"
    removed = tmp_path / "removed.ids.txt"
    summary = tmp_path / "summary.tsv"
    write_fasta(
        input_fasta,
        [("remove_host", "AAAA"), ("remove_provirus", "CCCC"),
         ("remove_unknown", "ATAT"), ("keep_viral", "GGGG"), ("keep_low", "TTTT")],
    )
    quality.write_text(
        "contig_id\tviral_genes\thost_genes\tprovirus\tcheckv_quality\n"
        "remove_host\t0\t2\tNo\tLow-quality\n"
        "remove_provirus\t0\t0\tYes\tNot-determined\n"
        "remove_unknown\t2\t0\tNo\tNot-determined\n"
        "keep_viral\t1\t8\tYes\tLow-quality\n"
        "keep_low\t0\t0\tNo\tLow-quality\n",
        encoding="utf-8",
    )
    argv = [
        "filter_checkv_sequences.py",
        "--quality-tsv", str(quality),
        "--input-fasta", str(input_fasta),
        "--output-fasta", str(output),
        "--output-quality-tsv", str(output_quality),
        "--removed-ids", str(removed),
        "--summary", str(summary),
    ]
    with patch.object(sys, "argv", argv):
        assert filter_checkv_sequences.main() == 0

    filtered = output.read_text(encoding="utf-8")
    assert ">remove_host" not in filtered
    assert ">remove_provirus" not in filtered
    assert ">remove_unknown" not in filtered
    assert "remove_unknown" not in output_quality.read_text(encoding="utf-8")
    assert ">keep_viral" in filtered
    assert ">keep_low" in filtered
    assert removed.read_text(encoding="utf-8").splitlines() == [
        "remove_host",
        "remove_provirus",
        "remove_unknown",
    ]
    assert "viral_genes_0_and_host_genes_gt_0" in summary.read_text(
        encoding="utf-8"
    )


def test_optional_checkv_quality_filters_are_combined_and_audited(tmp_path):
    input_fasta = tmp_path / "viruses.fasta"
    quality = tmp_path / "quality_summary.tsv"
    output = tmp_path / "filtered.fasta"
    output_quality = tmp_path / "filtered_quality.tsv"
    removed = tmp_path / "removed.ids.txt"
    summary = tmp_path / "summary.tsv"
    write_fasta(
        input_fasta,
        [
            ("keep", "AAAA"),
            ("low_complete", "CCCC"),
            ("high_contamination", "GGGG"),
            ("missing", "TTTT"),
            ("wrong_quality", "ACAC"),
        ],
    )
    quality.write_text(
        "contig_id\tviral_genes\thost_genes\tprovirus\tcheckv_quality\tcompleteness\tcontamination\n"
        "keep\t2\t0\tNo\tHigh-quality\t95\t1\n"
        "low_complete\t2\t0\tNo\tMedium-quality\t45\t1\n"
        "high_contamination\t2\t0\tNo\tHigh-quality\t95\t20\n"
        "missing\t2\t0\tNo\tNot-determined\tNA\tNA\n"
        "wrong_quality\t2\t0\tNo\tLow-quality\t75\t1\n",
        encoding="utf-8",
    )
    argv = [
        "filter_checkv_sequences.py",
        "--quality-tsv", str(quality),
        "--input-fasta", str(input_fasta),
        "--output-fasta", str(output),
        "--output-quality-tsv", str(output_quality),
        "--removed-ids", str(removed),
        "--summary", str(summary),
        "--min-completeness", "50",
        "--remove-missing-completeness",
        "--max-contamination", "10",
        "--allowed-qualities", "Complete,High-quality,Medium-quality",
    ]
    with patch.object(sys, "argv", argv):
        assert filter_checkv_sequences.main() == 0

    assert output.read_text(encoding="utf-8").count(">") == 1
    assert ">keep" in output.read_text(encoding="utf-8")
    summary_text = summary.read_text(encoding="utf-8")
    assert "completeness_below_threshold" in summary_text
    assert "completeness_missing" in summary_text
    assert "contamination_above_threshold" in summary_text
    assert "checkv_quality_not_allowed" in summary_text


def test_checkv_identifier_mismatch_stops_after_writing_diagnostics(tmp_path):
    input_fasta = tmp_path / "viruses.fasta"
    quality = tmp_path / "quality_summary.tsv"
    output = tmp_path / "filtered.fasta"
    output_quality = tmp_path / "filtered_quality.tsv"
    removed = tmp_path / "removed.ids.txt"
    summary = tmp_path / "summary.tsv"
    write_fasta(input_fasta, [("matched", "AAAA"), ("missing_checkv", "CCCC")])
    quality.write_text(
        "contig_id\tviral_genes\thost_genes\tprovirus\tcheckv_quality\n"
        "matched\t1\t0\tNo\tHigh-quality\n"
        "missing_fasta\t1\t0\tNo\tHigh-quality\n",
        encoding="utf-8",
    )
    argv = [
        "filter_checkv_sequences.py",
        "--quality-tsv", str(quality),
        "--input-fasta", str(input_fasta),
        "--output-fasta", str(output),
        "--output-quality-tsv", str(output_quality),
        "--removed-ids", str(removed),
        "--summary", str(summary),
    ]

    with patch.object(sys, "argv", argv):
        with pytest.raises(RuntimeError, match="identifiers do not match"):
            filter_checkv_sequences.main()

    assert ">matched" in output.read_text(encoding="utf-8")
    assert ">missing_checkv" not in output.read_text(encoding="utf-8")
    assert output_quality.is_file()
    assert removed.is_file()
    summary_text = summary.read_text(encoding="utf-8")
    assert "checkv_ids_missing_in_fasta\t1" in summary_text
    assert "fasta_ids_missing_in_checkv\t1" in summary_text


def test_all_filtered_sequences_write_audit_files_before_failure(tmp_path):
    input_fasta = tmp_path / "viruses.fasta"
    quality = tmp_path / "quality_summary.tsv"
    output = tmp_path / "filtered.fasta"
    output_quality = tmp_path / "filtered_quality.tsv"
    removed = tmp_path / "removed.ids.txt"
    summary = tmp_path / "summary.tsv"
    write_fasta(input_fasta, [("host_like", "AAAA")])
    quality.write_text(
        "contig_id\tviral_genes\thost_genes\tprovirus\tcheckv_quality\n"
        "host_like\t0\t2\tNo\tLow-quality\n",
        encoding="utf-8",
    )
    argv = [
        "filter_checkv_sequences.py",
        "--quality-tsv", str(quality),
        "--input-fasta", str(input_fasta),
        "--output-fasta", str(output),
        "--output-quality-tsv", str(output_quality),
        "--removed-ids", str(removed),
        "--summary", str(summary),
    ]

    with patch.object(sys, "argv", argv):
        with pytest.raises(RuntimeError, match="removed every input sequence"):
            filter_checkv_sequences.main()

    assert output.read_text(encoding="utf-8") == ""
    assert output_quality.read_text(encoding="utf-8").startswith("contig_id\t")
    assert removed.read_text(encoding="utf-8") == "host_like\n"
    assert "kept_fasta_records\t0" in summary.read_text(encoding="utf-8")


def test_finalize_validates_members_and_publishes_canonical_outputs(tmp_path):
    filtered = tmp_path / "filtered.fasta"
    representatives = tmp_path / "raw_rep_seq.fasta"
    clusters = tmp_path / "raw_cluster.tsv"
    output = tmp_path / "vOTUs.fasta"
    output_clusters = tmp_path / "vOTU_clusters.tsv"
    summary = tmp_path / "vOTU_clustering_summary.tsv"
    write_fasta(filtered, [("virus1", "AAAA"), ("virus2", "AAAT"), ("virus3", "CCCC")])
    write_fasta(representatives, [("virus1", "AAAA"), ("virus3", "CCCC")])
    clusters.write_text(
        "virus1\tvirus1\nvirus1\tvirus2\nvirus3\tvirus3\n",
        encoding="utf-8",
    )
    argv = [
        "finalize_votu_outputs.py",
        "--input-fasta", str(filtered),
        "--representative-fasta", str(representatives),
        "--cluster-tsv", str(clusters),
        "--output-fasta", str(output),
        "--output-clusters", str(output_clusters),
        "--summary", str(summary),
    ]
    with patch.object(sys, "argv", argv):
        assert finalize_votu_outputs.main() == 0

    assert output.read_text(encoding="utf-8") == representatives.read_text(
        encoding="utf-8"
    )
    assert output_clusters.read_text(encoding="utf-8").startswith(
        "representative_id\tmember_id\n"
    )
    assert "votu_representative_sequences\t2" in summary.read_text(
        encoding="utf-8"
    )


def test_mmseqs_wrapper_translates_advanced_options_to_official_flags(tmp_path):
    input_fasta = tmp_path / "filtered.fasta"
    prefix = tmp_path / "mmseqs" / "votus"
    temporary = tmp_path / "mmseqs" / "tmp"
    write_fasta(input_fasta, [("virus1", "AAAA")])
    captured = []

    def fake_run(command, check=False):
        captured.extend(command)
        Path(f"{prefix}_rep_seq.fasta").write_text(
            ">virus1\nAAAA\n", encoding="utf-8"
        )
        Path(f"{prefix}_cluster.tsv").write_text(
            "virus1\tvirus1\n", encoding="utf-8"
        )
        return subprocess.CompletedProcess(command, 0)

    argv = [
        "run_mmseqs_votu_cluster.py",
        "--input", str(input_fasta),
        "--output-prefix", str(prefix),
        "--tmp-dir", str(temporary),
        "--no-cluster-reassign",
        "--sensitivity", "7.0",
        "--kmer-size", "15",
        "--max-seqs", "1000",
        "--seq-id-mode", "1",
        "--min-aln-len", "500",
        "--single-step-clustering",
        "--split-memory-limit", "32G",
        "--db-load-mode", "2",
        "--mask-mode", "1",
        "--mask-lower-case", "1",
    ]
    with patch.object(sys, "argv", argv):
        with patch.object(
            run_mmseqs_votu_cluster.shutil,
            "which",
            return_value="/env/bin/mmseqs",
        ):
            with patch.object(
                run_mmseqs_votu_cluster.subprocess,
                "run",
                side_effect=fake_run,
            ):
                assert run_mmseqs_votu_cluster.main() == 0

    for option in (
        "-s",
        "-k",
        "--max-seqs",
        "--seq-id-mode",
        "--min-aln-len",
        "--single-step-clustering",
        "--split-memory-limit",
        "--db-load-mode",
        "--mask",
        "--mask-lower-case",
    ):
        assert option in captured
    assert "--cluster-reassign" not in captured


class CreatingExecutor:
    def __init__(self):
        self.ran = []

    def validate(self, command):
        assert command.environment.is_dir()
        assert command.work_dir.is_dir()

    def run(self, command, dry_run=False):
        self.ran.append(command.name)
        for output in command.expected_outputs:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text("test output\n", encoding="utf-8")
        step_manifest = command.log_file.with_suffix(command.log_file.suffix + ".json")
        step_manifest.parent.mkdir(parents=True, exist_ok=True)
        step_manifest.write_text(
            json.dumps(
                {
                    "status": "completed",
                    "expected_outputs": [
                        str(path) for path in command.expected_outputs
                    ],
                    "output_validation": CondaExecutor._output_details(
                        command.expected_outputs
                    ),
                }
            ),
            encoding="utf-8",
        )


def test_workflow_completes_and_identical_resume_skips_all_steps(tmp_path):
    config = make_config(tmp_path)
    first_executor = CreatingExecutor()
    commands = run_votus_cluster(config, executor=first_executor)

    assert first_executor.ran == [command.name for command in commands]
    manifest = json.loads(
        (config.output_dir / "votus_cluster_run.json").read_text(encoding="utf-8")
    )
    assert manifest["status"] == "completed"
    assert len(manifest["executed_steps"]) == 5

    resume_executor = CreatingExecutor()
    run_votus_cluster(config, executor=resume_executor, resume=True)
    assert resume_executor.ran == []
    resumed = json.loads(
        (config.output_dir / "votus_cluster_run.json").read_text(encoding="utf-8")
    )
    assert len(resumed["skipped_steps"]) == 5


def test_resume_reruns_an_incomplete_step_and_every_downstream_step(tmp_path):
    config = make_config(tmp_path)
    run_votus_cluster(config, executor=CreatingExecutor())
    (config.output_dir / "mmseqs" / "votus_cluster.tsv").unlink()

    resume_executor = CreatingExecutor()
    run_votus_cluster(config, executor=resume_executor, resume=True)

    assert resume_executor.ran == [
        "MMseqs2 nucleotide vOTU clustering",
        "Publish canonical vOTU outputs",
        "Final CheckV quality assessment for vOTUs",
    ]
    manifest = json.loads(
        (config.output_dir / "votus_cluster_run.json").read_text(encoding="utf-8")
    )
    assert manifest["skipped_steps"] == [
        "Initial CheckV quality assessment",
        "Filter viruses using CheckV evidence",
    ]


def test_resume_reruns_tampered_step_and_every_downstream_step(tmp_path):
    config = make_config(tmp_path)
    run_votus_cluster(config, executor=CreatingExecutor())
    tampered = config.output_dir / "mmseqs" / "votus_cluster.tsv"
    tampered.write_text("tampered\n", encoding="utf-8")

    resume_executor = CreatingExecutor()
    run_votus_cluster(config, executor=resume_executor, resume=True)

    assert resume_executor.ran == [
        "MMseqs2 nucleotide vOTU clustering",
        "Publish canonical vOTU outputs",
        "Final CheckV quality assessment for vOTUs",
    ]


def test_resume_rejects_changed_clustering_parameters(tmp_path):
    config = make_config(tmp_path)
    run_votus_cluster(config, executor=CreatingExecutor())
    changed = VOTUClusterConfig(
        input_viruses=config.input_viruses,
        output_dir=config.output_dir,
        database_root=config.database_root,
        conda_environment_root=config.conda_environment_root,
        mmseqs_min_seq_id=0.97,
    )
    executor = CreatingExecutor()
    try:
        run_votus_cluster(changed, executor=executor, resume=True)
    except RuntimeError as error:
        assert "configuration" in str(error)
    else:
        raise AssertionError("Changed clustering settings must not resume old results")
    assert executor.ran == []


def test_all_environments_are_checked_before_first_step(tmp_path):
    config = make_config(tmp_path)
    (config.conda_environment_root / "Virome-MMseqs2").rmdir()
    executor = CreatingExecutor()
    try:
        run_votus_cluster(config, executor=executor)
    except FileNotFoundError as error:
        assert "Virome-MMseqs2" in str(error)
    else:
        raise AssertionError("A missing MMseqs2 environment must fail preflight")
    assert executor.ran == []
    manifest = json.loads(
        (config.output_dir / "votus_cluster_run.json").read_text(encoding="utf-8")
    )
    assert manifest["status"] == "failed"


def test_help_source_is_detailed_english_and_exposes_all_options():
    cli_source = (
        Path(__file__).parents[1]
        / "MetaVirome"
        / "votus_cluster"
        / "cli.py"
    ).read_text(encoding="utf-8")
    for option in (
        "--input_viruses",
        "--output_dir",
        "--db_dir",
        "--conda_env_dir",
        "--mmseqs-min-seq-id",
        "--mmseqs-coverage",
        "--mmseqs-cov-mode",
        "--mmseqs-cluster-mode",
        "--mmseqs-evalue",
        "--checkv-min-completeness",
        "--checkv-max-contamination",
        "--checkv-allowed-qualities",
        "--mmseqs-sensitivity",
        "--mmseqs-kmer-size",
        "--mmseqs-max-seqs",
        "--mmseqs-seq-id-mode",
        "--mmseqs-min-aln-len",
        "--mmseqs-cluster-steps",
        "--mmseqs-single-step-clustering",
        "--mmseqs-split-memory-limit",
        "--mmseqs-db-load-mode",
        "--mmseqs-mask-mode",
        "--resume",
        "--force",
    ):
        assert option in cli_source
    assert "WORKFLOW:" in cli_source
    assert "Detailed English diagnostics" in cli_source
    assert not any("\u4e00" <= character <= "\u9fff" for character in cli_source)
