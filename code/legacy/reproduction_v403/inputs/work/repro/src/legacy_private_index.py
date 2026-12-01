"""Fixed-public-layout release-once association sketches; local implementation.

No scientific acceptance is implied. Production SplitMix hashes are public
pseudorandom maps; expected-hash theory additionally needs the WEB W02 assumptions.
Noise-generator seeds are builder-internal and are never serialized with release.
"""
from dataclasses import dataclass
from pathlib import Path
import json, math
import numpy as np

def rho_from_eps(epsilon,delta):
    if epsilon<=0 or not 0<delta<1:raise ValueError('positive epsilon and 0<delta<1 required')
    a=math.sqrt(math.log(1/delta))
    return (epsilon/(math.sqrt(a*a+epsilon)+a))**2
def eps_from_rho(rho,delta):
    if rho<0 or not 0<delta<1:raise ValueError('invalid rho/delta')
    return rho+2*math.sqrt(rho*math.log(1/delta))
def allocate_rho(costs,rho_release):
    c=np.asarray(costs,dtype=float)
    if np.any(c<0) or rho_release<=0:raise ValueError('nonnegative costs and positive rho required')
    s=np.sqrt(c);den=s.sum()
    return np.zeros_like(c) if den==0 else rho_release*s/den
def splitmix(v,seed):
    a=np.asarray(v,dtype=np.uint64)
    with np.errstate(over='ignore'):
        z=a+np.uint64(seed)+np.uint64(0x9e3779b97f4a7c15)
        z=(z^(z>>np.uint64(30)))*np.uint64(0xbf58476d1ce4e5b9)
        z=(z^(z>>np.uint64(27)))*np.uint64(0x94d049bb133111eb)
        return z^(z>>np.uint64(31))
def mapping(ids,width,bucket_seed,sign_seed,identity=False):
    a=np.asarray(ids,dtype=np.int64)
    if width<=0 or np.any(a<0):raise ValueError('invalid hash domain')
    if identity:
        if np.any(a>=width):raise ValueError('identity domain exceeds width')
        return a,np.ones(a.shape,dtype=float)
    return (splitmix(a,bucket_seed)%np.uint64(width)).astype(np.int64),np.where((splitmix(a,sign_seed)&np.uint64(1))==0,1.,-1.)
def cover(a,b,n):
    """Disjoint canonical binary cover for half-open [a,b), no padded buckets."""
    if not 0<=a<=b<=n:raise ValueError('range outside public time domain')
    result=[]
    while a<b:
        remaining=(b-a).bit_length()-1
        aligned=remaining if a==0 else (a&-a).bit_length()-1
        level=min(aligned,remaining);result.append((level,a>>level));a+=1<<level
    return result

@dataclass(frozen=True)
class Layer:
    level:int
    m:int
    w:int
    repeats:int=3
    row_identity:bool=False
    col_identity:bool=False
    def __post_init__(self):
        if min(self.m,self.w,self.repeats)<=0 or self.level<0:raise ValueError('invalid layer')

class Background:
    """Implicit low-rank H0=left @ right.T; arrays are public/DP release inputs."""
    def __init__(self,left,right,provenance='public data-independent factors'):
        self.left=np.asarray(left,dtype=float);self.right=np.asarray(right,dtype=float)
        if self.left.ndim!=2 or self.right.ndim!=2 or self.left.shape[1]!=self.right.shape[1]:raise ValueError('factor orientation')
        if not np.all(np.isfinite(self.left)) or not np.all(np.isfinite(self.right)):raise ValueError('nonfinite factors')
        self.provenance=provenance
        self.nkeys=len(self.left);self.ntime=len(self.right)
        self.prefix=np.vstack([np.zeros((1,self.right.shape[1])),np.cumsum(self.right,axis=0)])
    def query(self,x,a,b):return float(self.left[x]@(self.prefix[b]-self.prefix[a]))
    def projected(self,layer,seeds):
        rank=self.left.shape[1];left=np.zeros((layer.m,rank));right=np.zeros((layer.w,rank))
        for a in range(0,len(self.left),32768):
            ids=np.arange(a,min(a+32768,len(self.left)))
            rows,sign=mapping(ids,layer.m,seeds[0],seeds[1],layer.row_identity)
            np.add.at(left,rows,self.left[ids]*sign[:,None])
        t=np.arange(len(self.right));v=t>>layer.level
        cols,sign=mapping(v,layer.w,seeds[2],seeds[3],layer.col_identity)
        np.add.at(right,cols,self.right*sign[:,None])
        return left@right.T

