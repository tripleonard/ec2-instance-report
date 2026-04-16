#!/usr/bin/env python3
"""
EC2 Instance Type Report
Queries AWS accounts and regions for running EC2 instances and reports
the count of each instance type.  By default columns are regions; pass
--by-az to break each region out into individual availability zones.

Usage:
    python ec2_instance_report.py --accounts 123456789012 987654321098 \
                                  --regions us-east-1 us-west-2 eu-west-1 [--by-az]

Requirements:
    pip install boto3
"""

import argparse
import sys
from collections import defaultdict
from typing import Optional

import boto3
from botocore.exceptions import ClientError, NoCredentialsError


def get_running_instances(account_id: str, region: str, role_name: Optional[str] = None) -> dict:
    """
    Query a single account/region for running EC2 instances.

    Returns:
        { az: { instance_type: count } }   (AZ is always captured;
        callers collapse to region-level when --by-az is not set)
    """
    try:
        if role_name:
            sts = boto3.client("sts")
            role_arn = f"arn:aws:iam::{account_id}:role/{role_name}"
            creds = sts.assume_role(
                RoleArn=role_arn,
                RoleSessionName="ec2-instance-report",
            )["Credentials"]
            session = boto3.Session(
                aws_access_key_id=creds["AccessKeyId"],
                aws_secret_access_key=creds["SecretAccessKey"],
                aws_session_token=creds["SessionToken"],
                region_name=region,
            )
        else:
            session = boto3.Session(region_name=region)

        ec2 = session.client("ec2", region_name=region)

        az_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        paginator = ec2.get_paginator("describe_instances")

        for page in paginator.paginate(
            Filters=[{"Name": "instance-state-name", "Values": ["running"]}]
        ):
            for reservation in page["Reservations"]:
                for instance in reservation["Instances"]:
                    itype = instance.get("InstanceType", "unknown")
                    az    = instance.get("Placement", {}).get("AvailabilityZone", "unknown")
                    az_counts[az][itype] += 1

        return {az: dict(counts) for az, counts in az_counts.items()}

    except ClientError as e:
        code = e.response["Error"]["Code"]
        msg  = e.response["Error"]["Message"]
        print(f"  [ERROR] {account_id}/{region} — {code}: {msg}", file=sys.stderr)
        return {}
    except NoCredentialsError:
        print(f"  [ERROR] No credentials available for {account_id}/{region}", file=sys.stderr)
        return {}


def build_report(
    accounts: list[str],
    regions: list[str],
    role_name: Optional[str] = None,
) -> dict:
    """
    Returns:
        { account_id: { region: { az: { itype: count } } } }
    """
    report: dict = {}
    for account_id in accounts:
        report[account_id] = {}
        for region in regions:
            print(f"  Querying {account_id} / {region} …")
            report[account_id][region] = get_running_instances(account_id, region, role_name)
    return report


# ── Helpers ────────────────────────────────────────────────────────────────────

def _collapse_to_region(az_map: dict[str, dict[str, int]]) -> dict[str, int]:
    """Flatten { az: { itype: n } }  →  { itype: n }."""
    totals: dict[str, int] = defaultdict(int)
    for counts in az_map.values():
        for itype, n in counts.items():
            totals[itype] += n
    return dict(totals)


def _sorted_itypes(itypes: list[str], row_totals: dict[str, int], sort_by_count: bool) -> list[str]:
    if sort_by_count:
        return sorted(itypes, key=lambda t: row_totals.get(t, 0), reverse=True)
    return sorted(itypes)


def _print_table(
    title: str,
    columns: list[str],
    instance_types: list[str],
    data: dict[str, dict[str, int]],  # data[col][itype] = count
) -> None:
    """Generic grid: rows = instance types, columns = supplied list + TOTAL."""
    ITYPE_W = 22
    col_w   = max(12, max((len(c) for c in columns), default=10) + 2)
    all_cols = columns + ["TOTAL"]

    def fmt_row(label: str, cells: list[str]) -> str:
        parts = [f"{label:<{ITYPE_W}}"] + [f"{c:^{col_w}}" for c in cells]
        return "  " + " | ".join(parts)

    header   = fmt_row("Instance Type", all_cols)
    sep_full = "  " + "-" * (len(header) - 2)

    print(f"\n  {title}")
    print(sep_full)
    print(header)
    print(sep_full)

    if not instance_types:
        print("    (no running instances found)")
        print(sep_full)
        return

    col_totals: dict[str, int] = defaultdict(int)
    grand_total = 0

    for itype in instance_types:
        row_total = 0
        cells: list[str] = []
        for col in columns:
            count = data.get(col, {}).get(itype, 0)
            cells.append(str(count) if count else "-")
            col_totals[col] += count
            row_total += count
        cells.append(str(row_total))
        grand_total += row_total
        print(fmt_row(itype, cells))

    print(sep_full)
    footer = [str(col_totals[c]) if col_totals[c] else "-" for c in columns]
    footer.append(str(grand_total))
    print(fmt_row("TOTAL", footer))
    print(sep_full)


# ── Region-level report ────────────────────────────────────────────────────────

