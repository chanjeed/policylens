"use client";

import * as Tooltip from "@radix-ui/react-tooltip";
import { Info } from "lucide-react";
import { useRef, useState } from "react";

const hints = {
  "Member ID": {
    help: "Enter the patient’s insurance member number from their insurance card or eligibility record.",
    example: "SYN-MEMBER-004",
  },
  "Plan ID": {
    help: "Enter the plan covering this service. Check the patient’s coverage record for the plan identifier.",
    example: "DEMO-HEALTH",
  },
  "Service code": {
    help: "Enter the code for the test, procedure or treatment requested on the clinician’s order.",
    example: "SYN-SVC-001 (lumbar MRI)",
  },
  "Service date": {
    help: "Use the planned date of the test or treatment from the appointment record. Leave blank if unscheduled.",
    example: "January 6, 2027",
  },
  "Diagnosis codes": {
    help: "Copy the diagnosis codes that explain the request from the clinical record. Enter up to 30, separated by commas.",
    example: "M54.50, M54.16",
  },
  "Urgency": {
    help: "Use the priority on the clinician’s request. The demo counts the decision deadline from first receipt.",
    example: "Standard (7 days) or Expedited (72 hours)",
  },
  "External request ID": {
    help: "Use the provider’s reference from the original request. Reuse it for the same case across FAX, portal and FHIR.",
    example: "MRI-1044",
  },
  "Supporting PDFs": {
    help: "Attach evidence from the patient’s chart, such as clinical notes or test results. Include up to four PDFs, 40 MiB each.",
    example: "clinical-note.pdf",
  },
  "Scanned PDF": {
    help: "Choose the complete request from the incoming fax or scanner. PolicyLens reads the PDF to extract intake details.",
    example: "fax-request.pdf",
  },
  "Provider ID": {
    help: "Match the sender on the fax to their PolicyLens provider account. Leaving this blank assigns the request to the demo provider.",
    example: "provider-demo",
  },
  "Portal JSON file": {
    help: "Choose a single request exported in the PolicyLens portal format. A selected file takes priority over pasted JSON.",
    example: "portal.json",
  },
  "Or paste a JSON submission": {
    help: "Copy one complete request object from a portal export. Leave the file picker empty to use this text.",
    example: `{
  "member_id": "SYN-MEMBER-004",
  "plan_id": "DEMO-HEALTH",
  "service_code": "SYN-SVC-001",
  "diagnosis_codes": ["M54.50"]
}`,
  },
  "FHIR Bundle file": {
    help: "Choose a FHIR R4 collection exported from an electronic health record. Include one preauthorization Claim and embed any PDFs.",
    example: "fhir-request.json",
  },
  "Or paste a FHIR Bundle": {
    help: "Paste the complete JSON Bundle from an electronic health record export. Leave the file picker empty. Include the linked patient, provider, insurer and coverage.",
    example: "Copy the contents of backend/tests/fhir-request.json",
  },
};

type Props = { htmlFor: string; label: keyof typeof hints; optional?: boolean };

export default function IntakeLabel({ htmlFor, label, optional }: Props) {
  const { help, example } = hints[label];
  const [mode, setMode] = useState<"preview" | "active" | null>(null);
  const wasActive = useRef(false);

  return (
    <div className="flex items-center gap-1">
      <label htmlFor={htmlFor}>{label}{optional && <span className="muted"> (optional)</span>}</label>
      <Tooltip.Provider delayDuration={200}>
        <Tooltip.Root open={mode !== null} onOpenChange={open => setMode(open ? "preview" : null)}>
          <Tooltip.Trigger
            type="button"
            className="mt-1 inline-flex size-6 shrink-0 items-center justify-center rounded-full text-slate-500 hover:bg-indigo-50 hover:text-indigo-700 focus-visible:text-indigo-700 aria-expanded:bg-indigo-50 aria-expanded:text-indigo-700 pointer-coarse:size-9"
            aria-expanded={mode !== null}
            onPointerDown={() => { wasActive.current = mode === "active"; }}
            onClick={event => {
              // Radix closes on pointer down, before a click or tap reaches this button.
              event.preventDefault();
              const dismiss = event.detail === 0 ? mode === "active" : wasActive.current;
              setMode(dismiss ? null : "active");
            }}
          >
            <Info aria-hidden="true" size={16} />
            <span className="sr-only">Help for {label}</span>
          </Tooltip.Trigger>
          <Tooltip.Portal>
            <Tooltip.Content
              sideOffset={5}
              collisionPadding={12}
              className="z-50 w-72 max-w-[calc(100vw-24px)] rounded-lg bg-slate-900 px-4 py-3 text-sm leading-5 text-white shadow-lg"
            >
              {help}
              <div className="mt-2 text-indigo-100 whitespace-pre-wrap [overflow-wrap:anywhere]">
                <strong className="block text-xs tracking-wide text-indigo-200">Example</strong>
                {example}
              </div>
              <Tooltip.Arrow className="fill-slate-900" />
            </Tooltip.Content>
          </Tooltip.Portal>
        </Tooltip.Root>
      </Tooltip.Provider>
    </div>
  );
}
