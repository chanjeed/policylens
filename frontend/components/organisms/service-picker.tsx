"use client";

import { useRef, useState } from "react";
import IntakeLabel from "./intake-label";

// Synthetic services from dataset/synthetic_policies/policy_manifest.json.
const services = [
  ["SYN-SVC-001", "Lumbar MRI"],
  ["SYN-SVC-002", "Cataract Extraction"],
  ["SYN-SVC-003", "Total Knee Arthroplasty"],
  ["SYN-SVC-004", "Epidural Steroid Injection"],
  ["SYN-SVC-005", "Botulinum Toxin Injection"],
  ["SYN-SVC-006", "Positive Airway Pressure Device"],
  ["SYN-SVC-007", "Home Oxygen Equipment"],
  ["SYN-SVC-008", "Wheelchair Seating"],
  ["SYN-SVC-009", "Wound Care"],
  ["SYN-SVC-010", "Outpatient Physical Therapy"],
  ["SYN-SVC-011", "Shoulder MRI"],
  ["SYN-SVC-012", "Spinal Fusion"],
  ["SYN-SVC-013", "Knee Brace"],
  ["SYN-SVC-014", "Home Sleep Apnea Test"],
  ["SYN-SVC-015", "Continuous Glucose Monitor"],
  ["SYN-SVC-016", "Outpatient Occupational Therapy"],
  ["SYN-SVC-017", "Outpatient Speech Therapy"],
  ["SYN-SVC-018", "Home Nebulizer"],
  ["SYN-SVC-019", "Compression Garment"],
  ["SYN-SVC-020", "Low Vision Rehabilitation"],
].map(([code, name]) => ({ code, name }));

export default function ServicePicker({ onCode }: { onCode: (code: string) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [code, setCode] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const term = query.trim().toLowerCase();
  const matches = services.filter(item => code || (item.name + " " + item.code).toLowerCase().includes(term));

  function update(value: string, selected = "") {
    setQuery(value);
    setCode(selected);
    setActive(-1);
    setOpen(!selected);
    input.current?.setCustomValidity(value && !selected ? "Select a service from the list." : "");
    onCode(selected);
  }

  function choose(item: typeof services[number]) {
    update(item.name + " · " + item.code, item.code);
  }

  return (
    <div className="stack min-w-0">
      <IntakeLabel htmlFor="service-code" label="Service / Procedure" />
      <input type="hidden" name="service_code" value={code} />
      <div className="relative min-w-0">
        <input id="service-code" className="w-full" ref={input} role="combobox" required value={query}
          placeholder="Search by name or code" aria-autocomplete="list" aria-expanded={open}
          aria-controls={open ? "service-options" : undefined}
          aria-activedescendant={open ? matches[active]?.code : undefined}
          onFocus={event => { event.target.select(); setOpen(true); }}
          onClick={() => setOpen(true)}
          onBlur={() => { setOpen(false); setActive(-1); }}
          onChange={event => update(event.target.value)}
          onKeyDown={event => {
            if (event.nativeEvent.isComposing) return;
            if (event.key === "Escape" && open) {
              event.preventDefault();
              setOpen(false);
              setActive(-1);
            } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              event.preventDefault();
              setOpen(true);
              if (!matches.length) return;
              const next = event.key === "ArrowDown" ? (active + 1) % matches.length
                : active <= 0 ? matches.length - 1 : active - 1;
              setActive(next);
              document.getElementById(matches[next].code)?.scrollIntoView({ block: "nearest" });
            } else if (event.key === "Enter" && open && matches[active]) {
              event.preventDefault();
              choose(matches[active]);
            }
          }} />
        {open && <div className="absolute z-20 mt-1 max-h-56 w-full overflow-auto rounded-lg border bg-white shadow-lg">
          <ul id="service-options" role="listbox" aria-label="Services">
            {matches.map((item, index) => (
              <li key={item.code} id={item.code} role="option" aria-selected={item.code === code}
                className={`cursor-pointer px-3 py-2 text-sm hover:bg-sky-50 ${active === index ? "bg-sky-100" : ""}`}
                onMouseDown={event => event.preventDefault()} onClick={() => choose(item)}>
                {item.name}<small className="muted block">{item.code}</small>
              </li>
            ))}
          </ul>
          {!matches.length && <p className="p-3 text-sm" role="status">No matching services.</p>}
        </div>}
      </div>
    </div>
  );
}
