"""Apply the reviewed PolicyLens OpenVEX subset to unfiltered Trivy image findings."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import quote


DOCUMENT = Path(__file__).with_name("m20.openvex.json")
MEDCPT_COMPOSE = "fc325358080e3fc69c3f19d4cb11d96cfc45dd8c2f491bcbbd1eaa473a83063d"
MEDCPT_OVERLAY = "8b8028941070a5c6d1ba23a62213fbbfc9d2569da9b1d09762b0805044e5aa87"
# Image IDs must also match the deployment whose input paths were reviewed.
PROFILES = {
    MEDCPT_COMPOSE: {
        "api": "sha256:e612660e7ec5b2fc0f8a18c5fcd2448048c220ef914a0e4e1faa394233266f4c",
        "frontend": "sha256:feb2f7d7cace9ceff946029ea75decb006712405b34ce6735ea6f2223db0b942",
    },
    "58bca132c7150177744b9b7656c9d409d38dafa63c11715f21d7f977311e1e3b": {
        "api": "sha256:597ac7c4c6c6d9ca94146fbc01c4e1dbf221f1a807368317ab7180be9da9f0bc",
        "frontend": "sha256:1747c095869fb960ad2ec5deec63d213af813c778cbc83dceb47cd82a3850934",
    },
    "256f434239df7386876e6efc9e6fd1c826fbcca1df2ca5ebe6292e55a1688d2e": {
        "api": "sha256:58d5d1797977123d2151caaf2055983f84bb0c538e75f60fb25078716607f4bf",
        "frontend": "sha256:00d392f451c4285e8dd790c998778e08f203a79c93da41c187de45b96fade41e",
    },
}
JUSTIFICATIONS = {
    "vulnerable_code_not_present",
    "vulnerable_code_not_in_execute_path",
    "vulnerable_code_cannot_be_controlled_by_adversary",
}


def decisions(document):
    """Index only explicit image, Debian package URL and CVE triples."""
    if document["@context"] != "https://openvex.dev/ns/v0.2.0" or not document["statements"]:
        raise ValueError("Missing or unsupported OpenVEX document")
    index = {}
    for statement in document["statements"]:
        cve = statement["vulnerability"]["name"]
        status = statement["status"]
        if not re.fullmatch(r"CVE-\d{4}-\d{4,}", cve) or not statement["products"]:
            raise ValueError("Missing CVE or products")
        if status == "not_affected":
            if statement["justification"] not in JUSTIFICATIONS or not statement["impact_statement"].strip():
                raise ValueError(f"{cve} lacks a reviewed justification")
        elif status != "under_investigation" or not statement["status_notes"].strip():
            raise ValueError(f"Unsupported or undocumented status for {cve}")
        for product in statement["products"]:
            image = product["@id"]
            if not re.fullmatch(r"pkg:oci/policylens-(api|frontend)@sha256%3A[a-f0-9]{64}", image):
                raise ValueError("Expected a digest-pinned PolicyLens image")
            if not product["subcomponents"]:
                raise ValueError("Product without package scope")
            for component in product["subcomponents"]:
                purl = component["@id"]
                key = (image, purl, cve)
                if key in index or not re.fullmatch(r"pkg:deb/debian/[^@]+@[^?]+\?.+", purl):
                    raise ValueError(f"Duplicate or invalid VEX scope for {cve}")
                index[key] = status
    return index


def assess(report, role, images, compose_hash, document, scanner_exit, overlay_hash=None):
    digest = images[role]
    reviewed = PROFILES.get(compose_hash) == images
    if compose_hash == MEDCPT_COMPOSE:
        reviewed = reviewed and overlay_hash == MEDCPT_OVERLAY
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or report["Metadata"]["ImageID"] != digest:
        raise ValueError("Trivy image ID does not match Docker")
    if report["ArtifactType"] != "container_image" or not any(
        r.get("Class") == "os-pkgs" and r.get("Type") == "debian" for r in report["Results"]
    ):
        raise ValueError("Missing Debian image inventory")
    image = f"pkg:oci/policylens-{role}@{quote(digest, safe='')}"
    index = decisions(document)
    rows = []
    for result in report["Results"]:
        for finding in result.get("Vulnerabilities", []):
            cve = finding["VulnerabilityID"]
            purl = finding.get("PkgIdentifier", {}).get("PURL", "")
            status = "unmatched"
            if (reviewed and result.get("Class") == "os-pkgs"
                    and result.get("Type") == "debian"):
                status = index.get((image, purl, cve), "unmatched")
            rows.append({"cve": cve, "package": purl, "severity": finding["Severity"], "status": status})
    if scanner_exit != (10 if rows else 0):
        raise ValueError("Trivy failed or report disagrees with its exit code")
    excluded = sum(r["status"] == "not_affected" for r in rows)
    return {"product": image, "images": images, "compose_sha256": compose_hash,
            "medcpt_overlay_sha256": overlay_hash, "document": document["@id"],
            "version": document["version"], "raw": len(rows), "not_affected": excluded,
            "blocking": len(rows) - excluded, "findings": rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("api", "frontend"))
    parser.add_argument("api_id")
    parser.add_argument("frontend_id")
    parser.add_argument("report", type=Path)
    parser.add_argument("scanner_exit", type=int)
    args = parser.parse_args()
    images = {"api": args.api_id, "frontend": args.frontend_id}
    result = assess(json.loads(args.report.read_text()), args.role, images,
                    hashlib.sha256(Path("compose.yaml").read_bytes()).hexdigest(),
                    json.loads(DOCUMENT.read_text()), args.scanner_exit,
                    hashlib.sha256(Path("ops/medcpt.compose.yaml").read_bytes()).hexdigest())
    output = args.report.with_name(f"{args.role}-vex.json")
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"{args.role}: {result['raw']} raw, {result['not_affected']} not affected, "
          f"{result['blocking']} blocking")
    return int(result["blocking"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
