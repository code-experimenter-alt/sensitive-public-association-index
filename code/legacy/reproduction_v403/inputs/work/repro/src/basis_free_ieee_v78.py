# Exact time-mode execution; original p,w primitives remain the reference.
# No normalization, ridge, clipping, rank truncation, or PSD repair.
# Public preparation, resident arrays, workspace, and output must all be charged.
# 
import math
from itertools import chain
import numpy as np

def _ro(a):
    a.flags.writeable = False
    return a

def _float(a, ndim):
    a = np.array(a, dtype=np.float64, copy=True)
    if a.ndim != ndim or not np.isfinite(a).all():
        raise ValueError("wrong dimensionality or nonfinite numeric input")
    return a

def _ints(a):
    a = np.asarray(a)
    if a.ndim != 1 or (a.size and not np.issubdtype(a.dtype, np.integer)):
        raise ValueError("expected a one-dimensional integer array")
    return np.array(a, dtype=np.intp, copy=True)

def _sum(a):
    return math.fsum(float(x) for x in a)

def time_factors(vbar, g):
    # Retain all thin modes and the complete right basis for public J.
    vbar, g = _float(vbar, 2), _float(g, 1)
    s, T = vbar.shape
    if g.size != T or np.any(g < 0):
        raise ValueError("invalid time prior")
    active = np.flatnonzero(g > 0)
    t, k = active.size, min(s, active.size)
    with np.errstate(all="raise", under="ignore"):
        sqrtg = np.sqrt(g[active])
        if k:
            A = vbar[:, active] * sqrtg[None, :]
            u, singular, vh = np.linalg.svd(A, full_matrices=(s < t))
            U, W = u[:, :k], vh.T
        else:
            U, singular, W = np.empty((s, 0)), np.empty(0), np.eye(t)
        mu = singular * singular
        mu_all = np.zeros(t)
        mu_all[:k] = mu
        Bproj = vbar.T @ U
        prefix = np.zeros((k, T + 1))
        prefix[:, 1:] = np.cumsum((Bproj * g[:, None]).T, axis=1)
    arrays = dict(
        g=g, active=active, sqrtg=sqrtg, U=U, W=W,
        singular=singular, mu=mu, mu_all=mu_all,
        Bproj=Bproj, prefix=prefix
    )
    for a in arrays.values():
        if not np.isfinite(a).all():
            raise FloatingPointError("nonfinite time-factor output")
        _ro(a)
    return dict(T=T, s=s, t=t, k=k, **arrays)

