import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from MetaVirome.host_prediction.features import (
    cherry_four_mer_frequencies,
    cherry_model_bucket,
    combine_aai_tables,
    compute_aai,
    find_lca_for_orf,
    lineage_rank_name,
    parse_crispr_blast,
    parse_crt_spacers,
    parse_blastn_prophage,
    parse_mag_crispr_hits,
    parse_mag_trna_hits,
    reference_cluster_predictions,
    reorganize_cherry_kmer_predictions,
)
from MetaVirome.host_prediction.tools import (
    run_blastn_prophage,
    run_diamond_blastp,
    run_per_mag_prophage_search,
    scan_mag_directory,
)
from MetaVirome.host_prediction.orchestrator import (
    configure_automatic_gtdb,
    run_standalone_host_prediction,
)
from MetaVirome.host_prediction.workflow import (
    BASE_DATABASE_FILES,
    HostPredictionConfig,
    build_host_prediction_command,
    prepare_output_directory,
    run_host_prediction,
    run_manifest_path,
    validate_host_prediction_config,
)


def _write_fasta(path, sequence="A" * 1500):
    path.write_text(f">vOTU_1\n{sequence}\n", encoding="utf-8")


def _make_config(tmp_path, mode="basic", crispr_enabled=True):
    input_votus = tmp_path / "vOTUs.fasta"
    _write_fasta(input_votus)
    database_root = tmp_path / "MetaVirome_db"
    phabox2_db = database_root / "cherry_db"
    phabox2_db.mkdir(parents=True)
    for name in BASE_DATABASE_FILES:
        (phabox2_db / name).write_text("test\n", encoding="utf-8")
    environment_root = tmp_path / "MetaVirome_conda_environments"
    (environment_root / "Virome-cherry").mkdir(parents=True)

    mag_dir = None
    gtdb_file = None
    if crispr_enabled:
        (phabox2_db / "CRISPRs_acc2host.pkl").write_text("test\n", encoding="utf-8")
        crispr_dir = phabox2_db / "crispr_db"
        crispr_dir.mkdir()
        for suffix in (".nhr", ".nin", ".nsq"):
            (crispr_dir / ("allCRISPRs" + suffix)).write_text("test\n", encoding="utf-8")

    if mode == "mag":
        mag_dir = tmp_path / "MAGs"
        mag_dir.mkdir()
        _write_fasta(mag_dir / "MAG_1.fasta", "C" * 2000)
        gtdb_file = tmp_path / "gtdbtk.bac120.summary.tsv"
        gtdb_file.write_text(
            "user_genome\tclassification\n"
            "MAG_1\td__Bacteria;p__Test;c__Test;o__Test;f__Test;g__Test;s__Test species\n",
            encoding="utf-8",
        )
        (phabox2_db / "CRT1.2-CLI.jar").write_text("test\n", encoding="utf-8")
        model_dir = phabox2_db / "cherry"
        model_dir.mkdir()
        for index in range(1, 6):
            (model_dir / f"{index}.m").write_text("test\n", encoding="utf-8")
    return HostPredictionConfig(
        input_votus=input_votus,
        output_dir=tmp_path / "host_prediction",
        database_root=database_root,
        conda_environment_root=environment_root,
        mode=mode,
        mag_dir=mag_dir,
        gtdb_file=gtdb_file,
        crispr_enabled=crispr_enabled,
    )


def test_host_paths_are_resolved_from_shared_roots(tmp_path):
    config = _make_config(tmp_path)
    assert config.environment == (
        tmp_path / "MetaVirome_conda_environments" / "Virome-cherry"
    )
    assert config.database == tmp_path / "MetaVirome_db" / "cherry_db"
    assert config.mag_crispr_task == "blastn"
    assert config.crispr_task == "blastn"
    assert config.crispr_evalue == 1.0
    assert config.crispr_max_targets == 25