class UniformBackground:
    """Implicit public uniform sensitive-key factors, O(time) model storage."""
    def __init__(self,nkeys,right,provenance='data-independent uniform keys and fixed public time multiset'):
        self.nkeys=nkeys;self.right=np.asarray(right,dtype=float).reshape(-1,1);self.ntime=len(self.right);self.provenance=provenance
        self.prefix=np.r_[0,np.cumsum(self.right[:,0])]
    def query(self,x,a,b):return float((self.prefix[b]-self.prefix[a])/self.nkeys)
    def projected(self,layer,seeds):
        left=np.zeros(layer.m);right=np.zeros(layer.w)
        for a in range(0,self.nkeys,32768):
            ids=np.arange(a,min(a+32768,self.nkeys));rows,sign=mapping(ids,layer.m,seeds[0],seeds[1],layer.row_identity)
            np.add.at(left,rows,sign/self.nkeys)
        v=np.arange(self.ntime)>>layer.level;cols,sign=mapping(v,layer.w,seeds[2],seeds[3],layer.col_identity)
        np.add.at(right,cols,self.right[:,0]*sign)
        return np.outer(left,right)

class AssociationSketch:
    def __init__(self,nkeys,ntime,layers,hash_seed,background=None):
        self.nkeys=int(nkeys);self.ntime=int(ntime)
        if min(nkeys,ntime)<=0:raise ValueError('nonempty public domain')
        self.layers=list(layers);self.background=background;self.hash_seed=int(hash_seed)
        if background and (background.nkeys!=nkeys or background.ntime!=ntime):raise ValueError('background domain')
        if [l.level for l in layers]!=list(range(ntime.bit_length())):raise ValueError('all canonical-cover levels required in order')
        rng=np.random.default_rng(hash_seed)
        self.seeds=[rng.integers(0,2**63,size=(l.repeats,4),dtype=np.uint64) for l in layers]
        self.z=[np.zeros((l.repeats,l.m,l.w),dtype=float) for l in layers]
        self.sigma2=np.zeros(len(layers));self.rho_layers=np.zeros(len(layers));self.final=False
        self.measurement_label='two-sided-signed-hierarchy';self.rho_pilot=0.
    def add(self,x,y,count):
        if self.final:raise RuntimeError('immutable release')
        x=np.asarray(x,dtype=np.int64);y=np.asarray(y,dtype=np.int64);count=np.asarray(count,dtype=float)
        if x.shape!=y.shape or x.shape!=count.shape or np.any(x<0) or np.any(x>=self.nkeys) or np.any(y<0) or np.any(y>=self.ntime):raise ValueError('public domains/shape')
        for i,l in enumerate(self.layers):
            v=y>>l.level
            for r,seeds in enumerate(self.seeds[i]):
                rows,sx=mapping(x,l.m,seeds[0],seeds[1],l.row_identity)
                cols,sy=mapping(v,l.w,seeds[2],seeds[3],l.col_identity)
                np.add.at(self.z[i][r],(rows,cols),count*sx*sy)
    def finalize(self,rho_layers,noise_seed,rho_pilot=0.,nonprivate=False):
        if self.final:raise RuntimeError('cannot refresh noise')
        rho_layers=np.asarray(rho_layers,dtype=float)
        if rho_layers.shape!=(len(self.layers),) or np.any(rho_layers<=0) and not nonprivate:raise ValueError('each stored layer needs positive release budget; omit unused layers explicitly')
        if rho_pilot<0:raise ValueError('negative pilot cost')
        rng=np.random.default_rng(noise_seed)
        for i,l in enumerate(self.layers):
            if self.background:
                for r,s in enumerate(self.seeds[i]):self.z[i][r]-=self.background.projected(l,s)
            # Conditional on any public hashes, replacement squared sensitivity <=4d.
            self.sigma2[i]=0. if nonprivate else 4*l.repeats/(2*rho_layers[i])
            if not nonprivate:self.z[i]+=rng.normal(0,math.sqrt(self.sigma2[i]),self.z[i].shape)
        self.rho_layers=rho_layers;self.rho_pilot=float(rho_pilot);self.final=True
        self.nonprivate=bool(nonprivate)
    def coefficients(self,x,a,b):
        if not 0<=x<self.nkeys:raise ValueError('key outside public domain')
        result={}
        for level,v in cover(a,b,self.ntime):
            i=level;l=self.layers[i]
            for r,s in enumerate(self.seeds[i]):
                row,sx=mapping([x],l.m,s[0],s[1],l.row_identity)
                col,sy=mapping([v],l.w,s[2],s[3],l.col_identity)
                key=(i,r,int(row[0]),int(col[0]))
                result[key]=result.get(key,0.)+float(sx[0]*sy[0]/l.repeats)
        return {k:v for k,v in result.items() if v!=0}
    def cover_coefficients(self,x,blocks):
        result={}
        for i,v in blocks:
            l=self.layers[i]
            for r,s in enumerate(self.seeds[i]):
                row,sx=mapping([x],l.m,s[0],s[1],l.row_identity);col,sy=mapping([v],l.w,s[2],s[3],l.col_identity)
                k=(i,r,int(row[0]),int(col[0]));result[k]=result.get(k,0.)+float(sx[0]*sy[0]/l.repeats)
        return {k:v for k,v in result.items() if v}
    def covariance_decoder_coefficients(self,x,a,b,reference_variance=None):
        """GLS over public equivalent covers; fixed reference keeps W03 costs fixed.

        This minimizes noise variance within these covers, not total collision
        error or global private-data utility. No protected query truth is used.
        """
        variants=[];blocks=cover(a,b,self.ntime)
        for depth in range(3):
            if depth:blocks=[child for l,v in blocks for child in ([(l-1,2*v),(l-1,2*v+1)] if l else [(l,v)])]
            coeff=self.cover_coefficients(x,blocks)
            if coeff not in variants:variants.append(coeff)
        if not variants:return {},[]
        variance=self.sigma2 if reference_variance is None else np.asarray(reference_variance)
        if len(variance)!=len(self.layers):raise ValueError('variance dimension')
        C=np.array([[sum(v*b.get(k,0.)*variance[k[0]] for k,v in aa.items()) for b in variants] for aa in variants])
        # PSD singular duplicate/cancelling layouts handled by a constrained KKT solve.
        n=len(variants);K=np.block([[C,np.ones((n,1))],[np.ones((1,n)),np.zeros((1,1))]])
        sol=np.linalg.lstsq(K,np.r_[np.zeros(n),1.],rcond=None)[0][:n]
        if abs(sol.sum()-1)>1e-8:raise ArithmeticError('GLS normalization failure')
        result={}
        for weight,d in zip(sol,variants):
            for k,v in d.items():result[k]=result.get(k,0.)+weight*v
        return {k:v for k,v in result.items() if v},sol.tolist()
    def query_covariance_aware(self,x,a,b,reference_variance=None):
        coeff,_=self.covariance_decoder_coefficients(x,a,b,reference_variance)
        return (self.background.query(x,a,b) if self.background else 0.)+sum(v*self.z[i][r,u,w] for (i,r,u,w),v in coeff.items())
    def query(self,x,a,b,decoder='mean'):
        if not self.final:raise RuntimeError('not released')
        prior=self.background.query(x,a,b) if self.background else 0.
        if decoder=='mean':return prior+sum(value*self.z[i][r,u,v] for (i,r,u,v),value in self.coefficients(x,a,b).items())
        if decoder!='median':raise ValueError('unknown decoder')
        # Nonlinear robust ablation: median per hierarchy block, not linear covariance theory.
        ans=prior
        for i,v in cover(a,b,self.ntime):
            l=self.layers[i];vals=[]
            for r,s in enumerate(self.seeds[i]):
                row,sx=mapping([x],l.m,s[0],s[1],l.row_identity);col,sy=mapping([v],l.w,s[2],s[3],l.col_identity)
                vals.append(float(sx[0]*sy[0]*self.z[i][r,row[0],col[0]]))
            ans+=float(np.median(vals))
        return ans
    def batch(self,queries):
        weights=[self.coefficients(*q) for q in queries]
        cells={k:self.z[k[0]][k[1],k[2],k[3]] for d in weights for k in d}
        return np.array([(self.background.query(*q) if self.background else 0.)+sum(v*cells[k] for k,v in d.items()) for q,d in zip(queries,weights)])
    def public_lmmse_decoder(self,public_proxy):
        """Construct only from public hashes/noise and declared public factors."""
        from public_decoder import PublicStressDecoder
        return PublicStressDecoder(self,public_proxy)
    def batch_public_lmmse(self,queries,decoder):
        return decoder.apply(self,queries)
    def feasible_lmmse_decoder(self,public_reference):
        from feasible_decoder import FeasiblePublicDecoder
        return FeasiblePublicDecoder(self,public_reference)
    def covariance(self,queries):
        weights=[self.coefficients(*q) for q in queries];n=len(weights);cov=np.zeros((n,n))
        for i,a in enumerate(weights):
            for j in range(i,n):
                b=weights[j];v=sum(x*b.get(k,0)*self.sigma2[k[0]] for k,x in a.items());cov[i,j]=cov[j,i]=v
        return cov
    def layer_costs(self,queries):
        if not queries:raise ValueError('empty public workload')
        c=np.zeros(len(self.layers))
        for q in queries:
            for k,v in self.coefficients(*q).items():c[k[0]]+=(4*self.layers[k[0]].repeats/2)*v*v/len(queries)
        return c
    def measurement(self,x,y):
        blocks=[]
        for i,l in enumerate(self.layers):
            z=np.zeros_like(self.z[i])
            for r,s in enumerate(self.seeds[i]):
                row,sx=mapping([x],l.m,s[0],s[1],l.row_identity);col,sy=mapping([y>>l.level],l.w,s[2],s[3],l.col_identity)
                z[r,row[0],col[0]]=sx[0]*sy[0]
            blocks.append(z.ravel())
        return np.concatenate(blocks)
    def exact_small_certificate(self,full_covariance=None):
        if self.nkeys*self.ntime>1024:raise ValueError('enumeration reserved for small domains')
        var=np.concatenate([np.full(z.size,s) for z,s in zip(self.z,self.sigma2)])
        if full_covariance is not None:
            sigma=np.asarray(full_covariance);np.linalg.cholesky(sigma)
        else:
            if np.any(var<=0):raise ValueError('certificate needs positive definite noise')
        maximum=0.;arg=None
        for y in range(self.ntime):
            cols=[self.measurement(x,y) for x in range(self.nkeys)]
            for x in range(self.nkeys):
                for xp in range(x+1,self.nkeys):
                    d=cols[xp]-cols[x]
                    q=float(d@np.linalg.solve(sigma,d)/2) if full_covariance is not None else float(np.sum(d*d/var)/2)
                    if q>maximum:maximum=q;arg=(x,xp,y)
        return {'rho_release_exact_realized_hashes':maximum,'worst_neighbor':arg,'rho_pilot':self.rho_pilot,'rho_upper_bound_composed':float(self.rho_layers.sum()+self.rho_pilot),'label':'experimental full covariance' if full_covariance is not None else 'independent layer/repeat noise'}
    def save(self,path,compressed=True):
        if not self.final:raise RuntimeError('only final releases serialize')
        meta={'nkeys':self.nkeys,'ntime':self.ntime,'hash_seed':self.hash_seed,'hash_family':'public SplitMix64 maps with independent seeds; no unconditional W02 independence proof asserted','layers':[l.__dict__ for l in self.layers],'noise':'independent Gaussian per stored measurement','sigma2':self.sigma2.tolist(),'rho_layers':self.rho_layers.tolist(),'rho_pilot':self.rho_pilot,'nonprivate':self.nonprivate,'background_provenance':self.background.provenance if self.background else 'zero','adjacency':'replace one x at fixed public y','sensitive_dictionary':'omitted'}
        arrays={f'z{i}':z for i,z in enumerate(self.z)};arrays.update({f'seeds{i}':s for i,s in enumerate(self.seeds)})
        meta['sampler_scope']='NumPy Generator.normal in float64 with deterministic benchmark randomness; exact-Gaussian privacy is a separate mathematical model, not a deployment certificate'
        arrays['meta']=np.array(json.dumps(meta))
        if isinstance(self.background,UniformBackground):
            arrays.update(uniform_nkeys=np.array(self.background.nkeys),right=self.background.right)
        elif self.background:arrays.update(left=self.background.left,right=self.background.right)
        (np.savez_compressed if compressed else np.savez)(path,**arrays)
    @classmethod
    def load(cls,path):
        with np.load(path,allow_pickle=False) as d:
            meta=json.loads(str(d['meta']))
            bg=UniformBackground(int(d['uniform_nkeys']),d['right'],meta['background_provenance']) if 'uniform_nkeys' in d else Background(d['left'],d['right'],meta['background_provenance']) if 'left' in d else None
            obj=cls(meta['nkeys'],meta['ntime'],[Layer(**l) for l in meta['layers']],meta['hash_seed'],bg)
            obj.z=[d[f'z{i}'].copy() for i in range(len(obj.layers))];obj.seeds=[d[f'seeds{i}'].copy() for i in range(len(obj.layers))]
            obj.sigma2=np.array(meta['sigma2']);obj.rho_layers=np.array(meta['rho_layers']);obj.rho_pilot=meta['rho_pilot'];obj.nonprivate=meta['nonprivate'];obj.final=True
        return obj