class BFDecoder:
    def __init__(self, p, w, time, totals_prefix, selected=None, cache=True):
        # None: identity; S: public singleton keys plus all remaining keys.
        self.p, self.w = _float(p, 1), _float(w, 1)
        self.N = self.p.size
        if not self.N or self.w.shape != self.p.shape:
            raise ValueError("invalid original p,w primitives")
        self.time_id = id(time)
        self.T, self.k = time["T"], time["k"]
        self.mu, self.prefix = time["mu"], time["prefix"]
        if self.prefix.shape != (self.k, self.T + 1):
            raise ValueError("invalid prepared time state")
        self.totals = _float(totals_prefix, 1)
        if self.totals.size != self.T + 1:
            raise ValueError("invalid public totals prefix")
        with np.errstate(all="raise", under="ignore"):
            self.d = self.w * self.w
            self.v = self.p.copy()
            self.v[-1] = math.fsum(chain(
                (1.0,), (-float(x) for x in self.p[:-1])
            ))
            self.s0 = _sum(self.d)
            self.K = np.array([[0.0, -1.0], [-1.0, self.s0]])
            if selected is None:
                self.group = np.arange(self.N, dtype=np.intp)
                self.dg, self.vg = self.d.copy(), self.v.copy()
            else:
                selected = _ints(selected)
                if (np.any(selected < 0) or np.any(selected >= self.N)
                        or np.unique(selected).size != selected.size):
                    raise ValueError("invalid public singleton set")
                other = np.ones(self.N, dtype=bool)
                other[selected] = False
                self.group = np.full(self.N, selected.size, dtype=np.intp)
                self.group[selected] = np.arange(selected.size)
                self.dg, self.vg = self.d[selected].copy(), self.v[selected].copy()
                if other.any():
                    self.dg = np.r_[self.dg, _sum(self.d[other])]
                    self.vg = np.r_[self.vg, _sum(self.v[other])]
            self.m = self.dg.size
            self.delta_d = math.fsum(chain(
                (float(x) for x in self.dg), (-self.s0,)
            ))
            self.delta_v = math.fsum(chain(
                (float(x) for x in self.vg), (-1.0,)
            ))
            self.cached = bool(cache)
            self.Gs = self.Qs = None
            if self.cached:
                self.Gs, self.Qs = np.empty((self.k, 2, 2)), np.empty((self.k, 2, 2))
                for j, mu in enumerate(self.mu):
                    a, B, G, Q = self._mode(float(mu))
                    self.Gs[j], self.Qs[j] = G, Q
                    del a, B, G, Q
                _ro(self.Gs)
                _ro(self.Qs)
        for a in (
            self.p, self.w, self.d, self.v, self.K, self.group,
            self.dg, self.vg, self.totals
        ):
            _ro(a)
        self.Z = self.small = None

    def _ab(self, mu):
        a = 1.0 / (1.0 + mu * self.dg)
        return a, np.column_stack((self.dg * a, self.vg * a))

    def _mode(self, mu):
        if not math.isfinite(mu) or mu < 0:
            raise ValueError("invalid time eigenvalue")
        a, B = self._ab(mu)
        if mu == 0.0:
            G = self.K.copy()
        else:
            sd, sv = _sum(B[:, 0]), _sum(B[:, 1])
            svv = _sum(self.vg * B[:, 1])
            z11 = math.fsum((self.delta_d, -sd))
            z12 = math.fsum((self.delta_v, -sv))
            system = np.array([[z11, z12], [z12, mu * svv]])
            G = np.linalg.solve(system, np.eye(2))
        BGt = B @ G.T
        Q = BGt.T @ BGt
        if not np.isfinite(G).all() or not np.isfinite(Q).all():
            raise FloatingPointError("nonfinite mode constants")
        return a, B, G, Q

    def _constants(self, j):
        if self.cached:
            return self.Gs[j], self.Qs[j]
        a, B, G, Q = self._mode(float(self.mu[j]))
        return G, Q

    def load_projected(self, Z):
        # Own and freeze an m*k buffer from a whitened grouped release.
        Z = np.asarray(Z, dtype=np.float64)
        if Z.shape != (self.m, self.k) or not np.isfinite(Z).all():
            raise ValueError("invalid projected measurement state")
        small = np.empty((2, self.k))
        with np.errstate(all="raise", under="ignore"):
            for j, mu in enumerate(self.mu):
                if self.cached:
                    a, B = self._ab(float(mu))
                    G = self.Gs[j]
                else:
                    a, B, G, Q = self._mode(float(mu))
                small[:, j] = G @ (B.T @ Z[:, j])
        if not np.isfinite(small).all():
            raise FloatingPointError("nonfinite sufficient state")
        self.Z, self.small = _ro(Z), _ro(small)

    def storage_report(self, extra=None):
        # Array payload only; workspace, Python/BLAS and RSS are separate.
        named = {n: a for n, a in vars(self).items()
                 if isinstance(a, np.ndarray)}
        if extra is not None:
            named.update({"external." + str(n): a for n, a in extra.items()
                          if isinstance(a, np.ndarray)})
        owners, rows, total = {}, {}, 0
        for name, a in named.items():
            backing = a
            while isinstance(backing.base, np.ndarray):
                backing = backing.base
            token = id(backing)
            charge = 0
            if token not in owners:
                owners[token] = name
                charge = int(backing.nbytes)
                total += charge
            rows[name] = dict(
                shape=tuple(a.shape), dtype=str(a.dtype),
                logical_bytes=int(a.nbytes),
                backing_bytes_charged=charge, backing_owner=owners[token]
            )
        return dict(
            arrays=rows, unique_array_payload_bytes=total,
            cached=self.cached,
            exclusions="Python/BLAS allocations, non-NumPy backing buffers, "
                       "unlisted external arrays, transient workspace and RSS"
        )

    def queries(self, keys, starts, stops):
        x, l, r = _ints(keys), _ints(starts), _ints(stops)
        n = x.size
        if (not n or l.size != n or r.size != n
                or np.any(x < 0) or np.any(x >= self.N)
                or np.any(l < 0) or np.any(l > r) or np.any(r > self.T)):
            raise ValueError("invalid public queries")
        groups = self.group[x]
        labels, inv = {}, np.empty(n, dtype=np.intp)
        for i, a in enumerate(groups):
            a = int(a)
            if a not in labels:
                labels[a] = len(labels)
            inv[i] = labels[a]
        return dict(
            owner=id(self), x=_ro(x), l=_ro(l), r=_ro(r),
            group=_ro(groups), inv=_ro(inv), ng=len(labels), n=n
        )

    def _check(self, q):
        if q.get("owner") != id(self):
            raise ValueError("query belongs to a different decoder")

    def _nu(self, j, q):
        return self.prefix[j, q["r"]] - self.prefix[j, q["l"]]

    def _rows(self, j, q):
        x, group = q["x"], q["group"]
        dx, vx = self.d[x], self.v[x]
        dg, vg, mu = self.dg[group], self.vg[group], self.mu[j]
        a = 1.0 / (1.0 + mu * dg)
        t = dx * a
        Bq = np.column_stack((dg * a, vg * a))
        u = np.column_stack((
            t, (vx + mu * (dg * vx - dx * vg)) * a
        ))
        return t, u, Bq

    @staticmethod
    def _M(G, Q):
        M = np.zeros((4, 4))
        M[:2, 2:], M[2:, :2], M[2:, 2:] = G.T, G, Q
        return M

    def answers(self, q):
        self._check(q)
        if self.Z is None:
            raise ValueError("projected release not loaded")
        with np.errstate(all="raise", under="ignore"):
            out = self.p[q["x"]] * (
                self.totals[q["r"]] - self.totals[q["l"]]
            )
            for j in range(self.k):
                t, u, Bq = self._rows(j, q)
                value = t * self.Z[q["group"], j] + u @ self.small[:, j]
                out += self._nu(j, q) * value
        return out

    def full_cov(self, q, block_rows=8):
        # Raw release-noise covariance, including all same-group pairs.
        self._check(q)
        if not isinstance(block_rows, (int, np.integer)) or block_rows < 1:
            raise ValueError("invalid row block size")
        out = np.zeros((q["n"], q["n"]))
        with np.errstate(all="raise", under="ignore"):
            for j in range(self.k):
                G, Q = self._constants(j)
                t, u, Bq = self._rows(j, q)
                nu = self._nu(j, q)
                feat = np.column_stack((t[:, None] * Bq, u))
                feat *= nu[:, None]
                diag, M = t * nu, self._M(G, Q)
                for lo in range(0, q["n"], block_rows):
                    hi = min(lo + block_rows, q["n"])
                    out[lo:hi] += (feat[lo:hi] @ M) @ feat.T
                    same = q["group"][lo:hi, None] == q["group"][None, :]
                    out[lo:hi] += diag[lo:hi, None] * diag[None, :] * same
        return out

    def contrasts(self, q, coefficients):
        # Raw covariance for up to eight specified linear contrasts.
        self._check(q)
        coef = _float(coefficients, 2)
        if coef.shape[0] != q["n"] or not 1 <= coef.shape[1] <= 8:
            raise ValueError("expected q by r coefficients, r<=8")
        r, out = coef.shape[1], np.zeros((coef.shape[1], coef.shape[1]))
        with np.errstate(all="raise", under="ignore"):
            for j in range(self.k):
                G, Q = self._constants(j)
                t, u, Bq = self._rows(j, q)
                weighted = self._nu(j, q)[:, None] * coef
                grouped = np.zeros((q["ng"], r))
                np.add.at(grouped, q["inv"], t[:, None] * weighted)
                out += grouped.T @ grouped
                feat = np.column_stack((t[:, None] * Bq, u))
                low = weighted.T @ feat
                out += (low @ self._M(G, Q)) @ low.T
        return dict(variance=np.diag(out).copy(), covariance=out)

    def public_J(self, q, time, weights=None, normalize=True):
        # Complete fine-key public loss with nonnegative diagonal weights.
