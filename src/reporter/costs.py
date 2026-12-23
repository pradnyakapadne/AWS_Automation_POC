"""Transparent estimates from the reviewed offline regional rate catalog."""
from decimal import Decimal, InvalidOperation
from datetime import date


def amount(value):
    try:
        result = Decimal(str(value))
        if result.is_finite() and result >= 0:
            return result
    except (InvalidOperation, TypeError, ValueError):
        pass
    return None


def validate_catalog(rates, region):
    if rates["region"] != region or rates["currency"] != "USD":
        raise ValueError("Wrong pricing region or currency")
    date.fromisoformat(rates["as_of"])
    for value in [rates.get("ebs_gp3_gib_month"), rates.get("ebs_gp3_extra_iops_month"),
                  rates.get("ebs_gp3_extra_mibps_month"), rates.get("eip_hourly"),
                  *rates["ec2_linux_on_demand_hourly"].values()]:
        if value is not None and amount(value) is None:
            raise ValueError("Invalid pricing entry")


def estimate(row, rates):
    kind, state = row["resource_type"], row["state"]
    value, basis, incomplete = None, "Unsupported or unknown pricing", False
    if kind == "EC2":
        if state in {"stopped", "terminated"}:
            value, basis = Decimal(0), "No running compute charge"
        elif state == "running" and (row.get("platform") == "Linux/UNIX"
             and row.get("purchase_model") == "on-demand" and row.get("tenancy") == "default"):
            value = amount(rates["ec2_linux_on_demand_hourly"].get(row.get("instance_type")))
            basis = "Linux shared On-Demand compute; credits/CPU surcharges excluded"
    elif kind == "EBS" and state not in {"deleted", "deleting", "error"}:
        size, rate = amount(row.get("size_gib")), amount(rates.get("ebs_gp3_gib_month"))
        if row.get("volume_type") == "gp3" and size is not None and rate is not None:
            value, basis = size * rate / Decimal(720), "gp3 capacity, monthly rate / 720h"
            iops, throughput = amount(row.get("iops")), amount(row.get("throughput"))
            for provisioned, included, price_key, unit in [
                (iops, 3000, "ebs_gp3_extra_iops_month", "IOPS"),
                (throughput, 125, "ebs_gp3_extra_mibps_month", "MiB/s"),
            ]:
                if provisioned is None:
                    incomplete, basis = True, basis + f"; {unit} unknown"
                elif provisioned > included:
                    performance_rate = amount(rates.get(price_key))
                    if performance_rate is None:
                        incomplete, basis = True, basis + f"; extra {unit} price unknown"
                    else:
                        value += (provisioned - included) * performance_rate / Decimal(720)
                        basis += f"; includes extra {unit}"
    elif kind == "EIP" and row.get("pool") == "amazon":
        value, basis = amount(rates.get("eip_hourly")), "AWS-provided allocated public IPv4"
    row.update(hourly_cost_usd=None if value is None else str(value),
               projected_24h_usd=None if value is None else str(value * 24),
               cost_basis=basis, rates_as_of=rates["as_of"],
               cost_incomplete=value is None or incomplete)
    return row
