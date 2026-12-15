"use client";

import FileInput from "@/components/atoms/file-input";
import type { LeaveGuard } from "./workbench";
import { useImperativeHandle, useRef, useState, type FormEvent, type Ref } from "react";
import Icon from "@/components/atoms/icon";
import { errorText } from "@/lib/presentation";
import { api, post } from "@/services/api";
import IntakeLabel from "./intake-label";
import ServicePicker from "./service-picker";
import { DocumentChecklist, useDocumentChecklist } from "./document-checklist";

type IntakeResponse = { id: string };
type Channel = "form" | "fax" | "json" | "fhir";
type FhirReceipt = { entry: [{ resource: { id: string } }] };

function authorizationRequest(data: FormData) {
  const field = (name: string) => String(data.get(name) ?? "").trim();
  const diagnoses = field("diagnosis_codes").split(",").map(code => code.trim());
  if (!field("member_id") || !field("plan_id") || !field("service_code")) {
    throw new Error("Enter the member ID, plan ID and service code.");
  }
  if (diagnoses.length > 30 || diagnoses.some(code => !code || code.length > 24)) {
    throw new Error("Enter 1 to 30 diagnosis codes separated by commas. Each code can have up to 24 characters.");
  }
  // The API takes the provider identity from the signed-in account.
  return {
    provider_npi: field("provider_npi") || undefined,
    member_id: field("member_id"),
    plan_id: field("plan_id"),
    service_code: field("service_code"),
    service_date: field("service_date") || undefined,
    diagnosis_codes: diagnoses,
    urgency: field("urgency"),
  };
}

async function importSubmission(data: FormData, fhir = false) {
  const file = data.get("file");
  const input = file instanceof File && file.name ? await file.text() : String(data.get("json") ?? "");
  let payload: unknown;
  try {
    payload = JSON.parse(input);
  } catch {
    throw new Error("Choose a valid JSON file or paste one submission object.");
  }
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new Error("The submission must be one JSON object.");
  }
  if (fhir) {
    if (!("resourceType" in payload) || payload.resourceType !== "Bundle") {
      throw new Error("Choose one FHIR R4 Bundle with a preauthorization Claim.");
    }
    return payload;
  }
  if ("resourceType" in payload) {
    throw new Error("Use Import FHIR Bundle (test) for FHIR submissions.");
  }
  if ("documents" in payload && !Array.isArray(payload.documents)) {
    throw new Error("The documents field must be a list of supporting PDFs.");
  }
  return payload;
}

function Urgency({ id }: { id: string }) {
  return (
    <>
      <IntakeLabel htmlFor={id} label="Urgency" />
      <select id={id} name="urgency">
        <option value="standard">Standard</option>
        <option value="expedited">Expedited</option>
      </select>
    </>
  );
}

function AuthorizationFields({ onCode }: { onCode: (code: string) => void }) {
  return (
    <>
      <p className="muted">Submit for your signed-in provider. You can send supporting records later if needed.</p>
      <div className="grid min-w-0 gap-x-4 gap-y-2 sm:grid-cols-2">
        <div className="stack min-w-0">
          <IntakeLabel htmlFor="member-id" label="Member ID" />
          <input id="member-id" name="member_id" maxLength={128} required />
        </div>
        <div className="stack min-w-0">
          <IntakeLabel htmlFor="plan-id" label="Plan ID" />
          <input id="plan-id" name="plan_id" maxLength={64} required />
        </div>
        <ServicePicker onCode={onCode} />
        <div className="stack min-w-0">
          <IntakeLabel htmlFor="service-date" label="Service date" optional />
          <input id="service-date" name="service_date" type="date" />
        </div>
        <div className="stack min-w-0 sm:col-span-2">
          <IntakeLabel htmlFor="diagnosis-codes" label="Diagnosis codes" />
          <input id="diagnosis-codes" name="diagnosis_codes" required aria-describedby="diagnosis-help" placeholder="M54.50, M54.16" />
          <small id="diagnosis-help" className="muted">Separate multiple codes with commas.</small>
        </div>
        <div className="stack min-w-0">
          <Urgency id="portal-urgency" />
        </div>
        <div className="stack min-w-0">
          <IntakeLabel htmlFor="provider-npi" label="Provider NPI" optional />
          <input id="provider-npi" name="provider_npi" inputMode="numeric" pattern="[0-9]{10}" maxLength={10} title="Enter a 10-digit NPI." />
        </div>
      </div>
    </>
  );
}

