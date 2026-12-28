import csv
import json
from pathlib import Path
import sys
from unittest.mock import patch

from MetaVirome.config import MODULE_ENVIRONMENTS
from MetaVirome.core.executor import CondaExecutor
from MetaVirome.scripts import integrate_taxonomy_evidence
from MetaVirome.scripts.run_genomad_taxonomy import map_protein_to_votu
from MetaVirome.taxonomy_classification.workflow import (
    MAIN_RUN_TAXONOMY_PROFILE,
    TAXONOMY_DATABASE_FILES,
    TaxonomyClassificationConfig,
    build_taxonomy_commands,
    run_taxonomy_classification,
)
from MetaVirome.workflows.main_run import build_main_run_plan


def write_fasta(path, records):
    with path.open("w", encoding="utf-8") as handle:
        for identifier, sequence in records:
            handle.write(f">{identifier}\n{sequence}\n")


def make_config(tmp_path, method="integrated"):
    input_votus = tmp_path / "02_votus_cluster" / "vOTUs.fasta"
    input_votus.parent.mkdir(parents=True)
    write_fasta(input_votus, [("vOTU_1", "A" * 1000), ("vOTU_2", "C" * 1000)])
    database_root = tmp_path / "MetaVirome_db"
    tax_database = database_root / "Tax_db"
    tax_database.mkdir(parents=True)
    for name in TAXONOMY_DATABASE_FILES:
        (tax_database / name).write_text("test\n", encoding="utf-8")
    (database_root / "geNomad_db").mkdir()
    environment_root = tmp_path / "envs"
    for name in ("Virome-Tax", "Virome-vContact2", "Virome-geNomad"):
        (environment_root / name).mkdir(parents=True)
    cluster_one = environment_root / "Virome-vContact2" / "bin" / "cluster_one-1.0.jar"
    cluster_one.parent.mkdir()
    cluster_one.write_text(
        "test\n", encoding="utf-8"
    )
    return TaxonomyClassificationConfig(
        input_votus=input_votus,
        output_dir=tmp_path / "03_taxonomy_classification",
        database_root=database_root,
        conda_environment_root=environment_root,
        method=method,
    )


def test_genomad_cli_rejects_integrated_only_options(tmp_path):
    try:
        from click.testing import CliRunner
    except ImportError:
        return
    from MetaVirome.taxonomy_classification.cli import taxonomy_classification_cmd

    config = make_config(tmp_path, method="genomad")
    result = CliRunner().invoke(
        taxonomy_classification_cmd,
        [
            "-i", str(config.input_votus),
            "-o", str(config.output_dir),
            "-m", "genomad",
            "-d", str(config.database_root),
            "-c", str(config.conda_environment_root),
            "--refseq-evalue", "1e-20",
        ],
    )

    assert result.exit_code == 2
    assert "require --method integrated" in result.output


def test_integrated_mode_builds_meta_taxonomy_chain(tmp_path):
    config = make_config(tmp_path)
    commands = build_taxonomy_commands(config)

    assert MODULE_ENVIRONMENTS["tax-classification"] == (
        "Virome-Tax",
        "Virome-vContact2",
        "Virome-geNomad",
    )
    assert MAIN_RUN_TAXONOMY_PROFILE["method"] == "integrated"
    assert MAIN_RUN_TAXONOMY_PROFILE["refseq_sensitivity"] == "default"
    assert MAIN_RUN_TAXONOMY_PROFILE["vcontact_rel_mode"] == "Diamond"
    assert [command.name for command in commands] == [
        "geNomad protein and taxonomy annotation",
        "RefSeq and marker VOG evidence search",
        "vContact2 reference network",
        "MetaVirome taxonomy evidence integration",
    ]
    assert commands[0].environment.name == "Virome-geNomad"
    assert commands[1].environment.name == "Virome-Tax"
    assert commands[2].environment.name == "Virome-vContact2"
    assert commands[3].environment.name == "Virome-Tax"
    assert "--min-seq-id" not in commands[2].argv
    assert str(config.final_taxonomy) in commands[3].argv
    search = commands[1].argv
    assert search[search.index("--refseq-evalue") + 1] == "1e-05"
    assert search[search.index("--refseq-query-cover") + 1] == "50.0"
    assert search[search.index("--refseq-subject-cover") + 1] == "50.0"
    assert search[search.index("--refseq-max-targets") + 1] == "10000"
    assert search[search.index("--vog-report-evalue") + 1] == "0.01"
    network = commands[2].argv
    assert network[network.index("--rel-mode") + 1] == "Diamond"
    assert network[network.index("--pcs-mode") + 1] == "MCL"
    assert network[network.index("--vcs-mode") + 1] == "ClusterONE"
    integration = commands[3].argv
    assert integration[integration.index("--refseq-min-protein-fraction") + 1] == "0.3"
    assert integration[integration.index("--refseq-min-consensus") + 1] == "0.5"
    assert integration[integration.index("--vog-hit-evalue") + 1] == "1e-05"
    assert integration[integration.index("--vog-min-bitscore") + 1] == "40.0"
    assert integration[integration.index("--vcontact-min-confidence") + 1] == "0.9"


