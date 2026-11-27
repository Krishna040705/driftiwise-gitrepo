"""
HDDM-A: Hoeffding's Inequality based Drift Detection Method (Moving Average variant).

Reference:
    I. Frías-Blanco, J. d. Campo-Ávila, G. Ramos-Jiménez, R. Morales-Bueno,
    A. Ortiz-Díaz, and Y. Caballero-Mota, "Online and Non-Parametric Drift Detection
    Methods Based on Hoeffding's Bounds," IEEE Transactions on Knowledge and Data
    Engineering (TKDE), vol. 27, no. 3, pp. 810-823, 2015.

This implementation monitors a bounded [0, 1] performance indicator stream x_t
derived from prediction errors against a validation-calibrated error threshold:
    x_t = 1.0 if abs(y_t - y_hat_t) > error_threshold else 0.0
(Bernoulli error-exceedance indicator, strictly bounded in [0, 1]).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Dict, Optional


@dataclass
class HDDMResult:
    status: str  # "normal" | "warning" | "drift"
    indicator: float
    sample_index: int
    n_total: int
    n_min: int
    current_mean: float
    min_mean: float
    warning_bound: float
    drift_bound: float
    detection_delay_samples: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "indicator": round(self.indicator, 6),
            "sample_index": self.sample_index,
            "n_total": self.n_total,
            "n_min": self.n_min,
            "current_mean": round(self.current_mean, 6),
            "min_mean": round(self.min_mean, 6),
            "warning_bound": round(self.warning_bound, 6),
            "drift_bound": round(self.drift_bound, 6),
            "detection_delay_samples": self.detection_delay_samples,
        }


@dataclass
class HDDMA:
    drift_confidence: float = 0.001
    warning_confidence: float = 0.005
    two_sided_test: bool = False
    error_threshold: float = 1.5
    min_samples: int = 15

    # Internal running state
    n_min: int = 0
    c_min: float = 0.0
    n_max: int = 0
    c_max: float = 0.0
    n_estimation: int = 0
    c_estimation: float = 0.0
    sample_index: int = 0
    warning_start_index: Optional[int] = None
    in_warning: bool = False
    in_drift: bool = False
    history: list[Dict[str, Any]] = field(default_factory=list)

    def reset(self) -> None:
        self.n_min = 0
        self.c_min = 0.0
        self.n_max = 0
        self.c_max = 0.0
        self.n_estimation = 0
        self.c_estimation = 0.0
        self.warning_start_index = None
        self.in_warning = False
        self.in_drift = False

    def error_to_indicator(self, abs_error: float) -> float:
        return 1.0 if abs_error > self.error_threshold else 0.0

    @staticmethod
    def _check_mean_increase(
        c_min: float,
        n_min: int,
        c_total: float,
        n_total: int,
        confidence: float,
    ) -> tuple[bool, float]:
        if n_min <= 0 or n_total <= n_min:
            return False, 1.0
        m = (n_total - n_min) / (n_min * n_total)
        # Note: in HDDM-A, comparing prefix mean (n_min) against full window mean (n_total)
        # uses Hoeffding bound sqrt((1/n_min + 1/n_total) * ln(1/alpha) / 2)
        # or equivalently sqrt(((n_total - n_min) / (n_min * n_total)) * ln(1/alpha) / 2)
        cota = math.sqrt((1.0 / n_min + 1.0 / n_total) * math.log(1.0 / confidence) / 2.0)
        mean_min = c_min / n_min
        mean_total = c_total / n_total
        return (mean_total - mean_min >= cota), cota

    @staticmethod
    def _check_mean_decrease(
        c_max: float,
        n_max: int,
        c_total: float,
        n_total: int,
        confidence: float,
    ) -> tuple[bool, float]:
        if n_max <= 0 or n_total <= n_max:
            return False, 1.0
        cota = math.sqrt((1.0 / n_max + 1.0 / n_total) * math.log(1.0 / confidence) / 2.0)
        mean_max = c_max / n_max
        mean_total = c_total / n_total
        return (mean_max - mean_total >= cota), cota

    def update_from_error(self, abs_error: float) -> HDDMResult:
        indicator = self.error_to_indicator(abs_error)
        return self.update(indicator)

    def update(self, value: float) -> HDDMResult:
        value = min(1.0, max(0.0, float(value)))
        self.sample_index += 1
        self.n_estimation += 1
        self.c_estimation += value
        self.in_drift = False

        cota_drift = math.sqrt(math.log(1.0 / self.drift_confidence) / (2.0 * self.n_estimation))
        cota_warn = math.sqrt(math.log(1.0 / self.warning_confidence) / (2.0 * self.n_estimation))

        curr_mean = self.c_estimation / self.n_estimation

        if self.n_min == 0 or (curr_mean + cota_drift) <= (self.c_min / self.n_min + math.sqrt(math.log(1.0 / self.drift_confidence) / (2.0 * self.n_min))):
            self.c_min = self.c_estimation
            self.n_min = self.n_estimation

        if self.n_max == 0 or (curr_mean - cota_drift) >= (self.c_max / self.n_max - math.sqrt(math.log(1.0 / self.drift_confidence) / (2.0 * self.n_max))):
            self.c_max = self.c_estimation
            self.n_max = self.n_estimation

        drift_inc, drift_bound = self._check_mean_increase(
            self.c_min, self.n_min, self.c_estimation, self.n_estimation, self.drift_confidence
        )
        warn_inc, warn_bound = self._check_mean_increase(
            self.c_min, self.n_min, self.c_estimation, self.n_estimation, self.warning_confidence
        )

        drift_dec = False
        warn_dec = False
        if self.two_sided_test:
            drift_dec, _ = self._check_mean_decrease(
                self.c_max, self.n_max, self.c_estimation, self.n_estimation, self.drift_confidence
            )
            warn_dec, _ = self._check_mean_decrease(
                self.c_max, self.n_max, self.c_estimation, self.n_estimation, self.warning_confidence
            )

        status = "normal"
        delay: Optional[int] = None

        if self.n_estimation >= self.min_samples and (drift_inc or drift_dec):
            status = "drift"
            self.in_drift = True
            if self.warning_start_index is not None:
                delay = self.sample_index - self.warning_start_index
            result = HDDMResult(
                status="drift",
                indicator=value,
                sample_index=self.sample_index,
                n_total=self.n_estimation,
                n_min=self.n_min,
                current_mean=curr_mean,
                min_mean=(self.c_min / self.n_min) if self.n_min else curr_mean,
                warning_bound=warn_bound,
                drift_bound=drift_bound,
                detection_delay_samples=delay,
            )
            self.reset()
            return result

        if self.n_estimation >= self.min_samples and (warn_inc or warn_dec):
            status = "warning"
            if not self.in_warning:
                self.warning_start_index = self.sample_index
            self.in_warning = True
        else:
            self.in_warning = False
            self.warning_start_index = None

        return HDDMResult(
            status=status,
            indicator=value,
            sample_index=self.sample_index,
            n_total=self.n_estimation,
            n_min=self.n_min,
            current_mean=curr_mean,
            min_mean=(self.c_min / self.n_min) if self.n_min else curr_mean,
            warning_bound=warn_bound if self.n_estimation > self.n_min else cota_warn,
            drift_bound=drift_bound if self.n_estimation > self.n_min else cota_drift,
            detection_delay_samples=None,
        )
