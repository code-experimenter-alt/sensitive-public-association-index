#!/usr/bin/env python3
"""PUBLIC-first Taxi adapter for the frozen QS/RP+ S+other exports.

Web-side text draft only: not executed, imported, or compiled by its author.
Production execution/acceptance belongs to the authorized Terra wrapper.

prepare_public() accepts only public inputs and writes all 1,152 fixed query
weights.  Only its returned/loaded Prepared object accepts a protected H.
The full N=266 prior uses the original stored p AND stored w primitive.  It
is never replaced by a nine-category prior.  The public latent solve is 8T,
not a measurement-space or fine-domain square matrix.

The deployed real-arithmetic row operator is defined by frozen binary64
white factors (and frozen Fourier gains computed from exported std).  Raw
strategies/Gamma remain provenance.  All actual private blocks enter the
fixed-time replacement calibration; native privacy_cost is not epsilon.
The small outward helper below encloses its sensitivity, not decoder error
or machine-level random-number/sampling semantics.
"""
from __future__ import annotations

import argparse
import csv
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import time

import numpy as np
from scipy.linalg import cho_factor, cho_solve, solve_triangular

N, T, K, RANK = 266, 368, 9, 8
MAIN_SHA = "7b9bccbdff21812081547d121bb66f2173b354dafa237b58393e4d19ba90e92c"


def file_sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def checked_bytes(path, expected):
    b = Path(path).read_bytes()
    if hashlib.sha256(b).hexdigest() != expected:
        raise ValueError("frozen file SHA mismatch: " + str(path))
    return b


def write_json(path, obj):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, allow_nan=False)
        f.write("\n")


def array64(a, shape=None):
    a = np.array(a, dtype=np.float64, order="C", copy=True)
    if shape is not None and a.shape != shape:
        raise ValueError(f"shape {a.shape} != {shape}")
    if not np.isfinite(a).all():
        raise ValueError("nonfinite public primitive")
    return a


def down(x):
    return np.nextafter(x, -np.inf)


def up(x):
    return np.nextafter(x, np.inf)


def sum_nonnegative_bounds(lo, hi):
    """Outward binary-tree sum along axis 0; no BLAS/reduction assumption."""
    lo, hi = np.asarray(lo, dtype=np.float64), np.asarray(hi, dtype=np.float64)
    if lo.shape != hi.shape or lo.shape[0] < 1:
        raise ValueError("invalid outward sum")
    while lo.shape[0] > 1:
        n = lo.shape[0] // 2
        low = np.maximum(0.0, down(lo[:2*n:2] + lo[1:2*n:2]))
        high = up(hi[:2*n:2] + hi[1:2*n:2])
        if lo.shape[0] % 2:
            low = np.concatenate((low, lo[-1:]), axis=0)
            high = np.concatenate((high, hi[-1:]), axis=0)
        lo, hi = low, high
    if not np.isfinite(hi).all():
        raise FloatingPointError("sensitivity enclosure overflow")
    return lo[0], hi[0]


def squared_norm_bounds(x, y=None):
    """Norm-square along axis 0 of point x, or exact point difference x-y.

    Assumes IEEE binary64 elementwise operations with gradual underflow;
    each subtraction/multiplication/addition is widened by nextafter.
    No matrix-sized Fraction objects or claimed BLAS error certificates.
    """
    x = np.asarray(x, dtype=np.float64)
    if y is None:
        amin = amax = np.abs(x)
    else:
        d = x - np.asarray(y, dtype=np.float64)
        l, h = down(d), up(d)
        amin = np.where((l <= 0) & (h >= 0), 0.0,
                        np.minimum(np.abs(l), np.abs(h)))
        amax = np.maximum(np.abs(l), np.abs(h))
    return sum_nonnegative_bounds(np.maximum(0.0, down(amin * amin)), up(amax * amax))


def fraction_outward(x):
    v = float(x)
    if not math.isfinite(v):
        raise FloatingPointError("scalar enclosure overflow")
    f = Fraction.from_float(v)
    return (math.nextafter(v, -math.inf) if f > x else v,
            math.nextafter(v, math.inf) if f < x else v)


def _atan_inverse_bounds(d, terms=26):
    # Alternating arctan series: true value is between a partial sum and
    # that sum plus the next term.  This is used only for four K=9 angles.
    s = sum((Fraction((-1)**j, (2*j+1) * d**(2*j+1)) for j in range(terms)), Fraction(0))
    t = s + Fraction((-1)**terms, (2*terms+1) * d**(2*terms+1))
    return min(s, t), max(s, t)


def _sin_bounds(x, terms=20):
    # Here 0 <= x < pi/2, so the alternating term magnitudes decrease.
    term, s = x, Fraction(0)
    for j in range(terms):
        s += term
        term *= -x*x / ((2*j+2) * (2*j+3))
    return min(s, s+term), max(s, s+term)


