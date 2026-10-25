# Infrastructure (Terraform)

Terraform describes AWS resources in these `.tf` files. `terraform plan` shows
what would change, `terraform apply` makes the change, and the S3 state bucket
remembers what Terraform created. Everything here is in **us-east-1**.

This folder currently creates only:

- an **ECR repository** (`tanach-study-server`) for the server's Docker image,
  keeping the newest 10 images (storage costs pennies a month);
- a **GitHub OIDC provider and role** (`github-actions-image-push`), so GitHub
  Actions on `master` can push images to that repository with short-lived
  credentials and no stored AWS keys.

The existing RDS database, the CDN bucket and the old EC2 box are not managed
here. The new EC2 box, CloudFront and so on will be added in later changes.

## One-time setup

### 1. Don't use the root user

Terraform should not run as root: root can close the account and its keys can't
be limited. Root is only for account tasks like billing.

1. Sign in as root > *Security credentials* > turn on **MFA**.
2. Open **IAM Identity Center** (region us-east-1) > *Enable*. Create a user for
   yourself, then a permission set (`AdministratorAccess`), and assign the user
   to your account with it.
3. Install the AWS CLI v2, then `aws configure sso` (SSO start URL from Identity
   Center, region us-east-1, profile name `tanach`).
4. `aws sso login --profile tanach`, then `export AWS_PROFILE=tanach`.

Credentials last a few hours and need a new `aws sso login` after that. Do not
create access keys for root.

### 2. Create the state bucket (by hand, once)

Terraform can't create the bucket that holds its own state.

    aws s3api create-bucket --bucket tanachstudy-terraform-state --region us-east-1
    aws s3api put-bucket-versioning --bucket tanachstudy-terraform-state \
      --versioning-configuration Status=Enabled
    aws s3api put-public-access-block --bucket tanachstudy-terraform-state \
      --public-access-block-configuration \
      BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

Bucket names are global. If that one is taken, pick another and change it in
`backend.tf`. The bucket must stay private: state files can contain secrets.

### 3. Check for an existing GitHub OIDC provider

An AWS account can have only one provider for GitHub.

    aws iam list-open-id-connect-providers

If one for `token.actions.githubusercontent.com` is listed, import it before
applying: `terraform import aws_iam_openid_connect_provider.github <its ARN>`.

### 4. Plan and apply

Install Terraform (1.10 or newer; `brew install terraform`, or OpenTofu works
too), then:

    cd infra
    terraform init
    terraform plan      # read it: it should only add the resources above
    terraform apply

Then commit the `.terraform.lock.hcl` that `init` created. To make it work on
both your laptop and CI, run
`terraform providers lock -platform=linux_amd64 -platform=darwin_arm64`
first if you use both.

`terraform output` prints the ECR repository URL and the CI role ARN, which the
image-build workflow will use.

## Everyday use

Change a `.tf` file, run `plan`, read the diff, run `apply`. Never edit
resources by hand in the console that Terraform manages, or the next `plan`
will want to undo your change.
