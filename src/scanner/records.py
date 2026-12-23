"""Canonical resource inventory and safe ownership decisions."""
import re
from datetime import datetime

from src.shared.runtime import IST, utc, error_code

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def tags(resource):
    return {item["Key"]: item.get("Value", "") for item in resource.get("Tags", [])
            if "Key" in item}


def owner_status(value, allowlist):
    if value is None:
        return "missing", "absent"
    if value == "":
        return "missing", "empty"
    if not value.strip():
        return "missing", "whitespace"
    if not EMAIL.fullmatch(value.strip()):
        return "invalid", "invalid-email"
    if allowlist and value.strip().lower() not in allowlist:
        return "invalid", "unapproved-email"
    return "valid", "approved-format"


def mapped_owner(evidence, identity_map, allowlist):
    addresses = {identity_map[p].strip().lower() for p in evidence.get("principals", [])
                 if p in identity_map}
    if evidence.get("conflict") or len(addresses) != 1:
        return None
    address = addresses.pop()
    return address if owner_status(address, allowlist)[0] == "valid" else None


def normalize(raw, matches, creation, settings, run, observed, allowlist,
              identity_map, exceptions, eni_lookup):
    records, errors = [], []
    instance_by_eni = {}
    addresses_by_instance = {}
    volumes_by_instance = {}
    for instance_id, instance in raw.get("EC2", {}).items():
        for interface in instance.get("NetworkInterfaces", []):
            instance_by_eni[interface.get("NetworkInterfaceId")] = instance_id
        volumes_by_instance[instance_id] = [block["Ebs"]["VolumeId"]
                                             for block in instance.get("BlockDeviceMappings", [])
                                             if block.get("Ebs", {}).get("VolumeId")]
    for allocation, address in raw.get("EIP", {}).items():
        instance = address.get("InstanceId") or instance_by_eni.get(address.get("NetworkInterfaceId"))
        if instance:
            addresses_by_instance.setdefault(instance, []).append(allocation)

    for kind, resources in raw.items():
        for resource_id, resource in resources.items():
            data = tags(resource)
            owner = data.get("owner")
            status, reason = owner_status(owner, allowlist)
            evidence = creation.get(f"{kind}/{resource_id}", {})
            created, source = evidence.get("created_at_utc"), "CloudTrail"
            if kind == "EBS" and resource.get("CreateTime"):
                created, source = utc(resource["CreateTime"]).isoformat(), "EBS CreateTime"
            if not created:
                source = "unknown"
            is_today = "unknown" if not created else (
                "yes" if utc(created).astimezone(IST).date().isoformat() == run.date
                and utc(created) <= observed else "no")
            related, findings = [], []
            if status != "valid":
                findings.append("missing-owner" if status == "missing" else "invalid-owner")
            extra = {}
            exception_expiry = None
            if kind == "EC2":
                state = resource.get("State", {}).get("Name", "unknown")
                if state == "terminated":
                    continue
                related = volumes_by_instance.get(resource_id, []) + addresses_by_instance.get(resource_id, [])
                if state == "running":
                    expiry = exceptions.get(resource_id)
                    if expiry and utc(expiry) > run.as_of:
                        exception_expiry = expiry
                    findings.append("after-hours-running")
                extra = {"instance_type": resource.get("InstanceType"),
                         "platform": resource.get("PlatformDetails"),
                         "purchase_model": resource.get("InstanceLifecycle", "on-demand"),
                         "tenancy": resource.get("Placement", {}).get("Tenancy", "default")}
            elif kind == "EBS":
                state = resource.get("State", "unknown")
                related = [v["InstanceId"] for v in resource.get("Attachments", []) if v.get("InstanceId")]
                if state == "available" and not resource.get("Attachments"):
                    findings.append("unattached-ebs")
                elif state == "available" or (state == "in-use" and not related):
                    findings.append("state-inconsistent")
                extra = {"volume_type": resource.get("VolumeType"), "size_gib": resource.get("Size"),
                         "iops": resource.get("Iops"), "throughput": resource.get("Throughput")}
            else:
                association = resource.get("AssociationId")
                state = "associated" if association else "unassociated"
                eni = resource.get("NetworkInterfaceId")
                instance = resource.get("InstanceId") or instance_by_eni.get(eni)
                if not association:
                    findings.append("unused-eip")
                    if eni or instance:
                        state = "unknown"
                        findings.append("state-inconsistent")
                elif eni and not instance:
                    try:
                        interface = eni_lookup(eni)
                        instance = interface.get("Attachment", {}).get("InstanceId")
                        if interface.get("Status") != "in-use":
                            findings.append("association-needs-review")
                    except Exception as exc:
                        findings.append("association-needs-review")
                        errors.append({"source": "network-interface", "code": error_code(exc)})
                related = [i for i in (eni, instance) if i]
                extra = {"public_ipv4": resource.get("PublicIp"), "pool": resource.get("PublicIpv4Pool")}
            proposal = mapped_owner(evidence, identity_map, allowlist) if status == "missing" else None
            records.append({
                "account_id": settings.account, "region": settings.region,
                "resource_type": kind, "resource_id": resource_id, "name": data.get("Name", ""),
                "observed_at_utc": observed.isoformat(), "state": state, "owner": owner,
                "owner_status": status, "owner_reason": reason, "created_at_utc": created,
                "created_today": is_today, "created_by": proposal or mapped_owner(evidence, identity_map, allowlist),
                "creation_source": source, "managed_by": data.get("managed_by", "unknown"),
                "related_resource_ids": related, "findings": findings,
                "matched_policies": sorted(matches.get((kind, resource_id), [])),
                "exception_expiry": exception_expiry, "scan_status": "COMPLETE",
                "hourly_cost_usd": None, "projected_24h_usd": None, "cost_basis": None,
                "rates_as_of": None,
                "tag_action": "proposed" if proposal else "unchanged",
                "tag_reason": "approved-creator" if proposal else "no-approved-proposal",
                "proposed_owner": proposal, "poc_id": data.get("poc_id"), **extra
            })
    return records, errors
