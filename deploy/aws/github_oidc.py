"""One-time setup for auto-deploy from GitHub Actions (.github/workflows/deploy.yml).

  python deploy/aws/github_oidc.py

Creates (idempotent):
  IAM OIDC provider  token.actions.githubusercontent.com
  IAM role           sightline-github-deploy
      trust:  only pushes to refs/heads/main of afreenorbit/sightline (pinned by its immutable IDs)
      allow:  push images to the sightline ECR repo, update the sightline Lambda,
              write web assets to the web bucket, invalidate the SiteParakh CloudFront distribution
No long-lived AWS keys are created or stored in GitHub.
"""
from __future__ import annotations

import json
import pathlib

import boto3
from botocore.exceptions import ClientError

REPO = "afreenorbit/sightline"
# GitHub's OIDC `sub` now carries immutable owner/repo IDs (owner@id/repo@id). Both forms are accepted, main only.
SUBS = [f"repo:{REPO}:ref:refs/heads/main",
        "repo:afreenorbit@131018705/sightline@1482071106:ref:refs/heads/main"]
ROLE = "sightline-github-deploy"
STATE = pathlib.Path(__file__).with_name("state.json")


def main() -> None:
    st = json.loads(STATE.read_text())
    region = st["region"]
    acct = boto3.client("sts").get_caller_identity()["Account"]
    iam = boto3.client("iam")

    url = "token.actions.githubusercontent.com"
    arn = f"arn:aws:iam::{acct}:oidc-provider/{url}"
    try:
        iam.get_open_id_connect_provider(OpenIDConnectProviderArn=arn)
        print("· OIDC provider exists")
    except ClientError:
        # AWS validates GitHub's certificate itself; the thumbprint is required by the API but not used for GitHub
        iam.create_open_id_connect_provider(Url=f"https://{url}", ClientIDList=["sts.amazonaws.com"],
                                            ThumbprintList=["6938fd4d98bab03faadb97b34396831e3780aea1"])
        print("· created OIDC provider")

    trust = {"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Principal": {"Federated": arn}, "Action": "sts:AssumeRoleWithWebIdentity",
        "Condition": {"StringEquals": {f"{url}:aud": "sts.amazonaws.com",
                                       f"{url}:sub": SUBS}}}]}
    try:
        iam.create_role(RoleName=ROLE, AssumeRolePolicyDocument=json.dumps(trust), MaxSessionDuration=3600,
                        Description=f"GitHub Actions deploy for {REPO} (main only)")
        print("· created role", ROLE)
    except iam.exceptions.EntityAlreadyExistsException:
        iam.update_assume_role_policy(RoleName=ROLE, PolicyDocument=json.dumps(trust))
        print("· role exists; trust policy refreshed")

    policy = {"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*"},
        {"Effect": "Allow", "Action": ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload",
                                       "ecr:GetDownloadUrlForLayer", "ecr:InitiateLayerUpload", "ecr:PutImage",
                                       "ecr:UploadLayerPart"],
         "Resource": f"arn:aws:ecr:{region}:{acct}:repository/sightline"},
        {"Effect": "Allow", "Action": ["lambda:UpdateFunctionCode", "lambda:GetFunction", "lambda:GetFunctionConfiguration"],
         "Resource": f"arn:aws:lambda:{region}:{acct}:function:sightline"},
        {"Effect": "Allow", "Action": ["s3:PutObject", "s3:ListBucket"],
         "Resource": [f"arn:aws:s3:::{st['web_bucket']}", f"arn:aws:s3:::{st['web_bucket']}/assets/*"]},
        {"Effect": "Allow", "Action": "cloudfront:CreateInvalidation",
         "Resource": f"arn:aws:cloudfront::{acct}:distribution/{st['dist_id']}"},
    ]}
    iam.put_role_policy(RoleName=ROLE, PolicyName="deploy", PolicyDocument=json.dumps(policy))
    print("· role policy set")
    print(f"\nRole ARN: arn:aws:iam::{acct}:role/{ROLE}  (used by .github/workflows/deploy.yml)")


if __name__ == "__main__":
    main()
