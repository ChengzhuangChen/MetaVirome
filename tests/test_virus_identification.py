from argparse import Namespace
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

from MetaVirome.core.executor import (
    CommandExecutionError,
    CommandSpec,
    CondaExecutor,
)
from MetaVirome.scripts.run_genomad import build_command as build_genomad_command
from MetaVirome.scripts.filter_contigs_by_length import filter_fasta
from MetaVirome.scripts.run_vibrant import build_command as build_vibrant_command
from MetaVirome.scripts.run_vibrant import (
    ensure_expected_output,
    validate_vibrant_input,
)
from MetaVirome.scripts.run_virsorter2 import (
    build_command as build_virsorter2_command,
)
from MetaVirome.virus_identification.consensus import build_consensus
from MetaVirome.virus_identification.workflow import (
    MAIN_RUN_IDENTIFICATION_PROFILE,
    VirusIdentificationConfig,
    build_virus_identification_commands,
    filtered_input_path,
    prepare_output_directory,
    required_database_paths,
    run_virus_identification,
    virsorter2_dramv_result_paths,
)


def write_fasta(path, records):
    with path.open("w", encoding="utf-8") as handle:
        for header, sequence in records:
            handle.write(f">{header}\n{sequence}\n")


def test_two_of_three_consensus_maps_tool_specific_headers(tmp_path):
    input_fasta = tmp_path / "contigs.fasta"
    vibrant = tmp_path / "vibrant.fna"
    virsorter2 = tmp_path / "virsorter.fa"
    genomad = tmp_path / "genomad.fna"
    write_fasta(
        input_fasta,
        [("contig1", "AAAA"), ("contig2", "CCCC"), ("contig3", "GGGG")],
    )
    write_fasta(vibrant, [("contig1_fragment_1", "AA")])
    write_fasta(
        virsorter2,
        [("contig1||full", "AAAA"), ("contig2||full", "CCCC")],
    )
    write_fasta(
        genomad,
        [("contig2|provirus_1", "CC"), ("contig3", "GGGG")],
    )

    result = build_consensus(
        input_fasta,
        {"VIBRANT": vibrant, "VirSorter2": virsorter2, "geNomad": genomad},
        tmp_path / "consensus",
        2,
    )

    assert result.consensus_count == 2
    assert result.unmatched_count == 0
    final_text = result.final_fasta.read_text(encoding="utf-8")
    assert ">contig1" in final_text
    assert ">contig2" in final_text
    assert ">contig3" not in final_text


def test_nonempty_prediction_with_no_mappable_headers_fails(tmp_path):
    input_fasta = tmp_path / "contigs.fasta"
    prediction = tmp_path / "vibrant.fna"
    write_fasta(input_fasta, [("contig1", "A" * 1000)])
    write_fasta(prediction, [("unknown_contig", "C" * 1000)])

    try:
        build_consensus(
            input_fasta,
            {"VIBRANT": prediction},
            tmp_path / "consensus",
            1,
        )
    except ValueError as error:
        assert "could be mapped back" in str(error)
    else:
        raise AssertionError("Completely unmappable prediction headers must fail")


def test_three_tool_intersection_keeps_only_three_of_three_calls(tmp_path):
    input_fasta = tmp_path / "contigs.fasta"
    vibrant = tmp_path / "vibrant.fna"
    virsorter2 = tmp_path / "virsorter.fa"
    genomad = tmp_path / "genomad.fna"
    write_fasta(
        input_fasta,
        [("contig1", "AAAA"), ("contig2", "CCCC"), ("contig3", "GGGG")],
    )
    write_fasta(vibrant, [("contig1", "AAAA"), ("contig2", "CCCC")])
    write_fasta(
        virsorter2,
        [("contig1||full", "AAAA"), ("contig2||full", "CCCC")],
    )
    write_fasta(genomad, [("contig1", "AAAA"), ("contig3", "GGGG")])

    result = build_consensus(
        input_fasta,
        {"VIBRANT": vibrant, "VirSorter2": virsorter2, "geNomad": genomad},
        tmp_path / "intersection",
        3,
        result_prefix="intersection_3of3",
        summary_label="intersection_3of3",
    )

    assert result.consensus_count == 1
    assert result.consensus_fasta.name == "intersection_3of3.fasta"
    assert result.consensus_ids.name == "intersection_3of3.ids.txt"
    final_text = result.final_fasta.read_text(encoding="utf-8")
    assert ">contig1" in final_text
    assert ">contig2" not in final_text
    assert ">contig3" not in final_text
    assert "intersection_3of3\t1" in result.relationship_summary.read_text(
        encoding="utf-8"
    )


