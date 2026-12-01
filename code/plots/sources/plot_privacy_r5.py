#!/usr/bin/env python3
"""Replot the original 25 observations; no experiment or calibration."""
import argparse,hashlib,json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
ap=argparse.ArgumentParser()
ap.add_argument("--input",type=Path,required=True)
ap.add_argument("--out",type=Path,required=True)
a=ap.parse_args()
assert not a.out.exists()
d=json.loads(a.input.read_text())
e=np.array(d["epsilon"])
assert list(e)==[.1,.25,.5,1,2]
assert [r["label"] for r in d["methods"]]==["ExactTime","HDMM-G","QS","RP+","HDMM-L"]
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":8.2,
 "axes.labelsize":8.4,"axes.titlesize":8.3,"xtick.labelsize":8.1,
 "ytick.labelsize":8.1,"legend.fontsize":8.1,"pdf.fonttype":42,
 "axes.spines.top":False,"axes.spines.right":False,"axes.linewidth":.7,
 "savefig.facecolor":"white"})
fig,ax=plt.subplots(figsize=(3.35,2.45))
fig.subplots_adjust(left=.19,right=.985,bottom=.19,top=.70)
colors=["#0072B2","#009E73","#CC79A7","#D55E00","#333333"]
markers=["o","s","^","D","v"]
for method,col,mk in zip(d["methods"],colors,markers):
 rr=method["values"]
 assert [r["epsilon"] for r in rr]==list(e)
 assert all(r["partition"]=="Sother" and r["cohort"]=="public128" and r["queries"]==128 for r in rr)
 y=np.array([r["conditional_mse"] for r in rr])
 assert np.isfinite(y).all() and (y>0).all()
 assert all(abs(r["squared_bias"]+r["noise_variance"]-r["conditional_mse"])<1e-8 for r in rr)
 ax.plot(e,y,color=col,marker=mk,ms=4.2,mfc="white",mew=1.2,lw=1.25,label=method["label"])
ax.set_xscale("log");ax.set_yscale("log")
ax.set_xlim(.087,2.3);ax.set_ylim(20,5000)
ax.set_xticks(e,["0.1","0.25","0.5","1","2"])
ax.minorticks_off();ax.set_yticks([100,1000],[r"$10^2$",r"$10^3$"])
ax.set_xlabel(r"Privacy budget $\epsilon$")
ax.set_ylabel("Conditional MSE")
ax.set_title("Analytic Gaussian; pure Laplace",pad=6)
ax.grid(axis="y",color="#D7DFE6",lw=.6)
handles,labels=ax.get_legend_handles_labels()
fig.legend(handles,labels,loc="upper center",bbox_to_anchor=(.51,1.015),
 ncol=3,frameon=False,columnspacing=.9,handlelength=1.5,handletextpad=.45)
fig.savefig(a.out,metadata={"Creator":"Matplotlib "+matplotlib.__version__,"CreationDate":None,"ModDate":None})
plt.close(fig)
print(json.dumps({"status":"FIGURE_CREATED","path":str(a.out),"bytes":a.out.stat().st_size,"sha256":hashlib.sha256(a.out.read_bytes()).hexdigest(),"input_sha256":hashlib.sha256(a.input.read_bytes()).hexdigest(),"observations":25,"scope":"Original values unchanged; fresh vector plot removes hidden text from prior crop"}))