def test_command_uses_votu_input_and_forwards_host_parameters(tmp_path):
    config = HostPredictionConfig(
        input_votus=tmp_path / "vOTUs.fasta",
        output_dir=tmp_path / "out",
        database_root=tmp_path / "db",
        conda_environment_root=tmp_path / "envs",
        mode="mag",
        mag_dir=tmp_path / "MAGs",
        gtdb_file=tmp_path / "gtdb.tsv",
        protein_alignment_coverage=55.0,
        prophage_min_identity=95.0,
        prophage_min_coverage=55.0,
        prophage_min_length=1500,
        crispr_min_identity=93.0,
        crispr_min_coverage=91.0,
        mag_crispr_task="blastn",
        mag_kmer_protein_coverage=65.0,
        crispr_task="blastn-short",
    )
    command = build_host_prediction_command(config)
    argv = command.argv
    assert argv[argv.index("--input") + 1] == str(config.input_votus)
    assert argv[argv.index("--protein-alignment-coverage") + 1] == "55.0"
    assert argv[argv.index("--prophage-min-identity") + 1] == "95.0"
    assert argv[argv.index("--prophage-min-coverage") + 1] == "55.0"
    assert argv[argv.index("--prophage-min-length") + 1] == "1500"
    assert argv[argv.index("--crispr-min-identity") + 1] == "93.0"
    assert argv[argv.index("--crispr-min-coverage") + 1] == "91.0"
    assert argv[argv.index("--mag-crispr-task") + 1] == "blastn"
    assert argv[argv.index("--mag-kmer-protein-coverage") + 1] == "65.0"
    assert argv[argv.index("--crispr-task") + 1] == "blastn-short"
    assert command.environment.name == "Virome-cherry"


def test_mag_mode_requires_mag_directory_and_gtdb_table(tmp_path):
    config = _make_config(tmp_path)
    invalid = HostPredictionConfig(
        input_votus=config.input_votus,
        output_dir=config.output_dir,
        database_root=config.database_root,
        conda_environment_root=config.conda_environment_root,
        mode="mag",
    )
    try:
        validate_host_prediction_config(invalid)
    except ValueError as error:
        assert "both --mag_dir and --gtdb_file" in str(error)
    else:
        raise AssertionError("MAG mode accepted missing MAG inputs")


def test_automatic_gtdb_uses_deterministic_subdirectory_and_summary(tmp_path):
    config = _make_config(tmp_path, mode="mag")
    config = replace(config, gtdb_file=None)
    resolved, gtdb = configure_automatic_gtdb(config)
    assert gtdb.output_dir == config.output_dir / "gtdbtk_classification"
    assert resolved.gtdb_file == (
        config.output_dir
        / "gtdbtk_classification"
        / "gtdbtk.combined.summary.tsv"
    )


def test_automatic_gtdb_runs_before_mag_host_prediction(tmp_path):
    config = replace(_make_config(tmp_path, mode="mag"), gtdb_file=None)
    (config.database_root / "GTDB_R232_db").mkdir()
    (config.conda_environment_root / "Virome-gtdb-tk").mkdir()
    calls = []

    class SuccessfulExecutor:
        def validate(self, command):
            return None

        def run(self, command, dry_run=False):
            calls.append(command.name)
            if command.name == "GTDB-Tk classification":
                summary = command.expected_outputs[0]
                summary.parent.mkdir(parents=True, exist_ok=True)
                summary.write_text(
                    "user_genome\tclassification\n"
                    "MAG_1\td__Bacteria;s__Test species\n",
                    encoding="utf-8",
                )
            else:
                config.output_dir.mkdir(parents=True, exist_ok=True)
                config.result_tsv.write_text(
                    "accession\thost\n", encoding="utf-8"
                )
                config.summary_json.write_text("{}\n", encoding="utf-8")

    run_standalone_host_prediction(
        config,
        automatic_gtdb=True,
        executor=SuccessfulExecutor(),
    )
    assert calls == ["GTDB-Tk classification", "Host prediction"]
    assert config.result_tsv.is_file()


