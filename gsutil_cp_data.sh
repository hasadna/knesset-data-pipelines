#!/usr/bin/env bash

gsutil cp "gs://${KNESSET_DATA_PIPELINES_BUCKET:?Set the source bucket}/data/${1:?Specify a package path}/*" "data/${1}/"