def test_genomad_mode_uses_only_genomad_environment(tmp_path):
    config = make_config(tmp_path, method="genomad")
    commands = build_taxonomy_commands(config)

    assert [command.name for command in commands] == [
        "geNomad protein and taxonomy annotation",
        "Publish geNomad taxonomy",
    ]
    assert {command.environment.name for command in commands} == {"Virome-geNomad"}
    assert all("run_vcontact_taxonomy.py" not in command.argv for command in commands)
    assert all("--vcontact-overview" not in command.argv for command in commands)


def test_current_genomad_and_evidence_parameters_are_forwarded(tmp_path):
    base = make_config(tmp_path)
    config = TaxonomyClassificationConfig(
        input_votus=base.input_votus,
        output_dir=base.output_dir,
        database_root=base.database_root,
        conda_environment_root=base.conda_environment_root,
        genomad_splits=8,
        genomad_sensitivity=6.5,
        genomad_evalue=1e-5,
        genomad_lenient_taxonomy=True,
        genomad_full_ictv_lineage=True,
        genomad_use_minimal_db=True,
        genomad_cleanup=True,
        genomad_verbose=False,
        refseq_sensitivity="very-sensitive",
        refseq_min_identity=30.0,
        refseq_top=10.0,
        refseq_block_size=1.0,
        refseq_index_chunks=2,
        refseq_matrix="PAM70",
        refseq_min_protein_fraction=0.4,
        vog_max_sensitivity=True,
        vog_disable_bias_filter=True,
        vcontact_min_confidence=0.95,
        vcontact_rel_mode="BLASTP",
        vcontact_pcs_mode="MCL",
        vcontact_vcs_mode="MCL",
    )
    commands = build_taxonomy_commands(config)
    genomad = commands[0].argv
    integration = commands[-1].argv

    assert genomad[genomad.index("--splits") + 1] == "8"
    assert genomad[genomad.index("--sensitivity") + 1] == "6.5"
    assert "--lenient-taxonomy" in genomad
    assert "--full-ictv-lineage" in genomad
    assert "--use-minimal-db" in genomad
    assert "--cleanup" in genomad
    assert "--quiet" in genomad
    search = commands[1].argv
    assert search[search.index("--refseq-sensitivity") + 1] == "very-sensitive"
    assert search[search.index("--refseq-min-identity") + 1] == "30.0"
    assert search[search.index("--refseq-top") + 1] == "10.0"
    assert search[search.index("--refseq-block-size") + 1] == "1.0"
    assert search[search.index("--refseq-index-chunks") + 1] == "2"
    assert search[search.index("--refseq-matrix") + 1] == "PAM70"
    assert "--vog-max-sensitivity" in search
    assert "--vog-disable-bias-filter" in search
    vcontact = commands[2].argv
    assert vcontact[vcontact.index("--rel-mode") + 1] == "BLASTP"
    assert vcontact[vcontact.index("--pcs-mode") + 1] == "MCL"
    assert vcontact[vcontact.index("--vcs-mode") + 1] == "MCL"
    assert "--cluster-one-jar" not in vcontact
    assert "--genomad-full-ictv-lineage" in integration
    assert integration[integration.index("--refseq-min-protein-fraction") + 1] == "0.4"
    assert integration[integration.index("--vcontact-min-confidence") + 1] == "0.95"


def test_main_run_records_integrated_taxonomy_as_default(tmp_path):
    plan = build_main_run_plan(tmp_path / "out", "all", False, None)
    taxonomy_step = next(step for step in plan.steps if step.module == "tax-classification")

    assert taxonomy_step.output_dir.name == "03_taxonomy_classification"
    assert taxonomy_step.environments == (
        "Virome-Tax",
        "Virome-vContact2",
        "Virome-geNomad",
    )
    assert plan.metadata["taxonomy_classification"]["method"] == "integrated"
    assert plan.metadata["taxonomy_classification"]["profile"]["refseq_evalue"] == 1e-5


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