def print_report_by_region(report: dict, sort_by_count: bool) -> None:
    """One table per account; columns = regions."""
    sort_label = "count (desc)" if sort_by_count else "name (asc)"
    sep_wide   = "=" * 70

    print(f"\n{sep_wide}")
    print(f"  EC2 RUNNING INSTANCE TYPE REPORT  [by region | sorted by {sort_label}]")
    print(sep_wide)

    # Collect regions in encounter order
    all_regions: list[str] = []
    for region_map in report.values():
        for r in region_map:
            if r not in all_regions:
                all_regions.append(r)

    grand_data:   dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    grand_itypes: set[str] = set()

    for account_id, region_map in report.items():
        # Collapse each region's AZ data -> region totals
        region_totals: dict[str, dict[str, int]] = {}
        acct_itypes:   set[str] = set()
        acct_row_totals: dict[str, int] = defaultdict(int)

        for region, az_map in region_map.items():
            collapsed = _collapse_to_region(az_map)
            region_totals[region] = collapsed
            for itype, n in collapsed.items():
                acct_itypes.add(itype)
                acct_row_totals[itype] += n
                grand_data[region][itype] += n
                grand_itypes.add(itype)

        _print_table(
            title=f"Account: {account_id}",
            columns=all_regions,
            instance_types=_sorted_itypes(list(acct_itypes), acct_row_totals, sort_by_count),
            data=region_totals,
        )

    if len(report) > 1:
        grand_row_totals: dict[str, int] = defaultdict(int)
        for rc in grand_data.values():
            for itype, n in rc.items():
                grand_row_totals[itype] += n
        print(f"\n{'=' * 70}")
        _print_table(
            title="GRAND TOTAL — All Accounts",
            columns=all_regions,
            instance_types=_sorted_itypes(list(grand_itypes), grand_row_totals, sort_by_count),
            data=grand_data,
        )

    print(f"\n{sep_wide}\n")


# ── AZ-level report ────────────────────────────────────────────────────────────

def print_report_by_az(report: dict, sort_by_count: bool) -> None:
    """One table per account per region; columns = AZs."""
    sort_label = "count (desc)" if sort_by_count else "name (asc)"
    sep_wide   = "=" * 70

    print(f"\n{sep_wide}")
    print(f"  EC2 RUNNING INSTANCE TYPE REPORT  [by availability zone | sorted by {sort_label}]")
    print(sep_wide)

    grand_data:   dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    grand_itypes: set[str] = set()
    grand_azs:    list[str] = []

    for account_id, region_map in report.items():
        for region, az_map in region_map.items():
            region_azs = sorted(az_map.keys())
            region_itypes: set[str] = set()
            region_row_totals: dict[str, int] = defaultdict(int)

            for az, counts in az_map.items():
                for itype, n in counts.items():
                    region_itypes.add(itype)
                    region_row_totals[itype] += n
                    grand_data[az][itype] += n
                    grand_itypes.add(itype)
                    if az not in grand_azs:
                        grand_azs.append(az)

            _print_table(
                title=f"Account: {account_id}  |  Region: {region}",
                columns=region_azs,
                instance_types=_sorted_itypes(list(region_itypes), region_row_totals, sort_by_count),
                data=az_map,
            )

    total_tables = sum(len(rm) for rm in report.values())
    if total_tables > 1:
        grand_row_totals: dict[str, int] = defaultdict(int)
        for az_counts in grand_data.values():
            for itype, n in az_counts.items():
                grand_row_totals[itype] += n
        print(f"\n{'=' * 70}")
        _print_table(
            title="GRAND TOTAL — All Accounts & Regions",
            columns=sorted(grand_azs),
            instance_types=_sorted_itypes(list(grand_itypes), grand_row_totals, sort_by_count),
            data=grand_data,
        )

    print(f"\n{sep_wide}\n")


# ── CLI ────────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Report running EC2 instance types and counts across AWS accounts and regions.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Default: columns are regions
  python ec2_instance_report.py --accounts 123456789012 \\
      --regions us-east-1 us-west-2

  # AZ detail: columns are availability zones (one table per region)
  python ec2_instance_report.py --accounts 123456789012 \\
      --regions us-east-1 us-west-2 --by-az

  # Multiple accounts via cross-account role assumption
  python ec2_instance_report.py \\
      --accounts 111111111111 222222222222 333333333333 \\
      --regions us-east-1 eu-west-1 ap-southeast-1 \\
      --role OrganizationAccountAccessRole

  # Sort rows by count descending
  python ec2_instance_report.py --accounts 123456789012 \\
      --regions us-east-1 us-west-2 --sort-by-count
        """,
    )
    parser.add_argument(
        "--accounts",
        nargs="+",
        required=True,
        metavar="ACCOUNT_ID",
        help="One or more AWS account IDs to query.",
    )
    parser.add_argument(
        "--regions",
        nargs="+",
        required=True,
        metavar="REGION",
        help="One or more AWS regions to query (e.g. us-east-1 eu-west-1).",
    )
    parser.add_argument(
        "--role",
        default=None,
        metavar="ROLE_NAME",
        help=(
            "IAM role name to assume in each account (e.g. OrganizationAccountAccessRole). "
            "Omit to use the current session's credentials for every account."
        ),
    )
    parser.add_argument(
        "--sort-by-count",
        action="store_true",
        default=False,
        help="Sort instance types by count descending instead of alphabetically.",
    )
    parser.add_argument(
        "--by-az",
        action="store_true",
        default=False,
        help="Break out columns by availability zone instead of region (one table per region).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    print("\nEC2 Instance Type Report")
    print(f"Accounts : {', '.join(args.accounts)}")
    print(f"Regions  : {', '.join(args.regions)}")
    if args.role:
        print(f"Role     : {args.role}")
    print(f"Grouping : {'availability zone' if args.by_az else 'region'}")
    print("\nCollecting data …\n")

    report = build_report(args.accounts, args.regions, role_name=args.role)

    if args.by_az:
        print_report_by_az(report, sort_by_count=args.sort_by_count)
    else:
        print_report_by_region(report, sort_by_count=args.sort_by_count)


if __name__ == "__main__":
    main()