def nine_group_sin2_bounds():
    a, b = _atan_inverse_bounds(5)
    c, d = _atan_inverse_bounds(239)
    plo, phi = 16*a-4*d, 16*b-4*c  # Machin's identity, exact rational bounds.
    result = [(0.0, 0.0)]
    for m in range(1, K//2+1):
        lo, _ = _sin_bounds(plo*m/K)
        _, hi = _sin_bounds(phi*m/K)
        result.append((max(0.0, fraction_outward(lo*lo)[0]), fraction_outward(hi*hi)[1]))
    return result


def _log_upper(x, terms=48):
    """Small exact-rational upper bound for log(x), x>=1, scalar only."""
    if x < 1:
        raise ValueError("log bound expects x>=1")
    power = 0
    while x >= 2:
        x /= 2
        power += 1
    def atanh_series_upper(z):
        value = 2*sum((z**(2*j+1)/(2*j+1) for j in range(terms)), Fraction(0))
        return value + 2*z**(2*terms+1)/((2*terms+1)*(1-z*z))
    return power*atanh_series_upper(Fraction(1, 3)) + atanh_series_upper((x-1)/(x+1))


def calibrated_scale(epsilon, delta, kappa_upper):
    """Choose frozen scale s with s^2*kappa_upper <= 2*rho and valid conversion."""
    epsilon, delta = float(epsilon), float(delta)
    if not (epsilon > 0 and 0 < delta < 1 and math.isfinite(epsilon)
            and 0 < kappa_upper < math.inf):
        raise ValueError("invalid privacy calibration")
    ef, df = Fraction.from_float(epsilon), Fraction.from_float(delta)
    lupper = _log_upper(1/df)
    l = math.log(1/delta)
    rho = (epsilon / (math.sqrt(l+epsilon) + math.sqrt(l)))**2
    for _ in range(128):
        rf = Fraction.from_float(rho)
        if rho > 0 and ef >= rf and (ef-rf)**2 >= 4*rf*lupper:
            break
        rho = math.nextafter(rho, 0.0)
    else:
        raise ArithmeticError("could not enclose zCDP conversion")
    sf = math.sqrt(2*rho/kappa_upper)
    bound = Fraction.from_float(kappa_upper)
    for _ in range(128):
        if sf > 0 and Fraction.from_float(sf)**2 * bound <= 2*rf:
            break
        sf = math.nextafter(sf, 0.0)
    else:
        raise ArithmeticError("could not enclose final release scaling")
    return sf, rho, fraction_outward(lupper)[1]


class KronBlock:
    def __init__(self, key, temporal, block_id):
        self.key, self.temporal = array64(key), array64(temporal)
        if self.key.ndim != 2 or self.key.shape[1] != K:
            raise ValueError("bad Kron key factor")
        if self.temporal.ndim != 2 or self.temporal.shape[1] != T:
            raise ValueError("bad Kron time factor")
        self.block_id = block_id
        self.rows = self.key.shape[0] * self.temporal.shape[0]

    def forward(self, x):
        tmp = np.einsum("ak,ktb->atb", self.key, x, optimize=True)
        return np.einsum("ct,atb->acb", self.temporal, tmp, optimize=True).reshape(self.rows, x.shape[-1])

    def adjoint(self, y):
        y = y.reshape(self.key.shape[0], self.temporal.shape[0], -1)
        tmp = np.einsum("acb,ct->atb", y, self.temporal, optimize=True)
        return np.einsum("ak,atb->ktb", self.key, tmp, optimize=True)

    def pair_bounds(self):
        tl, th = squared_norm_bounds(self.temporal)
        lo, hi = np.zeros((K, K, T)), np.zeros((K, K, T))
        for i in range(K):
            for j in range(i+1, K):
                kl, kh = squared_norm_bounds(self.key[:, i], self.key[:, j])
                lo[i, j] = np.maximum(0.0, down(kl * tl))
                hi[i, j] = up(kh * th)
        return lo, hi

    def export(self, prefix, arrays):
        arrays[prefix+"_key"] = self.key
        arrays[prefix+"_time"] = self.temporal
        return {"kind": "kron", "id": self.block_id,
                "key": prefix+"_key", "time": prefix+"_time"}


class DenseBlock:
    def __init__(self, matrix, joint, block_id):
        self.matrix = array64(matrix)
        self.joint, self.block_id = bool(joint), block_id
        if self.matrix.ndim != 2 or self.matrix.shape[1] != (K*T if joint else K):
            raise ValueError("bad dense white matrix")
        self.rows = self.matrix.shape[0]

    def forward(self, x):
        v = x.reshape(K*T, -1) if self.joint else x.sum(axis=1)
        return self.matrix @ v

    def adjoint(self, y):
        v = self.matrix.T @ y
        return v.reshape(K, T, -1) if self.joint else np.broadcast_to(v[:, None, :], (K, T, y.shape[-1]))

    def pair_bounds(self):
        a = self.matrix.reshape(self.rows, K, T if self.joint else 1)
        lo, hi = np.zeros((K, K, T)), np.zeros((K, K, T))
        for i in range(K):
            for j in range(i+1, K):
                lo[i, j], hi[i, j] = squared_norm_bounds(a[:, i, :], a[:, j, :])
        return lo, hi

    def export(self, prefix, arrays):
        arrays[prefix+"_matrix"] = self.matrix
        return {"kind": "dense", "id": self.block_id,
                "matrix": prefix+"_matrix", "joint": self.joint}


class FourierBlock:
    def __init__(self, shape, frequencies, self_conjugate, gains, block_id):
        self.shape = tuple(int(x) for x in shape)
        if self.shape not in ((K,), (K, T)):
            raise ValueError("unsupported private Fourier marginal")
        self.freq = np.array(frequencies, dtype=np.int64, copy=True)
        self.same = np.array(self_conjugate, dtype=bool, copy=True)
        self.gain = array64(gains)
        self.block_id, self.count = block_id, len(self.freq)
        if self.freq.shape != (self.count, len(self.shape)) or self.same.shape != (self.count,) or self.gain.shape != (self.count,):
            raise ValueError("bad Fourier coordinates")
        if not np.all(self.gain > 0):
            raise ValueError("nonpositive Fourier whitening gain")
        covered = set()
        for j, same in zip(self.freq, self.same):
            j = tuple(int(v) for v in j)
            if any(v < 0 or v >= d for v, d in zip(j, self.shape)):
                raise ValueError("Fourier frequency out of range")
            jc = tuple((-v) % d for v, d in zip(j, self.shape))
            if bool(same) != (j == jc) or j in covered or jc in covered:
                raise ValueError("duplicate or inconsistent canonical Fourier coordinate")
            covered.update((j, jc))
        self.nonself = np.flatnonzero(~self.same)
        self.index = tuple(self.freq.T)
        self.conjugate_freq = np.column_stack([(-self.freq[:, d]) % n for d, n in enumerate(self.shape)])
        self.conjugate_index = tuple(self.conjugate_freq.T)
        self.rows = self.count + len(self.nonself)

    def forward(self, x):
        marginal = x if len(self.shape) == 2 else x.sum(axis=1)
        f = np.fft.fftn(marginal, axes=tuple(range(len(self.shape))))[self.index]
        return np.concatenate((f.real*self.gain[:, None],
                               f[self.nonself].imag*self.gain[self.nonself, None]), axis=0)

    def adjoint(self, y):
        imag = np.zeros((self.count, y.shape[-1]))
        imag[self.nonself] = y[self.count:]
        value = (y[:self.count] + 1j*imag) * self.gain[:, None]
        z = np.zeros(self.shape + (y.shape[-1],), dtype=np.complex128)
        # Assignment is safe: canonical rows contain neither duplicates nor
        # both members of a conjugate pair.  Self-conjugate rows are real.
        z[self.index] = value * np.where(self.same, 1.0, 0.5)[:, None]
        for n in self.nonself:
            jc = tuple(int(v[n]) for v in self.conjugate_index)
            z[jc] = 0.5*value[n].conjugate()
        out = math.prod(self.shape)*np.fft.ifftn(z, axes=tuple(range(len(self.shape)))).real
        return out if len(self.shape) == 2 else np.broadcast_to(out[:, None, :], (K, T, y.shape[-1]))

    def pair_bounds(self):
        trig = nine_group_sin2_bounds()
        masses = []
        for k in range(K):
            gains = self.gain[self.freq[:, 0] == k]
            masses.append(squared_norm_bounds(gains) if len(gains) else (0.0, 0.0))
        lo, hi = np.zeros((K, K, T)), np.zeros((K, K, T))
        for i in range(K):
            for j in range(i+1, K):
                low, high = 0.0, 0.0
                for k, (ml, mh) in enumerate(masses):
                    m = (k*(i-j)) % K
                    sl, sh = trig[min(m, K-m)]
                    if sh == 0 or mh == 0:
                        continue
                    term_lo = max(0.0, float(down(ml*sl)))
                    term_hi = float(up(mh*sh))
                    term_lo = max(0.0, float(down(4*term_lo)))
                    term_hi = float(up(4*term_hi))
                    low = max(0.0, float(down(low+term_lo)))
                    high = float(up(high+term_hi))
                lo[i, j], hi[i, j] = low, high
        return lo, hi

    def export(self, prefix, arrays):
        arrays[prefix+"_freq"] = self.freq
        arrays[prefix+"_self"] = self.same
        arrays[prefix+"_gain"] = self.gain
        arrays[prefix+"_nonself"] = self.nonself
        arrays[prefix+"_conjugate_freq"] = self.conjugate_freq
        return {"kind": "fourier", "id": self.block_id, "shape": list(self.shape),
                "freq": prefix+"_freq", "self": prefix+"_self", "gain": prefix+"_gain"}


class ReleaseOperator:
    def __init__(self, blocks, scale=1.0):
        if not blocks:
            raise ValueError("no private measurement blocks")
        self.blocks, self.scale = blocks, float(scale)
        self.rows = sum(b.rows for b in blocks)

    def forward(self, x):
        return self.scale*np.concatenate([b.forward(x) for b in self.blocks], axis=0)

    def adjoint(self, y):
        result = np.zeros((K, T, y.shape[-1]))
        start = 0
        for b in self.blocks:
            result += b.adjoint(y[start:start+b.rows])
            start += b.rows
        if start != y.shape[0]:
            raise ValueError("measurement length mismatch")
        return self.scale*result

    def sensitivity(self):
        lo, hi = np.zeros((K, K, T)), np.zeros((K, K, T))
        for b in self.blocks:
            bl, bh = b.pair_bounds()
            lo, hi = np.maximum(0.0, down(lo+bl)), up(hi+bh)
        mask = np.triu(np.ones((K, K), dtype=bool), 1)
        low, high = float(np.max(lo[mask])), float(np.max(hi[mask]))
        candidates = np.where(mask[:, :, None], hi, -np.inf)
        witness = [int(i) for i in np.unravel_index(np.argmax(candidates), candidates.shape)]
        if not (0 <= low <= high < math.inf):
            raise FloatingPointError("invalid replacement sensitivity enclosure")
        return low, high, witness


def load_export(export_dir, expected_json_sha):
    d = Path(export_dir)
    meta = json.loads(checked_bytes(d/"public_strategy.json", expected_json_sha))
    if meta["status"] != "PUBLIC_FIT_EXPORTED" or meta["original_domain"] != [N, T] or meta["physical_group_domain"] != [K, T]:
        raise ValueError("wrong public export status/domain")
    if file_sha(d/"public_strategy.npz") != meta["export_sha256"]:
        raise ValueError("public strategy NPZ changed")
    blocks, omitted = [], []
    with np.load(d/"public_strategy.npz", allow_pickle=False) as data:
        rows = np.array(data["rows_fine"], copy=True)
        selected = np.array(data["selected_fine_keys"], dtype=np.int64, copy=True)
        mapping = np.array(data["fine_to_group"], dtype=np.int64, copy=True)
        for b in meta["blocks"]:
            att, kind, name = b["attributes"], b["kind"], b["id"]
            if bool(b["private_under_fixed_time_totals"]) != (0 in att):
                raise ValueError("inconsistent fixed-time partition metadata")
            if 0 not in att:
                omitted.append({"id": name, "attributes": att,
                                "reason": "exact public time totals determine this partition"})
                continue
            if att not in ([0], [0, 1]):
                raise ValueError("unexpected private marginal ordering")
            if kind in ("kron_gaussian", "kron_correlated_gaussian"):
                fs = [data[n] for n in b["white_factors"]]
                if kind == "kron_correlated_gaussian" or att == [0, 1]:
                    if len(fs) != 2:
                        raise ValueError("missing Kron factor")
                    key, temporal = fs
                else:
                    if len(fs) != 1:
                        raise ValueError("unexpected key marginal factor")
                    key, temporal = fs[0], np.ones((1, T))
                blocks.append(KronBlock(key, temporal, name))
            elif kind == "dense_gaussian":
                blocks.append(DenseBlock(data[b["white_matrix"]], att == [0, 1], name))
            elif kind == "real_fourier_gaussian":
                std = np.asarray(data[b["white_std"]], dtype=np.float64)
                if np.any(std <= 0) or not np.isfinite(std).all():
                    raise ValueError("bad exported Fourier std")
                # Freeze the evaluated gain; this same stored binary64 value
                # is used by forward, adjoint, and the outward calibration.
                blocks.append(FourierBlock(b["shape"], data[b["frequencies"]],
                              data[b["self_conjugate"]], 1.0/std, name))
            else:
                raise ValueError("unsupported actual private block: " + kind)
    if rows.shape != (128, 3) or selected.shape != (RANK,) or mapping.shape != (N,):
        raise ValueError("wrong frozen workload/group dimensions")
    if not np.array_equal(selected, np.unique(rows[:, 0])):
        raise ValueError("selected keys do not match original public workload")
    expected_map = np.full(N, RANK, dtype=np.int64)
    expected_map[selected] = np.arange(RANK)
    if not np.array_equal(mapping, expected_map):
        raise ValueError("invalid singleton+other map")
    semantic = hashlib.sha256(json.dumps(rows.tolist(), separators=(",", ":")).encode()).hexdigest()
    if semantic != MAIN_SHA or meta["queries_compact_noLF_sha256"] != MAIN_SHA:
        raise ValueError("original 128 queries changed")
    return ReleaseOperator(blocks), rows, selected, mapping, meta, omitted


def ft(p, w, x):
    """Original F.T primitive, preserving the final-key constraint row."""
    shape = x.shape
    x = np.asarray(x, dtype=np.float64).reshape(N, -1)
    a = x[:-1]-x[-1]
    z = np.vstack((a, np.zeros((1, a.shape[1])))) - (p[:-1] @ a)[None, :]
    return (w[:, None]*z).reshape(shape)


def fwd_f(p, w, z):
    shape = z.shape
    z = np.asarray(z, dtype=np.float64).reshape(N, -1)
    u = w[:, None]*z
    head = u[:-1]-p[:-1, None]*u.sum(axis=0)
    return np.vstack((head, -head.sum(axis=0))).reshape(shape)


def group(x, selected, mapping):
    return np.concatenate((x[selected], x[mapping == RANK].sum(axis=0, keepdims=True)), axis=0)


def query_values(x, rows):
    prefix = np.pad(np.cumsum(x, axis=1), ((0, 0), (1, 0)))
    return prefix[rows[:, 0], rows[:, 2]]-prefix[rows[:, 0], rows[:, 1]]


def checked_cohorts(cohorts, original_rows):
    if len(cohorts) != 3 or sorted(len(v) for v in cohorts.values()) != [128, 512, 512]:
        raise ValueError("require original 128 plus two frozen 512-query cohorts")
    rows, labels = [], []
    for name, triples in cohorts.items():
        if not isinstance(name, str) or not name or len(name) > 64:
            raise ValueError("invalid cohort name")
        raw = np.asarray(triples)
        if raw.ndim != 2 or raw.shape[1] != 3 or raw.dtype.kind not in "iu":
            raise ValueError("cohort triples must be integers")
        a = np.array(raw, dtype=np.int64, copy=True)
        if not (np.all((a[:, 0] >= 0) & (a[:, 0] < N))
                and np.all((a[:, 1] >= 0) & (a[:, 1] < a[:, 2])) and np.all(a[:, 2] <= T)):
            raise ValueError("cohort domain/interval mismatch")
        if len(a) == 128 and not np.array_equal(a, original_rows):
            raise ValueError("main cohort differs from fitted original workload")
        rows.append(a)
        labels.extend([name]*len(a))
    return np.concatenate(rows), np.asarray(labels, dtype="U64")


class Prepared:
    """Frozen public decoder. No protected counts participate in preparation."""
    def __init__(self, operator, arrays, metadata):
        self.operator, self.a, self.metadata = operator, arrays, metadata
        self.public_frozen = False

    def _signal(self, h):
        if not self.public_frozen:
            raise RuntimeError("public weights must be frozen before reading H")
        h = np.asarray(h)
        if h.shape != (N, T) or not np.isfinite(h).all() or np.any(h < 0) or not np.equal(h, np.floor(h)).all():
            raise ValueError("H must contain finite nonnegative integer fine counts")
        # Fixed-time replacement contract: totals are declared public inputs.
        totals = h.sum(axis=0, dtype=np.float64)
        if not np.array_equal(totals, self.a["public_time_totals"]):
            raise ValueError("H does not match frozen public time totals")
        centered = np.asarray(h, dtype=np.float64)-self.a["mean_fine"]
        grouped = group(centered, self.a["selected"], self.a["mapping"])
        return self.operator.forward(grouped[:, :, None])[:, 0]

    def fixed_truth_statistics(self, h):
        signal = self._signal(h)
        truth = query_values(np.asarray(h, dtype=np.float64), self.a["rows"])
        expectation = self.a["query_mean"] + self.a["weights"] @ signal
        bias = expectation-truth
        return {"truth": truth, "expectation": expectation, "bias": bias,
                "bias_squared": bias*bias, "noise_variance": self.a["noise_variance"].copy(),
                "fixed_truth_mse": bias*bias+self.a["noise_variance"]}

    def sample_centered_release(self, h, *, seed):
        return self._signal(h) + np.random.default_rng(seed).standard_normal(self.operator.rows)

    def answer(self, centered_white_release, indices=None):
        z = np.asarray(centered_white_release, dtype=np.float64)
        if z.shape != (self.operator.rows,):
            raise ValueError("wrong release shape")
        idx = slice(None) if indices is None else np.asarray(indices, dtype=np.int64)
        return self.a["query_mean"][idx] + self.a["weights"][idx] @ z

    def noise_covariance(self, indices=None):
        idx = slice(None) if indices is None else np.asarray(indices, dtype=np.int64)
        w = self.a["weights"][idx]
        return w @ w.T

    def contrast_noise_covariance(self, contrasts):
        c = np.asarray(contrasts, dtype=np.float64)
        if c.ndim != 2 or c.shape[1] != len(self.a["rows"]):
            raise ValueError("contrast matrix must use the frozen query order")
        v = c @ self.a["weights"]
        return v @ v.T

    def write_fixed_truth_csv(self, path, h):
        stats = self.fixed_truth_statistics(h)
        names = ["query_id", "cohort", "key", "lo", "hi", "model_J", "within_other_variance", *stats]
        with Path(path).open("x", encoding="utf-8", newline="") as f:
            out = csv.writer(f); out.writerow(names)
            for q, row in enumerate(self.a["rows"]):
                out.writerow([q, self.a["cohort"][q], *row.tolist(), self.a["model_J"][q],
                              self.a["within_other_variance"][q], *[stats[n][q] for n in stats]])


def prepare_public(*, export_dir, export_json_sha256, p, w, g, mean_fine,
                   public_time_totals, cohorts, epsilon=0.5, delta,
                   out_dir, public_provenance, batch=24):
    """Return Prepared after writing a fresh public state and its SHA manifest.

    p/w/g/mean/totals and every cohort MUST already be frozen public inputs;
    the wrapper passes their immutable file hashes in public_provenance.
    This API has no H argument. delta is explicit, never inferred from H.
    """
    start = time.perf_counter()
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=False)
    if not isinstance(public_provenance, dict) or not public_provenance or batch < 1:
        raise ValueError("public input provenance and positive batch required")
    op, original, selected, mapping, source, omitted = load_export(export_dir, export_json_sha256)
    p, w, g = array64(p, (N,)), array64(w, (N,)), array64(g, (T,))
    mean = array64(mean_fine, (N, T))
    totals = array64(public_time_totals, (T,))
    if np.any(p <= 0) or np.any(w <= 0) or np.any(g < 0) or not np.any(g > 0):
        raise ValueError("invalid stored prior primitive")
    if np.any(mean < 0) or np.any(totals < 0) or not np.equal(totals, np.floor(totals)).all():
        raise ValueError("invalid public mean/totals")
    if not np.allclose(mean.sum(axis=0), totals, rtol=2e-12, atol=1e-9):
        raise ValueError("public mean is incompatible with fixed public totals")
    rows, cohort = checked_cohorts(cohorts, original)

    ks = time.perf_counter()
    kl, kh, kwitness = op.sensitivity()
    op.scale, rho, log_upper = calibrated_scale(epsilon, delta, kh)
    calibration_seconds = time.perf_counter()-ks

    # E selects the eight original singleton keys; A=EF uses original fine F.
    e = np.zeros((N, RANK)); e[selected, np.arange(RANK)] = 1.0
    a = ft(p, w, e).T
    l = np.linalg.cholesky(a @ a.T)  # No ridge, eigenvalue clipping, or new prior.
    v = solve_triangular(l, a, lower=True, check_finite=False).T
    bg = np.vstack((l, -l.sum(axis=0, keepdims=True)))
    bfine = fwd_f(p, w, v)
    sqrtg = np.sqrt(g)
    dim = RANK*T

    def pg(z):
        return np.einsum("ka,atb->ktb", bg, z.reshape(RANK, T, -1), optimize=True)*sqrtg[None, :, None]

    def pgt(x):
        return np.einsum("ka,ktb->atb", bg, x*sqrtg[None, :, None], optimize=True).reshape(dim, -1)

    def system(z):
        return z+pgt(op.adjoint(op.forward(pg(z))))

    # At Taxi scale only: 2944^2 public entries, explicitly charged below.
    build_start = time.perf_counter()
    normal = np.empty((dim, dim), dtype=np.float64, order="F")
    for begin in range(0, dim, batch):
        end = min(dim, begin+batch)
        z = np.zeros((dim, end-begin))
        z[np.arange(begin, end), np.arange(end-begin)] = 1.0
        normal[:, begin:end] = system(z)
    symmetry_error = float(np.linalg.norm(normal-normal.T)/max(np.linalg.norm(normal), 1.0))
    if symmetry_error > 1e-10:
        raise ArithmeticError("public normal operator failed symmetry check")
    factor = cho_factor(normal, lower=True, overwrite_a=True, check_finite=True)
    matrix_bytes = int(normal.nbytes)
    factor_seconds = time.perf_counter()-build_start

    qn = len(rows)
    weights = np.empty((qn, op.rows))
    noisevar, model_j, model_remaining, within_other, reduced_j, residual = [np.empty(qn) for _ in range(6)]
    gprefix = np.pad(np.cumsum(g), (1, 0))
    solve_start = time.perf_counter()
    for begin in range(0, qn, batch):
        end = min(qn, begin+batch)
        qr = rows[begin:end]; count = len(qr)
        rhs = np.zeros((RANK, T, count))
        for j, (key, lo, hi) in enumerate(qr):
            rhs[:, lo:hi, j] = bfine[key, :, None]*sqrtg[None, lo:hi]
        rhs = rhs.reshape(dim, count)
        solution = cho_solve(factor, rhs, check_finite=False)
        for _ in range(2):
            error = rhs-system(solution)
            rel = np.linalg.norm(error, axis=0)/np.maximum(1.0, np.linalg.norm(rhs, axis=0))
            if np.max(rel) <= 1e-10:
                break
            solution += cho_solve(factor, error, check_finite=False)
        error = rhs-system(solution)
        residual[begin:end] = np.linalg.norm(error, axis=0)/np.maximum(1.0, np.linalg.norm(rhs, axis=0))
        if np.max(residual[begin:end]) > 1e-6:
            raise ArithmeticError("public solve residual exceeds fixed tolerance")
        measurement_weights = op.forward(pg(solution))
        weights[begin:end] = measurement_weights.T
        nv = np.sum(measurement_weights*measurement_weights, axis=0)
        noisevar[begin:end] = nv

        # Evaluate actual fixed decoder on the ORIGINAL fine primitive.
        # This contains all within-other and unmeasured-time directions.
        fine_error = -op.adjoint(measurement_weights)[mapping]
        for j, (key, lo, hi) in enumerate(qr):
            fine_error[key, lo:hi, j] += 1.0
        fe = ft(p, w, fine_error)
        remaining = np.einsum("ntb,t,ntb->b", fe, g, fe, optimize=True)
        model_remaining[begin:end] = remaining
        model_j[begin:end] = remaining+nv
        ek = np.zeros((N, count)); ek[qr[:, 0], np.arange(count)] = 1.0
        key_residual = ft(p, w, ek)-v @ bfine[qr[:, 0]].T
        rw = np.sum(key_residual*key_residual, axis=0)*(gprefix[qr[:, 2]]-gprefix[qr[:, 1]])
        within_other[begin:end] = rw
        reduced_j[begin:end] = rw+np.sum(rhs*solution, axis=0)
    solve_seconds = time.perf_counter()-solve_start
    # Cholesky/latent work arrays are preparation-only, not falsely omitted
    # from preparation memory. Serving below retains the fixed full weights.
    del factor, normal, a, l, v, e
    arrays = {"p": p, "w": w, "g": g, "mean_fine": mean, "public_time_totals": totals,
              "selected": selected, "mapping": mapping, "rows": rows, "cohort": cohort,
              "weights": weights, "query_mean": query_values(mean, rows),
              "noise_variance": noisevar, "model_J": model_j,
              "model_remaining_variance": model_remaining, "within_other_variance": within_other,
              "reduced_model_J_numeric_check": reduced_j, "relative_solve_residual": residual}
    descriptions = [b.export(f"strategy_{i}", arrays) for i, b in enumerate(op.blocks)]
    if not all(np.isfinite(x).all() for x in arrays.values() if x.dtype.kind in "fc"):
        raise FloatingPointError("nonfinite public decoder output")
    state_path = out/"public_decoder.npz"
    with state_path.open("xb") as f:
        np.savez(f, **arrays)
    metadata = {"status": "PUBLIC_DECODER_FROZEN", "private_data_read": False,
                "method": source["method"], "domain": [N, T], "groups": K, "latent_dimension": dim,
                "export_json_sha256": export_json_sha256, "export_npz_sha256": source["export_sha256"],
                "source_pins": source["source_pins"], "public_provenance": public_provenance,
                "public_strategy_fit_seconds": source["fit_seconds"], "calibration_seconds": calibration_seconds,
                "public_factor_seconds": factor_seconds, "public_query_weights_seconds": solve_seconds,
                "public_prepare_seconds": time.perf_counter()-start,
                "epsilon": float(epsilon), "delta": float(delta), "rho": rho,
                "log_one_over_delta_upper": log_upper,
                "kappa_squared_lower": kl, "kappa_squared_upper": kh,
                "upper_maximizing_group_pair_time": kwitness, "white_release_scale": op.scale,
                "calibration": "fixed-time group replacement; outward primitive sensitivity; sufficient zCDP conversion",
                "primitive_definition": "frozen binary64 white factors and Fourier gains define deployed real-arithmetic rows; exact Gaussian noise of unit variance in each retained canonical coordinate",
                "outward_model": "IEEE binary64 elementwise RN operations with gradual underflow, widened by nextafter; pairwise directed sums; small scalar exact-rational Machin/Taylor and logarithm bounds",
                "scope": "sensitivity enclosure only; decoder calculations and floating Gaussian sampler are not claimed machine-level formal certificates",
                "prior_definition": "original stored p,w: F=R([I,0]Diag(w)-p[:-1]w^T), C=FF^T, time covariance Diag(g)",
                "public_partitions_omitted": omitted, "blocks": descriptions,
                "canonical_measurement_rows": op.rows, "release_bytes_float64": 8*op.rows,
                "dense_public_normal_matrix_bytes": matrix_bytes,
                "preparation_memory_note": "normal matrix and factorization/BLAS workspaces are preparation costs; peak RSS is measured separately, never inferred from payload sums",
                "retained_numpy_payload_bytes": sum(int(x.nbytes) for x in arrays.values()),
                "retained_payload_note": "counts every exported model, query, weight and strategy array; excludes Python/interpreter/allocator overhead; requested covariance outputs are additional",
                "state_file_bytes": state_path.stat().st_size, "state_sha256": file_sha(state_path),
                "array_inventory": {name: {"shape": list(x.shape), "dtype": str(x.dtype), "nbytes": int(x.nbytes)} for name, x in arrays.items()},
                "normal_symmetry_relative_error": symmetry_error,
                "max_relative_solve_residual": float(residual.max()),
                "reduced_vs_full_J_max_relative_difference": float(np.max(np.abs(reduced_j-model_j)/np.maximum(1.0, model_j))),
                "full_J_evaluation": "sum_t g_t ||F.T(q-Rgroup.T S.T w_q)||^2 + ||w_q||^2, using actual frozen decoder weights",
                "selection_rule": "all cohorts, privacy parameters, strategies and decoder weights fixed before any protected H",
                "timing_rule": "production wrapper uses nine paired uninstrumented repetitions; RSS profiling is a separate run"}
    write_json(out/"public_decoder.json", metadata)
    with (out/"public_query_statistics.csv").open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["query_id", "cohort", "key", "lo", "hi", "model_J", "noise_variance", "model_remaining_variance", "within_other_variance", "relative_solve_residual"])
        for i, row in enumerate(rows):
            writer.writerow([i, cohort[i], *row.tolist(), model_j[i], noisevar[i], model_remaining[i], within_other[i], residual[i]])
    for x in arrays.values():
        x.flags.writeable = False
    result = Prepared(op, arrays, metadata)
    result.public_frozen = True
    return result


