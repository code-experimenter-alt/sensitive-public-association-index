import argparse, hashlib, json, math, os, statistics
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import LogLocator, LogFormatterMathtext, NullLocator

def digest(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(65536),b""):
            h.update(chunk)
    return h.hexdigest()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    args=ap.parse_args()
    inp=Path(args.input)
    out=Path(args.out)
    assert inp.is_file() and not out.exists()
    data=json.loads(inp.read_text(encoding="utf-8"))
    assert data["version"]=="paired_scaling_r7"
    assert data["warmup_calls"]==1 and data["measured_calls"]==5
    pairs=[(4096,128),(4096,2048),(16384,2048),(65536,128)]
    cfgs=data["configurations"]
    assert [(x["N"],x["q"]) for x in cfgs]==pairs
    interfaces=("answers","contrasts","covariance")
    rows={}
    for i,c in enumerate(cfgs):
        expected={(b,f) for b in ("BF","PCG") for f in interfaces}
        if i==1: expected.add(("Gram","covariance"))
        got=set()
        for r in c["measurements"]:
            key=(r["backend"],r["interface"])
            assert key in expected and key not in got
            got.add(key)
            values=r["seconds"]
            assert len(values)==5
            assert all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>0 for v in values)
            assert isinstance(r["source_result_sha256"],str) and len(r["source_result_sha256"])==64
            int(r["source_result_sha256"],16)
            rows[(i,*key)]=values
        assert got==expected

    plt.rcParams.update({
        "font.family":"DejaVu Sans","font.size":8,
        "axes.labelsize":8.4,"axes.titlesize":9.1,
        "xtick.labelsize":7.6,"ytick.labelsize":7.6,
        "legend.fontsize":8.2,"axes.linewidth":0.65,
        "pdf.fonttype":42,"ps.fonttype":42,
        "savefig.transparent":False,
    })
    fig,axs=plt.subplots(1,3,figsize=(7.05,2.5))
    fig.subplots_adjust(left=.092,right=.997,bottom=.245,top=.765,wspace=.50)
    colors={"BF":"#0072B2","PCG":"#D55E00","Gram":"#5F6368"}
    markers={"BF":"o","PCG":"^","Gram":"D"}
    offsets={"BF":-.11,"PCG":.11,"Gram":.30}
    panels=[("covariance","(a) Full covariance",1.,"Time (s)"),
            ("contrasts","(b) Eight direct contrasts",1000.,"Time (ms)"),
            ("answers","(c) Answers only",1000.,"Time (ms)")]
    table=[]
    for ax,(interface,title,scale,ylabel) in zip(axs,panels):
        all_values=[]
        for backend in ("BF","PCG","Gram"):
            for i,(n,q) in enumerate(pairs):
                key=(i,backend,interface)
                if key not in rows: continue
                vals=[v*scale for v in rows[key]]
                lo,hi=min(vals),max(vals)
                med=statistics.median(vals)
                ax.errorbar(i+offsets[backend],med,
                    yerr=[[med-lo],[hi-med]],fmt=markers[backend],
                    markersize=4.5,markeredgewidth=.65,
                    color=colors[backend],ecolor=colors[backend],
                    elinewidth=.9,capsize=2.3,capthick=.8,zorder=3,
                    linestyle="none")
                all_values.extend(vals)
                table.append(dict(N=n,q=q,backend=backend,interface=interface,
                    median_seconds=statistics.median(rows[key]),
                    minimum_seconds=min(rows[key]),maximum_seconds=max(rows[key])))
        ax.set_yscale("log")
        low,high=min(all_values),max(all_values)
        pad=max(.12,.075*(math.log10(high)-math.log10(low)))
        ax.set_ylim(10**(math.log10(low)-pad),10**(math.log10(high)+pad))
        ax.set_xlim(-.45,3.50)
        ax.set_xticks(range(4))
        ax.set_xticklabels([str(n)+"\n"+str(q) for n,q in pairs])
        ax.set_xlabel(r"$N$ (top), $q$ (bottom)",labelpad=3)
        ax.set_ylabel(ylabel,labelpad=2.5)
        ax.set_title(title,pad=6)
        ax.yaxis.set_major_locator(LogLocator(base=10,numticks=5))
        ax.yaxis.set_major_formatter(LogFormatterMathtext(base=10))
        ax.yaxis.set_minor_locator(NullLocator())
        ax.grid(axis="y",which="major",color="#D9DEE3",linewidth=.45,zorder=0)
        ax.tick_params(axis="both",length=2.5,pad=2)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
    legend=[Line2D([],[],color=colors[b],marker=markers[b],linestyle="none",
                   markersize=4.7,label=label)
            for b,label in (("BF","Basis-free"),("PCG","Implicit PCG"),
                            ("Gram","Coefficient-Gram ablation"))]
    fig.legend(handles=legend,loc="upper center",bbox_to_anchor=(.53,1.00),
               ncol=3,frameon=False,handlelength=1.1,columnspacing=1.7,
               handletextpad=.5,borderaxespad=0.2)
    out.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(out,metadata={"Title":"Paired R7 execution",
        "Creator":"plot_scaling_r7.py","CreationDate":None,"ModDate":None})
    plt.close(fig)
    print(json.dumps(dict(status="FIGURE_CREATED",path=str(out),bytes=out.stat().st_size,
        sha256=digest(out),input_sha256=digest(inp),matplotlib=matplotlib.__version__,
        panels=3,configurations=4,measurements=25,summary=table,
        scope="Five measured warm calls after one warmup; separate unconnected (N,q) configurations; paired same-host comparisons.")))

if __name__=="__main__":
    main()
