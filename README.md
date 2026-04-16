# EC2 Instance Type Report

A Python CLI tool that queries one or more AWS accounts and regions for currently **running** EC2 instances, reporting the count of each instance type. Results are broken down by account and region, with subtotals and a grand total. This was created by AI. It has been validated, but with read-only permissions.

---

## Requirements

- Python 3.10+
- [boto3](https://boto3.amazonaws.com/v1/documentation/api/latest/index.html)
- AWS credentials configured (see [Credentials](#credentials))

---

## Installation

**1. Clone or download the script**

```bash
git clone <your-repo-url>
cd <your-repo-directory>
```

Or simply download `ec2_instance_report.py` directly.

**2. (Recommended) Create a virtual environment**

```bash
python3 -m venv .venv
source .venv/bin/activate        # macOS / Linux
.venv\Scripts\activate           # Windows
```

**3. Install dependencies**

```bash
pip install boto3
```

---

## Credentials

The script uses the standard boto3 credential chain. Configure credentials using **one** of the following methods:

**AWS CLI (recommended)**
```bash
aws configure
```

**Environment variables**
```bash
export AWS_ACCESS_KEY_ID=your_access_key
export AWS_SECRET_ACCESS_KEY=your_secret_key
export AWS_SESSION_TOKEN=your_session_token   # if using temporary credentials
```

**AWS credentials file** — `~/.aws/credentials`
```ini
[default]
aws_access_key_id = your_access_key
aws_secret_access_key = your_secret_key
```

For multi-account queries, see [Cross-Account Access](#cross-account-access) below.

---

## Usage

```
python ec2_instance_report.py --accounts ACCOUNT_ID [ACCOUNT_ID ...] \
                               --regions REGION [REGION ...] \
                               [--role ROLE_NAME]
```

### Arguments

| Argument | Required | Description |
|---|---|---|
| `--accounts` | Yes | One or more AWS account IDs to query |
| `--regions` | Yes | One or more AWS regions to query |
| `--role` | No | IAM role name to assume in each account (required for cross-account access) |

---

## Examples

**Single account, one region**
```bash
python ec2_instance_report.py \
  --accounts 123456789012 \
  --regions us-east-1
```

**Single account, multiple regions**
```bash
python ec2_instance_report.py \
  --accounts 123456789012 \
  --regions us-east-1 us-west-2 eu-west-1
```

**Multiple accounts via cross-account role assumption**
```bash
python ec2_instance_report.py \
  --accounts 111111111111 222222222222 333333333333 \
  --regions us-east-1 eu-west-1 ap-southeast-1 \
  --role OrganizationAccountAccessRole
```

---

## Sample Output

```
EC2 Instance Type Report
Accounts : 111111111111, 222222222222
Regions  : us-east-1, us-west-2

Collecting data …

  Querying 111111111111 / us-east-1 …
  Querying 111111111111 / us-west-2 …
  Querying 222222222222 / us-east-1 …
  Querying 222222222222 / us-west-2 …

======================================================================
  EC2 RUNNING INSTANCE TYPE REPORT
======================================================================

  Account: 111111111111
----------------------------------------------------------------------

    Region: us-east-1
    Instance Type             Count
    ······································································
    m5.large                     12
    m5.xlarge                     4
    t3.medium                     8

    Region: us-west-2
    Instance Type             Count
    ······································································
    c5.2xlarge                    2
    m5.large                      6

    — Account subtotal —
    Instance Type             Count
    ······································································
    c5.2xlarge                    2
    m5.large                     18
    m5.xlarge                     4
    t3.medium                     8
    TOTAL                        32

----------------------------------------------------------------------
...

  ════════════════════════════════════════
  GRAND TOTAL (all accounts & regions)
  ════════════════════════════════════════
  Instance Type             Count
  --------------------------------
  c5.2xlarge                    4
  m5.large                     30
  m5.xlarge                     8
  t3.medium                    12
  --------------------------------
  TOTAL                        54
```

---

## Cross-Account Access

When querying multiple accounts, the script uses AWS STS `AssumeRole` to temporarily obtain credentials for each target account.

**What you need in each target account:**

1. An IAM role (e.g. `OrganizationAccountAccessRole`) with the following permission:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "ec2:DescribeInstances",
      "Resource": "*"
    }
  ]
}
```

2. A trust policy on that role allowing your caller account to assume it:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "AWS": "arn:aws:iam::<CALLER_ACCOUNT_ID>:root"
      },
      "Action": "sts:AssumeRole"
    }
  ]
}
```

3. The IAM identity running the script in the caller account must have `sts:AssumeRole` permission for the target role ARNs.

> **Tip:** If you're using AWS Organizations, `OrganizationAccountAccessRole` is created automatically in member accounts and is already set up for cross-account access from the management account.

---

## How It Works

1. For each account/region pair, the script calls `ec2:DescribeInstances` filtered to `running` instances only.
2. Results are paginated automatically — no instance limit.
3. Instance types are tallied per region, then aggregated into per-account subtotals and a final grand total.
4. Errors (e.g. missing permissions, invalid region) are printed to stderr and the script continues with remaining accounts/regions.

---

## Troubleshooting

**`NoCredentialsError`** — No AWS credentials found. Run `aws configure` or set the environment variables described in [Credentials](#credentials).

**`AccessDenied` on `DescribeInstances`** — The IAM identity lacks `ec2:DescribeInstances`. Attach the required policy.

**`AccessDenied` on `AssumeRole`** — Check that the trust policy in the target account allows your caller account, and that your caller identity has `sts:AssumeRole` permission.

**`InvalidClientTokenId`** — The account ID or credentials are incorrect. Double-check the account IDs passed to `--accounts`.

**Region not found** — Verify the region string is valid (e.g. `us-east-1`, not `us-east`). A full list of regions is available in the [AWS documentation](https://docs.aws.amazon.com/general/latest/gr/rande.html).

---

## License

MIT