def test_prophage_parser_applies_query_coverage_and_preserves_mag_id(tmp_path):
    blastn_output = tmp_path / "prophage.tsv"
    blastn_output.write_text(
        "vOTU_1\tMAG_1|contig_a\t95\t600\t0\t0\t1\t600\t1\t600\t1e-50\t500\t2000\n"
        "vOTU_1\tMAG_2|contig_b\t96\t1000\t0\t0\t1\t1000\t1\t1000\t1e-60\t700\t2000\n",
        encoding="utf-8",
    )
    result = parse_blastn_prophage(
        str(blastn_output),
        min_identity=90,
        min_coverage=40,
        min_length=500,
    )
    assert list(result["mag_id"]) == ["MAG_2"]
    assert list(result["query_cov"]) == [50.0]


def test_aai_parser_reads_bitscore_from_diamond_column_twelve(tmp_path):
    diamond_output = tmp_path / "diamond.tsv"
    diamond_output.write_text(
        "vOTU_1_1\tRef_1\t10\t100\t0\t0\t1\t100\t1\t100\t1e-10\t20\n"
        "vOTU_1_1\tRef_2\t90\t100\t0\t0\t1\t100\t1\t100\t1e-20\t200\n",
        encoding="utf-8",
    )
    result = compute_aai(
        str(diamond_output),
        {"vOTU_1": 1, "Ref": 2},
    )
    assert list(result["aai"]) == [90.0]


def test_reference_protein_suffix_is_removed_for_lca_lookup():
    taxid, score = find_lca_for_orf(
        [("RefVirus_123_7", 250.0)],
        {"RefVirus_123": 42},
        {42: 1},
    )
    assert taxid == 42
    assert score == 250.0


def test_default_parameters_match_source_compatible_thresholds(tmp_path):
    config = _make_config(tmp_path)
    assert config.min_length == 3000
    assert config.protein_alignment_coverage == 50.0
    assert config.aai_threshold == 75.0
    assert config.coverage_threshold == 80.0
    assert config.aai_min_shared_genes == 15
    assert config.prophage_min_identity == 98.0
    assert config.crispr_min_identity == 90.0
    assert config.crispr_min_coverage == 90.0
    assert config.mag_crispr_min_identity == 90.0
    assert config.mag_crispr_min_coverage == 90.0
    assert config.mag_trna_min_identity == 90.0
    assert config.mag_trna_min_coverage == 95.0
    assert config.mag_kmer_protein_coverage == 50.0


def test_database_contract_includes_taxonomy_and_reference_network():
    for required in ("database_aai.tsv", "taxid.csv", "nodes.csv", "names.csv"):
        assert required in BASE_DATABASE_FILES


def test_genus_mapping_uses_name_and_host_lineage_uses_host_name():
    genus_name, support = lineage_rank_name(
        [11, 1], [0.8, 1.0],
        {11: "genus", 1: "no rank"},
        {11: "Testvirus", 1: "root"},
        "genus",
    )
    genus_to_host = {"Testvirus": "Testbacterium"}
    host_to_lineage = {"Testbacterium": "Bacteria;Testbacterium"}
    host = genus_to_host[genus_name]
    assert support == 0.8
    assert host_to_lineage[host] == "Bacteria;Testbacterium"


def test_combined_aai_keeps_precomputed_reference_edges():
    columns = [
        "query", "target", "aai", "sgenes", "qcov", "tcov", "qgenes", "tgenes"
    ]
    query_table = pd.DataFrame(
        [["vOTU_1", "Ref_1", 80, 20, 90, 90, 22, 22]], columns=columns
    )
    database_table = pd.DataFrame(
        [["Ref_1", "Ref_2", 85, 18, 82, 84, 22, 21]], columns=columns
    )
    combined = combine_aai_tables(query_table, database_table)
    assert set(zip(combined["query"], combined["target"])) == {
        ("vOTU_1", "Ref_1"), ("Ref_1", "Ref_2")
    }