def test_taxonomy_resume_skips_only_fingerprint_verified_steps(tmp_path):
    config = make_config(tmp_path)
    commands = run_taxonomy_classification(config, executor=CreatingExecutor())

    resume_executor = CreatingExecutor()
    run_taxonomy_classification(config, executor=resume_executor, resume=True)
    assert resume_executor.ran == []

    commands[1].expected_outputs[0].write_text("tampered\n", encoding="utf-8")
    tampered_resume = CreatingExecutor()
    run_taxonomy_classification(config, executor=tampered_resume, resume=True)
    assert tampered_resume.ran == [
        "RefSeq and marker VOG evidence search",
        "vContact2 reference network",
        "MetaVirome taxonomy evidence integration",
    ]


def test_meta_integration_selects_deepest_evidence_and_keeps_all_votus(tmp_path):
    votus = tmp_path / "vOTUs.fasta"
    write_fasta(
        votus,
        [("v1", "AAAA"), ("v2", "CCCC"), ("v3", "GGGG"), ("v4", "TTTT")],
    )
    genomad = tmp_path / "taxonomy.tsv"
    genomad.write_text(
        "seq_name\tlineage\n"
        "v1\tViruses;R;K;P;C;O;F\n"
        "v2\tUnclassified\n"
        "v3\tUnclassified\n"
        "v4\tUnclassified\n",
        encoding="utf-8",
    )
    protein_map = tmp_path / "protein_map.csv"
    protein_map.write_text(
        "protein_id,votu_id,keywords\np1,v1,None\np2,v2,None\n",
        encoding="utf-8",
    )
    diamond = tmp_path / "diamond.tsv"
    diamond.write_text("p1\trefp\t100\n", encoding="utf-8")
    refseq_map = tmp_path / "refseq.tsv"
    refseq_map.write_text("refp\tR;K;P;C;O;F;G;S\n", encoding="utf-8")
    hmm = tmp_path / "vog.tblout"
    hmm.write_text("p2 - VOG1 - 1e-20 50 0 - - -\n", encoding="utf-8")
    vog_map = tmp_path / "vog.tsv"
    vog_map.write_text("VOG1\tmarker\tR;K;P;C;O;F\n", encoding="utf-8")
    reference_map = tmp_path / "imgvr.csv"
    with reference_map.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("protein_id", "contig_id", "keywords"))
        writer.writerow(("ref_protein", "reference_1", "R;K;P;C;O;F;G;NA"))
    overview = tmp_path / "overview.csv"
    with overview.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("Genome", "x1", "x2", "VC", "x4", "x5", "x6", "x7", "x8", "Genus Confidence Score"))
        writer.writerow(("reference_1", "", "", "VC_1", "", "", "", "", "", "0.95"))
        writer.writerow(("v3", "", "", "VC_1", "", "", "", "", "", "0.95"))

    output = tmp_path / "vOTU_taxonomy.tsv"
    evidence = tmp_path / "evidence.tsv"
    summary = tmp_path / "summary.tsv"
    argv = [
        "integrate_taxonomy_evidence.py", "--method", "integrated",
        "--input-votus", str(votus), "--genomad-taxonomy", str(genomad),
        "--protein-map", str(protein_map), "--diamond-tsv", str(diamond),
        "--refseq-tax-map", str(refseq_map), "--hmm-tblout", str(hmm),
        "--vog-marker-table", str(vog_map), "--vcontact-overview", str(overview),
        "--imgvr-map", str(reference_map), "--output", str(output),
        "--evidence-output", str(evidence), "--summary", str(summary),
    ]
    with patch.object(sys, "argv", argv):
        assert integrate_taxonomy_evidence.main() == 0

    rows = {
        row["votu_id"]: row
        for row in csv.DictReader(output.open(encoding="utf-8"), delimiter="\t")
    }
    assert len(rows) == 4
    assert rows["v1"]["evidence_source"] == "refseq"
    assert rows["v1"]["assigned_rank"] == "species"
    assert rows["v2"]["evidence_source"] == "vog"
    assert rows["v3"]["evidence_source"] == "vcontact2"
    assert rows["v4"]["status"] == "Unclassified"


def test_genomad_protein_mapping_handles_votu_ids_with_underscores():
    identifiers = {"sample_1_vOTU_25", "sample_1_vOTU"}

    assert map_protein_to_votu("sample_1_vOTU_25_7", identifiers) == "sample_1_vOTU_25"