def load_prepared(directory, *, manifest_sha256):
    directory = Path(directory)
    meta = json.loads(checked_bytes(directory/"public_decoder.json", manifest_sha256))
    if meta["status"] != "PUBLIC_DECODER_FROZEN" or meta["domain"] != [N, T]:
        raise ValueError("wrong prepared state")
    if file_sha(directory/"public_decoder.npz") != meta["state_sha256"]:
        raise ValueError("prepared public state changed")
    with np.load(directory/"public_decoder.npz", allow_pickle=False) as f:
        arrays = {name: np.array(f[name], copy=True) for name in f.files}
    blocks = []
    for b in meta["blocks"]:
        if b["kind"] == "kron":
            blocks.append(KronBlock(arrays[b["key"]], arrays[b["time"]], b["id"]))
        elif b["kind"] == "dense":
            blocks.append(DenseBlock(arrays[b["matrix"]], b["joint"], b["id"]))
        elif b["kind"] == "fourier":
            blocks.append(FourierBlock(b["shape"], arrays[b["freq"]], arrays[b["self"]], arrays[b["gain"]], b["id"]))
        else:
            raise ValueError("unknown prepared block")
    # Rebind strategy arrays to the actual operator buffers, avoiding double
    # storage after constructors have checked/canonicalized their inputs.
    for i, b in enumerate(blocks):
        b.export(f"strategy_{i}", arrays)
    for x in arrays.values():
        x.flags.writeable = False
    obj = Prepared(ReleaseOperator(blocks, meta["white_release_scale"]), arrays, meta)
    obj.public_frozen = True
    return obj


