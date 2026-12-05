"""Deploy SiteParakh to AWS (idempotent: re-run to update).

  python deploy/aws/deploy.py            # build + push image, create/update everything, print the URL
  python deploy/aws/deploy.py --no-build # infra only

Creates, in one region (default ap-south-1, Mumbai):
  SSM Parameter Store  /sightline/anthropic_api_key   SecureString, read by Lambda at cold start (never in the image)
  S3   sightline-data-<acct>-<region>   private: label photos (images/...)
  S3   sightline-web-<acct>-<region>    private: large static assets (hero video), served only through CloudFront (OAC)
  DynamoDB  sightline                   on-demand single table: readings, results, review decisions, action log
  ECR  sightline                        container image
  IAM  sightline-lambda                 least-privilege execution role
  Lambda  sightline                     FastAPI REST + MCP (/mcp) + web UI, via Mangum; Function URL
  CloudFront                            HTTPS front door; adds a secret origin header so the Function URL is not usable directly
  CloudWatch Logs                       14-day retention
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import secrets
import subprocess
import sys
import time

import boto3
from botocore.exceptions import ClientError

ROOT = pathlib.Path(__file__).resolve().parents[2]
NAME = "sightline"
PARAM = "/sightline/anthropic_api_key"
RESERVED_CONCURRENCY = 20
CACHING_DISABLED = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
CACHING_OPTIMIZED = "658327ea-f89d-4fab-a63d-7e88639e58f6"
ALL_VIEWER_EXCEPT_HOST = "b689b0a8-53d0-40ab-baf2-68738e2966ac"


def log(*a):
    print("·", *a, flush=True)


def deep_merge(base, over):
    """Overlay `over` on `base`: dicts merge key by key; equal-length lists of dicts merge item by item."""
    if isinstance(base, dict) and isinstance(over, dict):
        return {**base, **{k: deep_merge(base[k], v) if k in base else v for k, v in over.items()}}
    if isinstance(base, list) and isinstance(over, list) and all(isinstance(x, dict) for x in base + over):
        key = next((k for k in ("Id", "PathPattern") if all(k in x for x in base + over)), None)
        if key:  # origins / cache behaviours: match by name, never by position
            by = {b[key]: b for b in base}
            return [deep_merge(by[o[key]], o) if o[key] in by else o for o in over]
        if len(base) == len(over):
            return [deep_merge(b, o) for b, o in zip(base, over)]
    return over


def read_key() -> str:
    for name in ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY"):
        if os.getenv(name, "").strip():
            return os.environ[name].strip()
    env = ROOT / ".env"
    if not env.exists():
        sys.exit("Set ANTHROPIC_API_KEY (or CLAUDE_API_KEY) in the environment or in .env")
    for line in env.read_text(encoding="utf-8").splitlines():
        k, _, v = line.partition("=")
        if k.strip() in {"ANTHROPIC_API_KEY", "CLAUDE_API_KEY"} and v.strip():
            return v.strip().strip('"').strip("'")
    sys.exit("No ANTHROPIC_API_KEY / CLAUDE_API_KEY in .env")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", default=os.getenv("AWS_REGION", "ap-south-1"))
    ap.add_argument("--no-build", action="store_true")
    a = ap.parse_args()
    region = a.region
    sess = boto3.Session(region_name=region)
    acct = sess.client("sts").get_caller_identity()["Account"]
    data_bucket, web_bucket = f"{NAME}-data-{acct}-{region}", f"{NAME}-web-{acct}-{region}"
    state_p = ROOT / "deploy" / "aws" / "state.json"
    state = json.loads(state_p.read_text()) if state_p.exists() else {}

    # ---------------------------------------------------------------- secret
    ssm = sess.client("ssm")
    ssm.put_parameter(Name=PARAM, Value=read_key(), Type="SecureString", Overwrite=True,
                      Description="Claude API key for SiteParakh (read by Lambda at cold start)")
    log("SSM parameter", PARAM, "(SecureString) set")

    # ---------------------------------------------------------------- buckets
    s3 = sess.client("s3")
    for b in (data_bucket, web_bucket):
        try:
            s3.head_bucket(Bucket=b)
        except ClientError:
            s3.create_bucket(Bucket=b, CreateBucketConfiguration={"LocationConstraint": region})
            log("created bucket", b)
        s3.put_public_access_block(Bucket=b, PublicAccessBlockConfiguration={
            "BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
        s3.put_bucket_encryption(Bucket=b, ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
    s3.put_bucket_lifecycle_configuration(Bucket=data_bucket, LifecycleConfiguration={"Rules": [{
        "ID": "expire-demo-photos", "Status": "Enabled", "Filter": {"Prefix": "images/"}, "Expiration": {"Days": 90}}]})
    for f in (ROOT / "sightline" / "web" / "assets").iterdir():
        ct = {".webm": "video/webm", ".jpg": "image/jpeg", ".png": "image/png"}.get(f.suffix, "application/octet-stream")
        s3.upload_file(str(f), web_bucket, f"assets/{f.name}", ExtraArgs={"ContentType": ct, "CacheControl": "public, max-age=86400"})
    log("uploaded web assets to", web_bucket)

    # ---------------------------------------------------------------- DynamoDB
    ddb = sess.client("dynamodb")
    try:
        ddb.describe_table(TableName=NAME)
    except ddb.exceptions.ResourceNotFoundException:
        ddb.create_table(TableName=NAME, BillingMode="PAY_PER_REQUEST",
                         AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}],
                         KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}])
        ddb.get_waiter("table_exists").wait(TableName=NAME)
        log("created DynamoDB table", NAME)
    try:
        ddb.update_continuous_backups(TableName=NAME, PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": True})
    except ClientError:
        pass

    # ---------------------------------------------------------------- ECR + image
    ecr = sess.client("ecr")
    try:
        repo = ecr.describe_repositories(repositoryNames=[NAME])["repositories"][0]
    except ecr.exceptions.RepositoryNotFoundException:
        repo = ecr.create_repository(repositoryName=NAME, imageScanningConfiguration={"scanOnPush": True})["repository"]
        ecr.put_lifecycle_policy(repositoryName=NAME, lifecyclePolicyText=json.dumps({"rules": [{
            "rulePriority": 1, "description": "keep last 5", "selection": {"tagStatus": "any", "countType": "imageCountMoreThan", "countNumber": 5},
            "action": {"type": "expire"}}]}))
        log("created ECR repo", NAME)
    uri = repo["repositoryUri"]
    tag = state.get("tag", "v0")
    if not a.no_build:
        tag = time.strftime("v%Y%m%d%H%M%S")
        tok = ecr.get_authorization_token()["authorizationData"][0]
        import base64

        user, pw = base64.b64decode(tok["authorizationToken"]).decode().split(":", 1)
        subprocess.run(["docker", "login", "--username", user, "--password-stdin", tok["proxyEndpoint"]], input=pw.encode(), check=True,
                       stdout=subprocess.DEVNULL)
        subprocess.run(["docker", "buildx", "build", "--platform", "linux/amd64", "--provenance=false", "-f", "deploy/aws/Dockerfile",
                        "-t", f"{uri}:{tag}", "--load", "."], cwd=ROOT, check=True)
        subprocess.run(["docker", "push", f"{uri}:{tag}"], check=True)
        log("pushed", f"{uri}:{tag}")
    image = f"{uri}:{tag}"

    # ---------------------------------------------------------------- IAM role
    iam = sess.client("iam")
    role_name = f"{NAME}-lambda"
    trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "sts:AssumeRole"}]}
    try:
        role_arn = iam.get_role(RoleName=role_name)["Role"]["Arn"]
    except iam.exceptions.NoSuchEntityException:
        role_arn = iam.create_role(RoleName=role_name, AssumeRolePolicyDocument=json.dumps(trust),
                                   Description="SiteParakh Lambda execution role (least privilege)")["Role"]["Arn"]
        log("created role", role_name)
        time.sleep(10)
    policy = {"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
         "Resource": f"arn:aws:logs:{region}:{acct}:log-group:/aws/lambda/{NAME}*"},
        {"Effect": "Allow", "Action": ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query"],
         "Resource": f"arn:aws:dynamodb:{region}:{acct}:table/{NAME}"},
        {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject"], "Resource": f"arn:aws:s3:::{data_bucket}/images/*"},
        {"Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": f"arn:aws:s3:::{data_bucket}"},
        {"Effect": "Allow", "Action": ["textract:DetectDocumentText"], "Resource": "*"},
        {"Effect": "Allow", "Action": ["rekognition:DetectFaces"], "Resource": "*"},
        {"Effect": "Allow", "Action": ["ssm:GetParameter"], "Resource": f"arn:aws:ssm:{region}:{acct}:parameter{PARAM}"},
        {"Effect": "Allow", "Action": ["kms:Decrypt"], "Resource": "*", "Condition": {"StringEquals": {"kms:ViaService": f"ssm.{region}.amazonaws.com"}}},
    ]}
    iam.put_role_policy(RoleName=role_name, PolicyName=f"{NAME}-least-privilege", PolicyDocument=json.dumps(policy))

    # ---------------------------------------------------------------- Lambda
    lam = sess.client("lambda")
    origin_secret = state.get("origin_secret") or secrets.token_urlsafe(32)
    env = {"Variables": {"STORE": "aws", "DDB_TABLE": NAME, "S3_BUCKET": data_bucket, "ANTHROPIC_KEY_PARAM": PARAM,
                         "ORIGIN_VERIFY_SECRET": origin_secret, "SIGHTLINE_PUBLIC": "1", "CACHE_WRITE": "0", "VAR_DIR": "/tmp/var",
                         "MODEL_READ": "claude-haiku-5-5", "MODEL_FALLBACK": "claude-sonnet-5-5", "BIS_MODE": "snapshot"}}
    try:
        lam.get_function(FunctionName=NAME)
        lam.update_function_code(FunctionName=NAME, ImageUri=image)
        lam.get_waiter("function_updated_v2").wait(FunctionName=NAME)
        lam.update_function_configuration(FunctionName=NAME, Role=role_arn, Timeout=90, MemorySize=2048, Environment=env)
        log("updated Lambda", NAME)
    except lam.exceptions.ResourceNotFoundException:
        for i in range(6):
            try:
                lam.create_function(FunctionName=NAME, PackageType="Image", Code={"ImageUri": image}, Role=role_arn, Timeout=90,
                                    MemorySize=2048, Architectures=["x86_64"], Environment=env,
                                    Description="SiteParakh: install-time equipment check (REST + MCP + UI)")
                break
            except ClientError as e:  # role propagation
                if "role" in str(e).lower() and i < 5:
                    time.sleep(8)
                    continue
                raise
        log("created Lambda", NAME)
    lam.get_waiter("function_updated_v2").wait(FunctionName=NAME)
    # Spend ceiling for a public URL: at most RESERVED_CONCURRENCY requests run at once, so paid model calls cannot
    # fan out without limit. A page load makes about eight short requests, so the cap stays well above one visitor.
    lam.put_function_concurrency(FunctionName=NAME, ReservedConcurrentExecutions=RESERVED_CONCURRENCY)
    log("reserved concurrency", RESERVED_CONCURRENCY)
    logs = sess.client("logs")
    try:
        logs.create_log_group(logGroupName=f"/aws/lambda/{NAME}")
    except logs.exceptions.ResourceAlreadyExistsException:
        pass
    logs.put_retention_policy(logGroupName=f"/aws/lambda/{NAME}", retentionInDays=14)

    try:
        fu = lam.get_function_url_config(FunctionName=NAME)
    except lam.exceptions.ResourceNotFoundException:
        fu = lam.create_function_url_config(FunctionName=NAME, AuthType="NONE", InvokeMode="BUFFERED")
        for sid, action, extra in [("url-invoke", "lambda:InvokeFunctionUrl", {"FunctionUrlAuthType": "NONE"}),
                                   ("url-invoke-fn", "lambda:InvokeFunction", {"InvokedViaFunctionUrl": True})]:
            try:
                lam.add_permission(FunctionName=NAME, StatementId=sid, Action=action, Principal="*", **extra)
            except (ClientError, TypeError) as e:
                log("permission", sid, "skipped:", str(e)[:120])
    fn_host = fu["FunctionUrl"].split("://", 1)[1].rstrip("/")
    log("function URL host", fn_host, "(blocked without the CloudFront origin header)")

    # ---------------------------------------------------------------- CloudFront
    cf = sess.client("cloudfront")
    oac_id = state.get("oac_id")
    if not oac_id:
        oac_id = cf.create_origin_access_control(OriginAccessControlConfig={
            "Name": f"{NAME}-web-oac-{acct}", "SigningProtocol": "sigv4", "SigningBehavior": "always",
            "OriginAccessControlOriginType": "s3", "Description": "SiteParakh web assets"})["OriginAccessControl"]["Id"]
    dist_cfg = {
        "CallerReference": state.get("cf_ref") or f"{NAME}-{int(time.time())}",
        "Comment": "SiteParakh", "Enabled": True, "HttpVersion": "http2and3", "PriceClass": "PriceClass_200",
        "Origins": {"Quantity": 2, "Items": [
            {"Id": "api", "DomainName": fn_host, "OriginPath": "",
             "CustomHeaders": {"Quantity": 1, "Items": [{"HeaderName": "x-origin-verify", "HeaderValue": origin_secret}]},
             "CustomOriginConfig": {"HTTPPort": 80, "HTTPSPort": 443, "OriginProtocolPolicy": "https-only",
                                    "OriginSslProtocols": {"Quantity": 1, "Items": ["TLSv1.2"]},
                                    "OriginReadTimeout": 60, "OriginKeepaliveTimeout": 5}},
            {"Id": "web", "DomainName": f"{web_bucket}.s3.{region}.amazonaws.com", "OriginPath": "",
             "S3OriginConfig": {"OriginAccessIdentity": ""}, "OriginAccessControlId": oac_id,
             "CustomHeaders": {"Quantity": 0}},
        ]},
        "DefaultCacheBehavior": {
            "TargetOriginId": "api", "ViewerProtocolPolicy": "redirect-to-https", "Compress": True,
            "AllowedMethods": {"Quantity": 7, "Items": ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"],
                               "CachedMethods": {"Quantity": 2, "Items": ["GET", "HEAD"]}},
            "CachePolicyId": CACHING_DISABLED, "OriginRequestPolicyId": ALL_VIEWER_EXCEPT_HOST},
        "CacheBehaviors": {"Quantity": 1, "Items": [{
            "PathPattern": "/assets/*", "TargetOriginId": "web", "ViewerProtocolPolicy": "redirect-to-https", "Compress": False,
            "AllowedMethods": {"Quantity": 2, "Items": ["GET", "HEAD"], "CachedMethods": {"Quantity": 2, "Items": ["GET", "HEAD"]}},
            "CachePolicyId": CACHING_OPTIMIZED}]},
    }
    dist_id = state.get("dist_id")
    if dist_id:
        cur = cf.get_distribution_config(Id=dist_id)
        dist_cfg["CallerReference"] = cur["DistributionConfig"]["CallerReference"]
        # deep-merge onto the live config: CloudFront fills in many defaults (SmoothStreaming, FieldLevelEncryption,
        # ...) that an update must send back, so a shallow replace of the behaviours is rejected
        merged = deep_merge(cur["DistributionConfig"], dist_cfg)
        d = cf.update_distribution(Id=dist_id, IfMatch=cur["ETag"], DistributionConfig=merged)["Distribution"]
        log("updated CloudFront", dist_id)
    else:
        d = cf.create_distribution(DistributionConfig=dist_cfg)["Distribution"]
        dist_id = d["Id"]
        log("created CloudFront", dist_id, "(takes a few minutes to deploy)")
    domain = d["DomainName"]
    s3.put_bucket_policy(Bucket=web_bucket, Policy=json.dumps({"Version": "2012-10-17", "Statement": [{
        "Sid": "CloudFrontOAC", "Effect": "Allow", "Principal": {"Service": "cloudfront.amazonaws.com"}, "Action": "s3:GetObject",
        "Resource": f"arn:aws:s3:::{web_bucket}/assets/*",
        "Condition": {"StringEquals": {"AWS:SourceArn": f"arn:aws:cloudfront::{acct}:distribution/{dist_id}"}}}]}))
    if state.get("dist_id"):
        cf.create_invalidation(DistributionId=dist_id, InvalidationBatch={"Paths": {"Quantity": 1, "Items": ["/*"]},
                                                                          "CallerReference": str(time.time())})

    state.update({"region": region, "tag": tag, "origin_secret": origin_secret, "oac_id": oac_id, "dist_id": dist_id,
                  "cf_ref": dist_cfg["CallerReference"], "url": f"https://{domain}", "data_bucket": data_bucket, "web_bucket": web_bucket})
    state_p.write_text(json.dumps(state, indent=1))
    print(f"\nSiteParakh: https://{domain}\nMCP:       https://{domain}/mcp\nAPI docs:  https://{domain}/docs")


if __name__ == "__main__":
    main()
