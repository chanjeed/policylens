"use client";

import { useEffect, useRef, useState, type ComponentPropsWithoutRef } from "react";

type FileInputProps = Pick<ComponentPropsWithoutRef<"input">,
  "id" | "name" | "accept" | "required" | "multiple" | "aria-describedby">;

export default function FileInput(props: FileInputProps) {
  const input = useRef<HTMLInputElement>(null);
  const [selection, setSelection] = useState("");

  useEffect(() => {
    const form = input.current?.form;
    const clear = () => setSelection("");
    form?.addEventListener("reset", clear);
    return () => form?.removeEventListener("reset", clear);
  }, []);

  return (
    <div className="file-input">
      <input {...props} ref={input} type="file" title="" onChange={event => {
        const files = event.currentTarget.files;
        setSelection(files && files.length > 1 ? `${files.length} files selected` : files?.[0]?.name ?? "");
      }} />
      <span aria-hidden="true">{props.multiple ? "Choose files" : "Choose file"}</span>
      <span aria-hidden="true">{selection || "No file selected"}</span>
    </div>
  );
}
