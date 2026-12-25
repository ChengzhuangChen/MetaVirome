"""Lazy loader for official PhaBOX files under MetaVirome_db/cherry_db."""

from pathlib import Path
import pickle
from typing import Dict, Any

import pandas as pd


class HostDatabase:
    """Access host mappings, taxonomy tables, and sequence databases."""

    def __init__(self, db_dir: str):
        self.db_dir = Path(db_dir)
        self._cache: Dict[str, Any] = {}

        self._validate()

    def _validate(self):
        required = [
            "genus2host.pkl",
            "genus2hostlineage.pkl",
            "hostacc2ncbi.pkl",
            "hostacc2gtdb.pkl",
            "RefVirus.faa",
            "RefVirus.dmnd",
            "RefVirus.csv",
            "database_aai.tsv",
            "taxid.csv",
            "nodes.csv",
            "names.csv",
        ]
        for fname in required:
            if not (self.db_dir / fname).exists():
                raise FileNotFoundError(
                    f"Missing database file: {fname}. "
                    f"Please download the host reference database "
                    f"and point db_dir to the correct directory."
                )

    # Pickle mappings
    def _load_pkl(self, name: str):
        if name not in self._cache:
            with open(self.db_dir / name, "rb") as f:
                self._cache[name] = pickle.load(f)
        return self._cache[name]

    @property
    def genus_to_host(self) -> dict:
        return self._load_pkl("genus2host.pkl")

    @property
    def genus_to_host_lineage(self) -> dict:
        return self._load_pkl("genus2hostlineage.pkl")

    @property
    def crispr_acc_to_host(self) -> dict:
        return self._load_pkl("CRISPRs_acc2host.pkl")

    @property
    def host_acc_to_ncbi(self) -> dict:
        return self._load_pkl("hostacc2ncbi.pkl")

    @property
    def host_acc_to_gtdb(self) -> dict:
        return self._load_pkl("hostacc2gtdb.pkl")

    # Tabular data
    def load_database_aai(self) -> pd.DataFrame:
        key = "database_aai"
        if key not in self._cache:
            self._cache[key] = pd.read_csv(
                self.db_dir / "database_aai.tsv", sep="\t"
            )
        return self._cache[key]

    def load_taxid_map(self) -> Dict[str, int]:
        """Load reference protein or genome identifiers to NCBI taxids."""
        key = "taxid_map"
        if key not in self._cache:
            table = pd.read_csv(
                self.db_dir / "taxid.csv", header=None, dtype=str
            )
            mapping: Dict[str, int] = {}
            for _, row in table.iterrows():
                if len(row) < 2:
                    continue
                try:
                    mapping[str(row.iloc[0]).strip()] = int(float(row.iloc[1]))
                except (TypeError, ValueError):
                    continue
            self._cache[key] = mapping
        return self._cache[key]

    @staticmethod
    def _taxonomy_table(path: Path, columns) -> pd.DataFrame:
        """Read taxonomy CSV files with or without a header row."""
        table = pd.read_csv(path)
        if set(columns).issubset(table.columns):
            result = table.loc[:, columns].copy()
        else:
            table = pd.read_csv(path, header=None)
            if table.shape[1] < len(columns):
                raise ValueError(f"Taxonomy table has too few columns: {path}")
            result = table.iloc[:, :len(columns)].copy()
            result.columns = columns
        result["taxid"] = pd.to_numeric(result["taxid"], errors="coerce")
        result = result.dropna(subset=["taxid"])
        result["taxid"] = result["taxid"].astype(int)
        if "parent" in result:
            result["parent"] = pd.to_numeric(result["parent"], errors="coerce")
            result = result.dropna(subset=["parent"])
            result["parent"] = result["parent"].astype(int)
        return result

    def load_ncbi_nodes(self) -> pd.DataFrame:
        key = "ncbi_nodes"
        if key not in self._cache:
            self._cache[key] = self._taxonomy_table(
                self.db_dir / "nodes.csv", ["taxid", "parent", "rank"]
            )
        return self._cache[key]

    def load_ncbi_names(self) -> pd.DataFrame:
        key = "ncbi_names"
        if key not in self._cache:
            self._cache[key] = self._taxonomy_table(
                self.db_dir / "names.csv", ["taxid", "name"]
            )
        return self._cache[key]

    def load_ref_virus_info(self) -> pd.DataFrame:
        return pd.read_csv(self.db_dir / "RefVirus.csv")

    # Search-database paths
    @property
    def ref_virus_faa(self) -> str:
        return str(self.db_dir / "RefVirus.faa")

    @property
    def ref_virus_dmnd(self) -> str:
        return str(self.db_dir / "RefVirus.dmnd")

    @property
    def crispr_db(self) -> str:
        return str(self.db_dir / "crispr_db" / "allCRISPRs")

    @property
    def kmer_models_dir(self) -> str:
        return str(self.db_dir / "cherry")
