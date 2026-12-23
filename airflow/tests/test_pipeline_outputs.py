import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner
from sqlalchemy import create_engine, event, inspect

from knesset_data_pipelines import cli, config, run_pipeline


class PipelineOutputTests(unittest.TestCase):
    pipeline_id = 'knesset/kns_faction'

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / self.pipeline_id
        self.rows = [{'Id': 42, 'Name': 'Test faction'}]
        self.engine = create_engine('sqlite://')
        self.addCleanup(self.engine.dispose)

        # The runner swaps the staging table and creates its view in one SQL batch.
        @event.listens_for(self.engine, 'do_execute')
        def execute_batch(cursor, statement, parameters, context):
            if ';\n' in statement:
                cursor.executescript(statement)
                return True

        self.mocked(patch.object(config, 'KNESSET_PIPELINES_DATA_PATH', directory.name))
        self.mocked(patch.object(config, 'KNESSET_DATA_OUTPUT_SUFFIX', ''))
        self.database = self.mocked(patch.object(run_pipeline.db, 'get_db_engine', return_value=self.engine))
        self.feed = self.mocked(patch.object(run_pipeline, 'get_response_content', side_effect=self.response))
        self.mocked(patch('google.auth.default', side_effect=AssertionError('unexpected Google credentials lookup')))
        # Data Package probes local filenames with requests before opening them.
        self.mocked(patch('requests.Session.send', side_effect=AssertionError('unexpected network request')))

    def mocked(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def response(self, url, params, timeout, proxies):
        self.assertIn('/KNS_Faction?', url)
        rows = [] if '$skip=' in url else self.rows
        return 200, json.dumps({'value': rows, '@odata.count': len(self.rows)}).encode()

    def assert_files(self):
        package = json.loads((self.output / 'datapackage.json').read_text())
        self.assertEqual(package['resources'][0]['path'], 'kns_faction.csv')
        with (self.output / 'kns_faction.csv').open() as f:
            self.assertEqual([(row['Id'], row['Name']) for row in csv.DictReader(f)], [('42', 'Test faction')])

    def assert_database(self):
        with self.engine.connect() as conn:
            for name in ('knesset_kns_faction', 'KNS_Faction'):
                self.assertEqual(conn.exec_driver_sql(f'SELECT "Id", "Name" FROM "{name}"').all(),
                                 [(42, 'Test faction')])

    def test_airflow_default_writes_files_and_sql_without_cloud_access(self):
        run_pipeline.main(pipeline_id=self.pipeline_id)
        self.assert_files()
        self.assert_database()

    def test_cli_path_only(self):
        result = CliRunner().invoke(cli.main, ['run', self.pipeline_id, '--dump-to-path'])
        self.assertEqual(result.exit_code, 0, result.exception)
        self.assert_files()
        self.database.assert_not_called()

    def test_cli_exposes_only_local_and_sql_destinations(self):
        runner = CliRunner(mix_stderr=False)
        help_text = runner.invoke(cli.main, ['run', '--help']).output
        self.assertIn('--dump-to-path', help_text)
        self.assertIn('--dump-to-db', help_text)
        self.assertNotIn('--dump-to-storage', help_text)
        result = runner.invoke(cli.main, ['list', '--full', '--filter-pipeline-ids', self.pipeline_id])
        self.assertEqual(result.exit_code, 0, result.exception)
        pipeline, = json.loads(result.stdout)
        self.assertEqual(pipeline['storage_path'], str(self.output))
        self.assertEqual(pipeline['table_name'], 'knesset_kns_faction')
        self.assertNotIn('storage_url', pipeline)

    def test_cli_database_only(self):
        result = CliRunner().invoke(cli.main, ['run', self.pipeline_id, '--dump-to-db'])
        self.assertEqual(result.exit_code, 0, result.exception)
        self.assert_database()
        self.assertFalse(self.output.exists())

    def test_empty_feed_cleans_up_without_cloud_access(self):
        run_pipeline.main(pipeline_id=self.pipeline_id)
        self.rows = []
        run_pipeline.main(pipeline_id=self.pipeline_id)
        self.assertFalse(self.output.exists())
        self.assertFalse(inspect(self.engine).has_table('knesset_kns_faction'))
        self.assertNotIn('KNS_Faction', inspect(self.engine).get_view_names())

    def test_empty_database_only_run_keeps_files(self):
        run_pipeline.main(self.pipeline_id, dump_to_path=True)
        self.rows = []
        run_pipeline.main(self.pipeline_id, dump_to_db=True)
        self.assert_files()

    def test_run_all_uses_local_freshness_and_respects_filter(self):
        run_pipeline.run_all(filter_pipeline_ids=self.pipeline_id)
        self.assert_files()
        self.database.assert_not_called()
        self.feed.reset_mock()
        run_pipeline.run_all(filter_pipeline_ids=self.pipeline_id)
        self.feed.assert_not_called()
        os.utime(self.output / 'datapackage.json', (0, 0))
        run_pipeline.run_all(filter_pipeline_ids=self.pipeline_id)
        self.feed.assert_called()

    def test_run_all_resumes_an_xml_feed_before_publishing(self):
        def page(row_id, next_link=''):
            return 200, (
                '<?xml version="1.0" encoding="utf-8"?><feed><entry><id>vote</id><content><m:properties>'
                f'<d:result_type_id m:type="Edm.Int32">{row_id}</d:result_type_id>'
                '<d:result_type_name>Test</d:result_type_name></m:properties></content></entry>'
                f'{next_link}</feed>'
            ).encode()

        pipeline_id = 'votes/vote_result_type'
        output = Path(config.KNESSET_PIPELINES_DATA_PATH) / pipeline_id / 'vote_result_type.csv'
        first = page(1, '<link rel="next" href="https://example.test/next"/>')
        self.feed.side_effect = [first, run_pipeline.RequestThrottledException()] * 3
        run_pipeline.run_all(filter_pipeline_ids=pipeline_id)
        self.assertFalse(output.exists())
        self.feed.side_effect = [page(2)] * 3
        run_pipeline.run_all(filter_pipeline_ids=pipeline_id)
        self.assertEqual(self.feed.call_args.args[0], 'https://example.test/next')
        with output.open() as f:
            self.assertEqual([row['result_type_id'] for row in csv.DictReader(f)], ['1', '2'])
