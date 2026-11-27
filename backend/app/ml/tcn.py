from __future__ import annotations

import os
import random
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, root_mean_squared_error

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers


def set_global_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    tf.random.set_seed(seed)


def _residual_tcn_block(
    x: tf.Tensor,
    filters: int,
    kernel_size: int,
    dilation_rate: int,
    dropout_rate: float,
    block_idx: int,
) -> tf.Tensor:
    prev = x
    conv1 = layers.Conv1D(
        filters=filters,
        kernel_size=kernel_size,
        dilation_rate=dilation_rate,
        padding="causal",
        activation="relu",
        name=f"tcn_b{block_idx}_conv1",
    )(x)
    norm1 = layers.LayerNormalization(name=f"tcn_b{block_idx}_ln1")(conv1)
    drop1 = layers.SpatialDropout1D(dropout_rate, name=f"tcn_b{block_idx}_drop1")(norm1)

    conv2 = layers.Conv1D(
        filters=filters,
        kernel_size=kernel_size,
        dilation_rate=dilation_rate,
        padding="causal",
        activation="relu",
        name=f"tcn_b{block_idx}_conv2",
    )(drop1)
    norm2 = layers.LayerNormalization(name=f"tcn_b{block_idx}_ln2")(conv2)
    drop2 = layers.SpatialDropout1D(dropout_rate, name=f"tcn_b{block_idx}_drop2")(norm2)

    if prev.shape[-1] != filters:
        prev = layers.Conv1D(
            filters=filters,
            kernel_size=1,
            padding="same",
            name=f"tcn_b{block_idx}_res_proj",
        )(prev)

    return layers.Add(name=f"tcn_b{block_idx}_add")([prev, drop2])


def build_tcn_model(
    window_size: int,
    num_features: int,
    *,
    channels: List[int] | None = None,
    kernel_size: int = 3,
    dilation_rates: List[int] | None = None,
    dropout_rate: float = 0.1,
    learning_rate: float = 0.001,
) -> keras.Model:
    channels = channels or [24, 24, 16]
    dilation_rates = dilation_rates or [1, 2, 4]
    if len(dilation_rates) < len(channels):
        dilation_rates = [2**i for i in range(len(channels))]

    inputs = keras.Input(shape=(window_size, num_features), name="sensor_window")
    x = inputs
    for idx, (ch, dil) in enumerate(zip(channels, dilation_rates)):
        x = _residual_tcn_block(
            x,
            filters=int(ch),
            kernel_size=int(kernel_size),
            dilation_rate=int(dil),
            dropout_rate=float(dropout_rate),
            block_idx=idx,
        )

    # Take last causal timestep output (representing full receptive field over window)
    last_step = layers.Lambda(lambda t: t[:, -1, :], name="causal_last_step")(x)
    dense = layers.Dense(16, activation="relu", name="head_dense")(last_step)
    output = layers.Dense(1, activation="linear", name="forecast_output")(dense)

    model = keras.Model(inputs=inputs, outputs=output, name="DRIFTWISE_TCN")
    model.compile(
        optimizer=keras.optimizers.Adam(learning_rate=learning_rate),
        loss="mse",
        metrics=["mae"],
    )
    return model


def _persistence_baseline_predict(
    X: np.ndarray,
    target_feature_idx: int,
    scaler_stats: Dict[str, Any],
    target_col: str,
) -> np.ndarray:
    last_scaled = X[:, -1, target_feature_idx]
    method = scaler_stats.get("method", "standard")
    params = scaler_stats.get("features", {}).get(target_col, {})
    if method == "standard" and "mean" in params:
        return last_scaled * params.get("std", 1.0) + params["mean"]
    if method == "minmax" and "min" in params:
        return last_scaled * (params["max"] - params["min"]) + params["min"]
    return last_scaled


