"""Signed one-sparse key maps with exact time-mode reconstruction.
The map is shared by all time measurements. Hash-average 1/r row
collision formulas do not apply to repetitions sharing this map.
"""
import math
from itertools import chain
import numpy as np
from basis_free_ieee_v78 import BFDecoder, _ro, _ints, _sum

class SignedBFDecoder(BFDecoder):
    def __init__(self,p,w,time,totals_prefix,group,sign,cache=True):
        super().__init__(p,w,time,totals_prefix,selected=None,cache=False)
        group=_ints(group)
        sign=np.asarray(sign,dtype=np.int8).copy()
        if group.shape!=(self.N,) or sign.shape!=(self.N,) or np.any(group<0) or not np.all((sign==1)|(sign==-1)):
            raise ValueError("one signed nonzero per key is required")
        self.group=_ro(group)
        self.sign=_ro(sign)
        self.m=int(group.max())+1
        self.dg=np.zeros(self.m)
        self.hg=np.zeros((self.m,2))
        for z in range(self.m):
            ids=np.flatnonzero(group==z)
            self.dg[z]=math.fsum(float(self.d[i]) for i in ids)
            self.hg[z,0]=math.fsum(float(sign[i])*float(self.d[i]) for i in ids)
            self.hg[z,1]=math.fsum(float(sign[i])*float(self.v[i]) for i in ids)
        self.vg=self.hg[:,1]
        self.delta_d=math.fsum(chain((float(x) for x in self.dg),(-self.s0,)))
        self.delta_v=math.fsum(chain((float(x) for x in self.vg),(-1.0,)))
        self.all_positive=bool(np.all(sign==1))
        self.cached=bool(cache)
        self.Gs=self.Qs=None
        if self.cached:
            self.Gs=np.empty((self.k,2,2))
            self.Qs=np.empty((self.k,2,2))
            for j,mu in enumerate(self.mu):
                a,B,G,Q=self._mode(float(mu))
                self.Gs[j],self.Qs[j]=G,Q
            _ro(self.Gs);_ro(self.Qs)
        for a in (self.dg,self.hg,self.vg):
            _ro(a)

    def _ab(self,mu):
        a=1.0/(1.0+mu*self.dg)
        return a,self.hg*a[:,None]

    def _mode(self,mu):
        # The parent constructor uses cache=False, hence this override is
        # called only after hg has been constructed.
        if not math.isfinite(mu) or mu<0:
            raise ValueError("invalid time eigenvalue")
        a,B=self._ab(mu)
        if mu==0.0:
            G=self.K.copy()
        elif mu*float(np.max(self.dg))>1e10:
            # Refine the 2x2 solve from the original p,w primitives when
            # rounded aggregate cancellation is magnified by a huge mode.
            # No dense key basis, regularization, clipping or dropped modes.
            import mpmath
            mp=mpmath.mp.clone();mp.dps=90
            md=[mp.mpf(float(x))**2 for x in self.w]
            mv=[mp.mpf(float(x)) for x in self.p[:-1]]
            mv.append(mp.mpf(1)-mp.fsum(mv))
            ms=mp.fsum(md);mm=mp.mpf(mu)
            dgm=[];hgm=[]
            for z in range(self.m):
                ids=np.flatnonzero(self.group==z)
                dgm.append(mp.fsum(md[i] for i in ids))
                hgm.append([mp.fsum(int(self.sign[i])*md[i] for i in ids),
                            mp.fsum(int(self.sign[i])*mv[i] for i in ids)])
            sys=mp.matrix([[-ms,-1],[-1,0]])
            for z in range(self.m):
                am=1/(1+mm*dgm[z])
                for i in range(2):
                    for j in range(2):sys[i,j]+=mm*am*hgm[z][i]*hgm[z][j]
            gg=sys**-1
            G=np.array([[float(gg[i,j]) for j in range(2)] for i in range(2)])
        elif self.all_positive:
            sd,sv=_sum(B[:,0]),_sum(B[:,1])
            svv=_sum(self.vg*B[:,1])
            sys=np.array([[math.fsum((self.delta_d,-sd)),math.fsum((self.delta_v,-sv))],
                          [math.fsum((self.delta_v,-sv)),mu*svv]])
            G=np.linalg.solve(sys,np.eye(2))
        else:
            active=self.dg>0
            d=self.dg[active]
            h0=self.hg[active,0]
            h1=self.hg[active,1]
            aa=a[active]
            deficit=(d-h0)*((d+h0)/d)
            mass=h0*(h0/d)
            cross=(h0/d)*h1
            z11=math.fsum(chain((self.delta_d,),(-float(x) for x in deficit),(-float(x) for x in mass*aa)))
            dcross=math.fsum(chain((float(x) for x in cross),(-1.0,)))
            z12=math.fsum(chain((dcross,),(-float(x) for x in cross*aa)))
            z22=mu*math.fsum(float(x) for x in self.hg[:,1]*(self.hg[:,1]*a))
            G=np.linalg.solve(np.array([[z11,z12],[z12,z22]]),np.eye(2))
        BG=B@G.T
        Q=BG.T@BG
        if not np.isfinite(G).all() or not np.isfinite(Q).all():
            raise FloatingPointError("nonfinite signed mode")
        return a,B,G,Q

    def _rows(self,j,q):
        x,g=q["x"],q["group"]
        d,v,sg=self.d[x],self.v[x],self.sign[x]
        dg,mu=self.dg[g],self.mu[j]
        h0,h1=self.hg[g,0],self.hg[g,1]
        a=1.0/(1.0+mu*dg)
        t=sg*d*a
        u=np.column_stack((d*a*(1.0+mu*(dg-sg*h0)),
                           a*(v+mu*(dg*v-sg*d*h1))))
        return t,u,self.hg[g]*a[:,None]

    def public_J(self,q,time,weights=None,normalize=True):
        self._check(q)
        if id(time)!=self.time_id:
            raise ValueError("different time factorization")
        ww=None if weights is None else np.asarray(weights,dtype=np.float64)
        if ww is not None and (ww.shape!=(q["n"],) or not np.isfinite(ww).all() or np.any(ww<0)):
            raise ValueError("invalid weights")
        mass=float(q["n"]) if ww is None else _sum(ww)
        if normalize and mass<=0:
            raise ValueError("zero weight")
        x,g=q["x"],q["group"]
        h=np.column_stack((self.d[x],self.v[x]))
        prior=self.d[x]+np.einsum("ij,ij->i",h@self.K,h)
        loss=np.zeros(q["n"])
        with np.errstate(all="raise",under="ignore"):
            for j in range(time["t"]):
                wp=np.zeros(self.T+1)
                wp[time["active"]+1]=time["W"][:,j]*time["sqrtg"]
                np.cumsum(wp,out=wp)
                wq=wp[q["r"]]-wp[q["l"]]
                if j<self.k:
                    G,_=self._constants(j)
                    _,u,_=self._rows(j,q)
                    mu=self.mu[j]
                    base=self.d[x]*(1.0+mu*(self.dg[g]-self.d[x]))/(1.0+mu*self.dg[g])
                    risk=base+np.einsum("ij,ij->i",u@G,u)
                else:
                    risk=prior
                loss+=wq*wq*risk
        total=_sum(loss) if ww is None else _sum(ww*loss)
        return dict(value=total/mass if normalize else total,mean=_sum(loss)/q["n"],
                    per_query=loss,weight_sum=mass,normalized=bool(normalize))
