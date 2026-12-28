#!/usr/bin/env python3
"""Pure-Python DeePhage inference without MATLAB Runtime.

This implementation reproduces the preprocessing, length-specific model
selection, weighted score aggregation, and classification used by DeePhage.
It uses the four original DeePhage Keras model files without modification.
"""

from __future__ import print_function

import argparse
import csv
import gzip
import os
import sys

import numpy as np


MODEL_FILES = {
    400: "100_400_all_train_model.h5",
    800: "400_800_all_train_model.h5",
    1200: "800_1200_all_train_model.h5",
    1800: "1200_1800_all_train_model.h5",
}
AMBIGUOUS_BASES = str.maketrans(
    {
        "N": "G",
        "X": "A",
        "H": "T",
        "M": "C",
        "K": "G",
        "D": "A",
        "R": "G",
        "Y": "T",
        "S": "C",
        "W": "A",
        "B": "C",
        "V": "G",
    }
)
BASE_TO_COLUMN = {"T": 0, "G": 1, "C": 2, "A": 3}


class DeePhageError(Exception):
    """Raised for expected DeePhage input, model, or prediction errors."""


def open_text(path):
    if str(path).lower().endswith(".gz"):
        return gzip.open(path, "rt")
    return open(path, "r")


def read_fasta(path):
    """Yield full-header FASTA records like MATLAB ``fastaread``."""
    header = None
    sequence_parts = []
    found_record = False
    try:
        handle = open_text(path)
    except OSError as error:
        raise DeePhageError("Cannot open input FASTA '{}': {}".format(path, error))
    with handle:
        for line_number, raw_line in enumerate(handle, 1):
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith(">"):
                if header is not None:
                    found_record = True
                    yield header, "".join(sequence_parts)
                header = line[1:].strip()
                if not header:
                    raise DeePhageError(
                        "Empty FASTA header at line {}: {}".format(line_number, path)
                    )
                sequence_parts = []
                continue
            if header is None:
                raise DeePhageError(
                    "Sequence data precedes the first FASTA header at line {}: {}".format(
                        line_number, path
                    )
                )
            sequence_parts.append("".join(line.split()))
        if header is not None:
            found_record = True
            yield header, "".join(sequence_parts)
    if not found_record:
        raise DeePhageError("Input FASTA '{}' contains no records".format(path))


def adjust_uncertain_bases(sequence):
    return sequence.upper().translate(AMBIGUOUS_BASES)


def encode_one_hot(sequence, padded_length, strict_bases=False):
    if len(sequence) > padded_length:
        raise DeePhageError(
            "Sequence fragment length {} exceeds padding length {}".format(
                len(sequence), padded_length
            )
        )
    adjusted = adjust_uncertain_bases(sequence)
    matrix = np.zeros((padded_length, 4), dtype=np.int8)
    unknown = set()
    for row, base in enumerate(adjusted):
        column = BASE_TO_COLUMN.get(base)
        if column is None:
            unknown.add(base)
        else:
            matrix[row, column] = 1
    if strict_bases and unknown:
        raise DeePhageError(
            "Unsupported nucleotide character(s): {}".format(
                ", ".join(repr(base) for base in sorted(unknown))
            )
        )
    return matrix, unknown


def split_sequence(sequence):
    if not sequence:
        yield ""
        return
    for start in range(0, len(sequence), 1800):
        yield sequence[start : start + 1800]


def padded_length(fragment_length):
    if fragment_length <= 400:
        return 400
    if fragment_length <= 800:
        return 800
    if fragment_length <= 1200:
        return 1200
    return 1800


def load_models(model_dir):
    missing = []
    paths = {}
    for length, filename in sorted(MODEL_FILES.items()):
        path = os.path.join(model_dir, filename)
        paths[length] = path
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            missing.append(path)
    if missing:
        raise DeePhageError(
            "Missing or empty DeePhage model file(s):\n  {}".format(
                "\n  ".join(missing)
            )
        )
    os.environ.setdefault("KERAS_BACKEND", "tensorflow")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    try:
        from keras.models import load_model
    except ImportError as error:
        raise DeePhageError(
            "Cannot import Keras/TensorFlow in Virome-DeePhage: {}".format(error)
        )
    models = {}
    for length, path in sorted(paths.items()):
        try:
            models[length] = load_model(path, compile=False)
        except TypeError:
            models[length] = load_model(path)
        except Exception as error:
            raise DeePhageError(
                "Failed to load DeePhage model '{}': {}".format(path, error)
            )
    return models


def predict_sequence(sequence, models, batch_size=128, strict_bases=False):
    fragments_by_length = {400: [], 800: [], 1200: [], 1800: []}
    unknown = set()
    for fragment in split_sequence(sequence):
        target_length = padded_length(len(fragment))
        encoded, fragment_unknown = encode_one_hot(
            fragment, target_length, strict_bases=strict_bases
        )
        fragments_by_length[target_length].append(encoded)
        unknown.update(fragment_unknown)
    weighted_sum = 0.0
    total_weight = 0
    for target_length in (400, 800, 1200, 1800):
        encoded_fragments = fragments_by_length[target_length]
        if not encoded_fragments:
            continue
        inputs = np.stack(encoded_fragments, axis=0)
        try:
            predictions = models[target_length].predict(
                inputs, batch_size=batch_size, verbose=0
            )
        except Exception as error:
            raise DeePhageError(
                "Prediction failed for the {}-nt model: {}".format(
                    target_length, error
                )
            )
        predictions = np.asarray(predictions).reshape(-1)
        if predictions.size != len(encoded_fragments):
            raise DeePhageError(
                "The {}-nt model returned {} predictions for {} fragments".format(
                    target_length, predictions.size, len(encoded_fragments)
                )
            )
        weighted_sum += target_length * float(
            np.sum(predictions, dtype=np.float64)
        )
        total_weight += target_length * len(encoded_fragments)
    if total_weight == 0:
        raise DeePhageError("No sequence fragments were generated")
    return weighted_sum / total_weight, unknown