def main():
    ap = argparse.ArgumentParser(description="PUBLIC-only preparation; no protected-data argument")
    ap.add_argument("--export-dir", type=Path, required=True)
    ap.add_argument("--export-json-sha256", required=True)
    ap.add_argument("--prior-npz", type=Path, required=True,
                    help="frozen public arrays p,w,g,mean_fine,public_time_totals")
    ap.add_argument("--prior-sha256", required=True)
    ap.add_argument("--cohorts-json", type=Path, required=True,
                    help="JSON object mapping three names to frozen integer query triples")
    ap.add_argument("--cohorts-sha256", required=True)
    ap.add_argument("--epsilon", type=float, default=0.5)
    ap.add_argument("--delta", type=float, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--batch", type=int, default=24)
    args = ap.parse_args()
    if file_sha(args.prior_npz) != args.prior_sha256:
        raise ValueError("public prior file changed")
    cohorts = json.loads(checked_bytes(args.cohorts_json, args.cohorts_sha256))
    with np.load(args.prior_npz, allow_pickle=False) as f:
        prior = {name: np.array(f[name], copy=True) for name in ("p", "w", "g", "mean_fine", "public_time_totals")}
    obj = prepare_public(export_dir=args.export_dir, export_json_sha256=args.export_json_sha256,
                         **prior, cohorts=cohorts, epsilon=args.epsilon, delta=args.delta,
                         out_dir=args.out_dir, batch=args.batch,
                         public_provenance={"prior_npz": str(args.prior_npz), "prior_sha256": args.prior_sha256,
                                            "cohorts_json": str(args.cohorts_json), "cohorts_sha256": args.cohorts_sha256})
    print(json.dumps({"status": obj.metadata["status"], "manifest_sha256": file_sha(args.out_dir/"public_decoder.json"),
                      "out_dir": str(args.out_dir), "private_data_read": False}))


if __name__ == "__main__":
    main()
