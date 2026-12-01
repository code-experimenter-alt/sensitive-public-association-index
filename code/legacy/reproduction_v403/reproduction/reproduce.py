#!/usr/bin/env python3
"""Check/recover packaged records or run one bounded reproduction from a pinned driver.

Only the numeric literal in the single top-level deadline assignment is
changed in a fresh driver copy. No source, input, or historical run is edited.
This is a future reproduction entry point, not an extension of the authors'
historical experiment window. See README.md for inputs and interpretation.
"""
import argparse
import ast
import difflib
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import signal
import shutil
import stat
import subprocess
import sys
import time
import traceback
import zipfile

HISTORICAL_DEADLINE = 1795847389.9161437
DRIVERS = {
    'e2': ('e2_agm_v401.py', 'fe75b352028be9de527fd1d7c87367b30b159110faf565112d43907d58d8bd01'),
    'e3': ('e3_batch_v401.py', '6addd9bea9cced6be5b1a3d7c2fd4672f1218fa9f48720163c17a33b7b47b39b'),
    'e4': ('e3_structured_control_v402.py', '7a0563e0d780fa99dab5fae54a8e52baff020d187ecccb674b7d3fe3ef4a4cdd'),
    'scaled': ('scaled_coverage_v402.py', 'ee9c846445d9b884210fd143e86f2d5858b349511db867be180fde54e952724e'),
    'covariance': ('public_covariance_discrepancy_v402.py', '62b94889e760f8a0b2efe8dd75de082b22ef8b7abd5254dd6fc2e7ad13028001'),
    'bf-preparation': ('bf_preparation_v403.py', '5bbb1560423ad0f8c4931acf491c2c4527bb8e4a116a178a0e9dcd030aa8b8a6'),
}
DEADLINE_NAMES = {'scaled': 'ABSOLUTE_DEADLINE', 'bf-preparation': 'ABSOLUTE_DEADLINE'}
RESULT_STATUSES = {'scaled': 'COMPLETE_PUBLIC_SCALED_COVERAGE',
                   'covariance': 'COMPLETE_PUBLIC_MODEL_DISCREPANCY',
                   'bf-preparation': 'COMPLETE_PUBLIC_BF_PREPARATION_COMPARISON'}
AUXILIARIES = {'e4': {'implicit_pcg.py': '15ce1f7f819cb291f6c43feff6ac7874f32a7399c2ba81e52bd13d6b5a725cac'}}
MAX_PACKAGE_BYTES = 100 * 1024**2
HISTORY_ARCHIVE = 'historical_v403_records.zip'
HISTORY_MANIFEST = 'historical_v403_records_manifest.json'
HISTORY_PREFIXES = ('historical/bf_preparation/','historical/bf_policy_fresh/','historical/final_revision_sources/')
HISTORY_MAX_EXPANDED_BYTES = 64 * 1024**2
HISTORY_MAX_MEMBERS = 4096
HISTORY_REQUIRED_RESULT_SHAS = {
    '83251f9c93ea3743775352062015e43885814794172370087139b5a34e655e21',
    '439d9d30213f2497b822993871913046096a5df869716c6e502661a9d8078646',
}
PACKAGE_COMMANDS = ('check','extract-history')
SOURCE_PINS = {
    'basis_free_ieee_v78.py': '61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020',
    'core_experiment_v78.py': '12c149eefb49e0b5acc6dd34e601b6daab660c0fa9a2b1036280170c63d46dc1',
    'legacy_private_index.py': '183894443938b4ae15cbb909167bf0bbfd0c15623808b20f64cd1bd96a899d0f',
    'strong_baseline_adapter.py': '5254c87d182a76d58134069951263ed1dd6acd5da1e1af9f98213e1d0f221f24',
    'e2e5_taxi_v85.py': 'a20f0f96bd43459e2e71b0255a32bb3fdc7d18598705ad15ebe881fa48e12baf',
}
SCALED_SOURCE_PINS = {
    'public_interval_runtime_guard_draft.py': 'bdda04ac16b70e8becb1ff40c35a44ec8722f8d5687963204932fc763054513e',
    'public_physical_plan_gate_v175.py': 'c27291723489339b96a8412b24dca208d110215a1950b8cbdc6f646baa90bd28',
    'preprocess_public_freeze.py': '7bc9c2468f6becf6d2796a0dc7fced41908e604b15e3c03c05fec2810654bb01',
}
SCALED_RUNTIME_PATHS = tuple('work/repro/src/' + name for name in (
    'basis_free_ieee_v78.py', 'core_experiment_v78.py', 'legacy_private_index.py',
    'e2e5_taxi_v85.py', *SCALED_SOURCE_PINS)) + (
    'results/taxi_core_e05_v78/public_prior.npz',
    'results/taxi_core_e05_v78/public_design.json',
)
BF_MEASUREMENTS_PATH = 'results/physical_plan_v175/measurements.json'
BF_MEASUREMENTS_SHA = '1a62b64f7086ec3c39909b0f7c1793e76b9bf0e65f67ef45e816f89c4ffbc1fc'
BF_ARCHIVE_PATH = 'results/physical_plan_v175/original_public_bundles.zip'
BF_ARCHIVE_MANIFEST_PATH = 'results/physical_plan_v175/original_public_bundles_manifest.json'
BF_MAX_EXPANDED_BYTES = 40 * 1024**2
BF_LAYOUT_IDS = tuple(k+'_'+s for k in ('Identity','ExactTime','HashTime8','HashTime64')
                     for s in ('identity','Sother')) + tuple('HDMM_'+k+'_'+s
                     for k in ('gaussian','laplace') for s in ('identity','Sother'))
BF_RUNTIME_SOURCES = tuple('work/repro/src/'+name
                           for name in (*SOURCE_PINS, *SCALED_SOURCE_PINS))