def test_reference_clusters_do_not_use_longest_query_propagation():
    predictions = reference_cluster_predictions(
        {
            "vOTU_1": "cluster_0",
            "vOTU_2": "cluster_0",
            "Ref_1": "cluster_0",
        },
        ["vOTU_1", "vOTU_2"],
        {"vOTU_1": ("Host A", 0.8, "NCBI A", "GTDB A")},
        {"vOTU_1": 5000, "vOTU_2": 3000},
        reference_ids=["Ref_1"],
    )
    assert predictions == {}


def test_reference_free_cluster_propagates_longest_classified_query():
    predictions = reference_cluster_predictions(
        {
            "vOTU_1": "cluster_0",
            "vOTU_short": "cluster_0",
            "vOTU_long": "cluster_0",
        },
        ["vOTU_1", "vOTU_short", "vOTU_long"],
        {
            "vOTU_short": ("Host short", 1.0, "", ""),
            "vOTU_long": ("Host long", 0.8, "", ""),
        },
        {"vOTU_short": 1000, "vOTU_long": 5000},
        reference_ids=[],
    )
    assert predictions["vOTU_1"][0] == "Host long"


def test_crispr_parser_filters_identity_and_spacer_coverage(tmp_path):
    output = tmp_path / "crispr.tsv"
    output.write_text(
        "vOTU_1\tspacer_good\t95\t29\t0\t0\t1\t29\t1\t29\t1e-20\t100\t30\n"
        "vOTU_2\tspacer_low_identity\t85\t30\t0\t0\t1\t30\t1\t30\t1e-20\t100\t30\n"
        "vOTU_3\tspacer_low_coverage\t99\t20\t0\t0\t1\t20\t1\t20\t1e-20\t100\t30\n",
        encoding="utf-8",
    )
    result = parse_crispr_blast(str(output), min_identity=90, min_coverage=90)
    assert list(result["contig_id"]) == ["vOTU_1"]
    assert round(float(result.iloc[0]["spacer_coverage"]), 2) == 96.67


def test_crt_parser_keeps_only_valid_spacer_rows(tmp_path):
    output = tmp_path / "MAG_1.crispr"
    output.write_text(
        "header\n1\t10\t20\tACGTN\n2\t30\t40\tACGTX\n",
        encoding="utf-8",
    )
    assert parse_crt_spacers(str(output), "MAG_1") == [
        ("MAG_1_CRISPR_0", "ACGTN")
    ]


def test_mag_crispr_parser_uses_spacer_coverage(tmp_path):
    output = tmp_path / "mag_crispr.tsv"
    output.write_text(
        "vOTU_1\tMAG_1_CRISPR_0\t1e-20\t95\t29\t30\n"
        "vOTU_2\tMAG_2_CRISPR_0\t1e-20\t99\t20\t30\n",
        encoding="utf-8",
    )
    result = parse_mag_crispr_hits(str(output), 90, 90)
    assert list(result["contig_id"]) == ["vOTU_1"]
    assert list(result["mag_id"]) == ["MAG_1"]


def test_mag_trna_parser_applies_phabox_coverage_rule(tmp_path):
    output = tmp_path / "mag_trna.tsv"
    output.write_text(
        "vOTU_1\tMAG_1_0\t1e-20\t96\t96\t100\n"
        "vOTU_2\tMAG_2_0\t1e-20\t99\t90\t100\n",
        encoding="utf-8",
    )
    result = parse_mag_trna_hits(str(output), 90, 95)
    assert list(result["contig_id"]) == ["vOTU_1"]
    assert list(result["mag_id"]) == ["MAG_1"]