def test_three_tool_union_keeps_calls_from_any_method(tmp_path):
    input_fasta = tmp_path / "contigs.fasta"
    vibrant = tmp_path / "vibrant.fna"
    virsorter2 = tmp_path / "virsorter.fa"
    genomad = tmp_path / "genomad.fna"
    write_fasta(
        input_fasta,
        [
            ("contig1", "AAAA"),
            ("contig2", "CCCC"),
            ("contig3", "GGGG"),
            ("contig4", "TTTT"),
        ],
    )
    write_fasta(vibrant, [("contig1", "AAAA")])
    write_fasta(virsorter2, [("contig2||full", "CCCC")])
    write_fasta(genomad, [("contig3", "GGGG")])

    result = build_consensus(
        input_fasta,
        {"VIBRANT": vibrant, "VirSorter2": virsorter2, "geNomad": genomad},
        tmp_path / "union",
        1,
        result_prefix="union_1of3",
        summary_label="union_1of3",
    )

    assert result.consensus_count == 3
    assert result.consensus_fasta.name == "union_1of3.fasta"
    assert result.consensus_ids.name == "union_1of3.ids.txt"
    final_text = result.final_fasta.read_text(encoding="utf-8")
    assert ">contig1" in final_text
    assert ">contig2" in final_text
    assert ">contig3" in final_text
    assert ">contig4" not in final_text
    assert "union_1of3\t3" in result.relationship_summary.read_text(
        encoding="utf-8"
    )


def test_single_method_uses_minimum_support_one(tmp_path):
    config = VirusIdentificationConfig(
        input_contigs=tmp_path / "contigs.fasta",
        output_dir=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
        methods="gn",
    )
    commands = build_virus_identification_commands(config)

    assert config.minimum_support == 1
    assert len(commands) == 3
    assert commands[0].name == "Filter input contigs by length"
    assert commands[1].environment == tmp_path / "envs" / "Virome-geNomad"
    assert commands[-1].environment == tmp_path / "envs" / "MetaVirome"
    assert "geNomad=" in " ".join(commands[-1].argv)
    assert config.result_prefix == "genomad_only"
    assert "genomad_only" in commands[-1].argv
    assert (
        tmp_path / "out" / "consensus" / "genomad_only.fasta"
        in commands[-1].expected_outputs
    )


def test_int_method_builds_three_tool_intersection_step(tmp_path):
    config = VirusIdentificationConfig(
        input_contigs=tmp_path / "contigs.fasta",
        output_dir=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
        methods="int",
    )
    commands = build_virus_identification_commands(config)

    assert config.selected_methods == ("VIBRANT", "VirSorter2", "geNomad")
    assert config.minimum_support == 3
    assert config.result_prefix == "intersection_3of3"
    assert len(commands) == 5
    assert commands[-1].name == "Virus identification three-tool intersection"
    assert "build_virus_intersection.py" in commands[-1].argv[1]
    assert "--minimum-support" not in commands[-1].argv
    assert (
        tmp_path / "out" / "consensus" / "intersection_3of3.fasta"
        in commands[-1].expected_outputs
    )


def test_un_method_builds_three_tool_union_step(tmp_path):
    config = VirusIdentificationConfig(
        input_contigs=tmp_path / "contigs.fasta",
        output_dir=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
        methods="un",
    )
    commands = build_virus_identification_commands(config)

    assert config.selected_methods == ("VIBRANT", "VirSorter2", "geNomad")
    assert config.minimum_support == 1
    assert config.result_prefix == "union_1of3"
    assert len(commands) == 5
    assert commands[-1].name == "Virus identification three-tool union"
    assert "build_virus_union.py" in commands[-1].argv[1]
    assert "--minimum-support" not in commands[-1].argv
    assert (
        tmp_path / "out" / "consensus" / "union_1of3.fasta"
        in commands[-1].expected_outputs
    )


def test_all_method_workflow_has_three_tools_then_consensus(tmp_path):
    config = VirusIdentificationConfig(
        input_contigs=tmp_path / "contigs.fasta",
        output_dir=tmp_path / "out",
        database_root=tmp_path / "MetaVirome_db",
        conda_environment_root=tmp_path / "envs",
        methods="all",
        threads=20,
    )
    commands = build_virus_identification_commands(config)

    assert [command.name for command in commands] == [
        "Filter input contigs by length",
        "VIBRANT virus identification",
        "VirSorter2 virus identification",
        "geNomad virus identification",
        "Virus identification consensus",
    ]
    assert str(tmp_path / "MetaVirome_db" / "VIBRANT_db") in commands[1].argv
    assert str(tmp_path / "MetaVirome_db" / "VirSorter2_db") in commands[2].argv
    assert str(tmp_path / "MetaVirome_db" / "geNomad_db") in commands[3].argv
    assert commands[-1].expected_outputs[0] == config.final_fasta


