# Synthea member and clinical history

This dataset was generated using the official Synthea `master-branch-latest` release with Eclipse Temurin Java 17. It contains 2,000 synthetic members from Massachusetts and one year of exported history. The reference date is December 12, 2026. The population and clinician seeds are both 42.

The CSV dataset supplies the member, encounter, and provider identifiers for the fax packets, PA requests, and historical decisions listed in the [dataset index](../README.md).

## CSV row counts

- patients.csv: 2,000
- encounters.csv: 24,040
- conditions.csv: 21,639
- medications.csv: 12,800
- procedures.csv: 30,078
- providers.csv: 962
- organizations.csv: 962

The same 2,000 patient identifiers are present in `fhir/` as FHIR R4 patient bundles. FHIR also includes encounter, condition, medication request, and procedure records.

## Reproduction

Release asset SHA-256: `1f3db1eba5fc4bb0808e1eab7a863801ddf77887ab71705f142ea9092390c15f`.

```text
java -Xmx4g -jar synthea-with-dependencies.jar --exporter.baseDirectory=/path/to/new/output/ -p 2000 -s 42 -cs 42 -r 20261212 -o false --generate.only_alive_patients=true --generate.log_patients.detail=none --generate.thread_pool_size=6 --exporter.years_of_history=1 --exporter.csv.export=true --exporter.fhir.export=true --exporter.csv.excluded_files= --exporter.csv.included_files=patients.csv,encounters.csv,conditions.csv,medications.csv,procedures.csv,providers.csv,organizations.csv Massachusetts
```
