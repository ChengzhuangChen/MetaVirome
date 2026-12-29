from pathlib import Path

from click.testing import CliRunner

from MetaVirome.cli import cli
from MetaVirome.qc_assembly.workflow import (
    QCAssemblyConfig,
    build_qc_assembly_commands,
)
from MetaVirome.votus_mapping.workflow import ReadPair


def _config(tmp_path: Path, assembler: str = "megahit") -> QCAssemblyConfig:
    read1 = tmp_path / "SampleA_R1.fastq.gz"
    read2 = tmp_path / "SampleA_R2.fastq.gz"
    read1.write_bytes(b"reads1")
    read2.write_bytes(b"reads2")
    return QCAssemblyConfig(
        read_pairs=(ReadPair("SampleA", read1, read2),),
        output_dir=tmp_path / "out",
        conda_environment_root=tmp_path / "envs",
        assembler=assembler,
    )


def test_megahit_is_default_and_uses_reference_fastp_settings(tmp_path):
    config = _config(tmp_path)
    fastp, assembly, publish, assessment = build_qc_assembly_commands(config)
    assert assessment.argv[0] == "metaquast"

    assert config.environment.name == "Virome-qc_assembly"
    assert fastp.argv[0] == "fastp"
    assert fastp.argv[fastp.argv.index("--qualified_quality_phred") + 1] == "20"
    assert fastp.argv[fastp.argv.index("--length_required") + 1] == "50"
    assert assembly.argv[0] == "megahit"
    assert assembly.argv[assembly.argv.index("--memory") + 1] == "0.9"
    assert config.raw_contigs(config.read_pairs[0]).name == "final.contigs.fa"
    assert publish.expected_outputs == (
        config.output_dir / "assembled_contigs" / "SampleA.contigs.fasta",
    )


def test_metaspades_uses_supplied_script_defaults(tmp_path):
    config = _config(tmp_path, assembler="metaspades")
    _, assembly, _, assessment = build_qc_assembly_commands(config)
    assert assessment.argv[0] == "metaquast"

    assert assembly.argv[0:2] == ("spades.py", "--meta")
    assert assembly.argv[assembly.argv.index("-k") + 1] == "21,33,55,77"
    assert assembly.argv[assembly.argv.index("--memory") + 1] == "300"
    assert "--only-assembler" in assembly.argv
    assert config.raw_contigs(config.read_pairs[0]).name == "contigs.fasta"


def test_qc_assembly_help_is_registered_and_detailed():
    result = CliRunner().invoke(cli, ["run", "qc-assembly", "--help"])

    assert result.exit_code == 0
    assert "--assembler [megahit|metaspades]" in result.output
    assert "--fastp-qualified-quality-phred" in result.output
    assert "--metaspades-memory-gb" in result.output
    assert "Virome-qc_assembly" in result.output


def test_old_fatsp_assembly_command_is_not_registered():
    result = CliRunner().invoke(cli, ["run", "--help"])

    assert result.exit_code == 0
    assert "qc-assembly" in result.output
    assert "fatsp-assembly" not in result.output
