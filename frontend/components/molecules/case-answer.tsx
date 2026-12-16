export function CaseAnswer({ text }: { text: string }) {
  const [heading, ...lines] = text.split(/\r?\n/);
  const plain = <p className="exchange-answer">{text}</p>;
  const criteria = [];
  const excerpts: string[] = [];
  for (const line of lines) {
    if (!line.trim()) continue;
    const match = /^\\?- (.+): (met|not_met|unclear) \((.+)\)$/.exec(line);
    if (match && !excerpts.length) {
      const [, description, status, source] = match;
      criteria.push({ description, status, source, details: [] as string[] });
    } else if (/^(Clinical|Policy) · p\. \d+ — /.test(line)) {
      excerpts.push(line);
    } else if (criteria.length && !excerpts.length && /^(  |&#x20; )/.test(line)) {
      criteria[criteria.length - 1].details.push(line.replace(/^(  |&#x20; )/, ""));
    } else {
      return plain;
    }
  }
  if (!criteria.length) return plain;

  const pending = [];
  const met = [];
  for (const [index, item] of criteria.entries()) {
    const confirmed = item.status === "met";
    const card = <div key={index} className="grid gap-1 rounded-md border border-slate-200 p-3">
      <strong className={confirmed ? "text-emerald-800" : "text-amber-800"}>
        {confirmed ? "Met" : item.status === "unclear" ? "Unclear" : "Not met"}
      </strong>
      {item.details.map((detail, i) => detail.startsWith("Documentation to verify: ") &&
        <strong key={i} className="text-slate-900">{detail}</strong>)}
      <p>{item.description}</p>
      {item.details.map((detail, i) => !detail.startsWith("Documentation to verify: ") &&
        <blockquote key={i} className="border-l-2 pl-2">{detail}</blockquote>)}
      <small>{item.source}</small>
    </div>;
    if (confirmed) met.push(card);
    else pending.push(card);
  }
  return <div className="exchange-answer grid gap-3 break-words">
    {pending}
    <p className="text-sm">{heading}</p>
    {met.length > 0 && <details open={!pending.length}>
      <summary className="cursor-pointer font-medium">Criteria met ({met.length})</summary>
      <div className="mt-2 grid gap-2">{met}</div>
    </details>}
    {excerpts.length > 0 && <details>
      <summary className="cursor-pointer font-medium">Source excerpts ({excerpts.length})</summary>
      {excerpts.map((excerpt, i) => <p key={i} className="mt-2 border-l-2 pl-2 text-sm">{excerpt}</p>)}
    </details>}
  </div>;
}