def test_genomad_taxonomy_requires_every_input_votu(tmp_path):
    taxonomy = tmp_path / "taxonomy.tsv"
    taxonomy.write_text(
        "seq_name\tlineage\nonly_one\tViruses;R;K;P;C;O;F\n",
        encoding="utf-8",
    )

    try:
        integrate_taxonomy_evidence.parse_genomad(
            taxonomy, {"only_one", "missing_votu"}
        )
    except ValueError as error:
        assert "missing input vOTU IDs" in str(error)
    else:
        raise AssertionError("Incomplete geNomad taxonomy output was accepted")


def test_full_genomad_lineage_is_reduced_to_major_ictv_ranks():
    lineage = (
        "Viruses;Realm;Subrealm;Kingdom;Subkingdom;Phylum;Subphylum;"
        "Class;Subclass;Order;Suborder;Family;Subfamily;Genus;Subgenus;Species"
    )

    assert integrate_taxonomy_evidence.normalize_genomad_taxonomy(
        lineage, full_ictv_lineage=True
    ) == (
        "Realm", "Kingdom", "Phylum", "Class", "Order", "Family", "Genus", "Species"
    )


def test_integrated_selection_uses_depth_before_source_priority(tmp_path):
    evidence = {
        "refseq": {
            "v1": integrate_taxonomy_evidence.Evidence(
                "refseq", ("R", "K", "P", "C", "O", "F", "NA", "NA"), "refseq"
            ),
            "v2": integrate_taxonomy_evidence.Evidence(
                "refseq", ("R", "K", "P", "C", "O", "F", "NA", "NA"), "refseq"
            ),
        },
        "vog": {
            "v2": integrate_taxonomy_evidence.Evidence(
                "vog", ("R", "K", "P", "C", "O", "F2", "NA", "NA"), "vog"
            )
        },
        "vcontact2": {},
        "genomad": {
            "v1": integrate_taxonomy_evidence.Evidence(
                "genomad", ("R", "K", "P", "C", "O", "F", "G", "NA"), "genomad"
            )
        },
    }
    output = tmp_path / "taxonomy.tsv"
    evidence_output = tmp_path / "evidence.tsv"
    summary = tmp_path / "summary.tsv"

    integrate_taxonomy_evidence.write_results(
        ["v1", "v2", "v3"],
        evidence,
        integrate_taxonomy_evidence.parse_priority(
            "refseq,vog,vcontact2,genomad"
        ),
        output,
        evidence_output,
        summary,
    )

    rows = {
        row["votu_id"]: row
        for row in csv.DictReader(output.open(encoding="utf-8"), delimiter="\t")
    }
    assert rows["v1"]["evidence_source"] == "genomad"
    assert rows["v1"]["assigned_rank"] == "genus"
    assert rows["v2"]["evidence_source"] == "refseq"
    assert rows["v2"]["assigned_rank"] == "family"
    assert rows["v3"]["status"] == "Unclassified"


def test_refseq_and_vog_ties_are_conservative(tmp_path):
    protein_map = {"p1": "v1", "p2": "v1"}
    protein_counts = {"v1": 2}
    refseq_map = tmp_path / "refseq.tsv"
    refseq_map.write_text(
        "r1\tR;K;P;C;O;F1;NA;NA\n"
        "r2\tR;K;P;C;O;F2;NA;NA\n",
        encoding="utf-8",
    )
    diamond = tmp_path / "diamond.tsv"
    diamond.write_text("p1\tr1\t100\np2\tr2\t100\n", encoding="utf-8")
    assert integrate_taxonomy_evidence.refseq_evidence(
        diamond, refseq_map, protein_map, protein_counts, 0.3, 0.5
    ) == {}

    marker_map = tmp_path / "vog.tsv"
    marker_map.write_text(
        "VOG1\tmarker\tR;K;P;C;O;F1\n"
        "VOG2\tmarker\tR;K;P;C;O;F2\n",
        encoding="utf-8",
    )
    hmm = tmp_path / "vog.tblout"
    hmm.write_text(
        "p1 - VOG1 - 1e-20 50 0 - - -\n"
        "p2 - VOG2 - 1e-20 50 0 - - -\n",
        encoding="utf-8",
    )
    assert integrate_taxonomy_evidence.vog_evidence(
        hmm, marker_map, protein_map, 1e-5, 40
    ) == {}
