from datapackage_pipelines.lib.load_resource import ResourceLoader
from datapackage_pipelines_knesset.common import get_knesset_data_url_or_path
import os


class KnessetResourceLoader(ResourceLoader):

    def __init__(self, **kwargs):
        super(KnessetResourceLoader, self).__init__()
        self.parameters.update(**kwargs)
        if self.parameters.get('path'):
            path = self.parameters.pop('path')
            app = self.parameters.pop('app') if self.parameters.get('app') else 'pipelines'
            roots = {'pipelines': '', 'committees': 'committees/dist', 'people': 'people'}
            if app in roots:
                self.parameters['url'] = get_knesset_data_url_or_path(os.path.join(roots[app], path), use_data=True)
        # logging.info(self.parameters)

    def process_datapackage(self, dp_):
        # logging.info(dp_.descriptor)
        return super(KnessetResourceLoader, self).process_datapackage(dp_)


if __name__ == '__main__':
    KnessetResourceLoader()()