def test_length_filter_is_shared_by_all_tools_and_consensus(tmp_path):
    config = VirusIdentificationConfig(
        input_contigs=tmp_path / "input with spaces.fasta",
        output_dir=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
        methods="all",
        min_length=3000,
    )

    commands = build_virus_identification_commands(config)
    filtered = str(filtered_input_path(config))

    assert filtered_input_path(config).name == "contigs_min_3000bp.fasta"
    assert commands[0].argv[commands[0].argv.index("--output") + 1] == filtered
    for command in commands[1:4]:
        assert command.argv[command.argv.index("--input") + 1] == filtered
    assert commands[-1].argv[commands[-1].argv.index("--input") + 1] == filtered


def test_length_filter_retains_only_contigs_at_or_above_threshold(tmp_path):
    input_fasta = tmp_path / "contigs.fasta"
    output_fasta = tmp_path / "input" / "contigs_min_1000bp.fasta"
    summary = tmp_path / "input" / "length_filter_summary.tsv"
    write_fasta(
        input_fasta,
        [
            ("short", "A" * 999),
            ("boundary description", "C" * 1000),
            ("long", "G" * 1200),
        ],
    )

    input_count, retained_count = filter_fasta(
        input_fasta, output_fasta, summary, 1000
    )

    assert input_count == 3
    assert retained_count == 2
    output_text = output_fasta.read_text(encoding="utf-8")
    assert ">short" not in output_text
    assert ">boundary description" in output_text
    assert ">long" in output_text
    assert "minimum_length_bp\t1000" in summary.read_text(encoding="utf-8")


def test_database_root_resolves_all_identification_databases(tmp_path):
    config = VirusIdentificationConfig(
        input_contigs=tmp_path / "contigs.fasta",
        output_dir=tmp_path / "out",
        database_root=tmp_path / "MetaVirome_db",
        conda_environment_root=tmp_path / "envs",
        methods="all",
    )

    requirements = required_database_paths(config)

    assert requirements["VIBRANT"] == (
        tmp_path / "MetaVirome_db" / "VIBRANT_db" / "databases",
        tmp_path / "MetaVirome_db" / "VIBRANT_db" / "files",
    )
    assert requirements["VirSorter2"] == (
        tmp_path / "MetaVirome_db" / "VirSorter2_db",
    )
    assert requirements["geNomad"] == (
        tmp_path / "MetaVirome_db" / "geNomad_db",
    )


def test_virsorter2_command_matches_pipeline_parameters(tmp_path):
    args = Namespace(
        input=tmp_path / "contigs.fasta",
        out_dir=tmp_path / "VirSorter2",
        db_dir=tmp_path / "VirSorter2_db",
        threads=20,
        min_length=5000,
        min_score=0.5,
    )
    command = build_virsorter2_command(args)

    assert command[:2] == ["virsorter", "run"]
    assert "--keep-original-seq" in command
    assert "--rm-tmpdir" in command
    assert command[-1] == "all"
    assert command[command.index("--min-score") + 1] == "0.5"
    assert command[command.index("--db-dir") + 1] == str(args.db_dir)


def test_genomad_command_uses_positional_database(tmp_path):
    args = Namespace(
        input=tmp_path / "contigs.fasta",
        out_dir=tmp_path / "geNomad",
        db_dir=tmp_path / "geNomad_db",
        threads=12,
    )
    command = build_genomad_command(args)

    assert command[:2] == ["genomad", "end-to-end"]
    assert command[2:5] == [str(args.input), str(args.out_dir), str(args.db_dir)]
    assert "--conservative-taxonomy" not in command


def test_main_run_profile_uses_stable_tool_defaults():
    assert MAIN_RUN_IDENTIFICATION_PROFILE["VIBRANT"] == {
        "min_orfs": None,
        "virome": False,
        "no_plot": False,
    }
    assert MAIN_RUN_IDENTIFICATION_PROFILE["VirSorter2"]["min_score"] == 0.5
    assert MAIN_RUN_IDENTIFICATION_PROFILE["VirSorter2"]["keep_original_seq"]
    assert MAIN_RUN_IDENTIFICATION_PROFILE["VirSorter2"]["remove_tmpdir"]
    assert (
        MAIN_RUN_IDENTIFICATION_PROFILE["geNomad"]["taxonomy_mode"]
        == "current-default"
    )
    assert not MAIN_RUN_IDENTIFICATION_PROFILE["geNomad"]["verbose"]
    assert not MAIN_RUN_IDENTIFICATION_PROFILE["geNomad"]["keep_intermediate"]


