import os
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from ruamel.yaml import YAML

from knesset_data_pipelines import run_pipeline


ROOT = Path(__file__).resolve().parents[2]


class LegacyOutputTests(unittest.TestCase):
    def test_source_specs_keep_local_outputs_without_the_retired_target(self):
        specs = {}
        for path in ROOT.glob('**/knesset.source-spec.yaml'):
            source = YAML(typ='safe').load(path)
            for name, spec in source.items():
                pipeline_id = str(path.parent.relative_to(ROOT) / name)
                specs[pipeline_id] = spec
                with self.subTest(pipeline=pipeline_id):
                    self.assertNotRegex(str(spec), r'(gs://|storage\.googleapis\.com/)knesset-data-pipelines/')
                    if 'pipeline' in spec:
                        self.assertTrue(spec['pipeline'])
        self.assertNotIn('committees/sync-documents', specs)
        self.assertNotIn('committees/dist/sync-dist', specs)
        homepage = 'committees/dist/render_homepage'
        self.assertTrue(run_pipeline.get_pipeline_schedule(homepage, specs[homepage]))
        for pipeline_id, step in [
            ('committees/kns_documentcommitteesession', 'knesset.dump_to_path'),
            ('members/presence', 'knesset.dump_to_sql'),
            ('people/plenum-session-voters-stats', 'knesset.dump_to_sql'),
            ('people/attendance/committee-meetings-export', 'knesset.dump_to_xlsx'),
        ]:
            self.assertIn(step, [s['run'] for s in specs[pipeline_id]['pipeline']])

    def run_dumper(self, **params):
        # DPP uses a separate legacy image. Substitute its base class and command
        # runner so a leftover deployment flag cannot run a real gsutil command.
        class PathDumper:
            def initialize(self, params):
                self.out_path = params['out-path']

            def finalize(self):
                self.finalized = True

        shell = MagicMock()
        modules = {'datapackage_pipelines.lib.dump.to_path': SimpleNamespace(PathDumper=PathDumper),
                   'sh': shell}
        with patch.dict(sys.modules, modules), patch.dict(os.environ, DUMP_TO_STORAGE='1'):
            module = runpy.run_path(str(ROOT / 'datapackage_pipelines_knesset/processors/dump_to_path.py'))
            dumper = module['StorageDumper']()
            params['out-path'] = '../data/members/example'
            dumper.initialize(params)
            dumper.finalize()
            self.assertTrue(dumper.finalized)
            self.assertTrue(params['pretty-descriptor'])
        return shell.Command

    def test_local_path_does_not_imply_an_upload(self):
        self.run_dumper().assert_not_called()

    def test_explicit_other_destination_is_preserved(self):
        command = self.run_dumper(**{'storage-url': 'http://storage.googleapis.com/example-bucket/export'})
        self.assertEqual(command.return_value.call_args_list[0].args[-2:],
                         ('../data/members/example', 'gs://example-bucket/export'))