def test_cherry_four_mer_features_and_length_models_are_source_compatible():
    features = cherry_four_mer_frequencies("AAAAA")
    assert len(features) == 256
    assert round(float(features[0]), 6) == 0.5
    assert cherry_model_bucket(13000) == 1
    assert cherry_model_bucket(10000) == 2
    assert cherry_model_bucket(5000) == 3
    assert cherry_model_bucket(3000) == 4
    assert cherry_model_bucket(1500) == 5


def test_kmer_reorganization_requires_protein_support_and_uses_gtdb_fallback():
    rankings = pd.DataFrame([
        {"contig_id": "v1", "mag_id": "MAG_1", "model_bucket": 4,
         "raw_model_score": -0.2},
        {"contig_id": "v2", "mag_id": "MAG_2", "model_bucket": 4,
         "raw_model_score": -0.3},
    ])
    hits = pd.DataFrame([
        {"contig_id": "v1", "mag_id": "MAG_1", "pident": 80.0},
        {"contig_id": "v2", "mag_id": "MAG_3", "pident": 70.0},
    ])
    taxonomy = pd.DataFrame([
        {"genome_id": "MAG_1", "domain": "Bacteria", "phylum": "P",
         "class": "C", "order": "O", "family": "F1", "genus": "G1",
         "species": "S1"},
        {"genome_id": "MAG_2", "domain": "Bacteria", "phylum": "P",
         "class": "C", "order": "O", "family": "F2", "genus": "G2",
         "species": "S2"},
        {"genome_id": "MAG_3", "domain": "Bacteria", "phylum": "P",
         "class": "C", "order": "O", "family": "F2", "genus": "G2",
         "species": "S3"},
    ])
    result = reorganize_cherry_kmer_predictions(rankings, hits, taxonomy)
    assert list(result["host"]) == ["MAG_1", "genus:G2"]
    assert list(result["match_level"]) == ["exact", "genus"]


def test_mag_scan_accepts_uppercase_fasta_suffixes(tmp_path):
    mag_dir = tmp_path / "MAGs"
    mag_dir.mkdir()
    _write_fasta(mag_dir / "MAG_1.FASTA")
    assert scan_mag_directory(str(mag_dir)) == {
        "MAG_1": str(mag_dir / "MAG_1.FASTA")
    }


def test_prophage_blast_command_requests_query_length_and_identity_filter():
    with patch("MetaVirome.host_prediction.tools.subprocess.run") as mocked_run:
        mocked_run.return_value.returncode = 0
        run_blastn_prophage(
            "vOTUs.fasta",
            "all_mags.fna",
            "hits.tsv",
            threads=12,
            identity_cutoff=92.0,
        )
    argv = mocked_run.call_args.args[0]
    assert "qlen" in argv[argv.index("-outfmt") + 1]
    assert argv[argv.index("-perc_identity") + 1] == "92.0"
    assert mocked_run.call_args.kwargs.get("shell") is None


def test_core_diamond_command_applies_query_and_subject_coverage():
    with patch("MetaVirome.host_prediction.tools.subprocess.run") as mocked_run:
        mocked_run.return_value.returncode = 0
        run_diamond_blastp(
            "query.faa",
            "RefVirus.dmnd",
            "hits.tsv",
            threads=12,
            query_cover=50.0,
            subject_cover=50.0,
        )
    argv = mocked_run.call_args.args[0]
    assert argv[argv.index("--query-cover") + 1] == "50.0"
    assert argv[argv.index("--subject-cover") + 1] == "50.0"