DATA_PINS = {
    'results/taxi_core_e05_v78/public_prior.npz': '040c7724076782816b3968f9846c49cde9157abe3e710798fd55dabd53d1ff7f',
    'results/taxi_core_e05_v78/queries_1152.json': '2ddaf91c8fc630476dd833bbcf12eb234da31c56a2e5c03663ac7f242eb9bedb',
    'results/taxi_core_e05_v78/public_design.json': '57f5601ae07ed57ca854a34f95507259a344be767aad62f8dc31ac95821c8eef',
    'work/repro/data/processed/taxi_2023_counts.parquet': 'e64eda6234fe204a8558f72f099a5ac2be9fbf95fefc1cdc804c021fb412e43a',
    'results/qs_rpp_public_v47/qs/public_strategy.json': '95d66379546b12096c9ea3aa83d3373cba25aeb7bd0e8c6b3d59a74bbf2616df',
    'results/qs_rpp_public_v47/rpp/public_strategy.json': '937eb8e16f41363a5d56ca87ac7799232269b18831df0960afef48b9d0fe5d1d',
}
DEPENDENCIES = {
    'numpy': '2.3.5', 'scipy': '1.16.3', 'pyarrow': '22.0.0', 'mpmath': '1.3.0',
}
THREAD_VARIABLES = (
    'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
    'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'BLIS_NUM_THREADS',
)
_child = None
_spawning = False
_pending_signal = None
_wall_deadline = None
_monotonic_deadline = None


class BudgetExpired(TimeoutError):
    pass