def train_and_evaluate_tcn(
    *,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    X_test: np.ndarray,
    y_test: np.ndarray,
    feature_columns: List[str],
    target_column: str,
    scaler_stats: Dict[str, Any],
    artifact_path: Path,
    hyperparameters: Dict[str, Any],
    random_seed: int = 42,
    initial_weights_model_path: Optional[Path] = None,
) -> Dict[str, Any]:
    set_global_seed(random_seed)
    t_start = time.perf_counter()

    window_size = int(X_train.shape[1])
    num_features = int(X_train.shape[2])

    channels = hyperparameters.get("channels", [24, 24, 16])
    kernel_size = int(hyperparameters.get("kernel_size", 3))
    dilation_rates = hyperparameters.get("dilation_rates", [1, 2, 4])
    dropout_rate = float(hyperparameters.get("dropout_rate", 0.1))
    learning_rate = float(hyperparameters.get("learning_rate", 0.0015))
    epochs = int(hyperparameters.get("epochs", 25))
    batch_size = int(hyperparameters.get("batch_size", 32))

    if initial_weights_model_path and initial_weights_model_path.exists():
        model = keras.models.load_model(initial_weights_model_path, safe_mode=False)
        model.compile(
            optimizer=keras.optimizers.Adam(learning_rate=learning_rate),
            loss="mse",
            metrics=["mae"],
        )
    else:
        model = build_tcn_model(
            window_size=window_size,
            num_features=num_features,
            channels=channels,
            kernel_size=kernel_size,
            dilation_rates=dilation_rates,
            dropout_rate=dropout_rate,
            learning_rate=learning_rate,
        )

    early_stop = keras.callbacks.EarlyStopping(
        monitor="val_loss" if len(X_val) > 0 else "loss",
        patience=5,
        restore_best_weights=True,
    )

    fit_kwargs: Dict[str, Any] = {
        "x": X_train,
        "y": y_train,
        "epochs": epochs,
        "batch_size": min(batch_size, max(1, len(X_train))),
        "shuffle": False,  # Chronological order preserved
        "verbose": 0,
        "callbacks": [early_stop],
    }
    if len(X_val) > 0:
        fit_kwargs["validation_data"] = (X_val, y_val)

    history = model.fit(**fit_kwargs)
    duration = round(time.perf_counter() - t_start, 3)

    # Save Keras model artefact
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    model.save(artifact_path)
    model_size_bytes = artifact_path.stat().st_size

    # Evaluate on validation set to calibrate HDDM error threshold (NO test leakage)
    val_preds = model.predict(X_val, verbose=0).reshape(-1) if len(X_val) > 0 else np.array([])
    val_abs_errors = np.abs(y_val - val_preds) if len(X_val) > 0 else np.array([0.5])
    calibrated_threshold = float(np.percentile(val_abs_errors, 90))
    calibrated_threshold = max(calibrated_threshold, 0.15)

    # Evaluate on held-out chronological test set (or val set if test empty)
    eval_X = X_test if len(X_test) > 0 else X_val
    eval_y = y_test if len(y_test) > 0 else y_val

    t_inf0 = time.perf_counter()
    preds = model.predict(eval_X, verbose=0).reshape(-1)
    total_inf_ms = (time.perf_counter() - t_inf0) * 1000.0
    per_sample_latency_ms = round(total_inf_ms / max(len(eval_X), 1), 4)

    mae = float(mean_absolute_error(eval_y, preds))
    rmse = float(root_mean_squared_error(eval_y, preds))

    # Persistence baseline
    if target_column in feature_columns:
        t_idx = feature_columns.index(target_column)
        pers_preds = _persistence_baseline_predict(eval_X, t_idx, scaler_stats, target_column)
    else:
        pers_preds = np.full_like(eval_y, float(np.mean(y_train)))
    pers_mae = float(mean_absolute_error(eval_y, pers_preds))
    pers_rmse = float(root_mean_squared_error(eval_y, pers_preds))

    # Ridge regression baseline on flattened windows
    ridge = Ridge(alpha=1.0)
    ridge.fit(X_train.reshape(len(X_train), -1), y_train)
    ridge_preds = ridge.predict(eval_X.reshape(len(eval_X), -1))
    ridge_mae = float(mean_absolute_error(eval_y, ridge_preds))
    ridge_rmse = float(root_mean_squared_error(eval_y, ridge_preds))

    # Estimate embedded RAM & Flash footprint from actual weight count
    total_params = int(model.count_params())
    estimated_ram_bytes = int(total_params * 4 + window_size * num_features * 4 + 8192)
    estimated_flash_bytes = int(total_params + 16384)  # INT8 ~1 byte/param + runtime overhead

    loss_history = []
    hist_dict = history.history
    n_epochs_ran = len(hist_dict.get("loss", []))
    for ep in range(n_epochs_ran):
        loss_history.append(
            {
                "epoch": ep + 1,
                "loss": round(float(hist_dict["loss"][ep]), 6),
                "mae": round(float(hist_dict["mae"][ep]), 6),
                "val_loss": round(float(hist_dict["val_loss"][ep]), 6)
                if "val_loss" in hist_dict
                else None,
                "val_mae": round(float(hist_dict["val_mae"][ep]), 6)
                if "val_mae" in hist_dict
                else None,
            }
        )

    # Store up to 120 evaluation points for Prediction vs Actual chart
    step = max(1, len(eval_y) // 120)
    eval_samples = [
        {
            "index": int(i),
            "actual": round(float(eval_y[i]), 4),
            "predicted": round(float(preds[i]), 4),
            "error": round(float(abs(eval_y[i] - preds[i])), 4),
            "persistence": round(float(pers_preds[i]), 4),
        }
        for i in range(0, len(eval_y), step)
    ]

    return {
        "mae": round(mae, 5),
        "rmse": round(rmse, 5),
        "val_mae": round(float(mean_absolute_error(y_val, val_preds)), 5) if len(X_val) > 0 else round(mae, 5),
        "baseline_metrics": {
            "persistence_mae": round(pers_mae, 5),
            "persistence_rmse": round(pers_rmse, 5),
            "ridge_mae": round(ridge_mae, 5),
            "ridge_rmse": round(ridge_rmse, 5),
        },
        "inference_latency_ms": per_sample_latency_ms,
        "model_size_bytes": int(model_size_bytes),
        "estimated_ram_bytes": estimated_ram_bytes,
        "estimated_flash_bytes": estimated_flash_bytes,
        "total_parameters": total_params,
        "calibrated_error_threshold": round(calibrated_threshold, 5),
        "duration_seconds": duration,
        "loss_history": loss_history,
        "evaluation_samples": eval_samples,
    }


def load_and_predict(artifact_path: Path, X_window: np.ndarray) -> Tuple[float, float]:
    model = keras.models.load_model(artifact_path, safe_mode=False)
    if X_window.ndim == 2:
        X_window = np.expand_dims(X_window, axis=0)
    t0 = time.perf_counter()
    pred = float(model.predict(X_window, verbose=0).reshape(-1)[0])
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 4)
    return pred, latency_ms
