# Knesset Data Pipelines Airflow

This is the Airflow implementation of the Knesset Data Pipelines project.

The Airflow project is defined under `airflow` subdirectory of knesset-data-pipelines, all the following commands are
assumed to run from this subdirectory.

The airflow pipelines themselves can all run locally using the knesset-data-pipelines CLI, so there is no need to
install Airflow unless you want to check some Airflow specific detail.

## Local Development

Prerequisites:

* Python 3.8 + [uv](https://pypi.org/project/uv/)
* Docker Compose

Create virtualenv and install dependencies

```
uv sync
```

Start a Database:

```
docker compose up -d db
```

Run commands from the CLI:

```
uv run knesset-data-pipelines --help
```

Depending on the specific command, you will probably need to run dependant pipelines or download some packages or
data to the database.

## Pipeline outputs

The scheduled dataservice tasks and `knesset-data-pipelines run` write a CSV and
`datapackage.json` under `KNESSET_PIPELINES_DATA_PATH` and refresh PostgreSQL.
Pass `--dump-to-path` or `--dump-to-db` to select just one output. An empty
feed clears the selected outputs. The former `--dump-to-storage` option has
been removed. These tasks require no Google Cloud credentials.

`run-all` writes files only. It skips local packages whose descriptor was
updated within the last 24 hours. Legacy DPP pods read the same files under
`/pipelines/data` that the scheduler writes under `/data`. Keep both mounts
on the same volume. The separate Drive and Calendar tasks still use
`GOOGLE_SERVICE_ACCOUNT_JSON`.

Run the offline regression tests from this directory after `uv sync`.

```
uv run --locked python -m unittest discover -s tests -b
```

## Local Airflow Development

Use the following steps only if you need to check some Airflow specific functionality, most of the times it won't
be necessary.

Install the Airflow system dependencies: https://airflow.apache.org/docs/apache-airflow/stable/installation.html#system-dependencies

Install the project Airflow dependencies:

```
bin/pip_install_airflow.sh
```

Create a `.env` file with the following contents:

```
export AIRFLOW_HOME=$(pwd)/.airflow
export AIRFLOW__CORE__DAGS_FOLDER=$(pwd)/dags
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export AIRFLOW__CORE__LOAD_DEFAULT_CONNECTIONS=False
export AIRFLOW__CORE__DAG_DISCOVERY_SAFE_MODE=False
export SQLALCHEMY_SILENCE_UBER_WARNING=1
```

Initialize the Airflow DB and create an admin user:

```
. venv/bin/activate &&\
. .env &&\
airflow db init &&\
airflow users create --username admin --firstname Admin --lastname Adminski \
    --role Admin --password 12345678 --email admin@localhost
```

Start the Airflow web server:

```
. venv/bin/activate && . .env && airflow webserver --port 8080
```

In a new terminal, start the Airflow scheduler:

```
. venv/bin/activate && . .env && airflow scheduler
```

Access the airflow webserver at [http://localhost:8080](http://localhost:8080) login using admin / 12345678

## Using docker-compose

```
docker-compose up -d --build
```