def stop_child():
    if _child is not None and _child.poll() is None:
        try:
            os.killpg(_child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def interrupted(signum, frame):
    global _pending_signal
    # Avoid a signal between Popen returning and assignment of _child.
    # Do not block signals around fork: the native driver's SIGALRM must
    # remain unblocked in the child and in its own worker subprocesses.
    if _spawning:
        _pending_signal = signum
        return
    stop_child()
    if signum == signal.SIGALRM:
        raise BudgetExpired('independent reproduction hard deadline reached')
    raise InterruptedError('wrapper interrupted by signal ' + str(signum))


def guard():
    if time.time() >= _wall_deadline or time.monotonic() >= _monotonic_deadline:
        stop_child()
        raise BudgetExpired('independent reproduction deadline reached')


def sha_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while True:
            guard()
            block = stream.read(1 << 20)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def write_new(path, data):
    with Path(path).open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def write_json_new(path, value):
    write_new(path, (json.dumps(value, indent=2, sort_keys=True,
                               ensure_ascii=True, allow_nan=False) + '\n').encode('ascii'))


def manifest_entries(document):
    files = document.get('files') if isinstance(document, dict) else None
    if isinstance(files, list):
        items = []
        for row in files:
            if not isinstance(row, dict) or 'path' not in row:
                raise ValueError('manifest file entries need a path')
            items.append((row['path'], row))
    elif isinstance(files, dict):
        items = list(files.items())
    else:
        raise ValueError('manifest requires a files mapping or list')
    result = {}
    for name, entry in items:
        if not isinstance(name, str):
            raise ValueError('manifest paths must be strings')
        relative = PurePosixPath(name)
        if (relative.is_absolute() or '..' in relative.parts or '\\' in name
                or not name or str(relative) != name):
            raise ValueError('manifest path must be canonical, relative POSIX: ' + name)
        if name in result:
            raise ValueError('duplicate manifest path: ' + name)
        entry = {'sha256': entry} if isinstance(entry, str) else entry
        if not isinstance(entry, dict) or not re.fullmatch('[0-9a-f]{64}', str(entry.get('sha256', ''))):
            raise ValueError('manifest entry needs lowercase SHA-256: ' + name)
        entry = dict(entry)
        for key in ('size_bytes', 'bytes'):
            if key in entry and (type(entry[key]) is not int or entry[key] < 0):
                raise ValueError('invalid manifest ' + key + ': ' + name)
        if 'size_bytes' in entry and 'bytes' in entry and entry['size_bytes'] != entry['bytes']:
            raise ValueError('conflicting manifest size fields: ' + name)
        if 'bytes' in entry:
            entry['size_bytes'] = entry['bytes']
        result[name] = entry
    if not result:
        raise ValueError('input manifest is empty')
    return result


def verify_inputs(root, manifest, experiment):
    raw = manifest.read_bytes()
    entries = manifest_entries(json.loads(raw))
    actual_paths = set()
    for path in root.rglob('*'):
        guard()
        if path.is_symlink():
            raise ValueError('packaged input symlinks are not accepted: ' + str(path))
        if path.is_file() and path != manifest:
            relative = path.relative_to(root).as_posix()
            if '__pycache__' in path.parts or path.suffix in ('.pyc', '.pyo'):
                raise ValueError('remove bytecode caches from the input package: ' + relative)
            actual_paths.add(relative)
    if actual_paths != set(entries):
        raise ValueError('manifest inventory mismatch; missing=' + repr(sorted(set(entries) - actual_paths))
                         + '; unlisted=' + repr(sorted(actual_paths - set(entries))))
    for relative, entry in sorted(entries.items()):
        path = root / relative
        if 'size_bytes' in entry and path.stat().st_size != entry['size_bytes']:
            raise ValueError('input size changed: ' + relative)
        if sha_file(path) != entry['sha256']:
            raise ValueError('input SHA-256 changed: ' + relative)
    pins = dict(SOURCE_PINS)
    if experiment in ('scaled', 'bf-preparation', *PACKAGE_COMMANDS):
        pins.update(SCALED_SOURCE_PINS)
    for name, expected in pins.items():
        relative = 'work/repro/src/' + name
        if relative not in entries or entries[relative]['sha256'] != expected:
            raise ValueError('required execution source pin missing or changed: ' + relative)
    return {'path': str(manifest), 'sha256': hashlib.sha256(raw).hexdigest(),
            'verified_file_count': len(entries), 'inventory_complete': True,
            'execution_source_pins': pins,
            'verified_bytes': sum((root / name).stat().st_size for name in entries)}, entries


def verify_package(package, root):
    """Check a delivered package; this does not import any scientific code."""
    if root == package or package not in root.parents:
        raise ValueError('--root must be an input subtree inside --package-root')
    manifest = package / 'PACKAGE_MANIFEST.json'
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError('package requires a regular PACKAGE_MANIFEST.json')
    raw = manifest.read_bytes()
    entries = manifest_entries(json.loads(raw))
    extras = {'PACKAGE_MANIFEST.json', 'DELIVERY_RECEIPT.json'}
    actual, total = set(), 0
    for path in package.rglob('*'):
        guard()
        if path.is_symlink():
            raise ValueError('package symlinks are not accepted: ' + str(path))
        if path.is_file():
            relative = path.relative_to(package).as_posix()
            total += path.stat().st_size
            if relative not in extras:
                actual.add(relative)
    if total > MAX_PACKAGE_BYTES:
        raise ValueError('uncompressed package exceeds 100 MiB: ' + str(total))
    if set(entries) & extras:
        raise ValueError('package manifest must not list itself or the delivery receipt')
    if actual != set(entries):
        raise ValueError('package inventory differs from PACKAGE_MANIFEST.json')
    for relative, entry in sorted(entries.items()):
        path = package / relative
        if 'size_bytes' not in entry or path.stat().st_size != entry['size_bytes']:
            raise ValueError('package size missing or changed: ' + relative)
        if sha_file(path) != entry['sha256']:
            raise ValueError('package SHA-256 changed: ' + relative)
    drivers = {}
    for experiment, (name, expected) in DRIVERS.items():
        path = package / 'drivers' / name
        if not path.is_file() or sha_file(path) != expected:
            raise ValueError('published driver missing or changed: ' + name)
        auxiliary = {}
        for aux_name, aux_sha in AUXILIARIES.get(experiment, {}).items():
            aux_path = path.with_name(aux_name)
            if not aux_path.is_file() or sha_file(aux_path) != aux_sha:
                raise ValueError('published auxiliary missing or changed: ' + aux_name)
            auxiliary[aux_name] = aux_sha
        drivers[experiment] = dict(filename=name, sha256=expected, auxiliaries=auxiliary)
    historical_records = verify_historical_archive(package, entries)
    return dict(path=str(package), manifest_sha256=hashlib.sha256(raw).hexdigest(),
                verified_file_count=len(entries), actual_uncompressed_bytes=total,
                maximum_uncompressed_bytes=MAX_PACKAGE_BYTES, inventory_complete=True,
                drivers=drivers, historical_records=historical_records,
                scientific_experiments_executed=False)


def verify_historical_archive(package, package_entries, destination=None, verify_links=True):
    """Verify all added historical bytes, optionally restore their exact logical paths."""
    for name in (HISTORY_ARCHIVE,HISTORY_MANIFEST):
        path=package/name;entry=package_entries.get(name,{})
        if (path.is_symlink() or not path.is_file() or path.stat().st_size!=entry.get('size_bytes')
                or sha_file(path)!=entry.get('sha256')):
            raise ValueError('historical archive or member manifest differs: '+name)
    raw=(package/HISTORY_MANIFEST).read_bytes();doc=json.loads(raw)
    archive_identity=dict(path=HISTORY_ARCHIVE,sha256=package_entries[HISTORY_ARCHIVE]['sha256'],
                          size_bytes=package_entries[HISTORY_ARCHIVE]['size_bytes'])
    if (doc.get('schema_version')!=1 or doc.get('archive')!=archive_identity
            or doc.get('allowed_prefixes')!=list(HISTORY_PREFIXES)
            or doc.get('base_historical_files_archived') is not False):
        raise ValueError('historical archive contract differs')
    members=manifest_entries({'files':doc['members']})
    if not 1<=len(members)<=HISTORY_MAX_MEMBERS or doc.get('member_count')!=len(members):
        raise ValueError('historical member count differs')
    for name,row in members.items():
        if not name.startswith(HISTORY_PREFIXES) or type(row.get('size_bytes')) is not int:
            raise ValueError('historical member outside the added record families: '+name)
    counts={prefix:sum(name.startswith(prefix) for name in members) for prefix in HISTORY_PREFIXES}
    total=sum(row['size_bytes'] for row in members.values())
    if (not all(counts.values()) or counts[HISTORY_PREFIXES[2]]!=5
            or doc.get('prefix_member_counts')!=counts or doc.get('uncompressed_bytes')!=total
            or total>HISTORY_MAX_EXPANDED_BYTES):
        raise ValueError('historical expanded inventory/size differs')
    required=doc.get('required_records',{})
    if (not isinstance(required,dict) or not HISTORY_REQUIRED_RESULT_SHAS.issubset(set(required.values()))
            or any(members.get(name,{}).get('sha256')!=digest for name,digest in required.items())):
        raise ValueError('historical all12/policy result anchors differ')
    with zipfile.ZipFile(package/HISTORY_ARCHIVE,'r') as archive:
        infos=archive.infolist()
        if (len(infos)!=len(members) or len({i.filename for i in infos})!=len(infos)
                or {i.filename for i in infos}!=set(members)):
            raise ValueError('historical archive has missing, duplicate or additional members')
        for info in infos:
            guard();name=info.filename;p=PurePosixPath(name)
            mode=(info.external_attr>>16)&0xffff;kind=stat.S_IFMT(mode)
            if (p.is_absolute() or '..' in p.parts or str(p)!=name or '\\' in name
                    or info.is_dir() or stat.S_ISLNK(mode) or kind not in (0,stat.S_IFREG)
                    or info.flag_bits&1 or info.compress_type!=zipfile.ZIP_DEFLATED
                    or info.file_size!=members[name]['size_bytes']):
                raise ValueError('unsafe or inconsistent historical member: '+name)
        if sum(i.file_size for i in infos)!=total:
            raise ValueError('historical archive expanded header total differs')
        actual_total=0
        for info in sorted(infos,key=lambda i:i.filename):
            name=info.filename;target=None if destination is None else destination/name
            if target is not None:
                if target.exists() or target.is_symlink():
                    raise ValueError('historical recovery target already exists: '+str(target))
                for parent in target.parents:
                    if parent.is_symlink():raise ValueError('historical recovery parent is a symlink')
                    if parent==destination:break
                target.parent.mkdir(parents=True,exist_ok=True)
            output=None if target is None else target.open('xb')
            h,count=hashlib.sha256(),0
            try:
                with archive.open(info,'r') as source:
                    while True:
                        guard();chunk=source.read(1<<20)
                        if not chunk:break
                        count+=len(chunk);actual_total+=len(chunk)
                        if count>members[name]['size_bytes'] or actual_total>HISTORY_MAX_EXPANDED_BYTES:
                            raise ValueError('historical archive exceeds frozen expanded bounds')
                        h.update(chunk)
                        if output is not None:output.write(chunk)
            finally:
                if output is not None:output.close()
            if count!=members[name]['size_bytes'] or h.hexdigest()!=members[name]['sha256']:
                raise ValueError('historical member bytes differ: '+name)
            if target is not None and sha_file(target)!=members[name]['sha256']:
                raise ValueError('recovered historical file differs: '+name)
        if actual_total!=total:raise ValueError('historical expanded byte total differs')
    if verify_links:
        node=json.loads((package/'node_artifacts.json').read_bytes())
        for row in node['artifacts']:
            for field in ('packaged_report','packaged_source_index'):
                if field not in row:continue
                name=row[field]
                if name in members:
                    wanted=dict(kind='zip_member',archive=HISTORY_ARCHIVE,member=name)
                    if row.get(field+'_location')!=wanted:
                        raise ValueError('retained native artifact has an incorrect archive locator: '+name)
                elif name not in package_entries:
                    raise ValueError('retained native artifact refers to a missing packaged record: '+name)
    return dict(archive=archive_identity,
                member_manifest=dict(path=HISTORY_MANIFEST,sha256=hashlib.sha256(raw).hexdigest(),size_bytes=len(raw)),
                member_count=len(members),expanded_bytes=total,prefix_member_counts=counts,
                all_member_sizes_and_hashes_verified=True,logical_paths_preserved=True,
                recovered_to=None if destination is None else str(destination),scientific_arrays_loaded=False)


def verify_complete_input_profile(root, entries):
    """Resolve frozen exported-state references using stdlib JSON only."""
    for relative, expected in DATA_PINS.items():
        if relative not in entries or entries[relative]['sha256'] != expected:
            raise ValueError('required input pin missing or changed: ' + relative)
    exported = []
    for mode in ('qs', 'rpp'):
        base = 'results/qs_rpp_public_v47/' + mode + '/'
        metadata = json.loads((root / (base + 'public_strategy.json')).read_bytes())
        name = base + 'public_strategy.npz'
        if name not in entries or entries[name]['sha256'] != metadata['export_sha256']:
            raise ValueError('exported public strategy state missing or changed: ' + name)
        exported.append(name)
    hdmm = []
    designs = [(path, json.loads(path.read_bytes())) for path in
               sorted((root / 'results').glob('hdmm_common*_v89/public_design.json'))]
    for epsilon in (.1, .25, .5, 1., 2.):
        for name in ('gaussian', 'laplace'):
            matches = []
            for path, design in designs:
                for row in design['candidates']:
                    if row.get('epsilon') == epsilon and row.get('time_state_file') == name + '_public_time.npz':
                        matches.append((path.parent / row['time_state_file'], row['time_state_sha256']))
                        break
            if len(matches) != 1:
                raise ValueError('need exactly one frozen HDMM state for ' + repr((epsilon, name)))
            path, expected = matches[0]
            relative = path.relative_to(root).as_posix()
            if relative not in entries or entries[relative]['sha256'] != expected:
                raise ValueError('HDMM exported state missing or changed: ' + relative)
            hdmm.append(dict(epsilon=epsilon, mechanism=name, path=relative, sha256=expected))
    bf_preparation = verify_bf_preparation_profile(root, entries)
    return dict(fixed_data_pins=DATA_PINS, hdmm_states=hdmm, exported_strategy_states=exported,
                bf_preparation=bf_preparation,
                state_arrays_loaded=False, strategy_refitting=False)


def verify_bf_preparation_profile(root, entries):
    """Resolve all 24 immutable bundles through the pinned 144-plan record."""
    if entries.get(BF_MEASUREMENTS_PATH, {}).get('sha256') != BF_MEASUREMENTS_SHA:
        raise ValueError('BF preparation requires the original 144-plan record')
    rows = json.loads((root / BF_MEASUREMENTS_PATH).read_bytes())['rows']
    suffixes = ([f'Generic_b{b}' for b in (1,8,32,128)]
                + [f'BF_cache{c}_b{b}' for c in (0,1) for b in (1,8,32,128)])
    expected = {mid+'__'+suffix for mid in BF_LAYOUT_IDS for suffix in suffixes}
    if len(rows) != 144 or {r['physical_plan_id'] for r in rows} != expected:
        raise ValueError('BF preparation historical plan inventory differs')
    if BF_ARCHIVE_MANIFEST_PATH not in entries or BF_ARCHIVE_PATH not in entries:
        raise ValueError('BF preparation requires its original-bundle archive and member manifest')
    archive_manifest = json.loads((root / BF_ARCHIVE_MANIFEST_PATH).read_bytes())
    if (archive_manifest.get('schema_version') != 1
            or archive_manifest.get('source_measurements_sha256') != BF_MEASUREMENTS_SHA
            or archive_manifest.get('archive') != dict(path=BF_ARCHIVE_PATH,
                sha256=entries[BF_ARCHIVE_PATH]['sha256'], size_bytes=entries[BF_ARCHIVE_PATH]['size_bytes'])):
        raise ValueError('BF original-bundle archive identity differs')
    members = archive_manifest['members']
    if not isinstance(members, dict) or len(members) != 24:
        raise ValueError('BF original-bundle manifest must contain exactly 24 members')
    bundles = []
    for mid in BF_LAYOUT_IDS:
        for backend in ('BF','Generic'):
            pins = {r['input_bundle_sha256'] for r in rows
                    if r['measurement_id'] == mid and r['backend'] == backend}
            if len(pins) != 1:
                raise ValueError('BF preparation bundle pin is ambiguous: '+mid+'/'+backend)
            expected_sha = pins.pop()
            relative = 'results/physical_plan_v175/bundles/'+mid+'/'+backend+'_public_zero.npz'
            member = members.get(relative, {})
            size = member.get('size_bytes')
            if (member.get('sha256') != expected_sha or type(size) is not int
                    or size <= 0 or size > BF_MAX_EXPANDED_BYTES):
                raise ValueError('BF preparation original bundle missing or changed: '+relative)
            bundles.append(dict(path=relative, sha256=expected_sha, size_bytes=size,
                                measurement_id=mid, backend=backend))
    total = sum(row['size_bytes'] for row in bundles)
    if (set(members) != {row['path'] for row in bundles} or total > BF_MAX_EXPANDED_BYTES
            or archive_manifest.get('uncompressed_bytes') != total):
        raise ValueError('BF original-bundle member inventory/expanded bytes differ')
    profile = dict(measurements_path=BF_MEASUREMENTS_PATH, measurements_sha256=BF_MEASUREMENTS_SHA,
                layout_count=12, original_bundle_count=24, original_bundles=bundles,
                original_bundle_archive=archive_manifest['archive'],
                expanded_bundle_bytes=total,
                prepared_state_copies_required=False, arrays_loaded=False)
    profile['member_verification'] = verify_bf_bundle_archive(root, profile)
    return profile


def verify_bf_bundle_archive(root, profile, destination=None):
    """Stream exact original members; optionally restore them in a fresh runtime tree."""
    expected = {row['path']: row for row in profile['original_bundles']}
    if len(expected) != 24:
        raise ValueError('BF archive must bind 24 unique original members')
    archive_path = root / BF_ARCHIVE_PATH
    if archive_path.is_symlink() or sha_file(archive_path) != profile['original_bundle_archive']['sha256']:
        raise ValueError('BF bundle archive changed before streaming')
    records, total = [], 0
    with zipfile.ZipFile(archive_path, 'r') as archive:
        infos = archive.infolist()
        if len(infos) != 24 or len({i.filename for i in infos}) != 24:
            raise ValueError('BF archive duplicate or incorrect member count')
        if {i.filename for i in infos} != set(expected):
            raise ValueError('BF archive missing or additional member')
        for info in infos:
            guard()
            name = info.filename
            p = PurePosixPath(name)
            mode = (info.external_attr >> 16) & 0xffff
            kind = stat.S_IFMT(mode)
            if (p.is_absolute() or '..' in p.parts or str(p) != name or '\\' in name
                    or info.is_dir() or stat.S_ISLNK(mode) or kind not in (0, stat.S_IFREG)
                    or info.flag_bits & 1 or info.compress_type != zipfile.ZIP_DEFLATED
                    or info.file_size != expected[name]['size_bytes']):
                raise ValueError('BF archive unsafe or inconsistent member: '+name)
        if sum(i.file_size for i in infos) > BF_MAX_EXPANDED_BYTES:
            raise ValueError('BF archive exceeds the 40 MiB expanded input bound')
        for info in sorted(infos, key=lambda i: i.filename):
            name = info.filename
            target = None if destination is None else destination / name
            if target is not None:
                if target.exists() or target.is_symlink():
                    raise ValueError('BF extraction destination already exists: '+str(target))
                for parent in target.parents:
                    if parent.is_symlink():
                        raise ValueError('BF extraction parent is a symlink: '+str(parent))
                    if parent == destination:
                        break
                target.parent.mkdir(parents=True, exist_ok=True)
            output = None if target is None else target.open('xb')
            h, count = hashlib.sha256(), 0
            try:
                with archive.open(info, 'r') as source:
                    while True:
                        guard()
                        chunk = source.read(1 << 20)
                        if not chunk:
                            break
                        count += len(chunk)
                        total += len(chunk)
                        if count > expected[name]['size_bytes'] or total > BF_MAX_EXPANDED_BYTES:
                            raise ValueError('BF archive inflated beyond frozen member sizes')
                        h.update(chunk)
                        if output is not None:
                            output.write(chunk)
            finally:
                if output is not None:
                    output.close()
            if count != expected[name]['size_bytes'] or h.hexdigest() != expected[name]['sha256']:
                raise ValueError('BF original archive member differs: '+name)
            if target is not None and sha_file(target) != expected[name]['sha256']:
                raise ValueError('BF extracted input differs: '+name)
            records.append(dict(path=name, size_bytes=count, sha256=h.hexdigest(), extracted=target is not None))
    if total != profile['expanded_bundle_bytes']:
        raise ValueError('BF expanded archive total differs')
    return dict(members=records, member_count=24, expanded_bytes=total,
                exact_inventory=True, numerical_arrays_loaded=False)


def copy_auxiliaries(experiment, source, derived_dir):
    records = []
    for name, expected in AUXILIARIES.get(experiment, {}).items():
        original = source.with_name(name)
        if original.is_symlink() or not original.is_file() or sha_file(original) != expected:
            raise ValueError('auxiliary source missing or changed: ' + name)
        copied = derived_dir / name
        write_new(copied, original.read_bytes())
        if sha_file(copied) != expected:
            raise RuntimeError('auxiliary copy differs: ' + name)
        records.append(dict(original=str(original), copied=str(copied), sha256=expected,
                            source_changed=False))
    return records


def copied_runtime_inputs(root, out, entries, paths):
    """Preserve native path confinement in a fresh, physically separate input tree."""
    runtime = out / 'runtime_inputs'
    runtime.mkdir()
    records = []
    for relative in paths:
        guard()
        if relative not in entries:
            raise ValueError('runtime input absent from manifest: ' + relative)
        source, target = root / relative, runtime / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with source.open('rb') as src, target.open('xb') as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        expected = entries[relative]['sha256']
        if sha_file(target) != expected:
            raise RuntimeError('runtime input copy differs: ' + relative)
        records.append(dict(path=relative, sha256=expected, size_bytes=target.stat().st_size))
    return runtime, records


def derive_driver(source_bytes, experiment, deadline):
    expected = DRIVERS[experiment][1]
    original_sha = hashlib.sha256(source_bytes).hexdigest()
    if original_sha != expected:
        raise ValueError('driver differs from the published original SHA-256')
    constant = DEADLINE_NAMES.get(experiment, 'DEADLINE')
    pattern = re.compile(rb'(?m)^' + constant.encode('ascii') + rb'[ \t]*=[ \t]*(1795847389\.9161437)([ \t]*(?:#[^\r\n]*)?)(\r?\n|$)')
    matches = list(pattern.finditer(source_bytes))
    if len(matches) != 1:
        raise ValueError('original must have one matching historical ' + constant + ' assignment')
    match = matches[0]
    old = match.group(1)
    new = repr(deadline).encode('ascii')
    begin, end = match.span(1)
    derived = source_bytes[:begin] + new + source_bytes[end:]
    # This byte-slice construction makes the single changed span explicit.
    if derived[:begin] != source_bytes[:begin] or derived[begin + len(new):] != source_bytes[end:]:
        raise AssertionError('unexpected source modification outside deadline literal')
    ast.parse(derived, filename=DRIVERS[experiment][0])
    diff = ''.join(difflib.unified_diff(source_bytes.decode('utf-8').splitlines(True),
                                      derived.decode('utf-8').splitlines(True),
                                      fromfile='original/' + DRIVERS[experiment][0],
                                      tofile='derived/' + DRIVERS[experiment][0], n=3))
    removed = [line for line in diff.splitlines() if line.startswith('-') and not line.startswith('---')]
    added = [line for line in diff.splitlines() if line.startswith('+') and not line.startswith('+++')]
    if len(removed) != 1 or len(added) != 1:
        raise AssertionError('derived driver must have exactly one changed source line')
    info = dict(original_sha256=original_sha, derived_sha256=hashlib.sha256(derived).hexdigest(),
                original_bytes=len(source_bytes), derived_bytes=len(derived),
                changed_line=source_bytes[:begin].count(b'\n') + 1,
                original_literal=old.decode('ascii'), derived_literal=new.decode('ascii'),
                changed_byte_span_in_original=[begin, end], changed_source_lines=1,
                deadline_constant=constant,
                only_change='numeric literal of the top-level ' + constant + ' assignment')
    return derived, diff.encode('utf-8'), info


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('experiment', choices=[*PACKAGE_COMMANDS, *sorted(DRIVERS)])
    parser.add_argument('--driver', type=Path, help='unchanged published driver; scientific commands only')
    parser.add_argument('--root', type=Path, required=True, help='complete packaged input tree')
    parser.add_argument('--package-root', type=Path, help='check/extract-history: complete delivered package')
    parser.add_argument('--manifest', type=Path, help='default: ROOT/input_manifest.json')
    parser.add_argument('--out', type=Path, required=True, help='fresh wrapper run directory; must not exist')
    parser.add_argument('--mode', choices=['core', 'qs', 'rpp'], help='E2 only')
    parser.add_argument('--case', choices=['TaxiIdentity', 'TaxiGroup', 'Zipf4096'], help='E3/E4 only')
    parser.add_argument('--scope', choices=['hdmm_laplace', 'all12'], help='BF preparation only; required')
    parser.add_argument('--cpu', type=int, help='E2 required; other modes default to maximum allowed CPU')
    parser.add_argument('--hours', type=float, default=2., help='hard budget, default 2h, maximum 12h')
    parser.add_argument('--reason', default='', help='required for an explicit budget above 2h')
    args = parser.parse_args()
    if not math.isfinite(args.hours) or not 0 < args.hours <= 12 or int(args.hours * 3600) < 1:
        parser.error('--hours must provide at least one second and at most twelve hours')
    if args.hours > 2 and not args.reason.strip():
        parser.error('an explicit --reason is required for a budget above the 2h default')
    if args.experiment in PACKAGE_COMMANDS:
        if args.package_root is None or args.driver is not None or args.mode is not None or args.case is not None:
            parser.error('check/extract-history require --package-root and take no --driver, --mode, or --case')
    elif args.driver is None or args.package_root is not None:
        parser.error('experiment runs require --driver and do not take --package-root')
    if args.experiment == 'e2' and (args.mode is None or args.cpu is None or args.case is not None):
        parser.error('E2 requires --mode and --cpu, and does not take --case')
    if args.experiment in ('e3', 'e4') and (args.case is None or args.mode is not None):
        parser.error('E3/E4 require --case and do not take --mode')
    if args.experiment in ('scaled', 'covariance') and (args.case is not None or args.mode is not None):
        parser.error('scaled/covariance take no --case or --mode')
    if args.experiment == 'bf-preparation':
        if args.scope is None or args.case is not None or args.mode is not None:
            parser.error('bf-preparation requires --scope and takes no --case or --mode')
    elif args.scope is not None:
        parser.error('--scope is only valid for bf-preparation')
    return args


def main():
    global _child, _spawning, _wall_deadline, _monotonic_deadline
    args = arguments()
    if not sys.platform.startswith('linux') or sys.version_info[:2] != (3, 12):
        raise RuntimeError('published reproduction environment requires Linux Python 3.12.x')
    start_wall, start_mono = time.time(), time.monotonic()
    seconds = int(args.hours * 3600)
    _wall_deadline, _monotonic_deadline = start_wall + seconds, start_mono + seconds
    for signum in (signal.SIGALRM, signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, interrupted)
    signal.setitimer(signal.ITIMER_REAL, max(.001, _monotonic_deadline - time.monotonic()))
    root = args.root.resolve(strict=True)
    source = args.driver.resolve(strict=True) if args.driver else None
    package = args.package_root.resolve(strict=True) if args.package_root else None
    manifest = (args.manifest or root / 'input_manifest.json').resolve(strict=True)
    out = args.out.resolve()
    if not root.is_dir() or (source is not None and not source.is_file()) or not manifest.is_file():
        raise ValueError('root, driver, or manifest has the wrong type')
    if out == root or root in out.parents:
        raise ValueError('run output must be outside the packaged input tree')
    if package is not None and (not package.is_dir() or out == package or package in out.parents):
        raise ValueError('check output must be outside the delivered package')
    for parent in out.parents:
        if (parent / 'run_manifest.json').is_file() or (parent / 'protocol.json').is_file():
            raise ValueError('refusing to create a new run inside an existing run')
    out.mkdir(parents=True, exist_ok=False)
    allowed = os.sched_getaffinity(0)
    cpu = max(allowed) if args.cpu is None else args.cpu
    request = dict(experiment=args.experiment, mode=args.mode, case=args.case, scope=args.scope,
                   root=str(root), source=str(source) if source else None, output=str(out),
                   package_root=str(package) if package else None,
                   start_epoch=start_wall, deadline_epoch=_wall_deadline,
                   budget_seconds=seconds, budget_reason=args.reason.strip(), cpu=cpu,
                   historical_deadline_epoch=HISTORICAL_DEADLINE,
                   historical_window_extended=False, automatic_retries=0)
    write_json_new(out / 'request.json', request)
    command = None
    launched = False
    exit_code = None
    native_out = None
    final_status, error = 'PRECHECK_FAILED', None
    try:
        if cpu not in allowed:
            raise ValueError('requested CPU is outside current affinity')
        os.sched_setaffinity(0, {cpu})
        versions = {} if args.experiment in PACKAGE_COMMANDS else {
            name: importlib.metadata.version(name) for name in DEPENDENCIES}
        if args.experiment not in PACKAGE_COMMANDS and versions != DEPENDENCIES:
            raise RuntimeError('dependency versions differ from requirements.txt: ' + repr(versions))
        guard()
        input_record, entries = verify_inputs(root, manifest, args.experiment)
        if args.experiment in PACKAGE_COMMANDS:
            package_record = verify_package(package, root)
            input_profile = verify_complete_input_profile(root, entries)
            write_json_new(out / 'check_report.json', dict(status='COMPLETE',
                           input_manifest=input_record, package=package_record,
                           required_input_profile=input_profile,
                           scientific_experiments_executed=False))
            recovery=None
            if args.experiment=='extract-history':
                history=package_record['historical_records']
                expected={HISTORY_ARCHIVE:history['archive'],HISTORY_MANIFEST:history['member_manifest']}
                destination=out/'history';destination.mkdir()
                recovery=verify_historical_archive(package,expected,destination,verify_links=False)
                write_json_new(out/'historical_extraction.json',dict(status='COMPLETE',**recovery,
                               package_integrity_verified_before_recovery=True,scientific_experiments_executed=False))
            write_json_new(out / 'run_manifest.json', dict(request=request,
                           input_manifest=input_record, package=package_record,
                           command=None, wrapper_sha256=sha_file(Path(__file__).resolve()),
                           python_executable=sys.executable, python_version=sys.version,
                           historical_sources_changed=False,historical_recovery=recovery))
            final_status = 'COMPLETE'
            print(json.dumps({'status': final_status, 'run': str(out),
                              'scientific_experiments_executed': False}, sort_keys=True), flush=True)
            return 0
        source_bytes = source.read_bytes()
        derived, diff, derivation = derive_driver(source_bytes, args.experiment, _wall_deadline)
        derived_dir = out / 'derived'
        derived_dir.mkdir()
        derived_path = derived_dir / DRIVERS[args.experiment][0]
        write_new(derived_path, derived)
        auxiliary_records = copy_auxiliaries(args.experiment, source, derived_dir)
        write_new(out / 'deadline.patch', diff)
        native_out = out / 'experiment'
        runtime_root, runtime_copies = root, []
        if args.experiment == 'scaled':
            runtime_root, runtime_copies = copied_runtime_inputs(root, out, entries, SCALED_RUNTIME_PATHS)
            native_out = runtime_root / 'results' / 'scaled_reproduction'
        elif args.experiment == 'bf-preparation':
            profile = verify_bf_preparation_profile(root, entries)
            paths = (*BF_RUNTIME_SOURCES, BF_MEASUREMENTS_PATH)
            runtime_root, runtime_copies = copied_runtime_inputs(root, out, entries, paths)
            extracted = verify_bf_bundle_archive(root, profile, runtime_root)
            runtime_copies.extend(extracted['members'])
            native_out = runtime_root / 'results' / 'bf_preparation_reproduction'
        command = [sys.executable, '-B', str(derived_path)]
        if args.experiment == 'covariance':
            command += ['--prior', str(root / 'results/taxi_core_e05_v78/public_prior.npz'),
                        '--out', str(native_out / 'result.json')]
        elif args.experiment == 'bf-preparation':
            command += ['--root', str(runtime_root), '--cpu', str(cpu),
                        'run', '--scope', args.scope, '--out', str(native_out)]
        else:
            command += ['--root', str(runtime_root), '--out', str(native_out)]
        if args.experiment == 'e2':
            command += ['--mode', args.mode, '--cpu', str(cpu)]
        elif args.experiment in ('e3', 'e4'):
            command += ['--case', args.case]
        elif args.experiment == 'scaled':
            command += ['--cpu', str(cpu)]
        env = os.environ.copy()
        overrides = {name: '1' for name in THREAD_VARIABLES}
        overrides.update(PYTHONDONTWRITEBYTECODE='1', CUDA_VISIBLE_DEVICES='')
        env.update(overrides)
        run_manifest = dict(request=request, input_manifest=input_record, derivation=derivation,
                            command=command, cwd=str(out), environment_overrides=overrides,
                            python_executable=sys.executable, python_version=sys.version,
                            dependency_versions=versions, host=os.uname().nodename,
                            inherited_worker_affinity=[cpu], uses_gpu=False,
                            derived_driver=str(derived_path), native_output=str(native_out),
                            expected_native_status=RESULT_STATUSES.get(args.experiment, 'COMPLETE'),
                            auxiliary_sources=auxiliary_records, runtime_root=str(runtime_root),
                            copied_runtime_inputs=runtime_copies,
                            wrapper_sha256=sha_file(Path(__file__).resolve()),
                            internal_driver_time_limits='unchanged: E2 5400 s; E3 node 7200 s and maximum covariance cell 5400 s; E4 supervisor 3600 s, node 3500 s; scaled 2400 s; public covariance 120 s; BF preparation 570 s and 45 s per worker; all shorter cell caps retained')
        write_json_new(out / 'run_manifest.json', run_manifest)
        guard()
        with (out / 'stdout.log').open('xb') as stdout, (out / 'stderr.log').open('xb') as stderr:
            _spawning = True
            try:
                _child = subprocess.Popen(command, cwd=out, env=env, stdout=stdout, stderr=stderr,
                                          start_new_session=True)
                launched = True
            finally:
                _spawning = False
            if _pending_signal is not None:
                interrupted(_pending_signal, None)
            while True:
                guard()
                remaining = min(_wall_deadline - time.time(), _monotonic_deadline - time.monotonic())
                try:
                    exit_code = _child.wait(timeout=max(.001, min(1., remaining)))
                    break
                except subprocess.TimeoutExpired:
                    continue
        if sha_file(source) != derivation['original_sha256']:
            raise RuntimeError('original published driver changed during the run')
        if sha_file(derived_path) != derivation['derived_sha256']:
            raise RuntimeError('derived driver changed during the run')
        for row in auxiliary_records:
            if sha_file(row['original']) != row['sha256'] or sha_file(row['copied']) != row['sha256']:
                raise RuntimeError('auxiliary source changed during the run')
        result_path = native_out / 'result.json'
        if exit_code == 0 and result_path.is_file():
            native_result = json.loads(result_path.read_bytes())
            expected_status = RESULT_STATUSES.get(args.experiment, 'COMPLETE')
            final_status = 'COMPLETE' if native_result.get('status') == expected_status else 'NATIVE_RESULT_NOT_COMPLETE'
        else:
            final_status = 'NATIVE_FAILED'
    except BudgetExpired as exc:
        final_status, error = 'TIME_LIMIT', str(exc)
    except InterruptedError as exc:
        final_status, error = 'INTERRUPTED', str(exc)
    except Exception as exc:
        final_status = 'WRAPPER_FAILED' if launched else 'PRECHECK_FAILED'
        error = type(exc).__name__ + ': ' + str(exc)
        write_new(out / 'wrapper_error.txt', traceback.format_exc().encode('utf-8'))
    finally:
        stop_child()
        signal.setitimer(signal.ITIMER_REAL, 0.)
        if _child is not None:
            try:
                exit_code = _child.wait(timeout=5.)
            except subprocess.TimeoutExpired:
                # SIGKILL was already issued; no extension or retry is started.
                exit_code = None
        result = dict(status=final_status, error=error, command=command,
                      launched=launched, child_exit_code=exit_code,
                      start_epoch=start_wall, deadline_epoch=_wall_deadline,
                      finish_epoch=time.time(), elapsed_seconds=time.monotonic() - start_mono,
                      budget_seconds=seconds, automatic_retries=0,
                      experiment=args.experiment,
                      native_output=str(native_out) if native_out else None,
                      historical_window_extended=False,
                      cleanup_note='at the deadline the child process group is killed; final log/reap time is not additional experiment time')
        write_json_new(out / 'run_result.json', result)
    print(json.dumps({'status': final_status, 'run': str(out), 'child_exit_code': exit_code}, sort_keys=True), flush=True)
    return 0 if final_status == 'COMPLETE' else 2


if __name__ == '__main__':
    raise SystemExit(main())
