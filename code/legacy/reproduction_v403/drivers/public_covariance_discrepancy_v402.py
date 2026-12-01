#!/usr/bin/env python3
"""Compare two stated public covariance models on the exact frozen Taxi input.

Decimal calculations interpret the stored binary64 p and w values exactly.
They assess model discrepancy, not the rounding error of a decoder and not an
extension of the represented-model selection certificate to a different model.
"""
import argparse
from decimal import Decimal, localcontext
import hashlib
import json
import os
from pathlib import Path
import signal
import time

DEADLINE = 1795847389.9161437
PRIOR_SHA = "040c7724076782816b3968f9846c49cde9157abe3e710798fd55dabd53d1ff7f"


def evaluate(p_float, w_float, precision):
    with localcontext() as ctx:
        ctx.prec = precision
        zero, one = Decimal(0), Decimal(1)
        p = [Decimal.from_float(float(v)) for v in p_float]
        w = [Decimal.from_float(float(v)) for v in w_float]
        n = len(p)
        d = [x*x for x in w[:-1]] + [zero]
        s0 = sum(d, zero)
        u = p[:-1] + [-sum(p[:-1], zero)]
        v = u[:-1] + [one + u[-1]]
        last = w[-1]*w[-1]
        maximum = reference_maximum = delta_squared = reference_squared = zero
        maximum_index = None
        for i in range(n):
            if time.time() >= DEADLINE - 10:
                raise TimeoutError("original experiment cutoff")
            for j in range(n):
                represented = ((d[i] if i == j else zero)
                    - d[i]*v[j] - v[i]*d[j] + s0*v[i]*v[j] + last*u[i]*u[j])
                analytic = (p[i] if i == j else zero) - p[i]*p[j]
                difference = abs(represented - analytic)
                if difference > maximum:
                    maximum, maximum_index = difference, [i, j]
                reference_maximum = max(reference_maximum, abs(analytic))
                delta_squared += difference*difference
                reference_squared += analytic*analytic
        norm_delta, norm_reference = delta_squared.sqrt(), reference_squared.sqrt()
        return dict(precision=precision, maximum_entry_difference=str(maximum),
            maximum_entry_index=maximum_index, reference_maximum_entry=str(reference_maximum),
            relative_maximum_entry=str(maximum/reference_maximum),
            frobenius_difference=str(norm_delta), reference_frobenius=str(norm_reference),
            relative_frobenius=str(norm_delta/norm_reference),
            exact_stored_probability_sum=str(sum(p, zero)),
            exact_stored_sqrt_square_sum=str(sum((x*x for x in w), zero)))


def main(args):
    start = time.time()
    assert start < DEADLINE - 150
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError("public model comparison cap")))
    signal.alarm(120)
    for name in ["OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"]:
        os.environ[name] = "1"
    import numpy as np
    raw = args.prior.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == PRIOR_SHA
    with np.load(args.prior, allow_pickle=False) as z:
        p, w = z["p"].copy(), z["w"].copy()
    assert p.shape == w.shape == (266,) and p.dtype == w.dtype == np.float64
    assert np.isfinite(p).all() and np.isfinite(w).all() and (p > 0).all() and (w > 0).all()
    rows = [evaluate(p, w, precision) for precision in [80, 120]]
    with localcontext() as ctx:
        ctx.prec = 150
        convergence = {k: str(abs(Decimal(rows[0][k])-Decimal(rows[1][k])))
            for k in ["maximum_entry_difference", "frobenius_difference", "relative_frobenius"]}
    assert all(Decimal(x) < Decimal("1e-60") for x in convergence.values())
    assert rows[0]["maximum_entry_index"] == rows[1]["maximum_entry_index"]
    result = dict(status="COMPLETE_PUBLIC_MODEL_DISCREPANCY", N=266, input_sha256=PRIOR_SHA,
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        represented_model="R G G^T R^T; R=[I;-1^T], G=[I 0]Diag(w)-p[:-1]w^T",
        comparison_model="Diag(p)-p p^T", arithmetic="exact binary64 inputs converted to Decimal; 80 and 120 digits",
        scope="difference between public models; no certificate transfer to comparison model",
        results=rows, cross_precision_absolute_differences=convergence,
        private_data_read=False, new_fit=False, numpy_version=np.__version__, host=os.uname().nodename,
        cpu_affinity=sorted(os.sched_getaffinity(0)), elapsed_seconds=time.time()-start,
        global_deadline_epoch=DEADLINE)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False); stream.write("\n")
    print(json.dumps(result))
    signal.alarm(0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args())
