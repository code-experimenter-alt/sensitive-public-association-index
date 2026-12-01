#!/usr/bin/env python3
"""Assemble a fresh v403 reproduction package from the validated v401 base.

Standard-library packaging only: no experiment imports, numerical arrays,
PDFs, downloads, source-clock edits, or modification of the base package.
"""
import argparse
import ast
import csv
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import socket
import stat
import sys
import tempfile
import time
import zipfile

BASE_SHA = 'bd2d35b836a22a053eac342c8f4ae11b8248246350a7d5f2bb27599e005f8350'
BASE_SIZE, BASE_COUNT = 79963270, 505
DRIVER_SHA = '5bbb1560423ad0f8c4931acf491c2c4527bb8e4a116a178a0e9dcd030aa8b8a6'
POLICY_DRIVER_SHA = 'c9ed3ab5434068c3c20a5bcc277f187187a0d150c1ccd5a6d67d2344990b0079'
POLICY_RESULT_SHA = '439d9d30213f2497b822993871913046096a5df869716c6e502661a9d8078646'
ALL12_RESULT_SHA = '83251f9c93ea3743775352062015e43885814794172370087139b5a34e655e21'
MEAS_SHA = '1a62b64f7086ec3c39909b0f7c1793e76b9bf0e65f67ef45e816f89c4ffbc1fc'
FREEZE_SHA = 'fb5c8c2b1583b812682e745856d674d5b5c6c8248862f3a245524e960fffbabc'
SOURCE_SNAPSHOT_SHA = '1ce9359c0e7dedf12cdb349d66d269984f3f0824ef13dc9f9b03803ff9519cc5'
LIMIT, RECEIPT_RESERVE, EXPANDED_LIMIT = 100*1024**2, 65536, 40*1024**2
ARCHIVE = 'results/physical_plan_v175/original_public_bundles.zip'
ARCHIVE_MANIFEST = 'results/physical_plan_v175/original_public_bundles_manifest.json'
HISTORY_ARCHIVE = 'historical_v403_records.zip'
HISTORY_MANIFEST = 'historical_v403_records_manifest.json'
HISTORY_PREFIXES = ('historical/bf_preparation/','historical/bf_policy_fresh/','historical/final_revision_sources/')
HISTORY_EXPANDED_LIMIT, HISTORY_MEMBER_LIMIT = 64*1024**2, 4096
MEAS = 'results/physical_plan_v175/measurements.json'
IDS = tuple(k+'_'+s for k in ('Identity','ExactTime','HashTime8','HashTime64')
            for s in ('identity','Sother')) + tuple('HDMM_'+k+'_'+s
            for k in ('gaussian','laplace') for s in ('identity','Sother'))
TARGET_IDS = ('HDMM_laplace_identity','HDMM_laplace_Sother')
REPRO_NAMES = {'reproduce.py','README.md','requirements.txt','PACKAGE_CONTENTS.md','package_spec.json','DATA_PROVENANCE.md'}
PROVENANCE_FILES = {
    'work/repro/metadata/taxi_2023_counts.json': ('taxi_2023_counts.json','562c0670ac27383b49123561f8949d0a58c3f4847f08e1da38f3e18dca780323'),
    'work/repro/metadata/taxi_2022_counts.json': ('taxi_2022_counts.json','ba17040c6f35a6c87cbd12fcf9ae12822b9ae9999f7f09da9c0cb99016bf9264'),
    'work/repro/metadata/public_freeze.json': ('public_freeze.json','91e10b34832408e9d56ccc7daad099522ef4fc20419c876091cc6845b256cd61'),
    'setup/DOWNLOAD_RESULT_v34.json': ('download_receipt.json','9a6a23daed4048dd3a7f47005d5520f1c2bf3ec5f733da61cea214d3f18cfc84'),
}
RECORDED_PROVENANCE_PINS = {
    'gowalla_counts.json': 'a1cdc305bd041fff33d3df8a46c34daa893d47631e032dab9440f72a7e0a9a08',
    'gowalla_download_receipt_v20.json': 'da9af38b290b8fb80a60abdde7f58adfeab05c8d5828349bcb1e2073d1bccda9',
    'protected_preprocess_receipt_v35.json': 'a71868b2f0d1f52662c526f34d79c21a7ba8e0f34a5cdaf900211c5c532e9b1b',
    'data_definition_v181.stdout': '24372e4347f4ab26e8204c83dd12222dd68d99cabeeb7d115b663d6b86edb8a1',
    'gowalla_fy_public_freeze.json': '7c403350336e3610808850a6f5d622e38d84f543bdb5f07d509b3f53548b20f7',
}
PROVENANCE_SNAPSHOT_PINS = {
    'f2d147979132f919ec728ee5e543ccd62f519a253861a1128100e4f4c25b2576',
    '7e30f57d67675212586a146bb7978388fee9902484c540b1650c44ae1218d3fc',
}
_until = None


def guard():
    if time.monotonic() >= _until:
        raise TimeoutError('900-second non-scientific packaging cap')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def rel(name):
    require(isinstance(name,str), 'relative path must be text')
    p = PurePosixPath(name)
    require(bool(name) and not p.is_absolute() and '..' not in p.parts and str(p)==name
            and '\\' not in name and name != '.', 'noncanonical package path: '+repr(name))
    return name