def test_vibrant_advanced_parameters_are_forwarded(tmp_path):
    args = Namespace(
        input=tmp_path / "contigs.fasta",
        out_dir=tmp_path / "VIBRANT",
        threads=16,
        min_length=3000,
        min_orfs=8,
        virome=True,
        no_plot=True,
    )
    command = build_vibrant_command(
        args,
        tmp_path / "VIBRANT_db" / "databases",
        tmp_path / "VIBRANT_db" / "files",
    )

    assert command[0] == "VIBRANT_run.py"
    assert command[command.index("-o") + 1] == "8"
    assert "-virome" in command
    assert "-no_plot" in command


def test_vibrant_verified_zero_hit_creates_empty_result(tmp_path):
    input_fasta = tmp_path / "contigs_min_1000bp.fasta"
    write_fasta(input_fasta, [("contig1", "A" * 1000)])
    output_dir = tmp_path / "VIBRANT"
    output_dir.mkdir()
    (output_dir / "VIBRANT_log_run_contigs_min_1000bp.log").write_text(
        "No phages found. No scaffolds passed the ORF requirement.\n",
        encoding="utf-8",
    )

    output = ensure_expected_output(input_fasta, output_dir)

    assert output.is_file()
    assert output.read_text(encoding="utf-8") == ""


def test_vibrant_zero_hit_rejects_non_nucleotide_input(tmp_path):
    input_fasta = tmp_path / "contigs_min_1000bp.fasta"
    write_fasta(input_fasta, [("contig1", "MPEPTIDE")])
    output_dir = tmp_path / "VIBRANT"
    output_dir.mkdir()
    (output_dir / "VIBRANT_log_run_contigs_min_1000bp.log").write_text(
        "No phages found. Input may not be FASTA nucleotide.\n",
        encoding="utf-8",
    )

    try:
        ensure_expected_output(input_fasta, output_dir)
    except ValueError as error:
        assert "IUPAC DNA" in str(error)
    else:
        raise AssertionError("Invalid nucleotide input must not become a zero-hit run")


def test_vibrant_input_rejects_fragment_in_header(tmp_path):
    input_fasta = tmp_path / "contigs.fasta"
    write_fasta(input_fasta, [("sample_fragment_1", "A" * 1000)])

    try:
        validate_vibrant_input(input_fasta)
    except ValueError as error:
        assert "headers containing 'fragment'" in str(error)
    else:
        raise AssertionError("VIBRANT-incompatible headers must fail before execution")


def test_vibrant_error_log_takes_precedence_over_zero_hit(tmp_path):
    input_fasta = tmp_path / "contigs_min_1000bp.fasta"
    write_fasta(input_fasta, [("contig1", "A" * 1000)])
    output_dir = tmp_path / "VIBRANT"
    output_dir.mkdir()
    log_file = output_dir / "VIBRANT_log_run_contigs_min_1000bp.log"
    log_file.write_text(
        "VIBRANT error: database setup is incomplete.\nNo phages found.\n",
        encoding="utf-8",
    )

    try:
        ensure_expected_output(input_fasta, output_dir)
    except RuntimeError as error:
        assert str(log_file) in str(error)
    else:
        raise AssertionError("A VIBRANT error must not be converted into zero hits")


def test_virsorter2_advanced_parameters_are_forwarded(tmp_path):
    args = Namespace(
        input=tmp_path / "contigs.fasta",
        out_dir=tmp_path / "VirSorter2",
        db_dir=tmp_path / "VirSorter2_db",
        threads=20,
        min_length=5000,
        min_score=0.8,
        include_groups="dsDNAphage,NCLDV",
        provirus_off=True,
        max_orf_per_seq=30,
        prep_for_dramv=True,
        keep_original_seq=False,
        remove_tmpdir=False,
    )
    command = build_virsorter2_command(args)

    assert "--keep-original-seq" not in command
    assert "--rm-tmpdir" not in command
    assert command[command.index("--include-groups") + 1] == "dsDNAphage,NCLDV"
    assert command[command.index("--max-orf-per-seq") + 1] == "30"
    assert "--provirus-off" in command
    assert "--prep-for-dramv" in command


