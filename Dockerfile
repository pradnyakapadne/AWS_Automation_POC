# Digest is supplied through the reviewed base-image lock by the build script.
ARG BASE_IMAGE=public.ecr.aws/lambda/python@sha256:9935ca3dbb043ffd9655914870cb24ee6700649cb69782761c630a5c4d490eb6
FROM ${BASE_IMAGE}
COPY requirements.lock ${LAMBDA_TASK_ROOT}/requirements.lock
RUN python -m pip install --no-cache-dir --require-hashes -r requirements.lock --target "${LAMBDA_TASK_ROOT}"
COPY src ${LAMBDA_TASK_ROOT}/src
CMD ["src.scanner.handler.handler"]
