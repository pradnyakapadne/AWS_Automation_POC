FROM public.ecr.aws/lambda/python@sha256:9935ca3dbb043ffd9655914870cb24ee6700649cb69782761c630a5c4d490eb6
COPY requirements.lock ${LAMBDA_TASK_ROOT}/requirements.lock
RUN python -m pip install --no-cache-dir --timeout 120 --require-hashes -r requirements.lock --target "${LAMBDA_TASK_ROOT}"
COPY src ${LAMBDA_TASK_ROOT}/src
COPY config.yaml ${LAMBDA_TASK_ROOT}/config.yaml
COPY email-template.html ${LAMBDA_TASK_ROOT}/email-template.html
COPY policies.yml ${LAMBDA_TASK_ROOT}/policies.yml
CMD ["src.handler.handler"]