def test_genomad_current_options_are_forwarded(tmp_path):
    args = Namespace(
        input=tmp_path / "contigs.fasta",
        out_dir=tmp_path / "geNomad",
        db_dir=tmp_path / "geNomad_db",
        threads=12,
        splits=8,
        taxonomy_mode="current-default",
        filter_preset="conservative",
        min_score=None,
        sensitivity=5.5,
        restart=True,
        disable_find_proviruses=True,
        disable_nn_classification=False,
        verbose=True,
        keep_intermediate=True,
    )
    command = build_genomad_command(args)

    assert "--conservative-taxonomy" not in command
    assert "--quiet" not in command
    assert "--cleanup" not in command
    assert command[command.index("--splits") + 1] == "8"
    assert command[command.index("--sensitivity") + 1] == "5.5"
    assert "--conservative" in command
    assert "--restart" in command
    assert "--disable-find-proviruses" in command


def test_workflow_forwards_advanced_tool_parameters(tmp_path):
    config = VirusIdentificationConfig(
        input_contigs=tmp_path / "contigs.fasta",
        output_dir=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
        methods="all",
        vibrant_min_orfs=6,
        vibrant_virome=True,
        virsorter_include_groups="RNA",
        virsorter_prep_for_dramv=True,
        genomad_splits=4,
        genomad_taxonomy_mode="current-default",
        genomad_min_score=0.75,
    )
    commands = build_virus_identification_commands(config)

    assert "--min-orfs" in commands[1].argv
    assert "--virome" in commands[1].argv
    assert "--include-groups" in commands[2].argv
    assert "--prep-for-dramv" in commands[2].argv
    assert "--splits" in commands[3].argv
    assert "--min-score" in commands[3].argv
    assert commands[2].expected_outputs == (
        tmp_path / "out" / "VirSorter2" / "pass" / "final-viral-combined.fa",
        *virsorter2_dramv_result_paths(config),
    )


def test_workflow_forwards_complete_advanced_parameter_profile(tmp_path):
    config = VirusIdentificationConfig(
        input_contigs=tmp_path / "contigs.fasta",
        output_dir=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
        methods="all",
        vibrant_min_orfs=7,
        vibrant_virome=True,
        vibrant_no_plot=True,
        virsorter_min_score=0.65,
        virsorter_include_groups="dsDNAphage,ssDNA",
        virsorter_provirus_off=True,
        virsorter_max_orf_per_seq=25,
        virsorter_prep_for_dramv=True,
        virsorter_keep_original_seq=False,
        virsorter_remove_tmpdir=False,
        genomad_splits=6,
        genomad_taxonomy_mode="lenient",
        genomad_filter_preset="relaxed",
        genomad_sensitivity=5.5,
        genomad_restart=True,
        genomad_disable_find_proviruses=True,
        genomad_disable_nn_classification=True,
        genomad_verbose=True,
        genomad_keep_intermediate=True,
    )

    commands = build_virus_identification_commands(config)
    vibrant_command = commands[1].argv
    virsorter_command = commands[2].argv
    genomad_command = commands[3].argv

    assert "--min-orfs" in vibrant_command
    assert "--virome" in vibrant_command
    assert "--no-plot" in vibrant_command
    assert "--min-score" in virsorter_command
    assert "--include-groups" in virsorter_command
    assert "--provirus-off" in virsorter_command
    assert "--max-orf-per-seq" in virsorter_command
    assert "--prep-for-dramv" in virsorter_command
    assert "--trim-original-seq" in virsorter_command
    assert "--keep-tmpdir" in virsorter_command
    assert "--splits" in genomad_command
    assert "--taxonomy-mode" in genomad_command
    assert "--filter-preset" in genomad_command
    assert "--sensitivity" in genomad_command
    assert "--restart" in genomad_command
    assert "--disable-find-proviruses" in genomad_command
    assert "--disable-nn-classification" in genomad_command
    assert "--verbose" in genomad_command
    assert "--keep-intermediate" in genomad_command


def test_dramv_outputs_are_optional(tmp_path):
    config = VirusIdentificationConfig(
        input_contigs=tmp_path / "contigs.fasta",
        output_dir=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
        methods="vs2",
    )

    commands = build_virus_identification_commands(config)

    assert "--prep-for-dramv" not in commands[1].argv
    assert len(commands[1].expected_outputs) == 1


