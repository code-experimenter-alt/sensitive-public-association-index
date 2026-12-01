#!/usr/bin/env python3
"""Stage or execute one explicitly selected, frozen artifact replay profile.

This entry edits only registered path/clock/platform literals in fresh copies.
The final native supervisor replaces this process and retains its own deadlines,
worker ownership checks, cleanup, numerical gates, and result status.
"""
import argparse, ast, copy, difflib, getpass, hashlib, importlib.metadata
import json, math, os, platform, shutil, subprocess, sys, time
from pathlib import Path

THREADS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
           "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "BLIS_NUM_THREADS")

def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()

def read(path):
    return json.loads(Path(path).read_text())

def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as f:
        json.dump(value, f, indent=2, allow_nan=False)
        f.write("\n")

def inside(root, relative):
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("expected a confined relative path: " + str(rel))
    path = root / rel
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("path escapes its root")
    if any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root)):
        raise ValueError("symlink is outside the replay contract")
    return path

def checked(package, index, relative):
    p = inside(package, relative)
    row = index["files"][relative]
    if not p.is_file() or p.stat().st_size != row["size_bytes"] or digest(p) != row["sha256"]:
        raise ValueError("package byte mismatch: " + relative)
    return p

def literal_derivation(raw, updates):
    """Change only enumerated ast.Constant spans and compare all remaining AST."""
    before = ast.parse(raw)
    nodes = list(ast.walk(before))
    spans, chosen = [], {}
    lines = raw.splitlines(keepends=True)
    starts, offset = [], 0
    for line in lines:
        starts.append(offset)
        offset += len(line)
    for update in updates:
        matches = [(i, n) for i, n in enumerate(nodes)
                   if isinstance(n, ast.Constant) and n.lineno == update["line"]
                   and type(n.value) is type(update["old"]) and n.value == update["old"]]
        if len(matches) != 1:
            raise ValueError("literal selector is not unique: " + repr(update))
        i, node = matches[0]
        if i in chosen or node.lineno != node.end_lineno:
            raise ValueError("duplicate or multiline literal selector")
        chosen[i] = update
        begin = starts[node.lineno - 1] + node.col_offset
        end = starts[node.end_lineno - 1] + node.end_col_offset
        spans.append((begin, end, repr(update["new"]).encode("utf-8")))
    spans.sort(reverse=True)
    for j in range(1, len(spans)):
        if spans[j][1] > spans[j-1][0]:
            raise ValueError("overlapping literal spans")
    revised = raw
    for begin, end, replacement in spans:
        revised = revised[:begin] + replacement + revised[end:]
    after = ast.parse(revised)
    new_nodes = list(ast.walk(after))
    if len(nodes) != len(new_nodes):
        raise ValueError("AST structure changed")
    left, right = copy.deepcopy(before), copy.deepcopy(after)
    ln, rn = list(ast.walk(left)), list(ast.walk(right))
    for i, update in chosen.items():
        if not isinstance(new_nodes[i], ast.Constant) or new_nodes[i].value != update["new"]:
            raise ValueError("derived literal mismatch")
        ln[i].value = rn[i].value = "__REGISTERED_PORTABLE_LITERAL_" + str(i)
    if ast.dump(left, include_attributes=False) != ast.dump(right, include_attributes=False):
        raise ValueError("nonregistered AST change")
    return revised

def replace_prefix(value, old, new):
    if isinstance(value, str):
        return new + value[len(old):] if value == old or value.startswith(old + "/") else value
    if isinstance(value, list):
        return [replace_prefix(v, old, new) for v in value]
    if isinstance(value, dict):
        return {replace_prefix(k, old, new): replace_prefix(v, old, new) for k, v in value.items()}
    return value

def pointer_set(obj, pointer, value):
    keys = [x.replace("~1", "/").replace("~0", "~") for x in pointer.split("/")[1:]]
    if not pointer.startswith("/") or not keys:
        raise ValueError("whole-document replacement is forbidden")
    target = obj
    for key in keys[:-1]:
        target = target[int(key)] if isinstance(target, list) else target[key]
    key = int(keys[-1]) if isinstance(target, list) else keys[-1]
    if isinstance(target, dict) and key not in target:
        raise ValueError("JSON pointer does not name an existing field")
    target[key] = value


