#!/usr/bin/env python3
"""Render the five frozen Gowalla partitions; no experiment or model fitting."""
import argparse,hashlib,json,os
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
import numpy as np
ap=argparse.ArgumentParser()
ap.add_argument("--input",required=True,type=Path)
ap.add_argument("--out",required=True,type=Path)
a=ap.parse_args()
assert not a.out.exists()
d=json.loads(a.input.read_text())
names=["S8","S64","S256","S1024","identity"]
labels=[r"$S_8$",r"$S_{64}$",r"$S_{256}$",r"$S_{1024}$","Identity"]
rows={(x["candidate"],x["cohort"]):x for x in d["metrics"]}
cost={x["candidate"]:x for x in d["per_candidate"]}
assert len(rows)==45 and list(cost)==names
assert set(d["selected_by_budget"].values())=={"S8"}
assert all(x["k"]==240 for x in cost.values())
assert all(np.isfinite([x[k] for k in ("J","conditional_mse","squared_bias","noise_variance","graph_prior_mse","uniform_prior_mse")]).all() for x in rows.values())
assert all(abs(x["conditional_mse"]-x["squared_bias"]-x["noise_variance"])<=1e-8+1e-12*x["conditional_mse"] for x in rows.values())
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":8.3,
 "axes.labelsize":8.3,"axes.titlesize":9,"xtick.labelsize":8.2,
 "ytick.labelsize":8.2,"legend.fontsize":8.0,"pdf.fonttype":42,
 "ps.fonttype":42,"axes.spines.top":False,"axes.spines.right":False,
 "axes.linewidth":0.7,"lines.linewidth":1.4,"savefig.facecolor":"white"})
fig,axs=plt.subplots(2,2,figsize=(7.0,3.70))
fig.subplots_adjust(left=.10,right=.985,top=.928,bottom=.14,wspace=.39,hspace=.73)
x=np.arange(5)
blue="#0072B2";orange="#D55E00";teal="#009E73";purple="#8A4F9B";grey="#69717B"
ax=axs[0,0]
m=[rows[n,"Mixture512"]["conditional_mse"] for n in names]
ax.plot(x,m,"o-",color=blue,label="Private index",markersize=4)
ax.axhline(rows["S8","Mixture512"]["graph_prior_mse"],color=grey,ls="--",lw=1,label="Graph prior")
ax.axhline(rows["S8","Mixture512"]["uniform_prior_mse"],color=grey,ls=":",lw=1.4,label="Uniform prior")
ax.set_yscale("log");ax.set_ylim(85,240000)
ax.set_title("(a) Mixture queries",loc="left")
ax.set_ylabel("Conditional MSE")
ax.set_xticks(x,labels)
ax.grid(axis="y",which="major",color="#D7DFE6",lw=.5)
ax.legend(loc="upper right",frameon=True,facecolor="white",edgecolor="none",framealpha=1.0,ncol=1)
ax.annotate("189.4",xy=(3,m[3]),xytext=(3.05,95),fontsize=8)
ax=axs[0,1]
for cohort,color,marker,label in [("Design128",purple,"s","Design128"),("Uniform512",teal,"^","Uniform512")]:
 vals=[rows[n,cohort]["conditional_mse"]/rows[n,cohort]["graph_prior_mse"] for n in names]
 ax.plot(x,vals,marker+"-",color=color,label=label,markersize=4)
ax.axhline(1,color=grey,ls=":",lw=1.1)
ax.text(4.02,1.045,"Prior",fontsize=8,color=grey,ha="right")
ax.set_title("(b) Design and uniform queries",loc="left")
ax.set_ylabel("MSE / graph-prior MSE")
ax.set_xticks(x,labels);ax.set_ylim(0,2.25)
ax.grid(axis="y",color="#D7DFE6",lw=.5)
ax.legend(loc="upper right",frameon=False)
ax=axs[1,0]
values=np.array([[rows[n,f"Stratum{i}"]["conditional_mse"]/rows[n,f"Stratum{i}"]["graph_prior_mse"] for n in names] for i in range(5)])
norm=LogNorm(vmin=1e-3,vmax=2)
im=ax.imshow(values,norm=norm,cmap="viridis_r",aspect="auto",interpolation="nearest")
ax.set_title("(c) Public-stratum MSE / prior",loc="left")
ax.set_xticks(x,labels)
ax.set_yticks(range(5),["A: design","B: +56","C: +192","D: +768","E: other"])
ax.tick_params(axis="both",length=0)
for i in range(5):
 for j in range(5):
  v=values[i,j]
  text=f"{v:.2f}" if v>=.1 else (f"{v:.3f}" if v>=.01 else f"{v:.4f}")
  ax.text(j,i,text,ha="center",va="center",fontsize=8,color="white" if norm(v)>.57 else "#17202A")
cb=fig.colorbar(im,ax=ax,fraction=.045,pad=.025)
cb.set_ticks([.001,.01,.1,1]);cb.set_ticklabels([".001",".01",".1","1"])
cb.ax.tick_params(labelsize=8,length=2)
f_index=[rows[n,"Stratum5"]["conditional_mse"] for n in names]
f_graph=rows["S8","Stratum5"]["graph_prior_mse"]
f_uniform=rows["S8","Stratum5"]["uniform_prior_mse"]
assert max(f_index+[f_graph])<5.8e-14
assert round(f_uniform,4)==0.6079
fig.text(.10,.018,r"F: index/graph prior MSE $<5.8\times10^{-14}$"+"\n"+f"Uniform prior MSE: {f_uniform:.4f}",fontsize=8,ha="left",va="bottom",linespacing=1.05)
ax=axs[1,1]
charge=np.array([cost[n]["actual_charge_bytes"] for n in names])/1048576
rss=np.array([cost[n]["service_lifetime_peak_rss_bytes"] for n in names])/1048576
ax.plot(x,charge,"o-",color=blue,markersize=4,label="Accounted service")
ax.plot(x,rss,"^--",color=grey,markersize=4,label="Process peak RSS")
ax.set_title("(d) Complete-service memory",loc="left")
ax.set_ylabel("MiB");ax.set_yscale("log");ax.set_ylim(25,6000)
ax.set_xticks(x,labels);ax.set_yticks([32,128,512,2048],["32","128","512","2048"])
ax.grid(axis="y",which="major",color="#D7DFE6",lw=.5)
ax.legend(loc="upper left",frameon=False)
ax.annotate("44.6",xy=(3,charge[3]),xytext=(2.9,28),fontsize=8)
ax.annotate("2218",xy=(4,charge[4]),xytext=(3.12,3150),fontsize=8)
for ax in (axs[0,0],axs[0,1],axs[1,1]):
 ax.set_xlim(-.15,4.25)
for ax in (axs[0,0],axs[0,1],axs[1,1]):
 ax.set_xlabel("Key partition")
a.out.parent.mkdir(parents=True,exist_ok=True)
fig.savefig(a.out,metadata={"Creator":"Matplotlib "+matplotlib.__version__,"CreationDate":None,"ModDate":None})
plt.close(fig)
print(json.dumps({"status":"FIGURE_CREATED","path":str(a.out),"bytes":a.out.stat().st_size,"sha256":hashlib.sha256(a.out.read_bytes()).hexdigest(),"input_sha256":hashlib.sha256(a.input.read_bytes()).hexdigest(),"matplotlib":matplotlib.__version__,"panels":4,"scope":"all five frozen partitions; complete three-cohort and active-strata comparisons; near-zero sixth stratum stated explicitly"}))
