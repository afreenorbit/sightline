# Deploying SiteParakh to AWS

One idempotent script builds the container, creates or updates every resource, and prints the URL. Re-run it to ship a new version.

```bash
python deploy/aws/deploy.py              # build + push image, create/update everything
python deploy/aws/deploy.py --no-build   # infrastructure / config only
python deploy/aws/deploy.py --region us-east-1
```

**Needs:** Docker (with `buildx`), AWS credentials with rights to create the resources below, and `ANTHROPIC_API_KEY` (or `CLAUDE_API_KEY`) in `.env` or the environment. **Use an IAM user or SSO role, not the root account.**

The script writes resource IDs to `deploy/aws/state.json` (git-ignored) and ends by printing:

```
App   https://dxxxxxxxx.cloudfront.net/
MCP   https://dxxxxxxxx.cloudfront.net/mcp
Docs  https://dxxxxxxxx.cloudfront.net/docs
```

## Live deployment

**https://dzmiyttaowyci.cloudfront.net** (ap-south-1). MCP at `/mcp`, API docs at `/docs`. Re-running `deploy.py` from a machine with the owner's AWS access updates it in place; resource IDs are in `deploy/aws/state.json` (git-ignored).

**Auto-deploy (active):** `.github/workflows/deploy.yml` runs the offline tests on every push to `main`, then builds the image, updates the Lambda, syncs `sightline/web/assets` and invalidates CloudFront. It authenticates with GitHub OIDC (no stored keys) through the role created once by `python deploy/aws/github_oidc.py`, which can only touch this app's ECR repo, Lambda, web bucket and distribution.

## What it creates (region default `ap-south-1`, Mumbai)

| Resource | Name | Settings |
|---|---|---|
| SSM Parameter Store | `/sightline/anthropic_api_key` | SecureString. The Lambda reads it at cold start. The key is never in the image, env vars or the repo |
| S3 (data) | `sightline-data-<account>-<region>` | Label photos (stored only after face blur). Public access blocked, SSE-S3, `images/` expire after 90 days |
| S3 (web) | `sightline-web-<account>-<region>` | Hero video and poster. Public access blocked; readable only by this CloudFront distribution (OAC) |
| DynamoDB | `sightline` | On-demand, `pk`/`sk` single table, point-in-time recovery on |
| ECR | `sightline` | Container image (`public.ecr.aws/lambda/python:3.12` base), scan on push |
| IAM role | `sightline-lambda` | Basic execution + an inline policy limited to `textract:DetectDocumentText`, `rekognition:DetectFaces`, this table, this bucket and this parameter |
| Lambda | `sightline` | Container image, 2048 MB, 90 s timeout, `STORE=aws`, Function URL (auth NONE, but it rejects requests without the secret origin header) |
| CloudWatch Logs | `/aws/lambda/sightline` | 14-day retention |
| CloudFront | one distribution | `/assets/*` → web bucket (cached); `/*` → Function URL (no cache, all methods, 60 s origin timeout) with the `x-origin-verify` header |

## Why it is shaped like this

- **One Lambda for app, API and MCP.** The web UI, REST routes and MCP endpoint share the same functions, so one image keeps them in step. The MCP server runs in stateless JSON mode, which suits Lambda's request/response model. A per-event-loop session manager (`McpEndpoint` in `sightline/api.py`) lets it survive many invocations in one container.
- **CloudFront in front.** It gives one HTTPS URL. It serves the 5.5 MB hero video from S3, since Lambda responses are capped at 6 MB. Its secret origin header stops anyone bypassing it to call the Function URL directly.
- **No API key in the image.** `sightline/config.py` reads `ANTHROPIC_KEY_PARAM` from SSM with decryption at cold start.

## Testing the image locally first

The Lambda base image includes the runtime interface emulator:

```bash
docker build --platform linux/amd64 -f deploy/aws/Dockerfile -t sightline:local .
docker run --rm -p 9055:8080 -e STORE=local -e OFFLINE=1 -e VAR_DIR=/tmp/var -e PRIVACY_PROVIDER=opencv sightline:local
curl -s localhost:9055/2015-03-31/functions/function/invocations -d '{"version":"2.0","rawPath":"/healthz","rawQueryString":"","headers":{"host":"x"},"requestContext":{"http":{"method":"GET","path":"/healthz","sourceIp":"1.2.3.4"}},"body":null,"isBase64Encoded":false}'
```

We ran this before deploying: `/healthz`, two `POST /v1/verify` calls (PASS for the DG set, FAIL "wrong place" for the chiller), `tools/list` on `/mcp` twice in a row, and the web UI all returned 200. The image is 1.34 GB.

## Cost

With no traffic, the only standing costs are a few cents a month: S3 storage, the ECR image (about 0.5 GB compressed) and one SSM parameter (free tier). Per check, the API spend is about $0.004 (see the main README), plus Lambda time of roughly 6 s × 2 GB ≈ $0.0002. The Lambda has a reserved concurrency of 20 (`RESERVED_CONCURRENCY` in `deploy.py`), which caps how many requests, and so how many paid model calls, can run at once; a page load makes about eight short requests, so this stays well above normal use. Set an AWS Budget alert and an Anthropic Console spend limit before sharing the URL.

## Tear down

Delete in this order: CloudFront distribution (disable, wait, delete) → Lambda + Function URL → ECR repo → DynamoDB table → both S3 buckets (empty them first) → IAM role `sightline-lambda` → SSM parameter → log group. IDs are in `deploy/aws/state.json`.