def classify_score(score, cutoff):
    lower = 0.5 - cutoff / 2.0
    upper = 0.5 + cutoff / 2.0
    if score <= lower:
        return "temperate"
    if score < 0.5:
        return "uncertain_temperate"
    if upper <= score <= 1:
        return "virulent"
    return "uncertain_virulent"


def verify_model_checksums(model_dir):
    """Verify SHA256SUMS when the file is present and return its status."""
    checksum_path = os.path.join(model_dir, "SHA256SUMS")
    if not os.path.isfile(checksum_path):
        return "not_available"
    import hashlib

    required = set(MODEL_FILES.values())
    checksums = {}
    with open(checksum_path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            fields = line.strip().split(None, 1)
            if len(fields) != 2:
                raise DeePhageError("Invalid SHA256SUMS line {}".format(number))
            expected, filename = fields
            if filename.startswith("*"):
                filename = filename[1:]
            if filename.startswith("./"):
                filename = filename[2:]
            if filename not in required or filename in checksums:
                raise DeePhageError("Unexpected or duplicate model in SHA256SUMS: {}".format(filename))
            checksums[filename] = expected
    missing = required.difference(checksums)
    if missing:
        raise DeePhageError("Missing models in SHA256SUMS: {}".format(", ".join(sorted(missing))))
    for filename, expected in checksums.items():
        path = os.path.join(model_dir, filename)
        digest = hashlib.sha256()
        with open(path, "rb") as model_handle:
            for chunk in iter(lambda: model_handle.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest().lower() != expected.lower():
            raise DeePhageError("Checksum mismatch for DeePhage model: {}".format(path))
    return "verified"


def run(
    input_path,
    output_path,
    model_dir,
    cutoff=0.4,
    batch_size=128,
    strict_bases=False,
    progress_every=1000,
    verify_checksums=True,
):
    if not 0 <= float(cutoff) < 1:
        raise DeePhageError("cutoff must be in the interval [0, 1)")
    if batch_size < 1 or progress_every < 0:
        raise DeePhageError("batch_size must be positive and progress_every cannot be negative")
    output_path = str(output_path)
    if not output_path.lower().endswith(".csv"):
        output_path += ".csv"
    output_dir = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(output_dir, exist_ok=True)
    if verify_checksums:
        status = verify_model_checksums(model_dir)
        print("DeePhage model checksum status: {}".format(status), file=sys.stderr)
    models = load_models(model_dir)
    temporary_output = output_path + ".tmp.{}".format(os.getpid())
    record_count = 0
    try:
        with open(temporary_output, "w", newline="") as output_handle:
            writer = csv.writer(output_handle)
            writer.writerow(
                ("Header", "Length", "lifestyle_score", "possible_lifestyle")
            )
            for header, sequence in read_fasta(input_path):
                if not sequence:
                    raise DeePhageError("Input FASTA contains an empty sequence: {}".format(header))
                score, unknown = predict_sequence(
                    sequence,
                    models,
                    batch_size=batch_size,
                    strict_bases=strict_bases,
                )
                writer.writerow(
                    (header, len(sequence), repr(float(score)), classify_score(score, cutoff))
                )
                record_count += 1
                if unknown:
                    print(
                        "Warning: record {!r} contains unsupported base(s) {}; "
                        "encoded as zero rows.".format(
                            header, ", ".join(repr(base) for base in sorted(unknown))
                        ),
                        file=sys.stderr,
                    )
                if progress_every and record_count % progress_every == 0:
                    print("Processed {} sequences...".format(record_count), file=sys.stderr)
        os.replace(temporary_output, output_path)
    except Exception:
        if os.path.exists(temporary_output):
            os.remove(temporary_output)
        raise
    if record_count == 0:
        raise DeePhageError("DeePhage produced no predictions")
    print("Finished: {} sequences -> {}".format(record_count, output_path))
    return output_path


def build_parser():
    parser = argparse.ArgumentParser(description="Run MetaVirome's pure-Python DeePhage adapter.")
    parser.add_argument("input")
    parser.add_argument("output")
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--cutoff", type=float, default=0.4)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--strict-bases", action="store_true")
    parser.add_argument("--progress-every", type=int, default=1000)
    parser.add_argument("--skip-checksum-verification", action="store_true")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        run(
            args.input,
            args.output,
            args.model_dir,
            cutoff=args.cutoff,
            batch_size=args.batch_size,
            strict_bases=args.strict_bases,
            progress_every=args.progress_every,
            verify_checksums=not args.skip_checksum_verification,
        )
    except (DeePhageError, OSError) as error:
        print("DeePhage error: {}".format(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
