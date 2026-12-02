# Finance Tracker (VERSION 2.0 SOON)

A containerised Python API deployed on AWS ECS Fargate with Terraform.


## Stack

- FastAPI (Python)
- AWS ECS Fargate
- AWS RDS (Postgresql)
- Terraform
- GitHub Actions


## Project Structure

- `app/` — FastAPI application and Dockerfile
- `infra/` — Terraform modules for networking, RDS, and ECS
- `scripts/` — deploy and destroy scripts


## Concepts

**Containerisation** — Dockerfile, building an image, running an app in a container

**CI/CD** — Automated build, push, and deploy on every commit using OIDC instead of hardcoded credentials

**Infrastructure as Code** — Cloud resources defined in Terraform modules with remote state management

**Networking** — VPC, public/private subnets, security groups. RDS sits in private subnets with no internet access

**IAM / Least Privilege** — Task execution role scoped to only what ECS needs, no over-permissioned roles

**Managed Services** — ECS Fargate runs containers without managing servers, RDS manages the database


## Deploy

1. Create a S3 bucket and DynamoDB table for Terraform state
2. Add `AWS_ROLE_ARN` to GitHub secrets
3. Push to main — pipeline handles the rest

## Destroy

```bash
bash scripts/destroy.sh
```

<img width="3840" height="3176" alt="outflow-architecture" src="https://github.com/user-attachments/assets/d7b687c5-aef3-4a02-80ea-17d398f604bc" />

## Tests

Unit tests need no database:

```bash
.venv/bin/python -m pytest -q
```

Integration tests need a disposable PostgreSQL database. Start one locally with:

```bash
docker run --rm --name outflow-test-db \
  -e POSTGRES_USER=financeadmin \
  -e POSTGRES_PASSWORD=test_password \
  -e POSTGRES_DB=financetracker_test \
  -p 5433:5432 \
  postgres:16
```

Then run only the integration tests against it:

```bash
RUN_INTEGRATION=1 \
TEST_DB_HOST=localhost TEST_DB_PORT=5433 \
TEST_DB_NAME=financetracker_test \
TEST_DB_USER=financeadmin TEST_DB_PASSWORD=test_password \
.venv/bin/python -m pytest -m integration -q
```

The suite refuses to run if `TEST_DB_NAME` does not contain `test` or matches the application's `DB_NAME`. CI uses the same environment variables with its PostgreSQL service container.