def allowed_final_argv(name):
    py = ["{python}", "-I", "-B"]
    if name == "budget-r7":
        return py + ["{root}/drivers/pcg_budget_r7/budget_supervise_r7.py",
                     "--manifest", "{root}/inputs/budget_manifest_replay.json",
                     "--manifest-sha", {"sha256_of":"{root}/inputs/budget_manifest_replay.json"}]
    if name == "gowalla-new-release":
        return py + ["{root}/drivers/gowalla_supervisor_r2.py", "--root", "{root}",
                     "--base", "{base}", "--out", "{root}/outputs/gowalla_r2", "--cpu", "{cpu}",
                     "--global-start", "{start}", "--deadline", "{deadline}"]
    if name == "signed-oracle":
        return py + ["{root}/drivers/signed_oracle_r5.py"]
    if name in ("timing-r7-pair0", "timing-r7-pair1", "timing-r7-pair2", "timing-r7-pair3"):
        return py + ["{root}/drivers/scaling_supervise_r3.py", "--root", "{root}",
                     "--prior", "{root}/inputs/public_prior.npz", "--out", "{root}/results/scaling_r3",
                     "--cpu", "{cpu}", "--pair-index", name[-1],
                     "--campaign-start", "{start}", "--deadline", "{deadline}"]
    raise ValueError("no registered native entry point for this profile")

QUALIFICATION_ARGV = ["{python}", "-I", "-B", "{root}/drivers/pcg_budget_r7/qualify_r7.py"]
BUDGET_JSON_POINTERS = {
    "/host", "/cpus", "/runtime/machine", "/factor_qualification/result/sha256",
    "/factor_qualification/protocol/sha256", "/version_scope"}

def confined_runtime(base, text, params):
    path = Path(text.format_map(params))
    if not path.is_absolute() or not path.resolve().is_relative_to(base):
        raise ValueError("path escapes the fresh runtime")
    return inside(base, str(path.relative_to(base)))

