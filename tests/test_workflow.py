import json
from pathlib import Path

from click.testing import CliRunner

from MetaVirome.commands.mainrun import mainrun_cmd
from MetaVirome.workflows import (
    MainRunHostBranchConfig,
    build_main_run_host_commands,
    build_main_run_plan,
    run_main_run_host_branch,
)
from MetaVirome.host_prediction.workflow import BASE_DATABASE_FILES


def test_explicit_host_opt_out_plan_excludes_assembly_and_host(tmp_path):
    plan = build_main_run_plan(tmp_path / "out", "all", False, None)
    ids = [step.step_id for step in plan.steps]

    assert "qc_assembly" not in ids
    assert "gtdb_classification" not in ids
    assert "votus_host_prediction" not in ids
    assert "votus_amg" in ids
    assert ids[-1] == "votus_anti_defense"
    mapping = next(step for step in plan.steps if step.step_id == "votu_mapping")
    assert mapping.module == "votus-mapping"
    assert mapping.environments == ("Virome-mapping",)
    assert mapping.output_dir.name == "05_votu_mapping"
    diversity = next(
        step for step in plan.steps if step.step_id == "votu_diversity"
    )
    assert diversity.output_dir.name == "07_votu_diversity"
    assert diversity.environments == ("Virome-metapop",)
    assert diversity.dependencies == ("votu_mapping",)
    amg = next(step for step in plan.steps if step.step_id == "votus_amg")
    assert amg.module == "votus-AMG"
    assert amg.output_dir.name == "08_votus_amg"
    assert amg.environments == ("Virome-VirSorter2", "Virome-dramv")
    assert amg.dependencies == ("votus_cluster",)
    anti_defense = next(
        step for step in plan.steps if step.step_id == "votus_anti_defense"
    )
    assert anti_defense.module == "votus-anti-defense"
    assert anti_defense.output_dir.name == "10_votus_anti_defense"
    assert anti_defense.environments == ("Virome-antidefense",)
    assert anti_defense.dependencies == ("votus_cluster",)
    assert plan.metadata["votus_anti_defense"]["profile"]["coverage"] == 0.4
    virus_binning = next(
        step for step in plan.steps if step.step_id == "virus_binning"
    )
    assert virus_binning.output_dir.name == "06_virus_binning"
    assert virus_binning.dependencies == ("virus_identification",)
    assert virus_binning.environments == (
        "Virome-CheckV",
        "Virome-mapping",
        "Virome-vRhyme",
    )
    assert plan.metadata["votus_mapping"]["profile"]["coverm_methods"] == (
        "rpkm,tpm"
    )
    assert plan.metadata["votu_diversity"]["profile"]["analysis_mode"] == "full"
    assert plan.steps[0].environments == (
        "Virome-VIBRANT",
        "Virome-VirSorter2",
        "Virome-geNomad",
    )


def test_default_main_run_plan_includes_host_and_antidefense(tmp_path):
    plan = build_main_run_plan(tmp_path / "out", "all")
    ids = [step.step_id for step in plan.steps]

    assert ids[-2:] == ["votus_host_prediction", "votus_anti_defense"]
    host = plan.steps[-2]
    assert host.module == "votus-host-prediction"
    assert host.output_dir.name == "09_votus_host_prediction"
    assert host.environments == ("Virome-host_prediction",)
    assert plan.metadata["votus_host_prediction"]["method"] == "iphop"
    assert plan.metadata["votus_host_prediction"]["mode"] == "basic"


def test_mainrun_cli_enables_host_by_default_and_supports_explicit_opt_out(tmp_path):
    contigs = tmp_path / "contigs.fasta"
    contigs.write_text(">contig_1\n" + "A" * 5000 + "\n", encoding="utf-8")
    reads = tmp_path / "reads"
    reads.mkdir()
    for mate in ("R1", "R2"):
        (reads / f"Sample_{mate}.fastq").write_text(
            "@read_1\nACGT\n+\nIIII\n", encoding="utf-8"
        )
    database_root = tmp_path / "db"
    environment_root = tmp_path / "envs"
    database_root.mkdir()
    environment_root.mkdir()

    def invoke(output, *extra):
        result = CliRunner().invoke(
            mainrun_cmd,
            [
                "-i", str(contigs),
                "-r", str(reads),
                "-o", str(output),
                "-d", str(database_root),
                "-c", str(environment_root),
                "--plan-only",
                *extra,
            ],
        )
        assert result.exit_code == 0, result.output
        return json.loads((output / "MetaVirome_plan.json").read_text(encoding="utf-8"))

    default_plan = invoke(tmp_path / "default")
    default_modules = [step["module"] for step in default_plan["steps"]]
    assert "votus-host-prediction" in default_modules
    assert default_modules[-1] == "votus-anti-defense"

    opt_out_plan = invoke(tmp_path / "opt_out", "--no-host-predictions")
    opt_out_modules = [step["module"] for step in opt_out_plan["steps"]]
    assert "votus-host-prediction" not in opt_out_modules
    assert opt_out_modules[-1] == "votus-anti-defense"


