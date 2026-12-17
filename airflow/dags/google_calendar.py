from airflow import DAG
from airflow.utils.dates import days_ago
from airflow.operators.python import PythonOperator

from knesset_data_pipelines.google_calendar import knesset_events
from knesset_data_pipelines.config import AIRFLOW_DEFAULT_EMAILS


dag_kwargs = dict(
    default_args={
        'owner': 'airflow',
    },
    # hourly, the Knesset agenda changes on short notice
    schedule_interval='25 * * * *',
    start_date=days_ago(1),
    catchup=False,
    max_active_runs=1,
)


with DAG('google_calendar.knesset_events', **dag_kwargs) as dag:
    PythonOperator(
        python_callable=knesset_events.main,
        task_id='knesset_events',
        email=AIRFLOW_DEFAULT_EMAILS,
    )
