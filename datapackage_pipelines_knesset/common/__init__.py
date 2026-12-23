import os


PUBLIC_DATA_URL = 'https://production.oknesset.org/pipelines/data/'


def get_knesset_data_url_or_path(path, use_data=False):
    """Resolve a path relative to the shared data directory for reading."""
    if use_data and os.environ.get('KNESSET_PIPELINES_DATA_PATH'):
        return os.path.join(os.environ['KNESSET_PIPELINES_DATA_PATH'], path)
    return PUBLIC_DATA_URL + path