def validate_steps(name, profile):
    steps = profile["steps"]
    if not steps or steps[-1]["kind"] != "exec" or steps[-1]["argv"] != allowed_final_argv(name):
        raise ValueError("final command differs from its fixed native CLI")
    preceding = steps[:-1]
    if name != "budget-r7":
        if preceding:
            raise ValueError("no additional commands are registered for this profile")
        return
    if len(preceding) != 2:
        raise ValueError("budget replay requires its exact qualification and manifest sequence")
    q, m = preceding
    if not (q["kind"] == "command" and q["label"] == "qualification" and q["argv"] == QUALIFICATION_ARGV
            and q["timeout_seconds"] == 125 and q["required_status"] == "QUALIFIED"
            and q["required_checks"] == 29
            and q["result_path"] == "{root}/results/pcg_qualification_r7/result.json"):
        raise ValueError("standalone qualification contract changed")
    pointers = [v["pointer"] for v in m["values"]]
    if not (m["kind"] == "json" and m["resource"] == "r7.manifest"
            and set(pointers) == BUDGET_JSON_POINTERS and len(pointers) == len(BUDGET_JSON_POINTERS)):
        raise ValueError("nonregistered manifest field update")

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("profile", help="'check' or a name in replay_profiles_v3.json")
    ap.add_argument("--package", type=Path, default=Path(__file__).resolve().parent)
    ap.add_argument("--out", type=Path, help="fresh directory outside the package")
    ap.add_argument("--cpus", help="comma-separated allowed CPU IDs; one or two as specified")
    ap.add_argument("--hours", type=float, help="explicit future replay wall-clock allowance")
    ap.add_argument("--stage-only", action="store_true", help="copy/derive only; no scientific imports or execution")
    args = ap.parse_args()
    package = args.package.resolve()
    index = read(package / "ARTIFACT_MANIFEST.json")
    if index["schema_version"] != 1:
        raise ValueError("unsupported artifact manifest")
    if args.profile == "check":
        total = 0
        for rel in index["files"]:
            total += checked(package, index, rel).stat().st_size
        print(json.dumps(dict(status="BYTE_VERIFIED", files=len(index["files"]),
                              bytes=total, science_executed=False)))
        return 0
    profiles = read(checked(package, index, "replay_profiles_v3.json"))
    profile = profiles["profiles"][args.profile]
    validate_steps(args.profile, profile)
    cpus = [int(x) for x in (args.cpus or "").split(",") if x]
    if len(cpus) != profile["cpu_count"] or len(set(cpus)) != len(cpus):
        raise ValueError("provide exactly the declared number of distinct CPUs")
    if not set(cpus) <= set(os.sched_getaffinity(0)):
        raise ValueError("requested CPU is not allowed by the current affinity")
    hours = profile["default_hours"] if args.hours is None else args.hours
    if not math.isfinite(hours) or not 0 < hours <= min(12., profile["max_hours"]):
        raise ValueError("wall-clock allowance exceeds this profile")
    if args.out is None:
        raise ValueError("--out is required")
    out = args.out.resolve()
    if out == package or out.is_relative_to(package) or package.is_relative_to(out):
        raise ValueError("fresh output must be separate from the package")
    out.mkdir(parents=True, exist_ok=False)
    t0 = time.time()
    base = out / "runtime"
    base.mkdir()
    root = inside(base, profile["root_relative"])
    root.mkdir(parents=True, exist_ok=True)
    params = dict(base=str(base), root=str(root), wrapper_out=str(out),
                  python=os.path.abspath(sys.executable), host=os.uname().nodename, user=getpass.getuser(),
                  machine=platform.machine(), cpus=cpus, cpu=cpus[0],
                  start=t0, deadline=t0+hours*3600.,
                  family_cap_seconds=profile["family_cap_seconds"],
                  call_cap_seconds=profile.get("call_cap_seconds", 480),
                  family_end=min(t0+hours*3600., t0+profile["family_cap_seconds"]))
    copies, derivations = [], []
    for relative in profile.get("mkdirs", []):
        inside(base, relative).mkdir(parents=True, exist_ok=True)
    for row in profile["copies"]:
        relative = index["resources"][row["resource"]]
        source = checked(package, index, relative)
        expected = index["files"][relative]
        dest = inside(base, row["target"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            raise ValueError("duplicate staged destination")
        shutil.copyfile(source, dest)
        if dest.stat().st_size != expected["size_bytes"] or digest(dest) != expected["sha256"]:
            raise ValueError("staged bytes changed")
        copies.append(dict(resource=row["resource"], target=str(dest), sha256=digest(dest)))
    for patch in profile.get("literal_updates", []):
        path = inside(base, patch["target"])
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != patch["original_sha256"]:
            raise ValueError("literal patch source differs from its frozen version")
        updates = [dict(line=u["line"], old=u["old"], new=params[u["parameter"]])
                   for u in patch["updates"]]
        new = literal_derivation(raw, updates)
        path.write_bytes(new)
        delta = "".join(difflib.unified_diff(raw.decode().splitlines(True), new.decode().splitlines(True),
                                            fromfile="original/"+patch["target"], tofile="derived/"+patch["target"]))
        patch_file = out / "derivations" / (path.name + ".patch")
        patch_file.parent.mkdir(parents=True, exist_ok=True)
        with patch_file.open("x") as f:
            f.write(delta)
        derivations.append(dict(target=str(path), original_sha256=hashlib.sha256(raw).hexdigest(),
                                derived_sha256=digest(path), updates=updates,
                                ast_outside_registered_constants_unchanged=True))
    staged_pins = {row["target"]:digest(row["target"]) for row in copies if row["target"].endswith(".py")}
    def value(spec, deferred=False):
        if "parameter" in spec:
            return params[spec["parameter"]]
        if "sha256_of" in spec:
            path = confined_runtime(base, spec["sha256_of"], params)
            if deferred and not path.exists():
                return "__PENDING_TRUE_QUALIFICATION_SHA__"
            return digest(path)
        return spec["literal"]
    templates = []
    for step in profile["steps"]:
        if step["kind"] != "json":
            confined_runtime(base, step["result_path"], params)
            continue
        obj = read(checked(package, index, index["resources"][step["resource"]]))
        if step["original_base"] != obj["root"]:
            raise ValueError("manifest relocation does not match the recorded root")
        obj = replace_prefix(obj, step["original_base"], params["base"])
        for update in step["values"]:
            pointer_set(obj, update["pointer"], value(update, deferred=True))
        source_checks = []
        for path, expected in obj["source_pins"].items():
            p = confined_runtime(base, path, params)
            if digest(p) != expected:
                raise ValueError("relocated native source pin mismatch")
            source_checks.append(dict(path=str(p), sha256=expected))
        for row in list(obj["historical_measurements"].values()) + [v["bundle"] for v in obj["layouts"]]:
            p = confined_runtime(base, row["path"], params)
            if digest(p) != row["sha256"]:
                raise ValueError("relocated fixed input pin mismatch")
        for key, resource in (("pcg","r7.pcg"), ("original_pcg","r7.original_pcg")):
            expected = index["files"][index["resources"][resource]]["sha256"]
            if digest(confined_runtime(base, obj[key], params)) != expected:
                raise ValueError("factor source pin mismatch")
        pending = [dict(kind=k, path=v["path"], sha256="PENDING_TRUE_EXECUTION")
                   for k,v in obj["factor_qualification"].items()]
        if any(confined_runtime(base, r["path"], params).exists() for r in pending):
            raise ValueError("qualification results must not be preloaded into a fresh replay")
        templates.append(dict(resource=step["resource"], existing_json_pointers_checked=True,
                              relocated_native_source_pins=source_checks, deferred_qualification=pending))
    write(out / "template_checks.json", dict(status="STATIC_TEMPLATE_CHECKED", templates=templates,
          staged_python_sha256=staged_pins, science_executed=False,
          native_driver_hash_policy="original supervisors hash their actual staged driver bytes"))
    plan = dict(status="STAGED_NOT_EXECUTED", profile=args.profile, parameters=params,
                copies=copies, derivations=derivations, steps=profile["steps"],
                original_records_modified=False, future_run_is_new_measurement=True)
    write(out / "plan.json", plan)
    if args.stage_only:
        print(json.dumps(dict(status="STAGED_NOT_EXECUTED", plan=str(out/"plan.json"),
                              science_executed=False, fresh_run_required_for_execution=True)))
        return 0
    if sys.platform != "linux" or list(sys.version_info[:3]) != profile["python_version"]:
        raise RuntimeError("use the declared Linux/Python runtime; stage-only is not execution validation")
    for name, version in profile["dependencies"].items():
        if importlib.metadata.version(name) != version:
            raise RuntimeError("dependency version differs: " + name)
    env = os.environ.copy()
    env.update({name:"1" for name in THREADS})
    env.update(PYTHONDONTWRITEBYTECODE="1", CUDA_VISIBLE_DEVICES="")
    for i, step in enumerate(profile["steps"]):
        if time.time() >= params["deadline"]:
            raise TimeoutError("explicit future replay deadline")
        if step["kind"] == "json":
            obj = read(checked(package, index, index["resources"][step["resource"]]))
            obj = replace_prefix(obj, step["original_base"], params["base"])
            for update in step.get("values", []):
                pointer_set(obj, update["pointer"], value(update))
            write(inside(base, step["target"]), obj)
            continue
        argv = [x.format_map(params) if isinstance(x, str) else value(x) for x in step["argv"]]
        if argv[:3] != [params["python"], "-I", "-B"]:
            raise ValueError("only the current interpreter with -I -B is registered")
        entry = confined_runtime(base, argv[3], params)
        if str(entry) not in staged_pins or digest(entry) != staged_pins[str(entry)]:
            raise ValueError("native entry point differs from its staged bytes")
        if step["kind"] == "command":
            if step["timeout_seconds"] > 125:
                raise ValueError("only the bounded standalone qualification may precede the final supervisor")
            with (out/(step["label"]+".stdout")).open("x") as so, (out/(step["label"]+".stderr")).open("x") as se:
                result = subprocess.run(argv, cwd=out, env=env, stdout=so, stderr=se,
                                        timeout=min(step["timeout_seconds"], params["deadline"]-time.time()))
            write(out/(step["label"]+".wait.json"), dict(argv=argv, returncode=result.returncode, wait_completed=True))
            if result.returncode:
                raise RuntimeError("qualification failed; no automatic retry")
            report = read(confined_runtime(base, step["result_path"], params))
            if report["status"] != step["required_status"]:
                raise RuntimeError("qualification status mismatch")
            if "required_checks" in step and (len(report["checks"]) != step["required_checks"] or not all(r["passed"] for r in report["checks"])):
                raise RuntimeError("qualification check inventory failed")
        elif step["kind"] == "exec" and i == len(profile["steps"])-1:
            write(out/"execution.json", dict(argv=argv, deadline=params["deadline"],
                  supervisor_replaces_wrapper=True, result_path=step["result_path"].format_map(params),
                  status_authority="native result/status and actual exit, not this launch record"))
            os.chdir(out)
            os.execve(argv[0], argv, env)
        else:
            raise ValueError("invalid or non-final native exec step")
    raise RuntimeError("profile has no final native supervisor")

if __name__ == "__main__":
    raise SystemExit(main())
