"""Safe command wrappers and input helpers for host prediction."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import logging
import shlex
import subprocess
import tempfile
import time
from typing import Dict, Optional, Sequence

from Bio import SeqIO
import pandas as pd


logger = logging.getLogger("host_prediction")


def run_command(command: Sequence[str]) -> None:
    """Run one external command without a shell and preserve its live output."""
    argv = tuple(str(item) for item in command)
    display_command = shlex.join(argv)
    logger.info("Starting external command: %s", display_command)
    started = time.monotonic()
    try:
        result = subprocess.run(argv, check=False)
    except FileNotFoundError as error:
        logger.error(
            "Executable was not found for command: %s", display_command
        )
        raise RuntimeError(
            f"Required executable is unavailable: {argv[0]}"
        ) from error
    elapsed = time.monotonic() - started
    logger.info(
        "External command finished: executable=%s; exit_code=%d; elapsed_seconds=%.3f",
        argv[0],
        result.returncode,
        elapsed,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed with exit code {result.returncode}: {display_command}"
        )


def run_prodigal_gv(fasta: str, out_protein: str) -> str:
    """Predict metagenomic genes with the PhaBOX Prodigal-gv dependency."""
    run_command(
        (
            "prodigal-gv",
            "-i",
            fasta,
            "-a",
            out_protein,
            "-p",
            "meta",
        )
    )
    return out_protein


def parallel_prodigal_gv(
    fasta: str,
    out_protein: str,
    threads: int = 8,
) -> str:
    """Run Prodigal-gv over independent FASTA chunks and merge proteins."""
    records = list(SeqIO.parse(fasta, "fasta"))
    if not records:
        raise ValueError(f"Input FASTA contains no sequences: {fasta}")

    worker_count = min(max(1, int(threads)), len(records))
    if worker_count == 1:
        return run_prodigal_gv(fasta, out_protein)

    logger.info(
        "Running Prodigal-gv in parallel: sequences=%d; workers=%d",
        len(records),
        worker_count,
    )
    with tempfile.TemporaryDirectory(prefix="metavirome_prodigal_gv_") as temp_dir:
        temp_root = Path(temp_dir)
        chunk_outputs = []
        futures = []
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            for index in range(worker_count):
                chunk_input = temp_root / f"chunk_{index:04d}.fasta"
                chunk_output = temp_root / f"chunk_{index:04d}.faa"
                SeqIO.write(records[index::worker_count], chunk_input, "fasta")
                chunk_outputs.append(chunk_output)
                futures.append(
                    executor.submit(
                        run_prodigal_gv,
                        str(chunk_input),
                        str(chunk_output),
                    )
                )
            for future in futures:
                future.result()

        output_path = Path(out_protein)
        with output_path.open("w", encoding="utf-8") as output_handle:
            for chunk_output in chunk_outputs:
                with chunk_output.open("r", encoding="utf-8") as chunk_handle:
                    for line in chunk_handle:
                        output_handle.write(line)
    return out_protein


def make_blastdb(
    fasta: str,
    dbtype: str = "nucl",
    parse_seqids: bool = False,
    out_prefix: Optional[str] = None,
) -> str:
    """Build a BLAST database and return its output prefix."""
    prefix = out_prefix or fasta
    command = ["makeblastdb", "-in", fasta, "-dbtype", dbtype, "-out", prefix]
    if parse_seqids:
        command.append("-parse_seqids")
    run_command(command)
    return prefix


def run_blastn(
    query: str,
    db: str,
    out: str,
    task: str = "blastn",
    evalue: float = 1e-5,
    max_target_seqs: int = 500,
    threads: int = 8,
    min_identity: Optional[float] = None,
    include_query_length: bool = False,
    include_subject_length: bool = False,
    output_fields: Optional[Sequence[str]] = None,
    gap_open: Optional[int] = None,
    penalty: Optional[int] = None,
    gap_extend: Optional[int] = None,
    word_size: Optional[int] = None,
    dust: Optional[str] = None,
) -> str:
    """Run BLASTN with a stable tabular schema and optional sequence lengths."""
    if output_fields is None:
        fields = [
            "qseqid", "sseqid", "pident", "length", "mismatch", "gapopen",
            "qstart", "qend", "sstart", "send", "evalue", "bitscore",
        ]
        if include_query_length:
            fields.append("qlen")
        if include_subject_length:
            fields.append("slen")
    else:
        fields = [str(field) for field in output_fields]
    command = [
        "blastn",
        "-task",
        task,
        "-query",
        query,
        "-db",
        db,
        "-out",
        out,
        "-outfmt",
        "6 " + " ".join(fields),
        "-evalue",
        str(evalue),
        "-max_target_seqs",
        str(max_target_seqs),
        "-num_threads",
        str(threads),
    ]
    if min_identity is not None:
        command.extend(("-perc_identity", str(min_identity)))
    for flag, value in (
        ("-gapopen", gap_open),
        ("-penalty", penalty),
        ("-gapextend", gap_extend),
        ("-word_size", word_size),
        ("-dust", dust),
    ):
        if value is not None:
            command.extend((flag, str(value)))
    run_command(command)
    return out


def make_diamond_db(fasta: str) -> str:
    """Build a DIAMOND protein database."""
    dmnd = f"{fasta}.dmnd"
    run_command(("diamond", "makedb", "--in", fasta, "-d", dmnd))
    return dmnd


def run_diamond_blastp(
    query: str,
    db: str,
    out: str,
    threads: int = 8,
    sensitive: Optional[bool] = True,
    evalue: Optional[float] = 1e-5,
    max_target_seqs: Optional[int] = 10000,
    query_cover: Optional[float] = None,
    subject_cover: Optional[float] = None,
) -> str:
    """Run DIAMOND BLASTP with a stable tabular output schema."""
    command = [
            "diamond",
            "blastp",
            "--query",
            query,
            "--db",
            db,
            "--out",
            out,
            "--outfmt",
            "6",
            "qseqid",
            "sseqid",
            "pident",
            "length",
            "mismatch",
            "gapopen",
            "qstart",
            "qend",
            "sstart",
            "send",
            "evalue",
            "bitscore",
            "--threads",
            str(threads),
    ]
    if sensitive is not None:
        command.insert(2, "--very-sensitive" if sensitive else "--sensitive")
    if evalue is not None:
        command.extend(("--evalue", str(evalue)))
    if max_target_seqs is not None:
        command.extend(("--max-target-seqs", str(max_target_seqs)))
    if query_cover is not None:
        command.extend(("--query-cover", str(query_cover)))
    if subject_cover is not None:
        command.extend(("--subject-cover", str(subject_cover)))
    run_command(command)
    return out


def run_crt(crt_jar: str, mag_fasta: str, output_file: str) -> str:
    """Find CRISPR spacers in one MAG with the CHERRY CRT invocation."""
    run_command(("java", "-cp", crt_jar, "crt", mag_fasta, output_file))
    return output_file


def run_aragorn(mag_fasta: str, output_fasta: str) -> str:
    """Predict bacterial/archaeal tRNAs in one MAG with ARAGORN."""
    run_command(("aragorn", "-t", "-gcbact", "-o", output_fasta, "-fo", mag_fasta))
    return output_fasta


def run_mcl(abc_file: str, out_file: str, inflation: float = 2.0) -> str:
    """Cluster a weighted ABC network with MCL."""
    run_command(("mcl", abc_file, "--abc", "-I", str(inflation), "-o", out_file))
    return out_file


def scan_mag_directory(mag_dir: str) -> Dict[str, str]:
    """Return one FASTA path per MAG ID from a non-recursive directory scan."""
    mags: Dict[str, str] = {}
    for path in sorted(Path(mag_dir).iterdir()):
        if path.is_file() and path.suffix.lower() in (".fa", ".fna", ".fasta"):
            mags.setdefault(path.stem, str(path))
    return mags


def run_blastn_prophage(
    query_fa: str,
    mag_db: str,
    out: str,
    threads: int = 8,
    identity_cutoff: float = 98.0,
) -> str:
    """Run the MAG nucleotide search used for prophage evidence."""
    return run_blastn(
        query=query_fa,
        db=mag_db,
        out=out,
        task="blastn",
        evalue=1,
        max_target_seqs=1,
        threads=threads,
        min_identity=identity_cutoff,
        include_query_length=True,
    )


def run_per_mag_prophage_search(
    query_fa: str,
    mag_fastas: Dict[str, str],
    work_dir: str,
    out: str,
    threads: int = 8,
    identity_cutoff: float = 98.0,
) -> str:
    """Search every MAG independently and combine PhaBOX-compatible hits."""
    work_root = Path(work_dir)
    database_dir = work_root / "blast_db"
    result_dir = work_root / "blast_out"
    database_dir.mkdir(parents=True, exist_ok=True)
    result_dir.mkdir(parents=True, exist_ok=True)

    output_path = Path(out)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as combined_handle:
        for index, (mag_id, mag_fasta) in enumerate(sorted(mag_fastas.items()), 1):
            safe_name = f"mag_{index:06d}"
            database_prefix = database_dir / safe_name
            result_path = result_dir / f"{safe_name}.tsv"
            logger.info(
                "Running independent prophage search: MAG=%s; index=%d/%d",
                mag_id,
                index,
                len(mag_fastas),
            )
            make_blastdb(
                mag_fasta,
                dbtype="nucl",
                parse_seqids=True,
                out_prefix=str(database_prefix),
            )
            run_blastn_prophage(
                query_fa,
                str(database_prefix),
                str(result_path),
                threads=threads,
                identity_cutoff=identity_cutoff,
            )
            if not result_path.is_file():
                raise RuntimeError(
                    f"Prophage BLASTN did not create its result for MAG {mag_id}: "
                    f"{result_path}"
                )
            with result_path.open(encoding="utf-8") as result_handle:
                for line_number, line in enumerate(result_handle, 1):
                    fields = line.rstrip("\n").split("\t")
                    if len(fields) < 2:
                        raise ValueError(
                            "Malformed prophage BLASTN row for MAG "
                            f"{mag_id} at line {line_number}: {line.rstrip()}"
                        )
                    fields[1] = f"{mag_id}|{fields[1]}"
                    combined_handle.write("\t".join(fields) + "\n")

    logger.info(
        "Combined independent prophage searches for %d MAGs: %s",
        len(mag_fastas),
        output_path,
    )
    return str(output_path)


def parse_gtdbtk(gtdb_file: str) -> pd.DataFrame:
    """Parse a GTDB-Tk summary table into explicit taxonomy ranks."""
    dataframe = pd.read_csv(gtdb_file, sep="\t")
    if dataframe.empty or "classification" not in dataframe.columns:
        raise ValueError(
            "GTDB-Tk summary must contain at least one row and a classification column"
        )
    dataframe = dataframe.rename(columns={dataframe.columns[0]: "genome_id"})
    ranks = ["domain", "phylum", "class", "order", "family", "genus", "species"]

    def parse_classification(text: str) -> pd.Series:
        parts = {}
        rank_map = {
            "d": "domain",
            "p": "phylum",
            "c": "class",
            "o": "order",
            "f": "family",
            "g": "genus",
            "s": "species",
        }
        for item in str(text).split(";"):
            item = item.strip()
            if item and "__" in item:
                prefix, value = item.split("__", 1)
                if prefix in rank_map:
                    parts[rank_map[prefix]] = value
        return pd.Series(parts)

    taxonomy = dataframe["classification"].apply(parse_classification)
    for rank in ranks:
        if rank not in taxonomy.columns:
            taxonomy[rank] = ""
    taxonomy[ranks] = taxonomy[ranks].fillna("")
    return pd.concat([dataframe[["genome_id"]], taxonomy[ranks]], axis=1)