function readPdf(file: File) {
  return new Promise<{ filename: string; content_base64: string }>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Could not read the supporting PDF."));
    reader.onload = () => {
      if (typeof reader.result !== "string") return reject(new Error("Could not read the supporting PDF."));
      resolve({ filename: file.name, content_base64: reader.result.split(",", 2)[1] });
    };
    reader.readAsDataURL(file);
  });
}

export default function Intake({ complete, close, intakeCoordinator, ref }: {
  ref?: Ref<LeaveGuard>;
  complete: (id: string) => void;
  close: () => void;
  intakeCoordinator: boolean;
}) {
  const [channel, selectChannel] = useState<Channel>(intakeCoordinator ? "fax" : "form");
  const checklist = useDocumentChecklist();
  const confirmation = useRef<HTMLDialogElement>(null);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const form = useRef<HTMLFormElement>(null);
  const dirty = useRef(false);
  function canDiscard() {
    return !pending && (!dirty.current || window.confirm("Discard unsaved request details and selected files?"));
  }
  useImperativeHandle(ref, () => ({ canDiscard, hasChanges: () => pending || dirty.current }));

  function setChannel(next: Channel) {
    if (next === channel || !canDiscard()) return;
    dirty.current = false;
    checklist.changeService(null);
    selectChannel(next);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const confirmed = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("name") === "confirm-incomplete";
    confirmation.current?.close();
    setPending(true);
    setNotice("");
    try {
      const data = new FormData(event.currentTarget);
      let result: IntakeResponse;
      if (channel === "fax") {
        if (!String(data.get("provider_id") ?? "").trim()) data.delete("provider_id");
        result = await post<IntakeResponse>("/api/intakes/fax", data);
      } else if (channel === "fhir") {
        const bundle = await importSubmission(data, true);
        const receipt = await api<FhirReceipt>("/api/fhir/Claim/$submit", {
          method: "POST", headers: { "Content-Type": "application/fhir+json" }, body: JSON.stringify(bundle),
        });
        result = receipt.entry[0].resource;
      } else {
        const payload = channel === "form" ? authorizationRequest(data) : await importSubmission(data);
        const attachments = data.getAll("attachments").filter((item): item is File => item instanceof File && !!item.name);
        const documents = "documents" in payload && Array.isArray(payload.documents) ? payload.documents : [];
        if (documents.length + attachments.length > 4) throw new Error("Submit at most four supporting documents.");
        if (attachments.some(file => !file.size || file.size > 40 * 1024 * 1024)) {
          throw new Error("Choose non-empty PDFs of up to 40 MiB each.");
        }
        for (const attachment of attachments) {
          if (await attachment.slice(0, 5).text() !== "%PDF-") {
            throw new Error("Choose a PDF for each supporting document.");
          }
        }
        if (channel === "form" && checklist.needsConfirmation && !confirmed) {
          confirmation.current?.showModal();
          return;
        }
        const files = await Promise.all(attachments.map(readPdf));
        result = await post<IntakeResponse>("/api/intakes/json", { ...payload, documents: [...documents, ...files] });
      }
      form.current?.reset();
      complete(result.id);
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="panel intake-panel" aria-labelledby="intake-title">
      <div className="panel-heading">
        <h2 id="intake-title">{intakeCoordinator ? "New intake" : "New Authorization Request"}</h2>
        <button type="button" className="icon-button on-light" disabled={pending} onClick={() => { if (canDiscard()) close(); }} aria-label="Close intake form"><Icon name="close" /></button>
      </div>
      <div className="segmented flex-wrap" role="group" aria-label="Intake channel">
        {!intakeCoordinator && (
          <button type="button" disabled={pending} aria-pressed={channel === "form"} onClick={() => { setChannel("form"); setNotice(""); }}>Request form</button>
        )}
        <button type="button" disabled={pending} aria-pressed={channel === "fax"} onClick={() => { setChannel("fax"); setNotice(""); }}>FAX PDF</button>
        <button type="button" disabled={pending} aria-pressed={channel === "json"} onClick={() => { setChannel("json"); setNotice(""); }}>
          {intakeCoordinator ? "Portal JSON" : "Import JSON (test)"}
        </button>
        <button type="button" disabled={pending} aria-pressed={channel === "fhir"} onClick={() => { setChannel("fhir"); setNotice(""); }}>
          Import FHIR Bundle (test)
        </button>
      </div>
      <form className="stack grid-cols-1" ref={form} onSubmit={submit} key={channel}
        onChange={event => {
          dirty.current = true;
          setNotice("");
          const input = event.target;
          if (channel !== "form" || !(input instanceof HTMLInputElement)) return;
          if (input.name === "plan_id") checklist.changeService(event.currentTarget);
          if (input.name === "attachments") checklist.changeFiles(input);
        }} autoComplete="off">
        {channel === "fax" ? (
          <>
            <IntakeLabel htmlFor="fax-file" label="Scanned PDF" />
            <FileInput id="fax-file" name="file" accept="application/pdf,.pdf" required />
            {intakeCoordinator && (
              <>
                <IntakeLabel htmlFor="provider-id" label="Provider ID" optional />
                <input id="provider-id" name="provider_id" type="text" maxLength={128} autoComplete="off" />
              </>
            )}
            <Urgency id="fax-urgency" />
          </>
        ) : channel === "fhir" ? (
          <>
            <p className="muted">Test an EHR submission with one FHIR R4 collection Bundle. Include one preauthorization Claim and embed any PDFs in the Bundle.</p>
            <IntakeLabel htmlFor="fhir-file" label="FHIR Bundle file" />
            <FileInput id="fhir-file" name="file" accept="application/fhir+json,application/json,.json" />
            <IntakeLabel htmlFor="fhir-json" label="Or paste a FHIR Bundle" />
            <textarea id="fhir-json" name="json" rows={5} spellCheck={false} />
            <small className="muted">A selected file takes priority. Use synthetic data only.</small>
          </>
        ) : (
          <>
            {channel === "form" ? <AuthorizationFields onCode={code => {
              dirty.current = true;
              checklist.changeService(form.current, code);
            }} /> : (
              <>
                <p className="muted">For demos and integration testing. A selected file takes priority over pasted JSON.</p>
                <IntakeLabel htmlFor="portal-file" label="Portal JSON file" />
                <FileInput id="portal-file" name="file" accept="application/json,.json" />
                <IntakeLabel htmlFor="portal-json" label="Or paste a JSON submission" />
                <textarea id="portal-json" name="json" rows={5} spellCheck={false} />
              </>
            )}
            <IntakeLabel htmlFor="portal-attachments" label="Supporting PDFs" optional={channel === "json"} />
            <FileInput id="portal-attachments" name="attachments" multiple accept="application/pdf,.pdf" aria-describedby="attachment-help" />
            <small id="attachment-help" className="muted">Up to four PDFs, 40 MiB each.</small>
            {channel === "form" && <DocumentChecklist checklist={checklist} />}
          </>
        )}
        {notice && <p className="error-panel" role="alert">{notice}</p>}
        <button type="submit" className="button primary" disabled={pending}>
          {pending ? "Submitting…" : "Submit request"} <Icon name="arrow" />
        </button>
        {channel === "form" && (
          <dialog ref={confirmation} aria-labelledby="incomplete-heading"
            className="m-auto w-[min(28rem,92vw)] rounded-xl bg-white p-5 text-slate-900 shadow-xl backdrop:bg-slate-900/40">
            <h2 id="incomplete-heading">Submit before confirming all records?</h2>
            {checklist.message && <p className="mt-3">{checklist.message}</p>}
            {checklist.missing.length > 0 && (
              <>
                <p className="mt-3">No PDF selected for these records</p>
                <ul className="list-disc pl-5 [overflow-wrap:anywhere]">
                  {checklist.missing.map(name => <li key={name}>{name}</li>)}
                </ul>
              </>
            )}
            <p className="mt-3">The review team may request more information. You can add documents to the same case after submission.</p>
            <div className="mt-4 flex flex-wrap gap-2">
              <button type="button" className="button" onClick={() => confirmation.current?.close()}>Review documents</button>
              <button type="submit" className="button primary" name="confirm-incomplete" disabled={pending}>Submit anyway</button>
            </div>
          </dialog>
        )}
      </form>
    </section>
  );
}