def jb(obj):
    return (json.dumps(obj,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()


def hs(raw):
    return hashlib.sha256(raw).hexdigest()


class Addition:
    def __init__(self, root, out, payload, staging):
        self.root, self.out, self.payload, self.staging = root, out, payload, staging
        self.revision = root/'work/revision_v400_20261128'
        self.base = self.revision/'reproduction_v401'
        self.files, self.changed, self.run_records = {}, [], []
        self.policy_record = None
        self.generated_source_indices = []
        self.host = socket.gethostname()
        self.base_raw = self.read(self.base/'PACKAGE_MANIFEST.json',BASE_SHA)
        manifest = json.loads(self.base_raw)
        entries = manifest['files']
        require(isinstance(entries,dict), 'base manifest files mapping')
        self.base_names = set(entries)
        actual = [p for p in self.base.rglob('*') if p.is_file()]
        require(not any(p.is_symlink() for p in self.base.rglob('*')), 'base symlink')
        require(len(actual)==BASE_COUNT and sum(p.stat().st_size for p in actual)==BASE_SIZE,
                'validated base inventory/size changed')
        excluded = {'PACKAGE_MANIFEST.json','DELIVERY_RECEIPT.json'}
        require({p.relative_to(self.base).as_posix() for p in actual}-excluded==set(entries)
                and not set(entries)&excluded, 'base manifest inventory differs')
        for name,item in sorted(entries.items()):
            row = self.record(self.base/rel(name),item['sha256'])
            require(row['size_bytes']==item['size_bytes'], 'base file size differs: '+name)
            self.files[name]=row
        self.old_input_manifest = json.loads(self.read(self.base/'inputs/input_manifest.json'))
        self.node_index = json.loads(self.read(self.base/'node_artifacts.json'))
        require(isinstance(self.node_index.get('artifacts'),list), 'base node artifact schema')
        self.old_artifact_count = len(self.node_index['artifacts'])
        self.artifact_keys = {(r['host'],r['absolute_path']) for r in self.node_index['artifacts']}
        require(len(self.artifact_keys)==self.old_artifact_count,'base duplicate node artifacts')

    def path(self,path):
        p=Path(path)
        require(p.is_absolute() and '..' not in p.parts and p.is_relative_to(self.root),
                'source outside canonical project: '+str(p))
        for q in (p,*p.parents):
            require(not q.is_symlink(),'source symlink: '+str(q))
            if q==self.root: break
        require(p.is_file() and p.suffix.lower()!='.pdf','required non-PDF file missing: '+str(p))
        return p

    def record(self,path,expected=None):
        p=self.path(path); h=hashlib.sha256(); size=0
        with p.open('rb') as f:
            for chunk in iter(lambda:f.read(1<<20),b''):
                guard();h.update(chunk);size+=len(chunk)
        require(expected is None or h.hexdigest()==expected,'source hash differs: '+str(p))
        require(size==p.stat().st_size,'source size changed: '+str(p))
        return dict(source=str(p),sha256=h.hexdigest(),size_bytes=size)

    def read(self,path,expected=None):
        record=self.record(path,expected); raw=Path(path).read_bytes()
        require(hs(raw)==record['sha256'],'source changed during read: '+str(path))
        return raw

    def blob(self,name,raw,replace=False):
        name=rel(name)
        require(replace or name not in self.files,'duplicate new package path: '+name)
        old=self.files.get(name)
        self.files[name]=dict(raw=raw,size_bytes=len(raw),sha256=hs(raw))
        self.changed.append(dict(path=name,old_sha256=None if old is None else old['sha256'],
                                 new_sha256=hs(raw),size_bytes=len(raw)))

    def file(self,name,source,expected=None,replace=False):
        name=rel(name);row=self.record(source,expected)
        require(replace or name not in self.files,'duplicate new package path: '+name)
        old=self.files.get(name);self.files[name]=row
        self.changed.append(dict(path=name,old_sha256=None if old is None else old['sha256'],
                                 new_sha256=row['sha256'],size_bytes=row['size_bytes']))

    def payload_files(self):
        require(self.payload.get('schema_version')==1,'payload schema')
        docs=self.payload.get('reproduction_files',{})
        require(set(docs)==REPRO_NAMES,'payload must contain the six reproduction documents')
        for name,item in docs.items():
            require(isinstance(item.get('text'),str),'payload text required: '+name)
            raw=item['text'].encode();require(hs(raw)==item['sha256'],'payload hash: '+name)
            self.blob('reproduction/'+name,raw,replace=True)
        self.spec=json.loads(docs['package_spec.json']['text'])
        require(set(self.spec['wrapper_commands'])=={'check','extract-history','e2','e3','e4','scaled','covariance','bf-preparation'},
                'reviewed command inventory differs')
        require(self.spec['maximum_extracted_bytes']==LIMIT,'package size contract differs')
        history=self.spec['historical_record_archive']
        require(history['archive']==HISTORY_ARCHIVE and history['member_manifest']==HISTORY_MANIFEST
                and history['logical_prefixes']==list(HISTORY_PREFIXES)
                and history['maximum_expanded_bytes']==HISTORY_EXPANDED_LIMIT
                and history['maximum_members']==HISTORY_MEMBER_LIMIT,'historical archive specification differs')
        tree=ast.parse(docs['reproduce.py']['text']);literal={}
        for node in tree.body:
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                if node.targets[0].id in ('DRIVERS','SOURCE_PINS','SCALED_SOURCE_PINS','DATA_PINS','AUXILIARIES','DEPENDENCIES'):
                    literal[node.targets[0].id]=ast.literal_eval(node.value)
        require(self.spec['execution_source_pins']==literal['SOURCE_PINS']|literal['SCALED_SOURCE_PINS']
                and self.spec['fixed_input_pins']==literal['DATA_PINS']
                and self.spec['auxiliary_pins']==literal['AUXILIARIES']
                and self.spec['dependencies']==literal['DEPENDENCIES'],'wrapper/spec pins differ')
        for command,(name,digest) in literal['DRIVERS'].items():
            require(self.spec['driver_pins'][command]['filename']==name
                    and self.spec['driver_pins'][command]['sha256']==digest,'driver/spec differs: '+command)
        require(literal['DRIVERS']['bf-preparation']==('bf_preparation_v403.py',DRIVER_SHA),'actual BF driver differs')
        for command,(name,digest) in literal['DRIVERS'].items():
            if command!='bf-preparation':
                require(self.files['drivers/'+name]['sha256']==digest,'historical driver changed: '+name)
        snapshot=self.payload['source_snapshot'];raw=snapshot['text'].encode()
        require(hs(raw)==SOURCE_SNAPSHOT_SHA and snapshot['sha256']==SOURCE_SNAPSHOT_SHA,'source snapshot pin')
        self.blob('historical/provenance/source_snapshot.json',raw)

    def archive_inputs(self):
        raw=self.read(self.root/MEAS,MEAS_SHA);rows=json.loads(raw)['rows']
        require(len(rows)==144 and {r['measurement_id'] for r in rows}==set(IDS),'historical layout inventory')
        self.file('inputs/'+MEAS,self.root/MEAS,MEAS_SHA)
        members={}
        for mid in IDS:
            for backend in ('BF','Generic'):
                pins={r['input_bundle_sha256'] for r in rows if r['measurement_id']==mid and r['backend']==backend}
                require(len(pins)==1,'ambiguous original bundle pin: '+mid+'/'+backend)
                name='results/physical_plan_v175/bundles/'+mid+'/'+backend+'_public_zero.npz'
                row=self.record(self.root/name,pins.pop())
                members[name]=dict(size_bytes=row['size_bytes'],sha256=row['sha256'],
                                   native_path=row['source'],host=self.host,measurement_id=mid,backend=backend)
        total=sum(row['size_bytes'] for row in members.values())
        require(total<=EXPANDED_LIMIT,'24 original bundles exceed declared 40MiB expansion cap')
        archive=self.staging/'original_public_bundles.zip'
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
            for name,item in sorted(members.items()):
                guard(); info=zipfile.ZipInfo(rel(name),date_time=(1980,1,1,0,0,0))
                info.compress_type=zipfile.ZIP_DEFLATED;info.create_system=3
                info.external_attr=(stat.S_IFREG|0o600)<<16
                info._compresslevel=9
                h=hashlib.sha256();count=0
                with Path(item['native_path']).open('rb') as src,z.open(info,'w',force_zip64=True) as dst:
                    for chunk in iter(lambda:src.read(1<<20),b''):
                        guard();h.update(chunk);count+=len(chunk);dst.write(chunk)
                require(h.hexdigest()==item['sha256'] and count==item['size_bytes'],'original input changed while archiving')
        # Read every generated member back as bytes before it is admitted to the package.
        with zipfile.ZipFile(archive) as z:
            require(len(z.infolist())==24 and set(z.namelist())==set(members),'archive inventory')
            for name,item in sorted(members.items()):
                h=hashlib.sha256();count=0
                with z.open(name) as src:
                    for chunk in iter(lambda:src.read(1<<20),b''):
                        guard();h.update(chunk);count+=len(chunk)
                require(h.hexdigest()==item['sha256'] and count==item['size_bytes'],'archive member round trip')
        archive_record=self.record(archive)
        manifest=dict(schema_version=1,archive=dict(path=ARCHIVE,sha256=archive_record['sha256'],size_bytes=archive_record['size_bytes']),
                      members=members,uncompressed_bytes=total,source_measurements_sha256=MEAS_SHA,
                      layout_count=12,backend_count=2,storage='lossless ZIP_DEFLATED; original member bytes unchanged',
                      original_paths_restored_only_in_fresh_runtime=True)
        self.file('inputs/'+ARCHIVE,archive,archive_record['sha256'])
        self.blob('inputs/'+ARCHIVE_MANIFEST,jb(manifest))
        self.archive_record=manifest
        self.file('drivers/bf_preparation_v403.py',self.revision/'src/bf_preparation_v403.py',DRIVER_SHA)

    def provenance(self):
        for native,(name,digest) in PROVENANCE_FILES.items():
            self.file('historical/provenance/'+name,self.root/native,digest)
        recorded=self.payload.get('recorded_provenance_files',{})
        require(set(recorded)==set(RECORDED_PROVENANCE_PINS),'complete recorded Gowalla provenance inventory')
        source_index=[]
        for name,digest in RECORDED_PROVENANCE_PINS.items():
            item=recorded[name];raw=item['text'].encode()
            require(hs(raw)==digest and item['sha256']==digest
                    and item['source_snapshot_sha256'] in PROVENANCE_SNAPSHOT_PINS,
                    'recorded original provenance bytes differ: '+name)
            self.blob('historical/provenance/'+name,raw)
            source_index.append(dict(package_path='historical/provenance/'+name,sha256=digest,
                original_record_relative_path=rel(item['original_record_relative_path']),
                source_snapshot_sha256=item['source_snapshot_sha256'],
                scope='exact original text supplied by the retrieved native-record snapshot; no remote fetch by this augmenter'))
        self.blob('historical/provenance/gowalla_record_index.json',jb(dict(records=source_index)))
        source=self.root/'results/public_coverage_v103/selection_freeze.json'
        raw=self.read(source,FREEZE_SHA);freeze=json.loads(raw)
        require(len(freeze['policies'])==25 and len(freeze['runs'])==5
                and all(len(r['candidates'])==8 for r in freeze['runs']),'complete old five-weight freeze')
        dest='historical/public_coverage_v103/'
        self.blob(dest+'selection_freeze.json',raw)
        fields=('status','created_utc','epsilon_grid','alpha_grid','budget_bytes','objective','normalization','tie_rule',
                'selection_kind','candidate_family','fixed_controls','roles_in_supplement','disclosure',
                'source_private_blind_claim','private_mse_used_for_selection','conditional_csv_content_accessed',
                'raw_H_accessed','service_budget_scope','policies','shared_deadline_epoch','additional_wall_limit_seconds')
        summary={k:freeze[k] for k in fields}
        summary.update(source_relative_path='results/public_coverage_v103/selection_freeze.json',source_sha256=FREEZE_SHA,
                       derivation='All 25 frozen policy rows and protocol fields copied; no new scores or selections.',
                       complete_policy_rows=25,complete_candidate_rows_in_original_freeze=40)
        self.blob(dest+'historical_five_alpha_freeze_summary.json',jb(summary))
        stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=list(freeze['policies'][0]))
        writer.writeheader();writer.writerows(freeze['policies'])
        self.blob(dest+'historical_five_alpha_freeze_summary.csv',stream.getvalue().encode())

    def collect_run(self,folder):
        require(folder.is_absolute() and '..' not in folder.parts and folder.is_relative_to(self.revision/'results')
                and folder.is_dir() and not folder.is_symlink(),'explicit BF result directory required')
        result_raw=self.read(folder/'result.json');result=json.loads(result_raw)
        protocol_raw=self.read(folder/'protocol.json',result['protocol_sha256']);protocol=json.loads(protocol_raw)
        scope=protocol['scope'];require(scope in ('hdmm_laplace','all12'),'BF run scope')
        ids=TARGET_IDS if scope=='hdmm_laplace' else IDS
        expected={mid+'__BF_'+loader+'_cache'+str(c)+'_b'+str(b)
                  for mid in ids for c in (0,1) for b in (1,8,32,128)
                  for loader in (('original','prepared') if mid in TARGET_IDS else ('prepared',))}
        diagnostics={mid+'__BF_'+loader+'_cache'+str(c)+'_b8_diagnostic'
                     for mid in TARGET_IDS for c in (0,1) for loader in ('original','prepared')}
        require(result['status']=='COMPLETE_PUBLIC_BF_PREPARATION_COMPARISON'
                and protocol['source_sha256']==DRIVER_SHA and protocol['host']==self.host
                and protocol['original_measurements_sha256']==MEAS_SHA
                and result['scope']==scope and result['measured_main_cells']==len(expected)
                and result['measured_diagnostic_cells']==8
                and (scope!='all12' or result['all12_prepared_complete']),'completed actual BF run/provenance differs')
        measurements=json.loads(self.read(folder/'measurements.json',result['measurements_sha256']))
        preparation=json.loads(self.read(folder/'preparation.json',result['preparation_sha256']))
        agreement=json.loads(self.read(folder/'numerical_agreement.json',result['numerical_agreement_sha256']))
        rows=measurements['rows']
        require(len(rows)==len(expected)+8 and {r['physical_plan_id'] for r in rows}==expected|diagnostics
                and agreement['complete'] and len(preparation['records'])==len(ids),'BF complete row inventory/agreement')
        require({r['physical_plan_id'] for r in protocol['configurations']}==expected|diagnostics,
                'BF protocol configuration inventory differs')
        raw_pins={}
        for row in preparation['records']:
            for item in row['prepared'].values(): raw_pins[str(self.path(item['path']))]=(item['sha256'],'derived_public_prepared_bundle')
            for item in row['references'].values(): raw_pins[str(self.path(item['path']))]=(item['sha256'],'public_nonzero_reference')
        for row in rows:
            pid=row['physical_plan_id'];report_path=folder/rel(row['report_path'])
            require(row['source_sha256']==DRIVER_SHA and row['protocol_sha256']==hs(protocol_raw)
                    and row['nonzero_check_pass'] and not row['inventory']['foreign_backing_types']
                    and row['diagnostic']==(pid in diagnostics),'BF worker provenance or numerical status')
            actual=json.loads(self.read(report_path,row['report_sha256']))
            require(actual=={k:v for k,v in row.items() if k not in ('report_path','report_sha256')},'BF aggregated/report content differs')
            raw_pins[str(report_path.parent/'outputs.npz')]=(row['outputs_sha256'],'public_zero_complete_outputs')
            raw_pins[str(report_path.parent/'nonzero_outputs.npz')]=(row['nonzero_outputs_sha256'],'public_nonzero_complete_outputs')
        actual_arrays={str(p) for p in folder.rglob('*') if p.is_file() and p.suffix.lower() in ('.npz','.npy')}
        require(actual_arrays==set(raw_pins),'BF retained raw-file inventory differs')
        dest='historical/bf_preparation/'+rel(folder.name)+'/'
        for path in sorted(folder.rglob('*')):
            guard();require(not path.is_symlink(),'BF result symlink')
            if not path.is_file(): continue
            relative=path.relative_to(folder).as_posix()
            if str(path) not in raw_pins:
                self.file(dest+relative,path)
        for path,(digest,role) in sorted(raw_pins.items()):
            row=self.record(path,digest);key=(self.host,path)
            require(key not in self.artifact_keys,'new BF artifact duplicates an existing artifact')
            self.artifact_keys.add(key)
            self.node_index['artifacts'].append(dict(experiment='BF_preparation',run_id=folder.name,
                case_or_mode=scope,role=role,host=self.host,absolute_path=path,size_bytes=row['size_bytes'],sha256=digest,
                original_driver_sha256=DRIVER_SHA,original_protocol_or_receipt_sha256=hs(protocol_raw),
                packaged_report=dest+'result.json',verification_scope='native byte hashing; arrays not loaded',
                regeneration=dict(mode='supported_wrapper_command',argv_template=['python3.12','reproduction/reproduce.py',
                    'bf-preparation','--driver','drivers/bf_preparation_v403.py','--root','inputs','--out',
                    '/replace/with/a/fresh/run','--scope',scope,'--cpu','0'],
                    replace_cpu_and_fresh_output_for_local_machine=True,
                    comparison='same original inputs and declared numerical tolerances; timing and NPZ serialization may differ')))
        self.run_records.append(dict(native_directory=str(folder),scope=scope,host=self.host,
            result_sha256=hs(result_raw),protocol_sha256=hs(protocol_raw),main_cells=len(expected),diagnostic_cells=8,
            retained_npz_files=len(raw_pins),packaged_result=dest+'result.json'))

    def collect_policy_run(self,folder):
        """Retain the completed reanalysis and 27 fixed-batch public services; no replay claim."""
        require(folder.is_absolute() and '..' not in folder.parts and folder.is_relative_to(self.revision/'results')
                and folder.is_dir() and not folder.is_symlink(),'explicit policy/fresh directory required')
        result_raw=self.read(folder/'result.json',POLICY_RESULT_SHA);result=json.loads(result_raw)
        protocol_raw=self.read(folder/'protocol.json',result['protocol_sha256']);protocol=json.loads(protocol_raw)
        freeze_raw=self.read(folder/'selection_freeze.json',result['selection_freeze_sha256']);freeze=json.loads(freeze_raw)
        measured=json.loads(self.read(folder/'fresh_measurements.json',result['fresh_measurements_sha256']))
        preparation=json.loads(self.read(folder/'fresh_public_preparation.json',result['fresh_public_preparation_sha256']))
        require(result['status']=='COMPLETE_240_PLAN_POLICY_AND_FRESH_QUALIFICATION'
                and protocol['driver_sha256']==POLICY_DRIVER_SHA and protocol['prep_worker_sha256']==DRIVER_SHA
                and protocol['host']==self.host and freeze['script_sha256']==POLICY_DRIVER_SHA
                and result['source_all12_result_sha256']==ALL12_RESULT_SHA
                and any(r['scope']=='all12' and r['result_sha256']==ALL12_RESULT_SHA for r in self.run_records),
                'policy actual source/result/all12 linkage differs; include its all12 run via --bf-run')
        suffixes=[f'Generic_b{b}' for b in (1,8,32,128)]+[f'BF_cache{c}_b{b}' for c in (0,1) for b in (1,8,32,128)]
        expected_candidates={mid+'__'+suffix for mid in IDS for suffix in suffixes}
        expected_candidates|={mid+f'__BF_prepared_cache{c}_b{b}' for mid in IDS for c in (0,1) for b in (1,8,32,128)}
        candidates=result['candidate_rows'];policies=result['policy_rows']
        expected_policies={(a,b,p) for a in (0.,.01) for b in (2,3,4,8) for p in ('TunedBF','TunedGeneric','Combined')}
        require(len(candidates)==240 and {r['physical_plan_id'] for r in candidates}==expected_candidates
                and candidates==freeze['candidate_rows'] and result['all_threshold_frontiers']==freeze['all_threshold_frontiers']
                and len(policies)==24 and {(r['alpha'],r['budget_mib'],r['policy']) for r in policies}==expected_policies
                and len(freeze['choices'])==24
                and {(r['alpha'],r['budget_mib'],r['policy']) for r in freeze['choices']}==expected_policies,
                'policy complete240 candidate/24 policy inventory differs')
        batches={c+'_'+str(seed) for c in ('design_keys_new_intervals','unseen_uniform','unseen_mixture')
                 for seed in (202611271,202611272,202611273)}
        selected={mid+'__BF_prepared_cache1_b128' for mid in ('HashTime8_Sother','HDMM_laplace_Sother','HDMM_laplace_identity')}
        expected_cells={pid+'__'+batch for pid in selected for batch in batches}
        original=result['all_original_cohort_summaries'];fresh=result['all_fresh_summaries'];reports=result['fresh_reports']
        require(len(original)==36 and {(r['id'],r['cohort']) for r in original}=={(mid,c) for mid in IDS for c in ('public128','uniform512','mixture512')}
                and len(fresh)==108 and {(r['id'],r['batch']) for r in fresh}=={(mid,b) for mid in IDS for b in batches}
                and result['fixed_budget_policy_count']==24 and result['prepared_fresh_plan_count']==3
                and result['new_fresh_cells']==27 and len(reports)==27
                and {r['physical_plan_id'] for r in reports}==expected_cells
                and measured['complete'] and measured['expected']==27 and measured['rows']==reports
                and set(freeze['selected_prepared_plans'])==selected,'policy complete accuracy/fresh inventory differs')
        records=preparation['records'];refs=preparation['reference_records']
        require(len(records)==27 and {r['id'] for r in records}==expected_cells
                and len(refs)==27 and {(r['measurement_id'],r['batch']) for r in refs}==
                    {(mid,b) for mid in ('HashTime8_Sother','HDMM_laplace_Sother','HDMM_laplace_identity') for b in batches},
                'policy public preparation/reference inventory differs')
        byid={r['id']:r for r in records};raw_pins={}
        for row in records:
            require(row['only_queries_replaced'] and row['physical_plan_id'] in selected and row['batch'] in batches,
                    'policy prepared input scope differs')
            item=row['bundle'];raw_pins[str(self.path(item['path']))]=(item['sha256'],'fixed_batch_prepared_bundle',POLICY_DRIVER_SHA)
        for row in refs:
            require(set(row['references'])=={'BF','Generic'},'policy independent reference pair')
            for item in row['references'].values():
                raw_pins[str(self.path(item['path']))]=(item['sha256'],'fixed_batch_nonzero_reference',POLICY_DRIVER_SHA)
        for row in reports:
            pid=row['physical_plan_id'];report_path=folder/rel(row['report_path']);prepared=byid[pid]
            require(row['source_sha256']==DRIVER_SHA and row['protocol_sha256']==hs(protocol_raw)
                    and row['status']=='MEASURED_PUBLIC_SERVICE' and row['nonzero_check_pass']
                    and row['complete_nonzero_outputs_recomputed'] and row['uninterrupted_cold_trace']
                    and not row['diagnostic'] and not row['inventory']['foreign_backing_types']
                    and row['selected_physical_plan_id']==prepared['physical_plan_id'] and row['batch']==prepared['batch']
                    and row['input_bundle_sha256']==prepared['bundle']['sha256'],'policy worker provenance/agreement differs')
            actual=json.loads(self.read(report_path,row['report_sha256']))
            added={'batch','selected_physical_plan_id','noise_variance_mean','report_sha256','report_path'}
            require(actual=={k:v for k,v in row.items() if k not in added},'policy aggregated/raw worker report differs')
            require(json.loads(self.read(folder/'fresh_completed'/(pid+'.json')))==row,'policy completed-cell copy differs')
            spec=json.loads(self.read(folder/'specs'/(pid+'.json')))
            require(spec['physical_plan_id']==pid and spec['driver_sha256']==DRIVER_SHA
                    and spec['protocol_sha256']==hs(protocol_raw) and spec['selection_freeze_sha256']==hs(freeze_raw)
                    and spec['bundle_sha256']==prepared['bundle']['sha256'],'policy worker spec linkage differs')
            for name,key in (('outputs.npz','outputs_sha256'),('nonzero_outputs.npz','nonzero_outputs_sha256')):
                raw_pins[str(report_path.parent/name)]=(row[key],name.removesuffix('.npz'),DRIVER_SHA)
        require(len(raw_pins)==135 and {str(p) for p in folder.rglob('*') if p.is_file() and p.suffix.lower() in ('.npz','.npy')}==set(raw_pins),
                'policy complete135 retained raw-file inventory differs')
        cert=json.loads(self.read(folder/'certificate_scope_link.json'))
        require(cert==result['certificate_scope'] and cert['records']==result['certificate_scope_link'],'policy certificate-scope record differs')
        with self.path(folder/'policy_table_qualified.csv').open(newline='') as stream:table=list(csv.DictReader(stream))
        require(table==[{k:'' if v is None else str(v) for k,v in row.items()} for row in policies],
                'policy CSV does not contain all24 exact policy rows')
        dest='historical/bf_policy_fresh/'+rel(folder.name)+'/'
        for path in sorted(folder.rglob('*')):
            guard();require(not path.is_symlink(),'policy result symlink')
            if path.is_file() and str(path) not in raw_pins:self.file(dest+path.relative_to(folder).as_posix(),path)
        self.file(dest+'source/bf_policy_fresh_v403.py',self.revision/'src/bf_policy_fresh_v403.py',POLICY_DRIVER_SHA)
        source_index=[]
        for name,digest in protocol['sources'].items():
            relative=rel(name);self.record(self.root/relative,digest)
            copies=sorted(k for k,v in self.files.items() if v['sha256']==digest)
            if not copies:
                target=dest+'source_inputs/'+relative;self.file(target,self.root/relative,digest);copies=[target]
            source_index.append(dict(original_native_path=str(self.root/relative),sha256=digest,packaged_copies=copies))
        for document,field in ((result,'source_accuracy_summary_sha256'),(result,'source_fresh_accuracy_sha256'),
                               (result,'source_all12_result_sha256'),(protocol,'old_qualified_sha256')):
            digest=document[field];copies=sorted(k for k,v in self.files.items() if v['sha256']==digest)
            require(bool(copies),'policy original accuracy source missing from package: '+field)
            source_index.append(dict(role=field,sha256=digest,packaged_copies=copies))
        self.blob(dest+'source_input_index.json',jb(dict(records=source_index,standalone_future_replay_implemented=False)))
        self.generated_source_indices.append(dest+'source_input_index.json')
        for path,(digest,role,producer) in sorted(raw_pins.items()):
            item=self.record(path,digest);key=(self.host,path)
            require(key not in self.artifact_keys,'duplicate policy raw artifact');self.artifact_keys.add(key)
            self.node_index['artifacts'].append(dict(experiment='BF_policy_fresh',run_id=folder.name,
                case_or_mode='three_selected_prepared_plans_by_nine_fixed_batches',role=role,host=self.host,
                absolute_path=path,size_bytes=item['size_bytes'],sha256=digest,original_driver_sha256=producer,
                orchestrator_driver_sha256=POLICY_DRIVER_SHA,original_protocol_or_receipt_sha256=hs(protocol_raw),
                packaged_report=dest+'result.json',verification_scope='native byte hashing; arrays not loaded',
                regeneration=dict(mode='historical_record_only',
                    reason='public execution on nine original fixed batches plus existing accuracy reanalysis; no standalone future replay command implemented')))
        self.policy_record=dict(native_directory=str(folder),host=self.host,result_sha256=POLICY_RESULT_SHA,
            driver_sha256=POLICY_DRIVER_SHA,worker_sha256=DRIVER_SHA,protocol_sha256=hs(protocol_raw),
            selection_freeze_sha256=hs(freeze_raw),candidates=240,policies=24,new_fresh_cells=27,
            original_cohort_summaries=36,original_fresh_summaries=108,retained_npz_files=135,
            packaged_result=dest+'result.json',standalone_future_replay_implemented=False)

    def archive_history(self):
        """Replace only added historical payloads by a verified lossless representation."""
        names=sorted(k for k in self.files if k.startswith(HISTORY_PREFIXES) and k not in self.base_names)
        selected=set(names)
        require(names and len(names)<=HISTORY_MEMBER_LIMIT,'added historical member count')
        counts={prefix:sum(name.startswith(prefix) for name in names) for prefix in HISTORY_PREFIXES}
        require(all(counts.values()) and counts['historical/final_revision_sources/']==5,
                'retain all three added record families and the five supplied final plotting source files')
        def location(name):
            return dict(kind='zip_member',archive=HISTORY_ARCHIVE,member=name) if name in selected else dict(kind='file',path=name)
        # These indices are generated by this augmenter; native records stay byte-exact.
        for name in self.generated_source_indices:
            require(name in selected and 'raw' in self.files[name],'generated source index identity')
            doc=json.loads(self.files[name]['raw'])
            for row in doc['records']:
                row['packaged_copy_locations']=[location(path) for path in row['packaged_copies']]
            doc['logical_path_index']=HISTORY_MANIFEST
            self.blob(name,jb(doc),replace=True)
        for row in self.node_index['artifacts'][self.old_artifact_count:]:
            for field in ('packaged_report','packaged_source_index'):
                if field in row:row[field+'_location']=location(row[field])
        for run in [*self.run_records,self.policy_record]:
            require(run['packaged_result'] in selected,'historical result is absent from added archive')
            run['packaged_result_location']=location(run['packaged_result'])
        members={name:dict(size_bytes=self.files[name]['size_bytes'],sha256=self.files[name]['sha256'],
                    **({'native_source_path':self.files[name]['source'],'native_source_host':self.host}
                       if 'source' in self.files[name] else {'origin':'generated package index'})) for name in names}
        total=sum(row['size_bytes'] for row in members.values())
        require(total<=HISTORY_EXPANDED_LIMIT,'added historical records exceed declared64MiB expansion cap')
        archive=self.staging/HISTORY_ARCHIVE
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
            for name in names:
                guard();row=self.files[name];info=zipfile.ZipInfo(rel(name),date_time=(1980,1,1,0,0,0))
                info.compress_type=zipfile.ZIP_DEFLATED;info.create_system=3
                info.external_attr=(stat.S_IFREG|0o600)<<16;info._compresslevel=9
                source=io.BytesIO(row['raw']) if 'raw' in row else Path(row['source']).open('rb')
                h=hashlib.sha256();count=0
                with source as src,z.open(info,'w',force_zip64=True) as dst:
                    for chunk in iter(lambda:src.read(1<<20),b''):
                        guard();h.update(chunk);count+=len(chunk);dst.write(chunk)
                require(count==row['size_bytes'] and h.hexdigest()==row['sha256'],
                        'historical source changed while archiving: '+name)
        with zipfile.ZipFile(archive) as z:
            require(len(z.infolist())==len(names) and set(z.namelist())==selected,'historical archive member inventory')
            for name in names:
                h=hashlib.sha256();count=0
                with z.open(name) as src:
                    for chunk in iter(lambda:src.read(1<<20),b''):
                        guard();h.update(chunk);count+=len(chunk)
                require(count==members[name]['size_bytes'] and h.hexdigest()==members[name]['sha256'],
                        'historical archive member round trip: '+name)
        record=self.record(archive)
        required={run['packaged_result']:run['result_sha256'] for run in [*self.run_records,self.policy_record]}
        require(all(members[name]['sha256']==digest for name,digest in required.items()),'historical anchor pins')
        manifest=dict(schema_version=1,archive=dict(path=HISTORY_ARCHIVE,sha256=record['sha256'],size_bytes=record['size_bytes']),
            members=members,member_count=len(names),uncompressed_bytes=total,allowed_prefixes=list(HISTORY_PREFIXES),
            prefix_member_counts=counts,required_records=required,logical_paths_are_original=True,
            storage='lossless ZIP_DEFLATED; every validated added record retained at its original logical path',
            base_historical_files_archived=False,native_record_bytes_changed=False,
            generated_indices_have_explicit_member_locations=True)
        manifest_raw=jb(manifest)
        # Only after round-trip verification replace the loose-file representation.
        for name in names:del self.files[name]
        self.file(HISTORY_ARCHIVE,archive,record['sha256'])
        self.blob(HISTORY_MANIFEST,manifest_raw)
        self.history_record=dict(archive=manifest['archive'],member_manifest=dict(path=HISTORY_MANIFEST,
            sha256=hs(manifest_raw),size_bytes=len(manifest_raw)),member_count=len(names),uncompressed_bytes=total,
            prefix_member_counts=counts,all_validated_records_preserved=True,base_historical_files_unchanged=True)

    def finalize(self):
        for item in self.payload.get('extra_native_files',[]):
            destination=rel(item['package_path'])
            require(destination.startswith(('historical/bf_preparation/','historical/bf_policy_fresh/',
                                            'historical/provenance/','historical/final_revision_sources/')),
                    'extra native record outside augmentation scope')
            self.file(destination,Path(item['native_path']),item['sha256'])
        self.archive_history()
        self.blob('historical/packaging_v401/PACKAGE_MANIFEST.json',self.base_raw)
        self.file('reproduction/augment_reproduction_v403.py',Path(__file__).resolve())
        inputs={k[len('inputs/'):]:dict(sha256=v['sha256'],size_bytes=v['size_bytes']) for k,v in sorted(self.files.items())
                if k.startswith('inputs/') and k!='inputs/input_manifest.json'}
        self.blob('inputs/input_manifest.json',jb(dict(schema_version=1,files=inputs)),replace=True)
        self.node_index['augmentation']=dict(bf_runs=self.run_records,
            policy_fresh_run=self.policy_record,
            historical_record_storage=self.history_record,
            added_artifacts=len(self.node_index['artifacts'])-self.old_artifact_count,
            original_public_bundles='all24 packaged losslessly with per-member original hashes',
            arrays_imported=False,base_package_unchanged=True)
        self.blob('node_artifacts.json',jb(self.node_index),replace=True)
        report=dict(status='AUGMENTATION_FROM_VERIFIED_NATIVE_RECORDS',base_package=str(self.base),
            base_manifest_sha256=BASE_SHA,base_bytes=BASE_SIZE,base_file_count=BASE_COUNT,
            payload_sha256=self.payload['_sha256'],driver_sha256=DRIVER_SHA,
            native_master_host=self.host,bf_runs=self.run_records,policy_fresh_run=self.policy_record,changed_or_added_files=self.changed,
            bf_archive=self.archive_record,historical_records=self.history_record,final_input_file_count=len(inputs),
            changed_file_path_semantics='logical package paths; archived records resolve through '+HISTORY_MANIFEST,
            retained_artifact_count=len(self.node_index['artifacts']),maximum_bytes=LIMIT,
            delivery_receipt_reserved_bytes=RECEIPT_RESERVE,base_modified=False,
            scientific_experiments_executed=False,scientific_arrays_loaded=False,pdfs_read=False,
            package_check_executed=False)
        self.blob('AUGMENTATION_REPORT.json',jb(report))
        manifest=jb(dict(schema_version=1,files={k:dict(sha256=v['sha256'],size_bytes=v['size_bytes'])
                      for k,v in sorted(self.files.items())},excludes=['PACKAGE_MANIFEST.json','DELIVERY_RECEIPT.json']))
        total=sum(v['size_bytes'] for v in self.files.values())+len(manifest)
        accounting=dict(payload_files=len(self.files),package_files_including_manifest=len(self.files)+1,
            package_bytes=total,receipt_reserve_bytes=RECEIPT_RESERVE,maximum_bytes=LIMIT,
            overage_bytes=max(0,total+RECEIPT_RESERVE-LIMIT),archive_bytes=self.archive_record['archive']['size_bytes'],
            original_bundle_bytes=self.archive_record['uncompressed_bytes'],
            history_archive_bytes=self.history_record['archive']['size_bytes'],
            history_expanded_bytes=self.history_record['uncompressed_bytes'],
            history_member_count=self.history_record['member_count'])
        require(total+RECEIPT_RESERVE<=LIMIT,'REQUIRED_PACKAGE_OVER_LIMIT; no files removed; '+json.dumps(accounting))
        return manifest,accounting

    def write(self,manifest,accounting):
        self.out.mkdir(exist_ok=False)
        for name,row in sorted(self.files.items()):
            guard();target=self.out/name;target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as dst:
                if 'raw' in row: dst.write(row['raw'])
                else:
                    with Path(row['source']).open('rb') as src:
                        shutil.copyfileobj(src,dst,1<<20)
            actual=self.record(target,row['sha256'])
            require(actual['size_bytes']==row['size_bytes'],'copy size differs: '+name)
        with (self.out/'PACKAGE_MANIFEST.json').open('xb') as f:f.write(manifest)
        require(sum(p.stat().st_size for p in self.out.rglob('*') if p.is_file())==accounting['package_bytes'],
                'post-copy final size differs')
        return dict(status='COMPLETE_AUGMENTED_PACKAGE',out=str(self.out),manifest_sha256=hs(manifest),
                    **accounting,bf_runs=self.run_records,policy_fresh_run=self.policy_record,scientific_experiments_executed=False,
                    wrapper_check_executed=False,base_modified=False)


def main():
    global _until
    _until=time.monotonic()+900
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',type=Path,default=Path('/home/fuyue_spark2/association_vldb_20261127'))
    ap.add_argument('--payload',required=True,help='JSON filename or - for stdin')
    ap.add_argument('--bf-run',type=Path,action='append',required=True,help='explicit completed native directory; repeat to retain both scopes')
    ap.add_argument('--policy-run',type=Path,required=True,help='actual completed BF_policy_fresh_v403 directory')
    ap.add_argument('--out',type=Path,help='fresh path, default PROJECT/work/revision_v400_20261128/reproduction_v403')
    args=ap.parse_args();root=args.root
    require(root.is_absolute() and '..' not in root.parts and root.is_dir() and not root.is_symlink(),'canonical native root')
    revision=root/'work/revision_v400_20261128';out=args.out or revision/'reproduction_v403'
    require(out.is_absolute() and '..' not in out.parts and out.is_relative_to(revision)
            and not out.exists() and not out.is_relative_to(revision/'reproduction_v401'),'fresh output outside base package')
    require(out.parent.is_dir() and not any(p.is_symlink() for p in (out,*out.parents)),'fresh canonical output parent')
    require(len(set(args.bf_run))==len(args.bf_run),'duplicate run directory')
    require(args.policy_run not in args.bf_run,'policy run must be distinct from preparation runs')
    require(not any(out.is_relative_to(folder) or folder.is_relative_to(out) for folder in [*args.bf_run,args.policy_run]),
            'new package must be separate from every historical BF run')
    for parent in out.parents:
        require(not (parent/'protocol.json').is_file() and not (parent/'run_manifest.json').is_file(),
                'new package must not be nested inside a historical run')
    raw=sys.stdin.buffer.read() if args.payload=='-' else Path(args.payload).read_bytes()
    payload=json.loads(raw);payload['_sha256']=hs(raw)
    with tempfile.TemporaryDirectory(prefix='reproduction_v403_stage_',dir=revision) as temp:
        assembly=Addition(root,out,payload,Path(temp));assembly.payload_files();assembly.archive_inputs();assembly.provenance()
        for folder in args.bf_run: assembly.collect_run(folder)
        assembly.collect_policy_run(args.policy_run)
        manifest,accounting=assembly.finalize()
        print(json.dumps(assembly.write(manifest,accounting),sort_keys=True),flush=True)


if __name__=='__main__':
    try: main()
    except Exception as exc:
        print(json.dumps(dict(status='AUGMENTATION_FAILED',error=type(exc).__name__+': '+str(exc),
                              no_experimental_execution=True)),flush=True)
        raise