#         Normalized value divides by sum(weights); otherwise reports the sum.
#         Full PSD Omega with off-diagonals uses the existing generic path.
#         
        self._check(q)
        if id(time) != self.time_id:
            raise ValueError("different public time factorization")
        if weights is None:
            mass = float(q["n"])
        else:
            weights = _float(weights, 1)
            if weights.size != q["n"] or np.any(weights < 0):
                raise ValueError("invalid nonnegative public weights")
            mass = _sum(weights)
        if normalize and mass == 0:
            raise ValueError("normalized weights must have positive mass")
        x, group = q["x"], q["group"]
        h = np.column_stack((self.d[x], self.v[x]))
        with np.errstate(all="raise", under="ignore"):
            prior = self.d[x] + np.einsum("ij,ij->i", h @ self.K, h)
            loss = np.zeros(q["n"])
            for j in range(time["t"]):
                wp = np.zeros(self.T + 1)
                wp[time["active"] + 1] = time["W"][:, j] * time["sqrtg"]
                np.cumsum(wp, out=wp)
                weight = wp[q["r"]] - wp[q["l"]]
                if j < self.k:
                    G, Q = self._constants(j)
                    t, u, Bq = self._rows(j, q)
                    base = t * (
                        1.0 + self.mu[j] * (self.dg[group] - self.d[x])
                    )
                    rho = base + np.einsum("ij,ij->i", u @ G, u)
                else:
                    rho = prior
                loss += weight * weight * rho
            total = _sum(loss) if weights is None else _sum(weights * loss)
            value = total / mass if normalize else total
            mean = _sum(loss) / q["n"]
        return dict(
            value=value, mean=mean, per_query=loss,
            weight_sum=mass, normalized=bool(normalize)
        )
