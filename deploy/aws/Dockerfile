# SiteParakh API + MCP + web UI as one AWS Lambda container image.
FROM public.ecr.aws/lambda/python:3.12

COPY requirements.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

# code, config and the demo project / sample photos / recorded responses for the sample photos
COPY sightline ${LAMBDA_TASK_ROOT}/sightline
COPY config ${LAMBDA_TASK_ROOT}/config
COPY data/projects ${LAMBDA_TASK_ROOT}/data/projects
COPY data/bis_snapshot ${LAMBDA_TASK_ROOT}/data/bis_snapshot
COPY data/images ${LAMBDA_TASK_ROOT}/data/images
COPY data/truth ${LAMBDA_TASK_ROOT}/data/truth
COPY data/recordings ${LAMBDA_TASK_ROOT}/data/recordings
COPY cache ${LAMBDA_TASK_ROOT}/cache

ENV STORE=aws CACHE_WRITE=0 VAR_DIR=/tmp/var SIGHTLINE_PUBLIC=1 PYTHONUTF8=1
CMD ["sightline.api.handler"]