def test_mag_host_plan_uses_one_iphop_host_step(tmp_path):
    plan = build_main_run_plan(
        tmp_path / "out",
        "gn",
        True,
        tmp_path / "MAGs",
    )
    ids = [step.step_id for step in plan.steps]

    assert ids[-2:] == ["votus_host_prediction", "votus_anti_defense"]
    host_step = next(
        step for step in plan.steps if step.step_id == "votus_host_prediction"
    )
    assert host_step.environments == (
        "Virome-host_prediction",
        "Virome-gtdb-tk",
    )
    assert host_step.dependencies == ("votus_cluster",)
    branch = plan.metadata["votus_host_prediction"]
    assert branch["method"] == "iphop"
    assert branch["mode"] == "mag"
    assert Path(branch["output_dir"]).name == "09_votus_host_prediction"


def test_basic_host_branch_builds_only_host_prediction(tmp_path):
    config = MainRunHostBranchConfig(
        votus_fasta=tmp_path / "out" / "02_votus_cluster" / "vOTUs.fasta",
        output_root=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
    )
    commands = build_main_run_host_commands(config)
    assert len(commands) == 1
    assert commands[0].name == "Predict vOTU hosts with iPHoP"
    assert "predict" in commands[0].argv
    assert "--no-qc" in commands[0].argv


def test_mag_host_branch_builds_custom_iphop_database_before_prediction(tmp_path):
    mags = tmp_path / "MAGs"
    config = MainRunHostBranchConfig(
        votus_fasta=tmp_path / "out" / "02_votus_cluster" / "vOTUs.fasta",
        output_root=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
        provide_mags=mags,
        threads=20,
    )
    prepare, gtdb_command, add_database, host_command = build_main_run_host_commands(config)
    assert prepare.name == "Prepare custom MAG FASTA files for iPHoP"
    assert gtdb_command.environment == tmp_path / "envs" / "Virome-gtdb-tk"
    assert "run_gtdbtk_denovo.py" in gtdb_command.argv[1]
    assert add_database.name == "Add custom MAGs to the iPHoP database"
    assert host_command.environment == (
        tmp_path / "envs" / "Virome-host_prediction"
    )
    assert str(config.host_output_dir / "01_custom_iphop_database" / "02_iphop_custom_db") in host_command.argv


def test_missing_iphop_environment_stops_before_host_prediction(tmp_path):
    votus = tmp_path / "out" / "02_votus_cluster" / "vOTUs.fasta"
    votus.parent.mkdir(parents=True)
    votus.write_text(">vOTU_1\n" + "A" * 3000 + "\n", encoding="utf-8")
    mags = tmp_path / "MAGs"
    mags.mkdir()
    (mags / "MAG_1.fasta").write_text(">MAG_1\nACGT\n", encoding="utf-8")

    database_root = tmp_path / "db"
    (database_root / "GTDB_R232_db").mkdir(parents=True)
    (database_root / "iPHoP_db").mkdir()

    environment_root = tmp_path / "envs"
    (environment_root / "Virome-gtdb-tk").mkdir(parents=True)
    config = MainRunHostBranchConfig(
        votus_fasta=votus,
        output_root=tmp_path / "out",
        database_root=database_root,
        conda_environment_root=environment_root,
        provide_mags=mags,
    )

    try:
        run_main_run_host_branch(config)
    except FileNotFoundError as error:
        assert "Virome-host_prediction" in str(error)
    else:
        raise AssertionError("Host prediction started without its iPHoP environment")


def test_plan_can_be_written_as_json(tmp_path):
    plan = build_main_run_plan(tmp_path / "out", "vb", False, None)
    plan_file = tmp_path / "out" / "MetaVirome_plan.json"

    plan.write(plan_file)

    assert plan_file.is_file()
    assert '"virus_identification"' in plan_file.read_text(encoding="utf-8")


def test_main_plan_accepts_three_tool_intersection_method(tmp_path):
    plan = build_main_run_plan(tmp_path / "out", "int", False, None)

    assert plan.steps[0].module == "virus-identification"
    assert plan.steps[0].environments == (
        "Virome-VIBRANT",
        "Virome-VirSorter2",
        "Virome-geNomad",
    )


