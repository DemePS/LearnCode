# --- GitHub Actions deploy: OIDC trust instead of a stored AWS access key -----------------------
# GitHub mints a short-lived signed token per workflow run; this role trusts only tokens that
# say "this is DemePS/LearnCode running on main", and the temporary credentials it hands back
# expire with the job. No long-lived AWS key ever sits in a GitHub secret.

data "tls_certificate" "github_actions" {
  url = "https://token.actions.githubusercontent.com"
}

resource "aws_iam_openid_connect_provider" "github_actions" {
  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = [data.tls_certificate.github_actions.certificates[0].sha1_fingerprint]
}

data "aws_iam_policy_document" "github_actions_assume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github_actions.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      # Not the plain "repo:DemePS/LearnCode:ref:..." the AWS/GitHub docs show as the common case:
      # this account has GitHub's "immutable IDs" OIDC format on, so the real sub claim suffixes
      # the owner and repo names with their numeric GitHub ids (stable across a rename, unlike the
      # name) -- confirmed by printing the token's own claims rather than guessing.
      values = ["repo:DemePS@75910042/LearnCode@1416641625:ref:refs/heads/main"]
    }
  }
}

resource "aws_iam_role" "github_actions_deploy" {
  name               = "learncode-github-actions-deploy"
  assume_role_policy = data.aws_iam_policy_document.github_actions_assume.json
}

data "aws_iam_policy_document" "github_actions_deploy_inline" {
  statement {
    sid       = "RunDeployOnTheInstance"
    actions   = ["ssm:SendCommand"]
    resources = [
      "arn:aws:ec2:${var.aws_region}:*:instance/${aws_instance.app.id}",
      "arn:aws:ssm:${var.aws_region}::document/AWS-RunShellScript",
    ]
  }
  statement {
    # GetCommandInvocation is keyed by command id, not by instance/document, so IAM has no
    # resource to scope it to -- this is the one "*" in the whole role, and it only reads status.
    sid       = "ReadDeployStatus"
    actions   = ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "github_actions_deploy_inline" {
  name   = "learncode-github-actions-deploy-inline"
  role   = aws_iam_role.github_actions_deploy.id
  policy = data.aws_iam_policy_document.github_actions_deploy_inline.json
}

output "github_actions_deploy_role_arn" {
  description = "Put this in the GitHub Actions workflow's role-to-assume"
  value       = aws_iam_role.github_actions_deploy.arn
}
