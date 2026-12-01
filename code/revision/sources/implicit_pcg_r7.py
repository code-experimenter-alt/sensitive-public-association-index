"""Implicit structured execution control for the frozen E3 linear decoder.

This module was planned on the web side; no numerical execution was used
to produce it. The native bounded run must pass the E3 output checks.

No dense key covariance/eigensystem, Woodbury inverse, or rank-four noise
covariance expansion is used. C applications use the original fine F/F.T
primitives. Independent right-hand sides are vectorized in bounded blocks;
this is ordinary columnwise PCG, not a block-Krylov approximation.
"""
import math
from itertools import chain
import numpy as np

RTOL = 2e-13
MAX_ITERATIONS = 32
BLOCK_ROWS = 128


def _frozen_copy(value, dtype=np.float64):
    result = np.array(value, dtype=dtype, copy=True)
    result.flags.writeable = False
    return result


def _statistics():
    return dict(solve_calls=0, rhs_columns=0, zero_rhs_columns=0,
                total_iterations=0, max_iterations=0, matvec_calls=0,
                reliable_restarts=0, max_final_true_relative_residual=0.)


class ImplicitPCG:
    def __init__(self, p, w, tm, totals_prefix, selected=None,
                 rtol=RTOL, max_iterations=MAX_ITERATIONS, block_rows=BLOCK_ROWS):
        self.p, self.w = _frozen_copy(p), _frozen_copy(w)
        self.v = self.p.copy()
        self.v[-1] = math.fsum(chain((1.,), (-float(x) for x in self.p[:-1])))
        self.h = int(np.argmax(self.v))
        self.v.flags.writeable = False
        self.N = len(self.p)
        self.T, self.k = tm['T'], tm['k']
        self.mu, self.prefix = tm['mu'], tm['prefix']
        self.totals = _frozen_copy(totals_prefix)
        if (self.N < 2 or self.p.shape != self.w.shape or self.p.ndim != 1
                or not np.isfinite(self.p).all() or not np.isfinite(self.w).all()
                or np.any(self.p <= 0) or np.any(self.w <= 0)
                or self.totals.shape != (self.T + 1,)
                or self.prefix.shape != (self.k, self.T + 1)
                or np.any(self.mu < 0) or not np.isfinite(self.mu).all()):
            raise ValueError('invalid original fine primitives/time factors')
        if rtol != RTOL or max_iterations != MAX_ITERATIONS or block_rows != BLOCK_ROWS:
            raise ValueError('structured-control solver settings must remain frozen')
        self.rtol, self.max_iterations, self.block_rows = rtol, max_iterations, block_rows
        self.identity = selected is None
        self.d = _frozen_copy(self.w * self.w)
        if self.identity:
            self.selected = _frozen_copy(np.arange(self.N), np.intp)
            self.other = _frozen_copy(np.zeros(self.N, dtype=bool), bool)
            self.group = _frozen_copy(np.arange(self.N), np.intp)
            self.dg = _frozen_copy(self.d)
        else:
            selected = np.asarray(selected)
            if (selected.ndim != 1 or selected.dtype.kind not in 'iu'
                    or len(np.unique(selected)) != len(selected)
                    or np.any(selected < 0) or np.any(selected >= self.N)):
                raise ValueError('invalid singleton+other keys')
            self.selected = _frozen_copy(selected, np.intp)
            other = np.ones(self.N, dtype=bool)
            other[self.selected] = False
            self.other = _frozen_copy(other, bool)
            groups = np.full(self.N, len(selected), dtype=np.intp)
            groups[self.selected] = np.arange(len(selected))
            self.group = _frozen_copy(groups, np.intp)
            diagonal = self.d[self.selected]
            if other.any():
                diagonal = np.r_[diagonal, math.fsum(float(x) for x in self.d[other])]
            self.dg = _frozen_copy(diagonal)
        self.m = len(self.dg)
        self.state = None
        self.preparation_statistics, self.service_statistics = _statistics(), _statistics()

    def _ft(self, fine):
        # Conserved transpose of the original factor, centered at a public pivot.
        a = fine - fine[self.h:self.h + 1]
        center = self.v @ a
        result = a - center[None, :]
        result *= self.w[:, None]
        return result

    def _f(self, latent):
        weighted = self.w[:, None] * latent
        total = weighted.sum(axis=0)
        result = weighted - self.v[:, None] * total
        result[self.h] = -(result[:self.h].sum(axis=0) + result[self.h + 1:].sum(axis=0))
        return result

    def _cov_fine(self, fine):
        return self._f(self._ft(fine))

    def _group(self, fine):
        if self.identity:
            return fine
        if self.other.any():
            return np.vstack((fine[self.selected], fine[self.other].sum(axis=0, keepdims=True)))
        return fine[self.selected]

    def _lift(self, grouped):
        return grouped if self.identity else grouped[self.group]

    def _apply(self, grouped, mu):
        # A_mu=I+mu Pi C Pi.T. Every column is a separate RHS.
        return grouped + mu * self._group(self._cov_fine(self._lift(grouped)))

    def _solve(self, rhs, mu, *, phase):
        rhs = np.asarray(rhs, dtype=np.float64)
        if rhs.ndim != 2 or rhs.shape[0] != self.m or not np.isfinite(rhs).all():
            raise ValueError('invalid grouped PCG right-hand side')
        stats = self.preparation_statistics if phase == 'prepare' else self.service_statistics
        stats['solve_calls'] += 1
        stats['rhs_columns'] += rhs.shape[1]
        norms = np.sqrt(np.sum(rhs * rhs, axis=0))
        active = norms > 0
        stats['zero_rhs_columns'] += int(np.count_nonzero(~active))
        safe_norms = np.where(active, norms, 1.)
        if mu == 0 or not np.any(active):
            return rhs.copy()
        diagonal = 1. + float(mu) * self.dg
        if not np.isfinite(diagonal).all() or np.any(diagonal <= 0):
            raise FloatingPointError('invalid diagonal-part preconditioner')
        solution = np.zeros_like(rhs)
        residual = rhs.copy()
        scaled = residual / diagonal[:, None]
        direction = scaled.copy()
        rz = np.sum(residual * scaled, axis=0)
        final_ratios = None
        for iteration in range(1, self.max_iterations + 1):
            product = self._apply(direction, float(mu))
            stats['matvec_calls'] += 1
            denominator = np.sum(direction * product, axis=0)
            if np.any(denominator[active] <= 0) or not np.isfinite(denominator[active]).all():
                raise FloatingPointError('PCG nonpositive or nonfinite search curvature')
            alpha = np.zeros(rhs.shape[1])
            np.divide(rz, denominator, out=alpha, where=active)
            solution += direction * alpha[None, :]
            residual -= product * alpha[None, :]
            recursive_ratios = np.sqrt(np.sum(residual * residual, axis=0)) / safe_norms
            verify = iteration % 4 == 0 or np.any(active & (recursive_ratios <= self.rtol))
            if verify or iteration == self.max_iterations:
                # Acceptance always uses a freshly recomputed true residual.
                true_residual = rhs - self._apply(solution, float(mu))
                stats['matvec_calls'] += 1
                final_ratios = np.sqrt(np.sum(true_residual * true_residual, axis=0)) / safe_norms
                if not np.isfinite(final_ratios).all():
                    raise FloatingPointError('PCG nonfinite true residual')
                active = (norms > 0) & (final_ratios > self.rtol)
                if not np.any(active):
                    break
                residual = true_residual
                residual[:, ~active] = 0.
                scaled = residual / diagonal[:, None]
                direction = scaled.copy()
                rz = np.sum(residual * scaled, axis=0)
                stats['reliable_restarts'] += 1
                continue
            scaled = residual / diagonal[:, None]
            new_rz = np.sum(residual * scaled, axis=0)
            beta = np.zeros(rhs.shape[1])
            np.divide(new_rz, rz, out=beta, where=active)
            direction = scaled + direction * beta[None, :]
            direction[:, ~active] = 0.
            rz = new_rz
        else:
            raise FloatingPointError('PCG exceeded its fixed iteration cap')
        if final_ratios is None or np.max(final_ratios) > self.rtol or not np.isfinite(solution).all():
            raise FloatingPointError('PCG true-residual tolerance was not attained')
        stats['total_iterations'] += iteration
        stats['max_iterations'] = max(stats['max_iterations'], iteration)
        stats['max_final_true_relative_residual'] = max(stats['max_final_true_relative_residual'], float(np.max(final_ratios)))
        return solution

    def load_projected(self, Z):
        Z = np.asarray(Z, dtype=np.float64)
        if Z.shape != (self.m, self.k) or not np.isfinite(Z).all():
            raise ValueError('invalid projected release')
        state = np.empty((self.N, self.k))
        for j, mu in enumerate(self.mu):
            column = Z[:, j:j+1]
            if self.identity:
                # C commutes with I+mu*C, even without an exact nullspace:
                # C(I+mu*C)^-1 Z = (I+mu*C)^-1(CZ).
                # No projection or null-direction removal is performed.
                rhs = self._cov_fine(column)
                state[:, j] = self._solve(rhs, float(mu), phase='prepare')[:, 0]
            else:
                solution = self._solve(column, float(mu), phase='prepare')
                state[:, j] = self._cov_fine(self._lift(solution))[:, 0]
        if not np.isfinite(state).all():
            raise FloatingPointError('nonfinite fine answer state')
        state.flags.writeable = False
        self.state = state

    def queries(self, keys, starts, stops):
        arrays = [np.asarray(v) for v in (keys, starts, stops)]
        if any(v.ndim != 1 or v.dtype.kind not in 'iu' for v in arrays):
            raise ValueError('query arrays must contain one-dimensional integers')
        x, lo, hi = [_frozen_copy(v, np.intp) for v in arrays]
        if (not len(x) or lo.shape != x.shape or hi.shape != x.shape
                or np.any(x < 0) or np.any(x >= self.N) or np.any(lo < 0)
                or np.any(hi < lo) or np.any(hi > self.T)):
            raise ValueError('invalid fine-query domain')
        unique, inverse = np.unique(x, return_inverse=True)
        return dict(owner=id(self), x=x, l=lo, r=hi, n=len(x),
                    unique=_frozen_copy(unique, np.intp), inverse=_frozen_copy(inverse, np.intp))

    def _check(self, q):
        if q.get('owner') != id(self):
            raise ValueError('queries belong to another decoder')

    def _nu(self, j, q):
        return self.prefix[j, q['r']] - self.prefix[j, q['l']]

    def answers(self, q):
        self._check(q)
        if self.state is None:
            raise ValueError('projected release not loaded')
        answer = self.p[q['x']] * (self.totals[q['r']] - self.totals[q['l']])
        for lo in range(0, q['n'], self.block_rows):
            hi = min(q['n'], lo + self.block_rows)
            coefficients = (self.prefix[:, q['r'][lo:hi]] - self.prefix[:, q['l'][lo:hi]]).T
            answer[lo:hi] += np.sum(self.state[q['x'][lo:hi]] * coefficients, axis=1)
        return answer

    def _key_rhs(self, keys):
        unit = np.zeros((self.N, len(keys)))
        unit[keys, np.arange(len(keys))] = 1.
        return self._group(self._cov_fine(unit))

    def full_cov(self, q, block_rows=BLOCK_ROWS):
        self._check(q)
        if block_rows != self.block_rows:
            raise ValueError('full covariance block size differs from frozen setting')
        unique, inv = q['unique'], q['inverse']
        count = len(unique)
        output = np.zeros((q['n'], q['n']))
        # Hoist the mode-independent fine-to-group covariance columns once
        # within this service call. This m by U array is charged workspace.
        right_hand_sides = np.empty((self.m, count))
        for lo in range(0, count, self.block_rows):
            hi = min(count, lo + self.block_rows)
            right_hand_sides[:, lo:hi] = self._key_rhs(unique[lo:hi])
        for j, mu in enumerate(self.mu):
            # Measurement coefficients are solved once per distinct fine key
            # and time mode. They are service workspace, never a hidden cache.
            gains = np.empty((count, self.m))
            for lo in range(0, count, self.block_rows):
                hi = min(count, lo + self.block_rows)
                rhs = right_hand_sides[:, lo:hi]
                gains[lo:hi] = self._solve(rhs, float(mu), phase='service').T
            del rhs
            gram = np.empty((count, count))
            for lo in range(0, count, self.block_rows):
                hi = min(count, lo + self.block_rows)
                gram[lo:hi] = gains[lo:hi] @ gains.T
            nu = self._nu(j, q)
            for lo in range(0, q['n'], self.block_rows):
                hi = min(q['n'], lo + self.block_rows)
                block = gram[np.ix_(inv[lo:hi], inv)]
                block *= nu[lo:hi, None]
                block *= nu[None, :]
                output[lo:hi] += block
            del block, nu, gram, gains
        return output

    def contrasts(self, q, coef):
        self._check(q)
        coef = np.asarray(coef, dtype=np.float64)
        if coef.ndim != 2 or coef.shape[0] != q['n'] or not 1 <= coef.shape[1] <= 8 or not np.isfinite(coef).all():
            raise ValueError('expected finite Q by R contrast coefficients, R<=8')
        output = np.zeros((coef.shape[1], coef.shape[1]))
        for j, mu in enumerate(self.mu):
            fine = np.zeros((self.N, coef.shape[1]))
            np.add.at(fine, q['x'], self._nu(j, q)[:, None] * coef)
            rhs = self._group(self._cov_fine(fine))
            coefficients = self._solve(rhs, float(mu), phase='service')
            output += coefficients.T @ coefficients
        return dict(variance=np.diag(output).copy(), covariance=output)

    def solver_statistics(self):
        return dict(rtol=self.rtol, max_iterations=self.max_iterations,
                    preconditioner='I + mu * diagonal-part of grouped C',
                    true_residual_required=True,
                    preparation=dict(self.preparation_statistics), service=dict(self.service_statistics),
                    fine_answer_state_shape=None if self.state is None else list(self.state.shape),
                    covariance_algorithm='per-mode solved measurement coefficient Gram, unique fine-key reuse; no rank-four expansion')
