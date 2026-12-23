import csv
import json
import re
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from knesset_data_pipelines import run_pipeline


class VoteFeed:
    def __init__(self, change=None):
        self.ids = [1, 3, 7]
        self.change = change
        self.max_id_requests = 0
        self.scans = 0

    def request(self, url, params, timeout, proxies):
        query = {**params, **{k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}}
        if query['$orderby'] == 'Id desc':
            self.max_id_requests += 1
            assert str(query['$top']) == '1'
            page = {'value': [{'Id': i} for i in self.ids[-1:]]}
        else:
            skip = int(query.get('$skip', 0))
            if not skip:
                self.scans += 1
            elif skip == 2 and self.change == 'append':
                self.ids.append(self.ids[-1] + 1)
            elif skip == 2 and self.change == 'delete':
                self.ids.remove(3)
                self.change = None
            ids = self.ids
            if '$filter' in query:
                bound = int(re.fullmatch(r'Id le (-?\d+)', query['$filter']).group(1))
                ids = [i for i in ids if i <= bound]
            page = {'value': [{'Id': i} for i in ids[skip:skip + 2]]}
            if query.get('$count') == 'true':
                page['@odata.count'] = len(ids) + int(self.change == 'wrong count')
        return 200, json.dumps(page).encode()


class ODataRowCountTests(unittest.TestCase):
    def run_import(self, feed, directory):
        params = {'service-name': 'api', 'method-name': 'KNS_PlenumVoteResult',
                  'bound-by-id': True,
                  'fields': {'Id': {'source': '{name}', 'type': 'integer', 'primaryKey': True}}}
        with patch.object(run_pipeline, 'get_response_content', side_effect=feed.request):
            run_pipeline._run_pipeline('test', 'knesset/test', directory, params,
                                       None, 'votes', dump_to_path=True, dump_to_db=False)

    def read_ids(self, directory):
        with (Path(directory) / 'votes.csv').open() as f:
            return [int(row['Id']) for row in csv.DictReader(f)]

    def test_appended_votes_wait_for_next_run(self):
        feed = VoteFeed('append')
        with tempfile.TemporaryDirectory() as directory:
            self.run_import(feed, directory)
            self.assertEqual(self.read_ids(directory), [1, 3, 7])
            self.assertEqual(feed.max_id_requests, 1)
            feed.change = None
            self.run_import(feed, directory)
            self.assertEqual(self.read_ids(directory), feed.ids)

    def test_deletion_discards_incomplete_pass_before_publishing(self):
        feed = VoteFeed('delete')
        with tempfile.TemporaryDirectory() as directory:
            self.run_import(feed, directory)
            self.assertEqual(self.read_ids(directory), [1, 7])
            self.assertGreaterEqual(feed.scans, 4)

    def test_persistent_mismatch_preserves_previous_output(self):
        feed = VoteFeed()
        with tempfile.TemporaryDirectory() as directory:
            self.run_import(feed, directory)
            feed.scans = 0
            feed.ids.append(9)
            feed.change = 'wrong count'
            with self.assertRaisesRegex(Exception, 'invalid rows count'):
                self.run_import(feed, directory)
            self.assertEqual(feed.scans, 5)
            self.assertEqual(self.read_ids(directory), [1, 3, 7])

    def test_unbounded_list_feed_still_works_without_a_count(self):
        params = {'service-name': 'api', 'method-name': 'ListFeed',
                  'fields': {'Id': {'source': '{name}', 'type': 'integer', 'primaryKey': True}}}
        pages = [(200, b'[{"Id": 2}]'), (200, b'[]')]
        stats = defaultdict(int)
        with patch.object(run_pipeline, 'get_response_content', side_effect=pages):
            rows = list(run_pipeline.add_dataservice_collection_resource(params, stats=stats))
        self.assertEqual([item['row']['Id'] for item in rows], [2])
        self.assertEqual(stats['rows'], 1)
