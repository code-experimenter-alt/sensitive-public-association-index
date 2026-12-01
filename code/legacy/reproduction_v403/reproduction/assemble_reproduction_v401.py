#!/usr/bin/env python3
"""Assemble a fresh native reproduction package; no experiment or PDF is read.

Payload: {"schema_version":1,"reproduction_files":{
  "reproduce.py":{"text":"...","sha256":"..."}, ...}}
The five required names are reproduce.py, README.md, requirements.txt,
PACKAGE_CONTENTS.md and package_spec.json. UTF-8 bytes are preserved exactly.
Use --payload FILE or --payload - for stdin. All native source locations below
are the explicitly collected project locations; absent inputs fail with an
exact NEEDED_METADATA record. This script neither fetches files from nodes nor
runs the reproduction wrapper. Root runs `reproduce.py check` separately.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import signal
import socket
import sys
import time


DEFAULT_ROOT = Path('/home/fuyue_spark2/association_vldb_20261127')
MAX_BYTES = 104857600
RECEIPT_RESERVE = 65536
REPRO_NAMES = {'reproduce.py', 'README.md', 'requirements.txt', 'PACKAGE_CONTENTS.md', 'package_spec.json'}
E3_CASES = ('TaxiIdentity', 'TaxiGroup', 'Zipf4096')
E3_RESULT_PINS = {
    'TaxiIdentity': '6f21a2417959ac534efbce03be33ca3bd074172ce8c419c48f24340ed212a4e2',
    'TaxiGroup': '76b1e61dd5721e19bc5ea7be3f373af1aa8b6e737ed08fab5768d08bac5d3f10',
    'Zipf4096': 'f9cbbeb0601748601c8803cf8c9671501a4e736dac9b658e6081d600c2eaa043',
}
SUMMARY_PINS = {
    'taxi_coverage_policy_v402.py': '6228e69c8a65699022ca0fb8fd0793cc731e3dc26e0c7c41987e7ea3d6e885cd',
    'taxi_fresh_gate_v402.py': '3b197249179c98ce1954dfdeedb59ed7bf26a23628d201d60aa090710e80e312',
    'taxi_design_accuracy_join_v402.py': '3ad364cc0327278c34e0090364e80fbb07994ba76d11d6f91e4e9164f5c02b62',
    'gowalla_coverage_summary_v402.py': 'bbc965ad04c2ddf7387e32a53ce733f6944333bcd5557b684e0a83eb8017346a',
    'gowalla_runs_manifest_v402.json': 'ec4c0a9a1dc85d3e1185ab3e71034e7c8ac6b7587931e486119875b2f1f3cf80',
}
RAW_MANIFEST_PINS = {
    'E3/TaxiIdentity/RAW_OUTPUT_HASHES.json': 'e1da42f34d338ba769d9841ddafb7a19874995391083b2d312aadb366b89cb9a',
    'E3/TaxiGroup/RAW_OUTPUT_HASHES.json': '28b8b8e9075a4806ce215bdcd63227bf0037bb82c1c0e08452047db5ea618b05',
    'E3/Zipf4096/RAW_OUTPUT_HASHES.json': 'b77445ea50008e48a7fbc7807dd7748b27d83872027e1be5623352486d670432',
    'E4_structured/raw_output_sha_manifest.json': '8a223ead3b82fb552c4db0cdccc212f5929ced515b5a95b4c9750d1725d38db1',
    'E5_scaled_coverage/raw_output_sha_manifest.json': '5afcd917fe61a3f412c62956d1a451cb091269db673a642516b9cc429dff45fb',
}
KNOWN_RESULT_PINS = {
    'E4_structured/result.json': '2c14081b81bbe414cde0cdbd05591fb98edc4176c051c183dfa1aa904544db92',
    'E5_taxi_coverage/result.json': 'be43064f2894a389631cd62df592a08fdf2777b8fa67d7071866bfa9b6e4e7e6',
    'E5_taxi_fresh/result.json': '8ad261755e8592d0d0917466857bcdfefc4dbc731b041c90803cf374e85c43be',
    'E5_taxi_complete/result.json': 'bfcec9914dd47f8d9027402a68fdc6216fd90316baba793b77897e4a3e34b044',
    'E5_gowalla_coverage/result.json': 'd37fe023606fef56fc7b2847d6ed203001bd02e0a1d9f44e87d497cd445a3102',
    'E5_scaled_coverage/result.json': '5d579f976bb0248291e78e3521d3c57143e991e155a4b7cb95e6c03a4060e1b0',
    'public_covariance_discrepancy_v402.json': 'c32602d98de843422a1cc3609bcd8963ef0d9b1b7064c4a8308d3ea7367dbf04',
}
SMALL_SUFFIXES = {'.json', '.csv', '.py', '.md', '.txt', '.log', '.out', '.err', '.stdout', '.stderr'}


class NeededMetadata(ValueError):
    def __init__(self, kind, path, reason):
        self.record = {'kind': kind, 'path': str(path), 'reason': reason}
        super().__init__(reason + ': ' + str(path))


def require(condition, reason, path='', kind='inconsistent_record'):
    if not condition:
        raise NeededMetadata(kind, path, reason)


def good_sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def relative(name):
    require(isinstance(name, str) and bool(name), 'empty/non-string relative path', name)
    path = PurePosixPath(name)
    require(not path.is_absolute() and '..' not in path.parts and '\\' not in name
            and str(path) == name and name != '.', 'noncanonical relative path', name)
    return path


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + '\n').encode('ascii')


def digest_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


class Assembly:
    def __init__(self, root, revision, out, payload):
        self.root, self.revision, self.out = root, revision, out
        self.payload = payload
        self.files = {}
        self.artifacts = {}
        self.source_cache = {}
        self.host = socket.gethostname()
        self.started = time.time()
        require(payload.get('schema_version') == 1, 'unsupported payload schema')
        documents = payload.get('reproduction_files', {})
        require(set(documents) == REPRO_NAMES, 'payload must provide exactly the five reproduction files')
        for name, item in documents.items():
            require(isinstance(item.get('text'), str) and good_sha(item.get('sha256')),
                    'payload requires UTF-8 text and its SHA-256', name)
            raw = item['text'].encode('utf-8')
            require(digest_bytes(raw) == item['sha256'], 'payload text SHA mismatch', name)
            self.add_blob('reproduction/' + name, raw)
        self.spec = json.loads(documents['package_spec.json']['text'])
        require(self.spec['schema_version'] == 1
                and self.spec['maximum_extracted_bytes'] == MAX_BYTES
                and set(self.spec['wrapper_commands']) == {'check', 'e2', 'e3', 'e4', 'scaled', 'covariance'},
                'package specification differs from reviewed command/size contract')
        tree = ast.parse(documents['reproduce.py']['text'], filename='reproduce.py')
        literals = {}
        wanted = {'DRIVERS', 'SOURCE_PINS', 'SCALED_SOURCE_PINS', 'DATA_PINS', 'AUXILIARIES', 'DEPENDENCIES'}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in wanted:
                    literals[node.targets[0].id] = ast.literal_eval(node.value)
        require(set(literals) == wanted, 'wrapper fixed inventories could not be read statically')
        require(self.spec['execution_source_pins'] == (literals['SOURCE_PINS'] | literals['SCALED_SOURCE_PINS'])
                and self.spec['fixed_input_pins'] == literals['DATA_PINS']
                and self.spec['auxiliary_pins'] == literals['AUXILIARIES']
                and self.spec['dependencies'] == literals['DEPENDENCIES'], 'wrapper/spec input pins differ')
        for command, (name, digest) in literals['DRIVERS'].items():
            require(self.spec['driver_pins'][command]['filename'] == name
                    and self.spec['driver_pins'][command]['sha256'] == digest, 'wrapper/spec driver pins differ', command)

    def checked_path(self, path):
        path = Path(path)
        require(path.is_absolute() and '..' not in path.parts, 'native source must be an absolute canonical path', path)
        require(path == self.root or self.root in path.parents, 'source outside the explicitly authorized native project', path)
        for parent in (path, *path.parents):
            require(not parent.is_symlink(), 'source symlinks are not accepted', parent)
            if parent == self.root:
                break
        require(path.suffix.lower() != '.pdf', 'PDF access is outside this packaging task', path)
        require(path.is_file(), 'required native file absent', path, 'missing_file')
        return path

    def record(self, path, expected=None):
        path = self.checked_path(path)
        key = str(path)
        if key not in self.source_cache:
            h = hashlib.sha256()
            with path.open('rb') as stream:
                for block in iter(lambda: stream.read(1 << 20), b''):
                    h.update(block)
            self.source_cache[key] = {'sha256': h.hexdigest(), 'size_bytes': path.stat().st_size}
        row = self.source_cache[key]
        if expected is not None:
            require(good_sha(expected) and row['sha256'] == expected, 'native source SHA mismatch', path)
        return row

    def read_json(self, path, expected=None):
        row = self.record(path, expected)
        raw = Path(path).read_bytes()
        require(digest_bytes(raw) == row['sha256'], 'JSON changed during preflight', path)
        return json.loads(raw)

    def add_blob(self, destination, raw):
        relative(destination)
        row = {'sha256': digest_bytes(raw), 'size_bytes': len(raw), 'blob': raw}
        self.add(destination, row)

    def add_file(self, source, destination, expected=None):
        relative(destination)
        row = dict(self.record(source, expected), source=str(source))
        self.add(destination, row)
        return row

    def add(self, destination, row):
        require(destination not in {'PACKAGE_MANIFEST.json', 'DELIVERY_RECEIPT.json'},
                'reserved generated filename', destination)
        if destination in self.files:
            old = self.files[destination]
            require((old['sha256'], old['size_bytes']) == (row['sha256'], row['size_bytes']),
                    'two different originals mapped to one package file', destination)
        else:
            self.files[destination] = row

    def regeneration(self, command=None, case=None, mode=None):
        if command is None:
            return {'mode': 'historical_record_only',
                    'reason': 'no standalone future replay is implemented for this historical reanalysis'}
        driver = self.spec['driver_pins'][command]['filename']
        argv = ['python3.12', 'reproduction/reproduce.py', command, '--driver', 'drivers/' + driver,
                '--root', 'inputs', '--out', '/replace/with/a/fresh/run', '--cpu', '0']
        if case:
            argv += ['--case', case]
        if mode:
            argv += ['--mode', mode]
        return {'mode': 'supported_wrapper_command', 'argv_template': argv,
                'replace_cpu_and_fresh_output_for_local_machine': True,
                'comparison': 'use declared input fingerprints and numerical tolerances; timing and NPZ bytes need not match across machines'}

    def artifact(self, *, experiment, run_id, case, role, host, path, size, digest, driver,
                 protocol_digest, packaged_report, regeneration, index_file=None):
        native = PurePosixPath(path)
        require(native.is_absolute() and '..' not in native.parts and str(native) == path,
                'retained artifact requires a real canonical absolute path', path)
        require(isinstance(host, str) and bool(host) and type(size) is int and size >= 0
                and good_sha(digest) and good_sha(driver) and good_sha(protocol_digest),
                'incomplete artifact host/size/hash/provenance', path)
        relative(packaged_report)
        row = {'experiment': experiment, 'run_id': run_id, 'case_or_mode': case, 'role': role,
               'host': host, 'absolute_path': path, 'size_bytes': size, 'sha256': digest,
               'original_driver_sha256': driver, 'original_protocol_or_receipt_sha256': protocol_digest,
               'packaged_report': packaged_report, 'regeneration': regeneration,
               'verification_scope': 'native file hashing or collected native hash index; no remote download by this assembler'}
        if index_file:
            relative(index_file)
            row['packaged_source_index'] = index_file
        key = (host, path)
        if key in self.artifacts:
            require(self.artifacts[key] == row, 'conflicting retained-artifact records', path)
        else:
            self.artifacts[key] = row

    def local_tree(self, folder, destination, context):
        require(folder.is_dir() and not folder.is_symlink(), 'required collected result directory absent', folder, 'missing_directory')
        count = 0
        for source in sorted(folder.rglob('*')):
            require(not source.is_symlink(), 'result-tree symlink rejected', source)
            if not source.is_file():
                continue
            name = source.relative_to(folder).as_posix()
            relative(name)
            is_raw = source.suffix in {'.npz', '.npy'} or (source.suffix == '.csv'
                      and (source.name.endswith('_conditional.csv') or source.name == 'public_query_statistics.csv'))
            if is_raw:
                rec = self.record(source)
                self.artifact(**context, role='original_raw_' + source.suffix[1:], host=self.host,
                              path=str(source), size=rec['size_bytes'], digest=rec['sha256'])
            else:
                require(source.suffix in SMALL_SUFFIXES, 'unclassified historical file; explicit handling needed', source, 'classification')
                self.add_file(source, destination + '/' + name)
            count += 1
        require(count > 0, 'empty historical directory', folder)

    def collect_inputs(self):
        for name, digest in sorted(self.spec['execution_source_pins'].items()):
            rel = 'work/repro/src/' + name
            self.add_file(self.root / rel, 'inputs/' + rel, digest)
        for rel, digest in sorted(self.spec['fixed_input_pins'].items()):
            self.add_file(self.root / rel, 'inputs/' + rel, digest)
        for mode in ('qs', 'rpp'):
            rel = 'results/qs_rpp_public_v47/' + mode + '/public_strategy.json'
            doc = self.read_json(self.root / rel, self.spec['fixed_input_pins'][rel])
            state = str(PurePosixPath(rel).with_suffix('.npz'))
            self.add_file(self.root / state, 'inputs/' + state, doc['export_sha256'])
        designs = [(p, self.read_json(p)) for p in sorted((self.root / 'results').glob('hdmm_common*_v89/public_design.json'))]
        require(bool(designs), 'HDMM metadata family absent', self.root / 'results/hdmm_common*_v89/public_design.json', 'missing_file')
        for epsilon in (.1, .25, .5, 1., 2.):
            for mechanism in ('gaussian', 'laplace'):
                matches = []
                for meta_path, doc in designs:
                    for row in doc['candidates']:
                        if row.get('epsilon') == epsilon and row.get('time_state_file') == mechanism + '_public_time.npz':
                            matches.append((meta_path, meta_path.parent / row['time_state_file'], row['time_state_sha256']))
                            break
                require(len(matches) == 1, 'need exactly one frozen HDMM state for ' + repr((epsilon, mechanism)),
                        self.root / 'results', 'input_inventory')
                meta, state, digest = matches[0]
                self.add_file(meta, 'inputs/' + meta.relative_to(self.root).as_posix())
                self.add_file(state, 'inputs/' + state.relative_to(self.root).as_posix(), digest)

    def collect_drivers(self):
        origins = {
            'e2': self.revision / 'src/e2_agm_v401.py',
            'e3': self.revision / 'results/E3/TaxiIdentity/e3_batch_v401.py',
            'e4': self.revision / 'results/E4_structured/sources/e3_structured_control_v402.py',
            'scaled': self.revision / 'results/E5_scaled_coverage/sources/scaled_coverage_v402.py',
            'covariance': self.revision / 'src/public_covariance_discrepancy_v402.py',
        }
        for command, source in origins.items():
            pin = self.spec['driver_pins'][command]
            self.add_file(source, 'drivers/' + pin['filename'], pin['sha256'])
        for name, digest in self.spec['auxiliary_pins']['e4'].items():
            self.add_file(self.revision / 'results/E4_structured/sources' / name, 'drivers/' + name, digest)
        for name, digest in SUMMARY_PINS.items():
            self.add_file(self.revision / 'src' / name, 'historical/e5/scripts/' + name, digest)

    def main_result(self, folder, destination, expected_status, driver, expected_sha=None):
        result = self.read_json(folder / 'result.json', expected_sha)
        require(result['status'] in expected_status, 'required complete result status absent', folder / 'result.json')
        protocol_path = folder / 'protocol.json'
        protocol = self.read_json(protocol_path, result.get('protocol_sha256'))
        if 'driver_sha256' in result:
            require(result['driver_sha256'] == driver, 'result uses another executed driver', folder)
        if 'driver_sha256' in protocol:
            require(protocol['driver_sha256'] == driver, 'protocol uses another executed driver', folder)
        return result, protocol, self.record(protocol_path)['sha256']

    def collect_e2(self):
        driver = self.spec['driver_pins']['e2']['sha256']
        base = self.revision / 'results/E2r2'
        self.add_file(base / 'launch.json', 'historical/e2/launch.json')
        for mode in ('core', 'qs', 'rpp'):
            folder, dest = base / mode, 'historical/e2/' + mode
            result, _, protocol_sha = self.main_result(folder, dest, {'COMPLETE'}, driver)
            expected = 180 if mode == 'core' else 15
            require(len(result['summary']) == expected
                    and len({(r['id'], r['cohort']) for r in result['summary']}) == expected,
                    'E2 complete configuration/cohort rows missing', folder / 'result.json')
            context = dict(experiment='E2', run_id='E2r2/' + mode, case=mode, driver=driver,
                           protocol_digest=protocol_sha, packaged_report=dest + '/result.json',
                           regeneration=self.regeneration('e2', mode=mode))
            self.local_tree(folder, dest, context)
        # Already collected launch logs are retained without requiring any new logs.
        for source in sorted(base.glob('*.log')):
            self.add_file(source, 'historical/e2/' + source.name)

    def collect_e3(self):
        driver = self.spec['driver_pins']['e3']['sha256']
        archive_root = self.revision / 'results/E3_original_archives'
        self.add_file(archive_root / 'COLLECTION_RECEIPT.json', 'historical/e3/COLLECTION_RECEIPT.json')
        for case in E3_CASES:
            folder = self.revision / 'results/E3' / case
            dest = 'historical/e3/' + case
            result, _, protocol_sha = self.main_result(folder, dest, {'COMPLETE'}, driver, E3_RESULT_PINS[case])
            require(len(result['rows']) == 18 and len({r['id'] for r in result['rows']}) == 18,
                    'E3 complete18 cell records required', folder / 'result.json')
            raw_rel = 'E3/' + case + '/RAW_OUTPUT_HASHES.json'
            raw = self.read_json(self.revision / 'results' / raw_rel, RAW_MANIFEST_PINS[raw_rel])
            old_map = raw.get('files', raw)
            original = archive_root / case
            index_path = original / 'original_file_index.json'
            index = self.read_json(index_path)
            require(index['case'] == case and index['result_sha256'] == E3_RESULT_PINS[case],
                    'E3 original-node index does not match the completed case', index_path)
            native_dir = PurePosixPath(index['native_dir'])
            host = index['host']
            require(native_dir.is_absolute() and '..' not in native_dir.parts and bool(host),
                    'E3 original-node location missing', index_path)
            records = {r['relative_path']: r for r in index['files']}
            require(len(records) == len(index['files']), 'duplicate E3 original file index entry', index_path)
            require(records['result.json']['sha256'] == E3_RESULT_PINS[case]
                    and records['protocol.json']['sha256'] == protocol_sha, 'E3 original index protocol/result mismatch', index_path)
            copied = index['packaged_small_files']
            require(len(copied) == len(set(copied)) and set(copied) <= set(records), 'E3 collected-small index mismatch', index_path)
            required_json = {'results/' + r['id'] + '.json' for r in result['rows']}
            require(required_json <= set(copied), 'E3 original cell JSON collection incomplete', original)
            for name, rec in records.items():
                relative(name)
                require(rec['host'] == host and rec['absolute_path'] == str(native_dir / name),
                        'E3 retained location differs from native index', name)
                require(type(rec['size_bytes']) is int and rec['size_bytes'] >= 0 and good_sha(rec['sha256']),
                        'E3 file size/hash missing', name)
                old = old_map.get(name, old_map.get(PurePosixPath(name).name))
                if old is not None:
                    require(old['sha256'] == rec['sha256'] and old['bytes'] == rec['size_bytes'],
                            'E3 old/new native hash indices disagree', name)
                if name in copied:
                    actual = self.add_file(original / name, dest + '/' + name, rec['sha256'])
                    require(actual['size_bytes'] == rec['size_bytes'], 'E3 copied original size mismatch', name)
                else:
                    self.artifact(experiment='E3', run_id=str(native_dir.name), case=case,
                                  role='original_' + (PurePosixPath(name).suffix[1:] or 'file'),
                                  host=host, path=rec['absolute_path'], size=rec['size_bytes'], digest=rec['sha256'],
                                  driver=driver, protocol_digest=protocol_sha, packaged_report=dest + '/result.json',
                                  regeneration=self.regeneration('e3', case=case),
                                  index_file=dest + '/original_file_index.json')
            require({'results/' + r['id'] + '.npz' for r in result['rows']} <= set(records),
                    'E3 raw output index lacks complete18 cells', index_path)
            self.add_file(index_path, dest + '/original_file_index.json')
            context = dict(experiment='E3', run_id=case, case=case, driver=driver,
                           protocol_digest=protocol_sha, packaged_report=dest + '/result.json',
                           regeneration=self.regeneration('e3', case=case))
            self.local_tree(folder, dest, context)

    def remote_manifest(self, group, destination, host, command, case, required_outputs):
        folder = self.revision / 'results' / group
        driver = self.spec['driver_pins'][command]['sha256']
        status = {'COMPLETE'} if command == 'e4' else {'COMPLETE_PUBLIC_SCALED_COVERAGE'}
        result, _, protocol_sha = self.main_result(folder, destination, status, driver,
                                                  KNOWN_RESULT_PINS.get(group + '/result.json'))
        manifest_rel = group + '/raw_output_sha_manifest.json'
        raw = self.read_json(self.revision / 'results' / manifest_rel, RAW_MANIFEST_PINS[manifest_rel])
        for name, rec in raw.items():
            relative(name)
            require(name.endswith('.npz') and good_sha(rec['sha256'])
                    and type(rec['bytes']) is int and rec['bytes'] >= 0,
                    'retained raw manifest entry malformed', name)
            path = rec['retained_native_path']
            require(PurePosixPath(path).is_absolute() and path.endswith('/' + name),
                    'retained native path missing or unrelated to file', name)
            report = destination + '/result.json'
            if name.startswith('workers/'):
                report = destination + '/' + str(PurePosixPath(name).parent / 'report.json')
            self.artifact(experiment='E4' if command == 'e4' else 'E5_scaled', run_id=group, case=case,
                          role='original_public_output_or_preparation_array', host=host, path=path,
                          size=rec['bytes'], digest=rec['sha256'], driver=driver,
                          protocol_digest=protocol_sha, packaged_report=report,
                          regeneration=self.regeneration(command, case=case if command == 'e4' else None),
                          index_file=destination + '/raw_output_sha_manifest.json')
        require(required_outputs(result) <= set(raw), 'complete requested raw output inventory missing', folder)
        context = dict(experiment='E4' if command == 'e4' else 'E5_scaled', run_id=group, case=case,
                       driver=driver, protocol_digest=protocol_sha, packaged_report=destination + '/result.json',
                       regeneration=self.regeneration(command, case=case if command == 'e4' else None))
        self.local_tree(folder, destination, context)
        return result, raw

    def collect_e4_scaled(self):
        def e4_outputs(result):
            require(len(result['rows']) == 18 and len({r['id'] for r in result['rows']}) == 18,
                    'E4 complete18 cell rows required')
            return {'results/' + r['id'] + '.npz' for r in result['rows']}
        e4, raw4 = self.remote_manifest('E4_structured', 'historical/e4/Zipf4096', 'spark-theta', 'e4', 'Zipf4096', e4_outputs)
        require(len(raw4) == 18, 'E4 expected18 raw output files')
        for row in e4['rows']:
            p = self.revision / 'results/E4_structured/results' / (row['id'] + '.json')
            report = self.read_json(p)
            require(report == row, 'E4 collected cell JSON differs from aggregate row', p)
        def scaled_outputs(result):
            require(result['expected_cells'] == result['measured_cells'] == 24,
                    'scaled complete24 family required')
            measured = self.read_json(self.revision / 'results/E5_scaled_coverage/measurements.json')
            require(measured['expected'] == 24 and len(measured['rows']) == 24
                    and len({r['physical_plan_id'] for r in measured['rows']}) == 24, 'scaled24 measurements missing')
            return {'workers/' + r['physical_plan_id'] + '/' + name for r in measured['rows']
                    for name in ('outputs.npz', 'nonzero_outputs.npz')}
        scaled, raw = self.remote_manifest('E5_scaled_coverage', 'historical/scaled', 'spark-fuyue',
                                           'scaled', 'Zipf4096_alpha0.01', scaled_outputs)
        measured = self.read_json(self.revision / 'results/E5_scaled_coverage/measurements.json')
        for row in measured['rows']:
            prefix = 'workers/' + row['physical_plan_id'] + '/'
            for name, field in [('outputs.npz', 'outputs_sha256'), ('nonzero_outputs.npz', 'nonzero_outputs_sha256')]:
                require(raw[prefix + name]['sha256'] == row[field], 'scaled raw hash differs from measured result', prefix + name)
            p = self.revision / 'results/E5_scaled_coverage' / prefix / 'report.json'
            report = self.read_json(p, row['report_sha256'])
            require(report == {k: v for k, v in row.items() if k != 'report_sha256'},
                    'scaled collected worker report differs from measurements', p)
        for candidate in scaled['public_model_scores']:
            for bundle in candidate['bundles'].values():
                matches = [r for r in raw.values() if r['retained_native_path'] == bundle['path']]
                require(len(matches) == 1 and matches[0]['sha256'] == bundle['sha256'], 'scaled prepared bundle provenance mismatch', bundle['path'])

    def collect_e5(self):
        configs = [
            ('E5_taxi_coverage', 'taxi/selection', 'taxi_coverage_policy_v402.py',
             {'COMPLETE_REANALYSIS_FRESH_QUALIFICATION_PENDING', 'COMPLETE_REANALYSIS'}, 'selection_freeze.json'),
            ('E5_taxi_fresh', 'taxi/qualification', 'taxi_fresh_gate_v402.py',
             {'COMPLETE_POLICY_AND_FRESH_QUALIFICATION'}, 'protocol.json'),
            ('E5_taxi_complete', 'taxi/complete', 'taxi_design_accuracy_join_v402.py',
             {'COMPLETE_COVERAGE_POLICY_SUMMARY'}, 'result.json'),
            ('E5_gowalla_coverage', 'gowalla/summary', 'gowalla_coverage_summary_v402.py',
             {'COMPLETE_EXISTING_GOWALLA_COVERAGE_SUMMARY'}, 'selection_freeze.json'),
        ]
        for group, label, driver_name, statuses, anchor_name in configs:
            folder = self.revision / 'results' / group
            result = self.read_json(folder / 'result.json', KNOWN_RESULT_PINS.get(group + '/result.json'))
            require(result['status'] in statuses, 'E5 historical stage status differs', folder)
            if group in {'E5_taxi_coverage', 'E5_taxi_fresh', 'E5_taxi_complete'}:
                freeze = self.revision / 'results/E5_taxi_coverage/selection_freeze.json'
                require(result['selection_freeze_sha256'] == self.record(freeze)['sha256'],
                        'Taxi stages refer to different public freezes', folder)
            if group == 'E5_taxi_fresh':
                protocol = self.read_json(folder / 'protocol.json')
                require(protocol['driver_sha256'] == SUMMARY_PINS[driver_name]
                        and protocol['selection_freeze_sha256'] == result['selection_freeze_sha256'],
                        'Taxi fresh qualification protocol/source mismatch', folder)
            if group == 'E5_taxi_complete':
                require(result['qualified_result_sha256'] == self.record(self.revision / 'results/E5_taxi_fresh/result.json')['sha256'],
                        'Taxi joined result links a different qualification', folder)
            if group == 'E5_gowalla_coverage':
                require(result['selection_freeze_sha256'] == self.record(folder / 'selection_freeze.json')['sha256']
                        and len(result['all_candidate_summaries']) == 144 and result['source_rows'] == 18432,
                        'Gowalla complete original summary inventory differs', folder)
            dest = 'historical/e5/' + label
            context = dict(experiment='E5', run_id=group, case=label, driver=SUMMARY_PINS[driver_name],
                           protocol_digest=self.record(folder / anchor_name)['sha256'],
                           packaged_report=dest + '/result.json', regeneration=self.regeneration())
            self.local_tree(folder, dest, context)
        for rel, digest in self.spec['historical_taxi_source_pins'].items():
            self.add_file(self.root / rel, 'historical/e5/original_native/' + rel, digest)
        for run in self.spec['historical_gowalla_runs']:
            rel = run['relative_directory']
            folder = self.root / relative(rel)
            dest = 'historical/e5/original_native/' + rel
            for name, field in [('protocol.json', 'protocol_sha256'), ('public_design.json', 'public_design_sha256'), ('result.json', 'result_sha256')]:
                self.add_file(folder / name, dest + '/' + name, run[field])
            protocol = self.read_json(folder / 'protocol.json', run['protocol_sha256'])
            result = self.read_json(folder / 'result.json', run['result_sha256'])
            require(result['status'] == 'COMPLETE_FULLSCALE_CONDITIONAL_AND_COMPACT_SERVICE'
                    and result['public_design_sha256'] == run['public_design_sha256'] and len(result['realized']) == 8,
                    'original Gowalla candidate family incomplete', folder)
            for row in result['realized']:
                source = folder / (row['candidate'] + '_conditional.csv')
                rec = self.record(source, row['conditional_csv_sha256'])
                self.artifact(experiment='E5_Gowalla', run_id=folder.name, case=run['label'], role='original_conditional_csv',
                              host=self.host, path=str(source), size=rec['size_bytes'], digest=rec['sha256'],
                              driver=protocol['driver_sha256'], protocol_digest=run['protocol_sha256'],
                              packaged_report=dest + '/result.json', regeneration=self.regeneration())

    def collect_covariance(self):
        rel = 'public_covariance_discrepancy_v402.json'
        source = self.revision / 'results' / rel
        doc = self.read_json(source, KNOWN_RESULT_PINS[rel])
        require(doc['status'] == 'COMPLETE_PUBLIC_MODEL_DISCREPANCY'
                and doc['script_sha256'] == self.spec['driver_pins']['covariance']['sha256'],
                'raw covariance result/source mismatch', source)
        self.add_file(source, 'historical/public_covariance/result.json', KNOWN_RESULT_PINS[rel])

    def finalize_plan(self):
        for row in self.artifacts.values():
            require(row['packaged_report'] in self.files, 'artifact references an unpackaged report', row['packaged_report'])
            if 'packaged_source_index' in row:
                require(row['packaged_source_index'] in self.files, 'artifact references an unpackaged source index', row['packaged_source_index'])
        inputs = {name[len('inputs/'):]: {'sha256': rec['sha256'], 'size_bytes': rec['size_bytes']}
                  for name, rec in sorted(self.files.items()) if name.startswith('inputs/')}
        self.add_blob('inputs/input_manifest.json', json_bytes({'schema_version': 1, 'files': inputs}))
        artifacts = [self.artifacts[k] for k in sorted(self.artifacts)]
        self.add_blob('node_artifacts.json', json_bytes({'schema_version': 1, 'artifacts': artifacts,
            'remote_artifacts_downloaded': False,
            'scope': 'every omitted raw file from the collected run families is individually indexed; uncollected diagnostic logs are not required for result verification'}))
        self.add_file(Path(__file__).resolve(), 'reproduction/assemble_reproduction_v401.py')
        report = {'status': 'ASSEMBLY_FROM_VERIFIED_NATIVE_RECORDS', 'native_master_host': self.host,
                  'project': str(self.root), 'revision': str(self.revision), 'source_script_sha256': self.record(Path(__file__).resolve())['sha256'],
                  'payload_sha256': self.payload['_payload_sha256'], 'fixed_input_file_count': len(inputs),
                  'fixed_input_bytes': sum(v['size_bytes'] for v in inputs.values()), 'retained_artifact_count': len(artifacts),
                  'raw_output_policy': 'all output NPZ/NPY and raw conditional/public-query-statistic CSV retained by true file index; all summary tables retained',
                  'scientific_experiments_executed': False, 'wrapper_check_executed': False, 'pdf_files_read': False,
                  'maximum_extracted_bytes_including_manifest_and_receipt': MAX_BYTES,
                  'delivery_receipt_reserved_bytes': RECEIPT_RESERVE,
                  'diagnostic_logs': 'already collected logs copied; no claim that all original diagnostics were collected',
                  'source_files': {str(Path(r['source']).relative_to(self.root)): {'sha256': r['sha256'], 'size_bytes': r['size_bytes']}
                                   for r in self.files.values() if 'source' in r}}
        self.add_blob('ASSEMBLY_REPORT.json', json_bytes(report))
        manifest = {'schema_version': 1,
                    'files': {name: {'sha256': row['sha256'], 'size_bytes': row['size_bytes']}
                              for name, row in sorted(self.files.items())},
                    'excludes': ['PACKAGE_MANIFEST.json', 'DELIVERY_RECEIPT.json']}
        raw_manifest = json_bytes(manifest)
        total = sum(row['size_bytes'] for row in self.files.values()) + len(raw_manifest)
        require(total + RECEIPT_RESERVE <= MAX_BYTES,
                'required package exceeds100MiB including manifest and receipt allowance; no files were silently removed; '
                + repr({'package_bytes': total, 'receipt_reserve': RECEIPT_RESERVE, 'limit': MAX_BYTES}),
                self.out, 'package_size')
        return raw_manifest, total

    def write(self, manifest, expected_total):
        self.out.mkdir(parents=True, exist_ok=False)
        for name, rec in sorted(self.files.items()):
            target = self.out / relative(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            h = hashlib.sha256()
            with target.open('xb') as dst:
                if 'blob' in rec:
                    dst.write(rec['blob']); h.update(rec['blob'])
                else:
                    source = self.checked_path(rec['source'])
                    with source.open('rb') as src:
                        for block in iter(lambda: src.read(1 << 20), b''):
                            dst.write(block); h.update(block)
            require(target.stat().st_size == rec['size_bytes'] and h.hexdigest() == rec['sha256'],
                    'source changed while copying; incomplete package retained without final manifest', target)
        # Completion marker is written last and excludes itself by construction.
        with (self.out / 'PACKAGE_MANIFEST.json').open('xb') as stream:
            stream.write(manifest)
        total = sum(p.stat().st_size for p in self.out.rglob('*') if p.is_file())
        require(total == expected_total and total + RECEIPT_RESERVE <= MAX_BYTES, 'final extracted-size accounting mismatch', self.out)
        return {'status': 'COMPLETE_REPRODUCTION_ASSEMBLY', 'output': str(self.out),
                'package_file_count': len(self.files) + 1, 'extracted_bytes_before_receipt': total,
                'receipt_reserve_bytes': RECEIPT_RESERVE, 'maximum_extracted_bytes': MAX_BYTES,
                'manifest_sha256': digest_bytes(manifest), 'node_artifacts': len(self.artifacts),
                'elapsed_seconds': time.time() - self.started, 'scientific_experiments_executed': False,
                'next_step': 'root-authorized native reproduce.py check; this assembler did not run it'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload', required=True, help='JSON filename or - for stdin')
    parser.add_argument('--root', type=Path, default=DEFAULT_ROOT)
    parser.add_argument('--revision', type=Path)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError('bounded900-second native assembly')))
    signal.alarm(900)
    raw = sys.stdin.buffer.read() if args.payload == '-' else Path(args.payload).read_bytes()
    payload = json.loads(raw)
    require(isinstance(payload, dict), 'payload must be an object')
    payload['_payload_sha256'] = digest_bytes(raw)
    root = args.root.resolve(strict=True)
    revision = (args.revision or root / 'work/revision_v400_20261128').resolve(strict=True)
    out = (args.out or revision / 'reproduction_v401').resolve()
    require(root.is_dir() and revision.is_dir() and root in revision.parents
            and revision in out.parents and not out.exists(), 'native project/revision and fresh package directory required', out)
    assembly = Assembly(root, revision, out, payload)
    assembly.collect_inputs()
    assembly.collect_drivers()
    assembly.collect_e2()
    assembly.collect_e3()
    assembly.collect_e4_scaled()
    assembly.collect_e5()
    assembly.collect_covariance()
    manifest, total = assembly.finalize_plan()
    result = assembly.write(manifest, total)
    signal.alarm(0)
    print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == '__main__':
    try:
        main()
    except NeededMetadata as exc:
        print(json.dumps({'status': 'NEEDED_METADATA', 'needed': [exc.record],
                          'scientific_experiments_executed': False}, sort_keys=True), file=sys.stderr, flush=True)
        raise SystemExit(2)