def test_per_mag_prophage_search_combines_candidates_before_length_ranking(tmp_path):
    mag_fastas = {
        "MAG_1": str(tmp_path / "MAG_1.fasta"),
        "MAG_2": str(tmp_path / "MAG_2.fasta"),
    }
    for fasta in mag_fastas.values():
        Path(fasta).write_text(">contig\nACGT\n", encoding="utf-8")

    def fake_make_blastdb(fasta, dbtype, parse_seqids, out_prefix):
        return out_prefix

    def fake_prophage_search(query_fa, mag_db, out, threads, identity_cutoff):
        if mag_db.endswith("mag_000001"):
            identity, align_len, bitscore = 99, 1200, 1000
        else:
            identity, align_len, bitscore = 98, 1500, 900
        Path(out).write_text(
            f"vOTU_1\tcontig_a\t{identity}\t{align_len}\t0\t0\t1\t{align_len}"
            f"\t1\t{align_len}\t1e-50\t{bitscore}\t2000\n",
            encoding="utf-8",
        )
        return out

    combined = tmp_path / "combined.tsv"
    with patch(
        "MetaVirome.host_prediction.tools.make_blastdb",
        side_effect=fake_make_blastdb,
    ) as mocked_make_db, patch(
        "MetaVirome.host_prediction.tools.run_blastn_prophage",
        side_effect=fake_prophage_search,
    ) as mocked_search:
        run_per_mag_prophage_search(
            "vOTUs.fasta",
            mag_fastas,
            str(tmp_path / "prophage_work"),
            str(combined),
            threads=8,
            identity_cutoff=98.0,
        )

    assert mocked_make_db.call_count == 2
    assert mocked_search.call_count == 2
    hits = parse_blastn_prophage(
        str(combined), min_identity=98, min_coverage=0, min_length=1000
    )
    assert list(hits["mag_id"]) == ["MAG_2", "MAG_1"]


def test_existing_results_require_resume_or_force(tmp_path):
    config = _make_config(tmp_path)
    prepare_output_directory(config, force=False, resume=False, dry_run=False)
    try:
        prepare_output_directory(config, force=False, resume=False, dry_run=False)
    except FileExistsError as error:
        assert "--resume" in str(error) and "--force" in str(error)
    else:
        raise AssertionError("Existing host-prediction output was silently reused")


def test_identical_completed_run_can_be_resumed_without_execution(tmp_path):
    config = _make_config(tmp_path)

    class SuccessfulExecutor:
        runs = 0

        def validate(self, command):
            assert command.environment == config.environment

        def run(self, command):
            self.runs += 1
            config.result_tsv.write_text("accession\thost\n", encoding="utf-8")
            config.summary_json.write_text("{}\n", encoding="utf-8")

    executor = SuccessfulExecutor()
    run_host_prediction(config, executor=executor)
    assert executor.runs == 1
    manifest = json.loads(run_manifest_path(config).read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"

    run_host_prediction(config, resume=True, executor=executor)
    assert executor.runs == 1


def test_missing_cherry_environment_is_detected_before_executor(tmp_path):
    config = _make_config(tmp_path)
    config.environment.rmdir()

    class UnexpectedExecutor:
        def validate(self, command):
            raise AssertionError("executor must not be reached")

        def run(self, command):
            raise AssertionError("executor must not be reached")

    try:
        run_host_prediction(config, executor=UnexpectedExecutor())
    except FileNotFoundError as error:
        assert "cherry Conda environment" in str(error)
    else:
        raise AssertionError("Missing cherry environment was not detected")


def test_host_prediction_help_is_detailed_and_english():
    try:
        from click.testing import CliRunner
        from MetaVirome.host_prediction.cli import host_prediction_cmd
    except ModuleNotFoundError:
        return

    result = CliRunner().invoke(host_prediction_cmd, ["--help"])
    assert result.exit_code == 0
    for expected in (
        "vOTUs.fasta",
        "--input_votus",
        "--protein-alignment-coverage",
        "--prophage-min-coverage",
        "--mag-crispr-task",
        "--mag-trna-min-coverage",
        "--mag-kmer-protein-coverage",
        "--crispr-task",
        "--gtdb-full-tree",
        "de_novo_wf",
        "--resume",
        "--force",
        "<CONDA_ENV_DIR>/Virome-host_prediction",
        "<DB_DIR>/iPHoP_db",
        "<CONDA_ENV_DIR>/Virome-cherry",
        "<DB_DIR>/cherry_db",
    ):
        assert expected in result.output