def _make_runnable_config(tmp_path, methods="all"):
    input_fasta = tmp_path / "contigs.fasta"
    write_fasta(input_fasta, [("contig1", "A" * 1500)])
    database_root = tmp_path / "db"
    for path in (
        database_root / "VIBRANT_db" / "databases",
        database_root / "VIBRANT_db" / "files",
        database_root / "VirSorter2_db",
        database_root / "geNomad_db",
    ):
        path.mkdir(parents=True, exist_ok=True)
    environment_root = tmp_path / "envs"
    for name in (
        "MetaVirome",
        "Virome-VIBRANT",
        "Virome-VirSorter2",
        "Virome-geNomad",
    ):
        (environment_root / name).mkdir(parents=True, exist_ok=True)
    return VirusIdentificationConfig(
        input_contigs=input_fasta,
        output_dir=tmp_path / "out",
        database_root=database_root,
        conda_environment_root=environment_root,
        methods=methods,
        min_length=1000,
    )


def test_output_policy_requires_explicit_resume_or_force(tmp_path):
    config = _make_runnable_config(tmp_path)
    first_manifest = prepare_output_directory(
        config, force=False, resume=False, dry_run=False
    )
    assert first_manifest["mode"] == "new"

    try:
        prepare_output_directory(config, force=False, resume=False, dry_run=False)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Existing results must require --resume or --force")

    resumed = prepare_output_directory(
        config, force=False, resume=True, dry_run=False
    )
    assert resumed["mode"] == "resume"


def test_force_removes_only_managed_module_outputs(tmp_path):
    config = _make_runnable_config(tmp_path)
    prepare_output_directory(config, force=False, resume=False, dry_run=False)
    old_result = config.output_dir / "VIBRANT" / "old.txt"
    old_result.parent.mkdir(parents=True)
    old_result.write_text("old", encoding="utf-8")
    unrelated = config.output_dir / "user_notes.txt"
    unrelated.write_text("keep", encoding="utf-8")

    manifest = prepare_output_directory(
        config, force=True, resume=False, dry_run=False
    )

    assert manifest["mode"] == "force"
    assert not old_result.exists()
    assert unrelated.read_text(encoding="utf-8") == "keep"


def test_force_refuses_to_delete_an_input_inside_managed_outputs(tmp_path):
    config = _make_runnable_config(tmp_path)
    prepare_output_directory(config, force=False, resume=False, dry_run=False)
    managed_input = config.output_dir / "input" / "user_contigs.fasta"
    managed_input.parent.mkdir(parents=True, exist_ok=True)
    write_fasta(managed_input, [("contig1", "A" * 1500)])
    unsafe_config = VirusIdentificationConfig(
        input_contigs=managed_input,
        output_dir=config.output_dir,
        database_root=config.database_root,
        conda_environment_root=config.conda_environment_root,
        methods="all",
        min_length=1000,
    )

    try:
        prepare_output_directory(
            unsafe_config, force=True, resume=False, dry_run=False
        )
    except ValueError as error:
        assert "protected input/resource" in str(error)
    else:
        raise AssertionError("--force must not delete its own input FASTA")

    assert managed_input.is_file()


def test_resume_rejects_changed_configuration(tmp_path):
    config = _make_runnable_config(tmp_path)
    prepare_output_directory(config, force=False, resume=False, dry_run=False)
    changed = VirusIdentificationConfig(
        input_contigs=config.input_contigs,
        output_dir=config.output_dir,
        database_root=config.database_root,
        conda_environment_root=config.conda_environment_root,
        methods="un",
        min_length=1000,
    )

    try:
        prepare_output_directory(changed, force=False, resume=True, dry_run=False)
    except RuntimeError as error:
        assert "configuration" in str(error)
    else:
        raise AssertionError("Resume must reject changed analysis parameters")


def test_resume_rejects_changed_database_inventory(tmp_path):
    config = _make_runnable_config(tmp_path, methods="gn")
    prepare_output_directory(config, force=False, resume=False, dry_run=False)
    (config.database_root / "geNomad_db" / "database.version").write_text(
        "new-release\n", encoding="utf-8"
    )

    try:
        prepare_output_directory(
            config, force=False, resume=True, dry_run=False
        )
    except RuntimeError as error:
        assert "configuration" in str(error)
    else:
        raise AssertionError("Resume accepted a changed geNomad database")


