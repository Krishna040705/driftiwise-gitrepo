from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def infer_csv_schema(file_path: Path, preview_rows: int = 25) -> Dict[str, Any]:
    df = pd.read_csv(file_path)
    columns_info: List[Dict[str, Any]] = []
    timestamp_candidates: List[str] = []
    numeric_columns: List[str] = []
    categorical_columns: List[str] = []
    device_id_candidates: List[str] = []

    for col in df.columns:
        series = df[col]
        col_lower = col.lower()
        inferred_type = "categorical"

        if "device" in col_lower or "node" in col_lower or "sensor_id" in col_lower:
            device_id_candidates.append(col)

        if pd.api.types.is_numeric_dtype(series):
            inferred_type = "numeric"
            numeric_columns.append(col)
        else:
            # Check if convertible to numeric mostly
            numeric_conv = pd.to_numeric(series.dropna(), errors="coerce")
            if len(series.dropna()) > 0 and numeric_conv.notna().mean() > 0.85:
                inferred_type = "numeric"
                numeric_columns.append(col)
            else:
                # Check if timestamp
                try:
                    parsed = pd.to_datetime(series.dropna().head(50), errors="coerce", format="mixed")
                    if len(parsed) > 0 and parsed.notna().mean() > 0.8:
                        inferred_type = "timestamp"
                        timestamp_candidates.append(col)
                    else:
                        categorical_columns.append(col)
                except Exception:
                    categorical_columns.append(col)

        missing_count = int(series.isna().sum())
        columns_info.append(
            {
                "name": col,
                "inferred_type": inferred_type,
                "missing_count": missing_count,
                "missing_pct": round((missing_count / max(len(df), 1)) * 100, 2),
                "unique_count": int(series.nunique(dropna=True)),
            }
        )

    # Fallback timestamp heuristic by name
    if not timestamp_candidates:
        for col in df.columns:
            if any(k in col.lower() for k in ("time", "date", "ts", "stamp")):
                timestamp_candidates.append(col)

    preview = df.head(preview_rows).replace({np.nan: None}).to_dict(orient="records")
    return {
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "columns": columns_info,
        "timestamp_candidates": timestamp_candidates,
        "device_id_candidates": device_id_candidates,
        "numeric_columns": numeric_columns,
        "categorical_columns": categorical_columns,
        "preview": preview,
    }


def validate_dataset_quality(
    file_path: Path,
    timestamp_column: Optional[str] = None,
    numeric_columns: Optional[List[str]] = None,
    device_id_column: Optional[str] = None,
) -> Dict[str, Any]:
    df = pd.read_csv(file_path)
    total_rows = int(len(df))
    missing_by_col = {col: int(df[col].isna().sum()) for col in df.columns}
    total_missing = sum(missing_by_col.values())
    duplicate_rows = int(df.duplicated().sum())

    invalid_numeric: Dict[str, int] = {}
    check_num_cols = numeric_columns or [
        c for c in df.columns if c not in {timestamp_column, device_id_column}
    ]
    for col in check_num_cols:
        if col in df.columns:
            non_null = df[col].dropna()
            coerced = pd.to_numeric(non_null, errors="coerce")
            invalid_count = int(coerced.isna().sum())
            if invalid_count > 0:
                invalid_numeric[col] = invalid_count

    invalid_timestamps = 0
    out_of_order_timestamps = 0
    inconsistent_intervals = 0
    median_interval_seconds: Optional[float] = None

    if timestamp_column and timestamp_column in df.columns:
        parsed_ts = pd.to_datetime(df[timestamp_column], errors="coerce", utc=True)
        invalid_timestamps = int(parsed_ts.isna().sum())
        valid_ts = parsed_ts.dropna()
        if len(valid_ts) > 1:
            diffs = valid_ts.diff().dt.total_seconds().dropna()
            out_of_order_timestamps = int((diffs < 0).sum())
            positive_diffs = diffs[diffs > 0]
            if len(positive_diffs) > 0:
                median_interval = float(positive_diffs.median())
                median_interval_seconds = round(median_interval, 3)
                if median_interval > 0:
                    inconsistent_intervals = int(
                        ((positive_diffs - median_interval).abs() > (0.5 * median_interval)).sum()
                    )

    quality_score = 100.0
    if total_rows > 0:
        quality_score -= min(30.0, (total_missing / (total_rows * max(len(df.columns), 1))) * 100.0)
        quality_score -= min(20.0, (duplicate_rows / total_rows) * 100.0)
        quality_score -= min(20.0, (invalid_timestamps / total_rows) * 100.0)
        quality_score -= min(15.0, (out_of_order_timestamps / total_rows) * 100.0)
        quality_score -= min(15.0, (sum(invalid_numeric.values()) / total_rows) * 100.0)

    return {
        "total_rows": total_rows,
        "total_columns": int(len(df.columns)),
        "missing_by_column": missing_by_col,
        "total_missing_cells": int(total_missing),
        "duplicate_rows": duplicate_rows,
        "invalid_numeric_counts": invalid_numeric,
        "invalid_timestamps": invalid_timestamps,
        "out_of_order_timestamps": out_of_order_timestamps,
        "inconsistent_intervals": inconsistent_intervals,
        "median_interval_seconds": median_interval_seconds,
        "quality_score": round(max(0.0, quality_score), 2),
        "passed_basic_checks": total_rows >= 30 and invalid_timestamps < total_rows,
    }