def test_main_plan_accepts_three_tool_union_method(tmp_path):
    plan = build_main_run_plan(tmp_path / "out", "un", False, None)

    assert plan.steps[0].module == "virus-identification"
    assert plan.steps[0].environments == (
        "Virome-VIBRANT",
        "Virome-VirSorter2",
        "Virome-geNomad",
    )


def test_mainrun_builds_ready_module_configs_including_mapping(tmp_path):
    try:
        import click  # noqa: F401
    except ImportError:
        return
    from MetaVirome.commands.mainrun import _ready_module_configs

    input_contigs = tmp_path / "contigs.fasta"
    input_contigs.write_text(">contig_1\n" + "A" * 5000 + "\n", encoding="utf-8")
    configs = _ready_module_configs(
        input_contigs=input_contigs,
        output_dir=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
        methods="all",
        min_length=5000,
        threads=20,
        read_pairs=[
            (tmp_path / "S_R1.fastq.gz", tmp_path / "S_R2.fastq.gz")
        ],
    )

    (
        virus,
        curate,
        contig_mapping,
        binning,
        votus,
        taxonomy,
        lifestyle,
        mapping,
        diversity,
        amg,
        anti_defense,
    ) = configs
    assert virus.output_dir.name == "01_virus_identification"
    assert curate.input_viruses == virus.final_fasta
    assert curate.stage == "curate"
    assert contig_mapping.input_votus == curate.curated_fasta
    assert contig_mapping.calculate_abundance is False
    assert contig_mapping.bowtie2_no_unal is True
    assert contig_mapping.bowtie2_no_discordant is True
    assert contig_mapping.output_dir == tmp_path / "out" / "06_virus_binning" / "viral_contig_mapping"
    assert binning.input_votus == curate.curated_fasta
    assert binning.bam_files == (contig_mapping.bam_dir / "S.sorted.bam",)
    assert binning.input_mode == "contigs"
    assert votus.input_viruses == binning.viral_genome_catalog
    assert votus.stage == "cluster"
    assert votus.checkv_input_fasta == binning.checkv_linked_catalog
    assert taxonomy.input_votus == votus.final_fasta
    assert taxonomy.method == "integrated"
    assert lifestyle.input_votus == votus.final_fasta
    assert lifestyle.method == "deephage"
    assert mapping.input_votus == votus.final_fasta
    assert mapping.output_dir.name == "05_votu_mapping"
    assert mapping.read_pairs[0].sample_id == "S"
    assert mapping.bowtie2_no_unal is False
    assert mapping.sort_compression_level is None
    assert diversity.input_votus == votus.final_fasta
    assert diversity.output_dir.name == "07_votu_diversity"
    assert diversity.bam_files == (mapping.bam_dir / "S.sorted.bam",)
    assert diversity.read_pairs == mapping.read_pairs
    assert diversity.environment.name == "Virome-metapop"
    assert diversity.analysis_mode == "full"
    assert amg.input_votus == votus.final_fasta
    assert amg.output_dir.name == "08_votus_amg"
    assert amg.environment.name == "Virome-dramv"
    assert anti_defense.input_votus == votus.final_fasta
    assert anti_defense.output_dir.name == "10_votus_anti_defense"
    assert anti_defense.environment.name == "Virome-antidefense"
    assert anti_defense.coverage == 0.4
    assert anti_defense.db_type == "gembase"
    assert binning.output_dir.name == "06_virus_binning"
    assert binning.environment.name == "Virome-vRhyme"


def test_mainrun_source_exposes_execution_and_plan_only_modes():
    source = (
        Path(__file__).resolve().parents[1]
        / "MetaVirome"
        / "commands"
        / "mainrun.py"
    ).read_text(encoding="utf-8")
    assert '"--plan-only"' in source
    assert "run_ready_main_workflow" in source
    assert "run_virus_identification" in source
    assert "run_votus_cluster" in source
    assert "run_taxonomy_classification" in source
    assert "run_lifestyle_prediction" in source
    assert "run_votus_mapping" in source
    assert "run_votu_diversity" in source
    assert "run_votus_amg" in source
    assert "run_votus_anti_defense" in source
    assert "anti_defense_resource_paths" in source
    assert "validate_adf_models" in source
    assert "run_virus_binning" in source
    assert "READS DIRECTORY (recommended)" in source
    assert "Sample1_R1.fastq.gz" in source
    assert "-r /path/to/clean_reads" in source
    assert "--mapping-jobs" not in source
    assert "--mapping-bowtie2-preset" not in source
    assert "--mapping-sort-memory" not in source