class _OutputCreatingExecutor:
    def __init__(self, empty=False):
        self.run_count = 0
        self.empty = empty

    def validate(self, spec):
        assert spec.environment.is_dir()
        assert spec.work_dir.is_dir()

    def run(self, spec, dry_run=False):
        self.run_count += 1
        for output in spec.expected_outputs:
            output.parent.mkdir(parents=True, exist_ok=True)
            content = "" if self.empty else (
                ">contig1\nAAAA\n" if output.suffix in (".fa", ".fasta", ".fna") else "fixture\n"
            )
            output.write_text(content, encoding="utf-8")
        step_manifest = spec.log_file.with_suffix(spec.log_file.suffix + ".json")
        step_manifest.parent.mkdir(parents=True, exist_ok=True)
        step_manifest.write_text(
            json.dumps(
                {
                    "status": "completed",
                    "expected_outputs": [str(path) for path in spec.expected_outputs],
                    "output_validation": CondaExecutor._output_details(
                        spec.expected_outputs
                    ),
                }
            ),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(spec.argv, 0)


def test_resume_skips_steps_with_complete_expected_outputs(tmp_path):
    config = _make_runnable_config(tmp_path)
    first_executor = _OutputCreatingExecutor()
    run_virus_identification(config, executor=first_executor)
    assert first_executor.run_count == 5

    resume_executor = _OutputCreatingExecutor()
    run_virus_identification(config, executor=resume_executor, resume=True)

    assert resume_executor.run_count == 0
    manifest = json.loads(
        (config.output_dir / "virus_identification_run.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["status"] == "completed"
    assert len(manifest["skipped_steps"]) == 5
    workflow_log = (
        config.output_dir / "logs" / "virus_identification.log"
    ).read_text(encoding="utf-8")
    assert "workflow started" in workflow_log
    assert "All required databases" in workflow_log
    assert "workflow completed successfully" in workflow_log
    assert "Skipping verified completed step" in workflow_log


def test_resume_preserves_zero_hit_status(tmp_path):
    config = _make_runnable_config(tmp_path)
    run_virus_identification(config, executor=_OutputCreatingExecutor(empty=True))
    resumed = _OutputCreatingExecutor(empty=True)
    run_virus_identification(config, executor=resumed, resume=True)
    assert resumed.run_count == 0
    record = json.loads((config.output_dir / "virus_identification_run.json").read_text())
    assert record["status"] == "completed-no-viruses"


def test_resume_reruns_tampered_step_and_consensus(tmp_path):
    config = _make_runnable_config(tmp_path)
    run_virus_identification(config, executor=_OutputCreatingExecutor())
    tampered = config.output_dir / "VirSorter2" / "pass" / "final-viral-combined.fa"
    tampered.write_text("tampered\n", encoding="utf-8")

    resume_executor = _OutputCreatingExecutor()
    run_virus_identification(config, executor=resume_executor, resume=True)

    assert resume_executor.run_count == 3
    manifest = json.loads(
        (config.output_dir / "virus_identification_run.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["executed_steps"] == [
        "VirSorter2 virus identification",
        "geNomad virus identification",
        "Virus identification consensus",
    ]


def test_all_environments_are_checked_before_first_step(tmp_path):
    config = _make_runnable_config(tmp_path)
    missing_environment = config.conda_environment_root / "Virome-geNomad"
    missing_environment.rmdir()
    executor = _OutputCreatingExecutor()

    try:
        run_virus_identification(config, executor=executor)
    except FileNotFoundError as error:
        assert str(missing_environment) in str(error)
    else:
        raise AssertionError("Missing environment must fail during preflight")

    assert executor.run_count == 0
    manifest = json.loads(
        (config.output_dir / "virus_identification_run.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["status"] == "failed"
    assert manifest["error_type"] == "FileNotFoundError"
    workflow_log = (
        config.output_dir / "logs" / "virus_identification.log"
    ).read_text(encoding="utf-8")
    assert "Conda environment check: MISSING" in workflow_log
    assert str(missing_environment) in workflow_log
    assert "workflow failed" in workflow_log


def test_missing_expected_output_is_recorded_as_failed(tmp_path):
    environment = tmp_path / "env"
    work_dir = tmp_path / "work"
    environment.mkdir()
    work_dir.mkdir()
    log_file = work_dir / "step.log"
    missing_output = work_dir / "missing.fasta"
    spec = CommandSpec(
        name="missing output test",
        environment=environment,
        argv=("tool",),
        work_dir=work_dir,
        log_file=log_file,
        expected_outputs=(missing_output,),
    )
    executor = CondaExecutor()

    with patch(
        "MetaVirome.core.executor.subprocess.run",
        return_value=subprocess.CompletedProcess(("tool",), 0),
    ):
        try:
            executor.run(spec)
        except CommandExecutionError:
            pass
        else:
            raise AssertionError("A missing expected output must fail the step")

    manifest = json.loads(
        log_file.with_suffix(".log.json").read_text(encoding="utf-8")
    )
    assert manifest["status"] == "failed"
    assert manifest["missing_outputs"] == [str(missing_output)]
    assert manifest["duration_seconds"] >= 0
    step_log = log_file.read_text(encoding="utf-8")
    assert "STEP START" in step_log
    assert "Command:" in step_log
    assert "STEP FAILED OUTPUT VALIDATION" in step_log
    assert "Missing expected outputs:" in step_log
    assert str(missing_output) in step_log


def test_successful_step_log_contains_diagnostics_and_output_metadata(tmp_path):
    environment = tmp_path / "env"
    work_dir = tmp_path / "work"
    environment.mkdir()
    work_dir.mkdir()
    log_file = work_dir / "step.log"
    output = work_dir / "result.fasta"
    spec = CommandSpec(
        name="successful test step",
        environment=environment,
        argv=("tool", "--example"),
        work_dir=work_dir,
        log_file=log_file,
        expected_outputs=(output,),
    )

    def create_output(*args, **kwargs):
        output.write_text(">contig1\nAAAA\n", encoding="utf-8")
        return subprocess.CompletedProcess(("tool",), 0)

    with patch("MetaVirome.core.executor.subprocess.run", side_effect=create_output):
        CondaExecutor().run(spec)

    manifest = json.loads(
        log_file.with_suffix(".log.json").read_text(encoding="utf-8")
    )
    assert manifest["status"] == "completed"
    assert manifest["output_validation"][0]["size_bytes"] > 0
    assert len(manifest["output_validation"][0]["sha256"]) == 64
    step_log = log_file.read_text(encoding="utf-8")
    assert "Conda environment:" in step_log
    assert "Working directory:" in step_log
    assert "STEP COMPLETED" in step_log
    assert "size_bytes=" in step_log
    assert "sha256=" in step_log


def test_virus_identification_help_is_detailed_and_english():
    try:
        from click.testing import CliRunner
    except ImportError:
        return

    from MetaVirome.cli import cli

    runner = CliRunner()
    required_text = (
        "Identify viral contigs with VIBRANT, VirSorter2, and geNomad.",
        "METHOD MODES:",
        "OUTPUT DIRECTORY POLICY:",
        "DATABASE LAYOUT UNDER --db_dir:",
        "--input_contigs",
        "--output_dir",
        "--methods",
        "--len",
        "--threads",
        "--db_dir",
        "--conda_env_dir",
        "--virsorter-min-score",
        "--vibrant-min-orfs",
        "--vibrant-virome",
        "--vibrant-no-plot",
        "--virsorter-include-groups",
        "--virsorter-provirus-off",
        "--virsorter-max-orf-per-seq",
        "--virsorter-prep-for-dramv",
        "--virsorter-keep-original-seq",
        "--virsorter-remove-tmpdir",
        "--genomad-splits",
        "--genomad-taxonomy-mode",
        "--genomad-filter-preset",
        "--genomad-min-score",
        "--genomad-sensitivity",
        "--genomad-restart",
        "--genomad-disable-find-proviruses",
        "--genomad-disable-nn-classification",
        "--genomad-verbose",
        "--genomad-keep-intermediate",
        "--dry-run",
        "--resume",
        "--force",
    )

    for help_option in ("--help", "-h"):
        result = runner.invoke(
            cli,
            ["run", "virus-identification", help_option],
        )
        assert result.exit_code == 0, result.output
        for expected in required_text:
            assert expected in result.output
        assert not any("\u4e00" <= character <= "\u9fff" for character in result.output)


def test_cli_rejects_options_for_tools_not_selected(tmp_path):
    try:
        from click.testing import CliRunner
    except ImportError:
        return

    from MetaVirome.virus_identification.cli import virus_identification_cmd

    input_fasta = tmp_path / "contigs.fasta"
    write_fasta(input_fasta, [("contig1", "A" * 1500)])
    database_root = tmp_path / "db"
    environment_root = tmp_path / "envs"
    database_root.mkdir()
    environment_root.mkdir()
    common = [
        "-i",
        str(input_fasta),
        "-o",
        str(tmp_path / "out"),
        "-d",
        str(database_root),
        "-c",
        str(environment_root),
    ]
    cases = (
        (["-m", "gn", "--vibrant-no-plot"], "VIBRANT-specific options"),
        (
            ["-m", "vb", "--virsorter-prep-for-dramv"],
            "VirSorter2-specific options",
        ),
        (["-m", "vs2", "--genomad-restart"], "geNomad-specific options"),
    )

    runner = CliRunner()
    for tool_arguments, expected_error in cases:
        result = runner.invoke(virus_identification_cmd, common + tool_arguments)
        assert result.exit_code == 2
        assert expected_error in result.output
