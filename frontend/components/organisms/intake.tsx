"use client";

import { useRef, useState, type FormEvent } from "react";
import Icon from "@/components/atoms/icon";
import { errorText } from "@/lib/presentation";
import { post } from "@/services/api";
import type { ReviewCase } from "@/types/workbench";

type IntakeResponse = ReviewCase | { case: ReviewCase; duplicate?: boolean } | { case_id?: string; duplicate?: boolean };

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

export default function Intake({ complete, close, intakeCoordinator }: {
  complete: (id?: string) => void;
  close: () => void;
  intakeCoordinator: boolean;
}) {
  const [channel, setChannel] = useState<"fax" | "json">("fax");
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const form = useRef<HTMLFormElement>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setNotice("");
    try {
      const data = new FormData(event.currentTarget);
      let result: IntakeResponse;
      if (channel === "fax") {
        for (const field of ["external_id", "provider_id"]) {
          if (!String(data.get(field) ?? "").trim()) data.delete(field);
        }
        result = await post<IntakeResponse>("/api/intakes/fax", data);
      } else {
        const file = data.get("file");
        const fromFile = file instanceof File && file.size > 0;
        const input = fromFile ? await file.text() : String(data.get("json") ?? "");
        let payload: unknown;
        try {
          payload = JSON.parse(input);
        } catch {
          throw new Error("Choose a valid JSON file or paste one submission object.");
        }
        if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
          throw new Error("The portal submission must be one JSON object.");
        }
        const attachments = data.getAll("attachments").filter((item): item is File => item instanceof File && item.size > 0);
        const documents = "documents" in payload && Array.isArray(payload.documents) ? payload.documents : [];
        if (documents.length + attachments.length > 4) throw new Error("Submit at most four supporting documents.");
        if (attachments.length) {
          payload = { ...payload, documents: [...documents, ...await Promise.all(attachments.map(readPdf))] };
        }
        result = await post<IntakeResponse>("/api/intakes/json", payload);
      }
      const id = "case" in result ? result.case.id : "id" in result ? result.id : result.case_id;
      form.current?.reset();
      complete(id);
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="panel intake-panel" aria-labelledby="intake-title">
      <div className="panel-heading">
        <h2 id="intake-title">New intake</h2>
        <button type="button" className="icon-button on-light" onClick={close} aria-label="Close intake form"><Icon name="close" /></button>
      </div>
      <div className="segmented" role="group" aria-label="Intake channel">
        <button type="button" disabled={pending} aria-pressed={channel === "fax"} onClick={() => { setChannel("fax"); setNotice(""); }}>FAX PDF</button>
        <button type="button" disabled={pending} aria-pressed={channel === "json"} onClick={() => { setChannel("json"); setNotice(""); }}>Portal JSON</button>
      </div>
      <form className="stack" ref={form} onSubmit={submit} key={channel}>
        {channel === "fax" ? (
          <>
            <label htmlFor="fax-file">Scanned PDF</label>
            <input id="fax-file" name="file" type="file" accept="application/pdf,.pdf" required />
            <label htmlFor="external-id">External request ID <span className="muted">(optional)</span></label>
            <input id="external-id" name="external_id" type="text" maxLength={128} autoComplete="off" />
            {intakeCoordinator && (
              <>
                <label htmlFor="provider-id">Provider ID <span className="muted">(optional)</span></label>
                <input id="provider-id" name="provider_id" type="text" maxLength={128} autoComplete="off" />
              </>
            )}
            <label htmlFor="fax-urgency">Urgency</label>
            <select id="fax-urgency" name="urgency">
              <option value="standard">Standard</option>
              <option value="expedited">Expedited</option>
            </select>
          </>
        ) : (
          <>
            <label htmlFor="portal-file">Portal JSON file</label>
            <input id="portal-file" name="file" type="file" accept="application/json,.json" />
            <label htmlFor="portal-json">Or paste a JSON submission</label>
            <textarea id="portal-json" name="json" rows={5} spellCheck={false} />
            <label htmlFor="portal-attachments">Supporting PDFs <span className="muted">(optional)</span></label>
            <input id="portal-attachments" name="attachments" type="file" multiple accept="application/pdf,.pdf" />
          </>
        )}
        {notice && <p className="error-panel" role="alert">{notice}</p>}
        <button type="submit" className="button primary" disabled={pending}>
          {pending ? "Submitting…" : "Submit request"} <Icon name="arrow" />
        </button>
      </form>
    </section>
  );
}