def preprocess_and_window(
    file_path: Path,
    output_npz_path: Path,
    output_csv_path: Path,
    *,
    timestamp_column: str,
    feature_columns: List[str],
    target_column: str,
    device_id_column: Optional[str] = None,
    missing_strategy: str = "linear",  # ffill | bfill | linear | mean | drop
    normalization: str = "standard",  # standard | minmax | none
    window_size: int = 24,
    horizon: int = 1,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
) -> Dict[str, Any]:
    if not feature_columns:
        raise ValueError("At least one input feature column must be selected.")
    if target_column not in feature_columns:
        # Ensure target is also kept in working columns, and optionally included in features
        all_cols = list(dict.fromkeys(feature_columns + [target_column]))
    else:
        all_cols = list(dict.fromkeys(feature_columns))

    df = pd.read_csv(file_path)
    if timestamp_column not in df.columns:
        raise ValueError(f"Timestamp column '{timestamp_column}' not found in dataset.")

    # Parse timestamps and sort strictly chronologically (no random shuffling)
    df[timestamp_column] = pd.to_datetime(df[timestamp_column], errors="coerce", utc=True)
    dropped_bad_ts = int(df[timestamp_column].isna().sum())
    df = df.dropna(subset=[timestamp_column])

    # Remove exact duplicate rows
    before_dedup = len(df)
    if device_id_column and device_id_column in df.columns:
        df = df.sort_values([device_id_column, timestamp_column])
        df = df.drop_duplicates(subset=[device_id_column, timestamp_column], keep="first")
    else:
        df = df.sort_values(timestamp_column)
        df = df.drop_duplicates(subset=[timestamp_column], keep="first")
    duplicates_removed = before_dedup - len(df)

    # Coerce numeric feature and target columns
    for col in all_cols:
        if col not in df.columns:
            raise ValueError(f"Column '{col}' not found in dataset.")
        df[col] = pd.to_numeric(df[col], errors="coerce")

    missing_before = int(df[all_cols].isna().sum().sum())
    if missing_strategy == "ffill":
        df[all_cols] = df[all_cols].ffill().bfill()
    elif missing_strategy == "bfill":
        df[all_cols] = df[all_cols].bfill().ffill()
    elif missing_strategy == "linear":
        df[all_cols] = df[all_cols].interpolate(method="linear", limit_direction="both")
    elif missing_strategy == "mean":
        for col in all_cols:
            df[col] = df[col].fillna(df[col].mean())
    elif missing_strategy == "drop":
        df = df.dropna(subset=all_cols)
    else:
        raise ValueError(f"Unsupported missing_strategy: {missing_strategy}")

    df = df.dropna(subset=all_cols).reset_index(drop=True)
    if len(df) < window_size + horizon + 10:
        raise ValueError(
            f"Insufficient clean rows ({len(df)}) for window_size={window_size} and horizon={horizon}."
        )

    # Sort globally chronologically before splitting
    df = df.sort_values(timestamp_column).reset_index(drop=True)

    n = len(df)
    train_end = int(n * train_ratio)
    val_end = int(n * (train_ratio + val_ratio))
    if train_end <= window_size + horizon or val_end <= train_end + window_size + horizon:
        raise ValueError("Dataset too small to form non-empty chronological train/val/test splits.")

    # Fit scaler strictly on training split only (prevents future-data leakage)
    train_feat_df = df.iloc[:train_end][feature_columns]
    scaler_stats: Dict[str, Any] = {"method": normalization, "features": {}}
    scaled_features = df[feature_columns].copy().astype(np.float32)

    for col in feature_columns:
        col_vals = train_feat_df[col].to_numpy(dtype=np.float64)
        if normalization == "standard":
            mean = float(np.mean(col_vals))
            std = float(np.std(col_vals))
            if std < 1e-8:
                std = 1.0
            scaled_features[col] = ((df[col].to_numpy(dtype=np.float64) - mean) / std).astype(np.float32)
            scaler_stats["features"][col] = {"mean": mean, "std": std}
        elif normalization == "minmax":
            cmin = float(np.min(col_vals))
            cmax = float(np.max(col_vals))
            rng = cmax - cmin if (cmax - cmin) > 1e-8 else 1.0
            scaled_features[col] = ((df[col].to_numpy(dtype=np.float64) - cmin) / rng).astype(np.float32)
            scaler_stats["features"][col] = {"min": cmin, "max": cmax}
        elif normalization == "none":
            scaler_stats["features"][col] = {"identity": True}
        else:
            raise ValueError(f"Unsupported normalization method: {normalization}")

    # Save cleaned CSV (preserving timestamps + normalized features + raw target)
    processed_df = pd.DataFrame({timestamp_column: df[timestamp_column].dt.strftime("%Y-%m-%dT%H:%M:%SZ")})
    if device_id_column and device_id_column in df.columns:
        processed_df[device_id_column] = df[device_id_column]
    for col in feature_columns:
        processed_df[col] = scaled_features[col]
    processed_df[f"{target_column}_raw"] = df[target_column].astype(np.float32)
    processed_df.to_csv(output_csv_path, index=False)

    # Create chronological sliding windows inside each split boundary to prevent boundary leakage
    feat_matrix = scaled_features.to_numpy(dtype=np.float32)
    target_vec = df[target_column].to_numpy(dtype=np.float32)
    ts_vec = df[timestamp_column].dt.strftime("%Y-%m-%dT%H:%M:%SZ").to_numpy()

    def build_windows(start_idx: int, end_idx: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        xs, ys, ts_out = [], [], []
        limit = end_idx - window_size - horizon + 1
        for i in range(start_idx, max(start_idx, limit)):
            xs.append(feat_matrix[i : i + window_size])
            ys.append(target_vec[i + window_size + horizon - 1])
            ts_out.append(ts_vec[i + window_size + horizon - 1])
        if not xs:
            return (
                np.empty((0, window_size, len(feature_columns)), dtype=np.float32),
                np.empty((0,), dtype=np.float32),
                np.empty((0,), dtype=object),
            )
        return np.stack(xs), np.array(ys, dtype=np.float32), np.array(ts_out)

    X_train, y_train, ts_train = build_windows(0, train_end)
    X_val, y_val, ts_val = build_windows(train_end, val_end)
    X_test, y_test, ts_test = build_windows(val_end, n)

    np.savez_compressed(
        output_npz_path,
        X_train=X_train,
        y_train=y_train,
        X_val=X_val,
        y_val=y_val,
        X_test=X_test,
        y_test=y_test,
        feature_columns=np.array(feature_columns),
        target_column=np.array([target_column]),
        scaler_json=np.array([json.dumps(scaler_stats)]),
    )

    split_boundaries = {
        "total_clean_rows": int(n),
        "train_rows": int(train_end),
        "val_rows": int(val_end - train_end),
        "test_rows": int(n - val_end),
        "train_windows": int(len(X_train)),
        "val_windows": int(len(X_val)),
        "test_windows": int(len(X_test)),
        "train_time_range": [str(ts_vec[0]), str(ts_vec[train_end - 1])],
        "val_time_range": [str(ts_vec[train_end]), str(ts_vec[val_end - 1])],
        "test_time_range": [str(ts_vec[val_end]), str(ts_vec[-1])],
    }

    report = {
        "dropped_invalid_timestamps": dropped_bad_ts,
        "duplicates_removed": duplicates_removed,
        "missing_cells_imputed_or_dropped": missing_before,
        "missing_strategy": missing_strategy,
        "normalization": normalization,
        "window_size": window_size,
        "horizon": horizon,
        "feature_columns": feature_columns,
        "target_column": target_column,
        "scaler_stats": scaler_stats,
        "split_boundaries": split_boundaries,
    }
    return report


def apply_scaler_to_window(
    raw_rows: List[Dict[str, float]],
    feature_columns: List[str],
    scaler_stats: Dict[str, Any],
) -> np.ndarray:
    method = scaler_stats.get("method", "standard")
    feat_cfg = scaler_stats.get("features", {})
    matrix = np.zeros((len(raw_rows), len(feature_columns)), dtype=np.float32)
    for r_idx, row in enumerate(raw_rows):
        for c_idx, col in enumerate(feature_columns):
            val = float(row.get(col, 0.0))
            params = feat_cfg.get(col, {})
            if method == "standard" and "mean" in params:
                std = params.get("std", 1.0) or 1.0
                val = (val - params["mean"]) / std
            elif method == "minmax" and "min" in params:
                rng = (params["max"] - params["min"]) or 1.0
                val = (val - params["min"]) / rng
            matrix[r_idx, c_idx] = val
    return matrix
